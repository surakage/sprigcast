package com.slothbloom.sprigcast_companion

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioAttributes
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.media.AudioFocusRequest
import android.media.MediaPlayer
import android.media.audiofx.LoudnessEnhancer
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import io.flutter.plugin.common.MethodChannel
import java.io.File

/**
 * Read Chat Aloud (user 2026-12-11): chat lines spoken into the streamer's headphones only. With no headphones the
 * phone's speaker would reach the mic, so speaking stops the moment the last headphones go away.
 *
 * - Headphones: wired, USB-C, Bluetooth (A2DP/SCO/LE) and hearing aids, watched with an AudioDeviceCallback.
 * - Speech: played as media ([voice]), so it follows the phone's volume buttons, and marked so no app may capture it:
 *   the stream's own sound capture leaves it out and viewers never hear it. It was USAGE_ASSISTANT until 2026-12-17
 *   ("The read aloud is still low"): newer Android gives the assistant its own volume, apart from media.
 *   It never asks for call mode, so a Bluetooth headset's mic is not pulled in.
 * - Dart sends one line at a time ("say") and gets "done" when it ends; "headphones" {on} on every change.
 * - Route (user 2026-12-15, S26 + Bluetooth earbuds: the engine said it played at volume 100% yet nothing was
 *   heard): "direct" (default) has the engine write the line to a file and plays it on the headphones themselves
 *   (setPreferredDevice: wired, then Bluetooth music, LE, USB, hearing aid; never a call headset or the speaker),
 *   logging the device it really played on. "engine" lets the speech engine play it as before. Dart keeps the pick
 *   (Test Voice's "Did You Hear It?" No swaps it).
 * - Loud enough over music (user 2026-12-17: "If listening to something n it starts i barely hear it"): while a line
 *   plays, other apps' sound is ducked (transient audio focus, may duck), held 1.5 s between lines so music doesn't
 *   bob up and down. Never while the phone's own sound goes into a stream or to SprigCast, so viewers never hear the
 *   game dip. A line played on the headphones also gets +[BOOST_MB] of loudness (LoudnessEnhancer, it limits peaks).
 * - Still low (user 2026-12-17, build 400): the written line is first raised so its loudest sound sits just under
 *   full level (speech engines write well under it, up to +18 dB, peaks soft-limited), then boosted; the engine's own
 *   playback ("engine" route) gets the boost too, on its own audio session.
 */
object ReadAloud {
    private const val TAG = "ReadAloud"
    private const val BOOST_MB = 1200 // +12 dB on top, limited: speech is quiet even at full level
    private const val MOST_GAIN = 8.0 // +18 dB at most when raising a written line
    private var channel: MethodChannel? = null
    private var app: Context? = null
    private var tts: TextToSpeech? = null
    private var ready = false
    private var pending: String? = null
    private var watching = false
    private val main = Handler(Looper.getMainLooper())

    private val HEADPHONES = buildSet {
        add(AudioDeviceInfo.TYPE_WIRED_HEADSET)
        add(AudioDeviceInfo.TYPE_WIRED_HEADPHONES)
        add(AudioDeviceInfo.TYPE_BLUETOOTH_A2DP)
        add(AudioDeviceInfo.TYPE_BLUETOOTH_SCO)
        if (Build.VERSION.SDK_INT >= 26) add(AudioDeviceInfo.TYPE_USB_HEADSET)
        if (Build.VERSION.SDK_INT >= 28) add(AudioDeviceInfo.TYPE_HEARING_AID)
        if (Build.VERSION.SDK_INT >= 31) add(AudioDeviceInfo.TYPE_BLE_HEADSET)
    }

    fun attach(context: Context, ch: MethodChannel) {
        app = context.applicationContext
        channel = ch
        ch.setMethodCallHandler { call, result ->
            when (call.method) {
                "headphones" -> { watch(); result.success(headphones()) }
                "say" -> {
                    logNext = call.argument<Boolean>("log") == true
                    say(call.argument<String>("text") ?: "")
                    result.success(null)
                }
                "volume" -> { watch(); result.success(volumePct()) }
                "route" -> { direct = call.argument<String>("mode") != "engine"; result.success(null) }
                "stop" -> { tts?.stop(); stopPlayer(); unduck(); pending = null; result.success(null) }
                else -> result.notImplemented()
            }
        }
    }

