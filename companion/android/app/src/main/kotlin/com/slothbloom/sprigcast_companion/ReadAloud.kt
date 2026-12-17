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
 * - Speech: TextToSpeech played as media ([voice]), so it follows the phone's volume buttons, and marked so no app may
 *   capture it: the stream's own sound capture leaves it out and viewers never hear it. It was USAGE_ASSISTANT until
 *   2026-12-17 ("The read aloud is still low"): Android 17 gives that its own volume, apart from the media volume.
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
 *   game dip. Every line also gets +[BOOST_MB] of loudness (LoudnessEnhancer, it limits peaks), on both routes.
 */
object ReadAloud {
    private const val TAG = "ReadAloud"
    private const val BOOST_MB = 900 // +9 dB: speech engines write their lines well under full level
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

    /** +[BOOST_MB] on the sound session [id]'s line plays in. */
    private fun boost(session: Int, id: String) {
        unboost()
        boost = try {
            LoudnessEnhancer(session).apply { setTargetGain(BOOST_MB); enabled = true }
        } catch (e: Exception) {
            if (id == logging) AppLog.i(TAG, "no loudness boost: ${e.javaClass.simpleName}")
            null
        }
    }

    private fun unboost() {
        boost?.let { try { it.release() } catch (_: Exception) {} }
        boost = null
    }

    private fun stopPlayer() {
        unboost()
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
            boost(p.audioSessionId, id)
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
        // the engine plays it in a sound session of ours, so this route gets the boost too
        val how = Bundle()
        val session = (app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager)?.generateAudioSessionId() ?: 0
        if (session > 0) {
            how.putInt(TextToSpeech.Engine.KEY_PARAM_SESSION_ID, session)
            boost(session, id)
        }
        val r = tts?.speak(text, TextToSpeech.QUEUE_FLUSH, how, id) ?: TextToSpeech.ERROR
        if (r != TextToSpeech.SUCCESS) {
            unboost()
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
        if (player == null && id == "line$n") unboost() // not a stopped line before it, heard of late
        done()
    }

    private fun done() {
        // the next line usually follows at once: let other sound back up only after a short quiet
        main.removeCallbacks(letGo)
        if (ducking) main.postDelayed(letGo, 1500)
        channel?.invokeMethod("done", null)
    }
}
