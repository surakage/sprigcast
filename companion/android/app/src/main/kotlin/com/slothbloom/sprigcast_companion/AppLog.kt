package com.slothbloom.sprigcast_companion

import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import io.flutter.plugin.common.MethodChannel

/**
 * Android's own lines (encoders, links, Go Live, sharing) also go into the phone's log, so Send Logs carries them,
 * not only logcat (user 2026-12-11: "let the log track everything it can"). Dart writes them with
 * PhoneLog.add, which cuts addresses; key-shaped words are hidden here. At most 20 lines a second: a line repeated every frame can't flood the log.
 */
object AppLog {
    private val main = Handler(Looper.getMainLooper())
    private var channel: MethodChannel? = null
    private val waiting = ArrayDeque<String>()
    private var second = 0L
    private var inSecond = 0
    private var skipped = 0

    fun attach(ch: MethodChannel) = main.post {
        channel = ch
        while (waiting.isNotEmpty()) send(waiting.removeFirst())
    }

    fun i(tag: String, msg: String) {
        Log.i(tag, msg)
        keep(tag, msg)
    }

    fun w(tag: String, msg: String) {
        Log.w(tag, msg)
        keep(tag, msg)
    }

    @Synchronized
    private fun keep(tag: String, msg: String) {
        val now = SystemClock.elapsedRealtime() / 1000
        if (now != second) {
            if (skipped > 0) post("AppLog: $skipped lines skipped (more than 20 a second)")
            second = now
            inSecond = 0
            skipped = 0
        }
        if (++inSecond > 20) {
            skipped++
            return
        }
        post("$tag: ${hide(msg)}")
    }

    /** Anything shaped like a stream key or token (24+ letters/digits/_- in a row, not all digits) never leaves. */
    private val secret = Regex("[A-Za-z0-9_\\-]{24,}")

    fun hide(msg: String) = secret.replace(msg) { if (it.value.all(Char::isDigit)) it.value else "[hidden]" }

    private fun post(line: String) = main.post {
        if (channel == null) {
            waiting.addLast(line)
            if (waiting.size > 200) waiting.removeFirst()
        } else {
            send(line)
        }
    }

    private fun send(line: String) {
        try {
            channel?.invokeMethod("line", line)
        } catch (_: Exception) {
        }
    }
}