    fun headphones(): Boolean {
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return false
        return am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any { it.type in HEADPHONES }
    }

    private var last: Boolean? = null

    /** How the voice plays: at the media volume, and never captured (capture only exists from Android 10 on). */
    private fun voice(): AudioAttributes = AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_MEDIA)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
        .apply { if (Build.VERSION.SDK_INT >= 29) setAllowedCapturePolicy(AudioAttributes.ALLOW_CAPTURE_BY_NONE) }
        .build()

    /** The separate assistant volume for the log, where the phone has one (11 = STREAM_ASSISTANT, not public). */
    private fun assistantVolume(): String {
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return "?"
        return try { "${am.getStreamVolume(11)} of ${am.getStreamMaxVolume(11)}" } catch (_: Exception) { "none" }
    }

    /** The media volume in percent: the voice plays at it (0 = silent, no other sign). */
    fun volumePct(): Int? {
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return null
        val most = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        if (most <= 0) return null
        return am.getStreamVolume(AudioManager.STREAM_MUSIC) * 100 / most
    }

    /** Output devices by name for the log (types only, never device names). */
    private fun outputs(): String {
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return "?"
        return am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).filter { it.type in HEADPHONES }.joinToString { kind(it.type) }
            .ifEmpty { "none" } + ", mode ${am.mode}" + if (am.isBluetoothScoOn) ", call audio on" else ""
    }

    private fun kind(type: Int) = when (type) {
        AudioDeviceInfo.TYPE_WIRED_HEADSET, AudioDeviceInfo.TYPE_WIRED_HEADPHONES -> "wired"
        AudioDeviceInfo.TYPE_BLUETOOTH_A2DP -> "bluetooth"
        AudioDeviceInfo.TYPE_BLUETOOTH_SCO -> "bluetooth call"
        AudioDeviceInfo.TYPE_BUILTIN_SPEAKER -> "phone speaker"
        AudioDeviceInfo.TYPE_BUILTIN_EARPIECE -> "phone earpiece"
        26 -> "bluetooth LE"
        22 -> "USB headset"
        else -> "type $type"
    }

    /** Play on the headphones ourselves (true) or let the speech engine play (false). */
    private var direct = true
    private var player: MediaPlayer? = null
    private var boost: LoudnessEnhancer? = null

    /** The phone's own sound is being shared (a stream or SprigCast hears it): ducking would dip it for viewers. */
    private fun soundShared(): Boolean = PhoneLive.sharesSound() || DirectScreen.sharesSound() || ScreenSound.sharesSound()

    private var focus: AudioFocusRequest? = null
    private var focusLegacy: AudioManager.OnAudioFocusChangeListener? = null
    private var ducking = false
    private val letGo = Runnable { unduck() }

    /** Other apps' sound goes quieter while lines are read, unless the phone's own sound is being shared. */
    private fun duck() {
        main.removeCallbacks(letGo)
        if (ducking || soundShared()) return
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        val got = try {
            if (Build.VERSION.SDK_INT >= 26) {
                val r = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
                    .setAudioAttributes(voice())
                    .setOnAudioFocusChangeListener {}
                    .build()
                focus = r
                am.requestAudioFocus(r)
            } else {
                val l = AudioManager.OnAudioFocusChangeListener {}
                focusLegacy = l
                @Suppress("DEPRECATION")
                am.requestAudioFocus(l, AudioManager.STREAM_MUSIC, AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
            }
        } catch (_: Exception) {
            AudioManager.AUDIOFOCUS_REQUEST_FAILED
        }
        ducking = got == AudioManager.AUDIOFOCUS_REQUEST_GRANTED
        if (ducking && logging != null) AppLog.i(TAG, "other sound ducked while lines are read")
    }

    private fun unduck() {
        main.removeCallbacks(letGo)
        if (!ducking) return
        ducking = false
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        try {
            if (Build.VERSION.SDK_INT >= 26) focus?.let { am.abandonAudioFocusRequest(it) }
            else focusLegacy?.let { @Suppress("DEPRECATION") am.abandonAudioFocus(it) }
        } catch (_: Exception) {}
        focus = null
        focusLegacy = null
    }
    private val files = HashMap<String, File>()

    /** The headphones to play on: wired first (what's plugged in is worn), then Bluetooth music, LE, USB, aids. */
    private fun headphoneDevice(): AudioDeviceInfo? {
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return null
        val all = am.getDevices(AudioManager.GET_DEVICES_OUTPUTS)
        val order = buildList {
            add(AudioDeviceInfo.TYPE_WIRED_HEADPHONES)
            add(AudioDeviceInfo.TYPE_WIRED_HEADSET)
            add(AudioDeviceInfo.TYPE_BLUETOOTH_A2DP)
            if (Build.VERSION.SDK_INT >= 31) add(AudioDeviceInfo.TYPE_BLE_HEADSET)
            if (Build.VERSION.SDK_INT >= 26) add(AudioDeviceInfo.TYPE_USB_HEADSET)
            if (Build.VERSION.SDK_INT >= 28) add(AudioDeviceInfo.TYPE_HEARING_AID)
        }
        for (t in order) all.firstOrNull { it.type == t }?.let { return it }
        return null
    }

    /** The engine's own playback: one audio session for all its lines, with the same loudness boost. */
    private var engineSession = 0
    private var engineEnhancer: LoudnessEnhancer? = null
    private fun engineBoost(): Int? {
        if (engineSession != 0) return engineSession
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return null
        return try {
            val id = am.generateAudioSessionId()
            engineEnhancer = LoudnessEnhancer(id).apply { setTargetGain(BOOST_MB); enabled = true }
            engineSession = id
            id
        } catch (e: Exception) {
            AppLog.i(TAG, "no loudness boost for the engine: ${e.javaClass.simpleName}")
            null
        }
    }

    /** Raises a written 16-bit WAV line so its loudest sound sits just under full level (at most [MOST_GAIN]), soft
     *  limiting anything that would clip. Returns the dB raised (0 when it can't read the file). */
    internal fun louder(f: File): Double {
        try {
            val b = f.readBytes()
            if (b.size < 44 || String(b, 0, 4, Charsets.US_ASCII) != "RIFF" || String(b, 8, 4, Charsets.US_ASCII) != "WAVE") return 0.0
            fun le16(i: Int) = (b[i].toInt() and 0xff) or (b[i + 1].toInt() shl 8)
            fun le32(i: Int) = (b[i].toInt() and 0xff) or ((b[i + 1].toInt() and 0xff) shl 8) or
                ((b[i + 2].toInt() and 0xff) shl 16) or ((b[i + 3].toInt() and 0xff) shl 24)
            var at = 12
            var bits = 0
            var start = -1
            var length = 0
            while (at + 8 <= b.size) {
                val id = String(b, at, 4, Charsets.US_ASCII)
                val size = le32(at + 4)
                if (id == "fmt " && at + 8 + 16 <= b.size) {
                    if (le16(at + 8) != 1) return 0.0 // not plain PCM
                    bits = le16(at + 8 + 14)
                } else if (id == "data") {
                    start = at + 8
                    length = minOf(if (size < 0) Int.MAX_VALUE else size, b.size - start)
                    break
                }
                if (size < 0) return 0.0
                at += 8 + size + (size and 1)
            }
            if (bits != 16 || start < 0 || length < 2) return 0.0
            val n = length / 2
            var peak = 1
            for (k in 0 until n) {
                val v = (b[start + 2 * k].toInt() and 0xff) or (b[start + 2 * k + 1].toInt() shl 8)
                val a = if (v < 0) -v else v
                if (a > peak) peak = a
            }
            val gain = minOf(MOST_GAIN, 29_000.0 / peak)
            if (gain <= 1.05) return 0.0
            for (k in 0 until n) {
                val i = start + 2 * k
                val v = ((b[i].toInt() and 0xff) or (b[i + 1].toInt() shl 8)) * gain
                // soft knee above ~0.8 of full level, so a raised peak never cracks
                val knee = 26_000.0
                val a = kotlin.math.abs(v)
                val out = if (a <= knee) v else Math.signum(v) * (knee + (32_000.0 - knee) * kotlin.math.tanh((a - knee) / (32_000.0 - knee)))
                val o = out.toInt().coerceIn(-32768, 32767)
                b[i] = o.toByte()
                b[i + 1] = (o shr 8).toByte()
            }
            f.writeBytes(b)
            return 20 * kotlin.math.log10(gain)
        } catch (_: Exception) {
            return 0.0
        }
    }

    private fun stopPlayer() {
        boost?.let { try { it.release() } catch (_: Exception) {} }
        boost = null
        val p = player ?: return
        player = null
        try { p.stop() } catch (_: Exception) {}
        try { p.release() } catch (_: Exception) {}
    }

    /** The engine wrote [id]'s line to its file: play it on the headphones. */
    private fun play(id: String) {
        val f = files.remove(id) ?: return ended(id, "finished")
        val device = headphoneDevice()
        if (device == null) { f.delete(); return ended(id, "not played: no headphones") }
        stopPlayer()
        val p = MediaPlayer()
        player = p
        try {
            p.setAudioAttributes(voice())
            val raised = louder(f)
            if (id == logging) AppLog.i(TAG, "line raised ${"%.1f".format(raised)} dB before playing")
            p.setDataSource(f.path)
            p.setPreferredDevice(device)
            p.setOnCompletionListener {
                if (player === p) stopPlayer()
                f.delete()
                ended(id, "finished")
            }
            p.setOnErrorListener { _, what, extra ->
                if (player === p) stopPlayer()
                f.delete()
                ended(id, "error playing $what/$extra")
                true
            }
            p.prepare()
            boost = try {
                LoudnessEnhancer(p.audioSessionId).apply { setTargetGain(BOOST_MB); enabled = true }
            } catch (e: Exception) {
                if (id == logging) AppLog.i(TAG, "no loudness boost: ${e.javaClass.simpleName}")
                null
            }
            p.start()
            if (id == logging) {
                started = true
                main.postDelayed({
                    val on = try { p.routedDevice } catch (_: Exception) { null }
                    AppLog.i(TAG, "line playing on ${on?.let { kind(it.type) } ?: "?"} (asked for ${kind(device.type)}, volume ${volumePct()}%)")
                }, 300)
            }
        } catch (e: Exception) {
            if (player === p) stopPlayer()
            f.delete()
            ended(id, "error playing ${e.javaClass.simpleName}")
        }
    }

    /** The next line's start, end or error goes in the log (first line of a stream, and test lines). */
    private var logNext = false
    private var logging: String? = null
    private var started = false

    private fun watch() {
        if (watching) return
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        watching = true
        val volumes = object : BroadcastReceiver() {
            override fun onReceive(c: Context?, i: Intent?) {
                if (i?.getIntExtra("android.media.EXTRA_VOLUME_STREAM_TYPE", -1) != AudioManager.STREAM_MUSIC) return
                channel?.invokeMethod("volume", mapOf("pct" to volumePct()))
            }
        }
        val filter = IntentFilter("android.media.VOLUME_CHANGED_ACTION")
        if (Build.VERSION.SDK_INT >= 33) {
            app?.registerReceiver(volumes, filter, Context.RECEIVER_EXPORTED)
        } else {
            app?.registerReceiver(volumes, filter)
        }
        am.registerAudioDeviceCallback(object : AudioDeviceCallback() {
            override fun onAudioDevicesAdded(added: Array<out AudioDeviceInfo>) = changed()
            override fun onAudioDevicesRemoved(removed: Array<out AudioDeviceInfo>) = changed()
        }, main)
    }

    private fun changed() {
        val now = headphones()
        if (now == last) return
        val first = last == null
        last = now
        AppLog.i(TAG, if (first) "headphones at start: ${if (now) "connected" else "none"}" else "headphones ${if (now) "connected" else "gone"}")
        if (!now && !first && (tts?.isSpeaking == true || pending != null)) AppLog.i(TAG, "stopped reading: headphones gone")
        if (!now) { tts?.stop(); stopPlayer(); pending = null } // never on the speaker, where the mic would hear it
        channel?.invokeMethod("headphones", mapOf("on" to now))
    }

    /** When the speech engine last failed to start: tried again on a later line, at most every 30 s. */
    private var failedAt = 0L

    private fun say(text: String) {
        if (text.isBlank()) return done()
        if (!headphones()) {
            if (logNext) { logNext = false; AppLog.i(TAG, "line not spoken: no headphones") }
            return done()
        }
        val t = tts
        if (t == null) {
            if (System.currentTimeMillis() - failedAt < 30_000) {
                if (logNext) { logNext = false; AppLog.i(TAG, "line not spoken: speech engine failed under 30 s ago") }
                return done()
            }
            pending = text
            tts = TextToSpeech(app) { status ->
                main.post {
                    ready = status == TextToSpeech.SUCCESS
                    if (!ready) {
                        // was stuck here for good: tts stayed set and not ready, so later lines waited forever
                        AppLog.i(TAG, "speech engine didn't start ($status)")
                        try { tts?.shutdown() } catch (_: Exception) {}
                        tts = null
                        failedAt = System.currentTimeMillis()
                        pending = null
                        done()
                        return@post
                    }
                    tts?.setAudioAttributes(voice())
                    tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                        override fun onStart(id: String?) {
                            if (id == logging && id !in files) {
                                started = true
                                AppLog.i(TAG, "line started playing (volume ${volumePct()}%, headphones ${outputs()})")
                            }
                        }
                        override fun onDone(id: String?) = main.post {
                            if (id != null && id in files) play(id) else ended(id, "finished")
                        }.let {}
                        @Deprecated("old API") override fun onError(id: String?) = main.post { ended(id, "error") }.let {}
                        override fun onError(id: String?, errorCode: Int) = main.post { ended(id, "error $errorCode") }.let {}
                        override fun onStop(id: String?, interrupted: Boolean) = main.post { ended(id, "stopped") }.let {}
                    })
                    pending?.let { speak(it) }
                    pending = null
                }
            }
            return
        }
        if (!ready) { pending = text; return }
        speak(text)
    }

    private var n = 0

    private fun speak(text: String) {
        val id = "line${++n}"
        if (logNext) {
            logNext = false
            logging = id
            started = false
            AppLog.i(TAG, "line handed to ${tts?.defaultEngine ?: "?"} (${if (direct) "played on the headphones" else "engine plays it"}, volume ${volumePct()}%, assistant volume ${assistantVolume()}, headphones ${outputs()}, phone sound shared ${soundShared()})")
        }
        duck()
        val folder = app?.cacheDir
        if (direct && folder != null && headphoneDevice() != null) {
            val f = File(folder, "read-aloud-${n % 2}.wav")
            files.clear()
            files[id] = f
            val made = tts?.synthesizeToFile(text, Bundle(), f, id) ?: TextToSpeech.ERROR
            if (made == TextToSpeech.SUCCESS) return
            files.remove(id)
            AppLog.i(TAG, "couldn't write the line to play it on the headphones ($made); the engine plays it")
        }
        val params = Bundle()
        engineBoost()?.let { params.putInt(TextToSpeech.Engine.KEY_PARAM_SESSION_ID, it) }
        val r = tts?.speak(text, TextToSpeech.QUEUE_FLUSH, params, id) ?: TextToSpeech.ERROR
        if (r != TextToSpeech.SUCCESS) {
            AppLog.i(TAG, "line not spoken ($r)")
            done()
        }
    }

    private fun ended(id: String?, how: String) {
        if (id != null && id == logging) {
            logging = null
            AppLog.i(TAG, if (started) "line $how" else "line $how without ever playing")
        } else if (how.startsWith("error")) {
            AppLog.i(TAG, "line $how")
        }
        done()
    }

    private fun done() {
        // the next line usually follows at once: let other sound back up only after a short quiet
        main.removeCallbacks(letGo)
        if (ducking) main.postDelayed(letGo, 1500)
        channel?.invokeMethod("done", null)
    }
}
