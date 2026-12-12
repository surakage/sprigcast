package com.slothbloom.sprigcast_companion

import android.content.Context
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
                "say" -> { say(call.argument<String>("text") ?: ""); result.success(null) }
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

    private fun watch() {
        if (watching) return
        val am = app?.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        watching = true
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
        if (!headphones()) return done()
        val t = tts
        if (t == null) {
            if (System.currentTimeMillis() - failedAt < 30_000) return done()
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
                            if (!spokeOnce) { spokeOnce = true; AppLog.i(TAG, "first line heard (speech started)") }
                        }
                        override fun onDone(id: String?) = main.post { done() }.let {}
                        @Deprecated("old API") override fun onError(id: String?) = main.post { done() }.let {}
                        override fun onStop(id: String?, interrupted: Boolean) = main.post { done() }.let {}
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

    private var spokeOnce = false

    private fun speak(text: String) {
        val r = tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, "line${++n}") ?: TextToSpeech.ERROR
        if (r != TextToSpeech.SUCCESS) {
            AppLog.i(TAG, "line not spoken ($r)")
            done()
        }
    }

    private fun done() {
        channel?.invokeMethod("done", null)
    }
}
