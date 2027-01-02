package com.slothbloom.sprigcast_companion

import android.content.Context
import android.os.BatteryManager
import android.os.Process
import android.os.SystemClock
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * What the app used over a live minute, for that minute's log line: processor time, battery draw, and how many of its
 * seconds a face filter was drawn. Two minutes of one stream, filter off and on, show what the filter costs
 * (user 2027-01-02: "use less resource when triggered"). Called on the main thread, once a second.
 */
class MinuteUse {
    private var cpuMs = 0L
    private var atMs = 0L
    private var seconds = 0
    private var faceSeconds = 0
    private var drawSum = 0.0
    private var draws = 0
    private var charged = false

    fun clear() {
        cpuMs = Process.getElapsedCpuTime()
        atMs = SystemClock.elapsedRealtime()
        seconds = 0
        faceSeconds = 0
        drawSum = 0.0
        draws = 0
        charged = false
    }

    fun second(context: Context?, face: Boolean) {
        if (face) faceSeconds++
        if (seconds++ % EVERY_S != 0) return
        val battery = context?.getSystemService(Context.BATTERY_SERVICE) as? BatteryManager ?: return
        if (battery.isCharging) charged = true
        val now = battery.getIntProperty(BatteryManager.BATTERY_PROPERTY_CURRENT_NOW)
        if (now == 0 || now == Int.MIN_VALUE) return // (this phone doesn't say)
        // Android asks for microamps, but some phones answer in milliamps. A live stream draws far more than 20 mA
        // and a phone never 20 A, so the size tells which. Its sign differs by phone too.
        val size = abs(now.toDouble())
        drawSum += if (size < 20_000) size else size / 1000
        draws++
    }

    /** The minute in words, and a new one starts. */
    fun take(): String {
        val span = SystemClock.elapsedRealtime() - atMs
        val cpu = if (span > 0) ((Process.getElapsedCpuTime() - cpuMs) * 100.0 / span).roundToInt() else 0
        val draw = when {
            charged -> "charging"
            draws == 0 -> "battery draw not given"
            else -> "battery draw ${(drawSum / draws).roundToInt()} mA"
        }
        val words = "app used $cpu% of one core, $draw, ${memory()}, face filter on $faceSeconds of $seconds s"
        clear()
        return words
    }

    /** What the app holds in memory now (the system's own count, one short read). */
    private fun memory(): String = try {
        val pages = java.io.File("/proc/self/statm").readText().split(' ')[1].toLong()
        "memory ${pages * android.system.Os.sysconf(android.system.OsConstants._SC_PAGESIZE) / 1_048_576} MB"
    } catch (_: Exception) {
        "memory not read"
    }

    private companion object {
        const val EVERY_S = 5
    }
}
