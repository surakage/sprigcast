package com.slothbloom.sprigcast_companion

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioAttributes
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import io.flutter.plugin.common.MethodChannel

/**
 * Read Chat Aloud (user 2026-12-11): chat lines spoken into the streamer's headphones only. With no headphones the
 * phone's speaker would reach the mic, so speaking stops the moment the last headphones go away.
 *
 * - Headphones: wired, USB-C, Bluetooth (A2DP/SCO/LE) and hearing aids, watched with an AudioDeviceCallback.
 * - Speech: TextToSpeech with USAGE_ASSISTANT, which the stream's own sound capture (media, game, unknown) leaves out,
 *   so viewers never hear it. It never asks for call mode, so a Bluetooth headset's mic is not pulled in.
 * - Dart sends one line at a time ("say") and gets "done" when it ends; "headphones" {on} on every change.
 */
object ReadAloud {
    private const val TAG = "ReadAloud"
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
                "stop" -> { tts?.stop(); pending = null; result.success(null) }
                else -> result.notImplemented()
            }
        }
    }

    fun headphones(): Boolean {
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return false
        return am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any { it.type in HEADPHONES }
    }

    private var last: Boolean? = null

    /** The media volume in percent: speech with USAGE_ASSISTANT plays at it on phones (0 = silent, no other sign). */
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
        else -> "type $type"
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
        if (!now) { tts?.stop(); pending = null } // never on the speaker, where the mic would hear it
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
                    tts?.setAudioAttributes(
                        AudioAttributes.Builder()
                            .setUsage(AudioAttributes.USAGE_ASSISTANT)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .build(),
                    )
                    tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                        override fun onStart(id: String?) {
                            if (id == logging) {
                                started = true
                                AppLog.i(TAG, "line started playing (volume ${volumePct()}%, headphones ${outputs()})")
                            }
                        }
                        override fun onDone(id: String?) = main.post { ended(id, "finished") }.let {}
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
            AppLog.i(TAG, "line handed to ${tts?.defaultEngine ?: "?"} (volume ${volumePct()}%, headphones ${outputs()})")
        }
        val r = tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, id) ?: TextToSpeech.ERROR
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
        channel?.invokeMethod("done", null)
    }
}
