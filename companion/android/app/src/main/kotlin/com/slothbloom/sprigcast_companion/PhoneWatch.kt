package com.slothbloom.sprigcast_companion

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.net.wifi.WifiManager
import android.os.BatteryManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager

/**
 * What the phone itself says, without timers (all from Android's own callbacks):
 * - heat (thermal status, Android 10+) and Battery Saver: while either is on, direct shares step down (ideas 6/10);
 * - Wi-Fi gone for 3 s while sharing: the share stops with a clear note instead of a minute of retries (idea 11);
 * - battery level and charging, for SprigCast's phone status (idea 14);
 * - the Wi-Fi band and strength, for the hint before sharing (idea 10).
 */
object PhoneWatch {
    private const val TAG = "PhoneWatch"
    private const val LEFT_WIFI_MS = 3000L
    val LEFT_WIFI_NOTE get() = Tr.t("Your phone left Wi-Fi, so sharing stopped. Join the same Wi-Fi as SprigCast and start again.")

    /** Step down (true) or back up (false); [why] for the note. */
    var onStepDown: ((Boolean, String) -> Unit)? = null

    /** Wi-Fi has been gone for 3 s while sharing. */
    var onLeftWifi: (() -> Unit)? = null

    /** Battery percent and charging, when either changes (whole percents only). */
    var onBattery: ((Int, Boolean) -> Unit)? = null

    private val main = Handler(Looper.getMainLooper())
    private var context: Context? = null
    private var users = 0
    var hot = false
        private set
    private var saver = false
    /** Long Stream: battery at 20% or less and not charging. */
    var low = false
        private set
    private var thermal = 0
    private var stepped = false
    private var lowReceiver: BroadcastReceiver? = null

    /**
     * Long Stream (user 2026-12-15, a Go Live pick): steps down sooner so a stream lasts for hours, at the phone's
     * "moderate" heat instead of "severe", and when the battery is at 20% or less and not charging.
     */
    @Volatile
    var longStream = false
        set(on) {
            field = on
            main.post { rejudge() }
        }

    private fun hotAt(status: Int): Boolean =
        status >= if (longStream) PowerManager.THERMAL_STATUS_MODERATE else PowerManager.THERMAL_STATUS_SEVERE

    @Synchronized
    private fun rejudge() {
        if (users == 0) return
        hot = hotAt(thermal)
        val app = context
        if (longStream && app != null && lowReceiver == null) watchLow(app)
        if (!longStream) low = false
        changed()
    }

    private fun watchLow(context: Context) {
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context, i: Intent) {
                val level = i.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
                val scale = i.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
                if (level < 0 || scale <= 0) return
                val status = i.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
                val charging = status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL
                val now = longStream && !charging && level * 100 / scale <= 20
                if (now == low) return
                low = now
                changed()
            }
        }
        context.registerReceiver(receiver, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        lowReceiver = receiver
    }
    private var thermalListener: Any? = null
    private var saverReceiver: BroadcastReceiver? = null
    private var batteryReceiver: BroadcastReceiver? = null
    private var wifiCallback: ConnectivityManager.NetworkCallback? = null
    private var wifiOn = true
    private val leftWifi = Runnable { if (users > 0 && !wifiOn) onLeftWifi?.invoke() }
    private var lastPct = -1
    private var lastCharging = false

    /** A direct share started: watch heat, Battery Saver and Wi-Fi until the last one stops. */
    @Synchronized
    fun sharing(context: Context, on: Boolean) {
        val app = context.applicationContext
        if (on) {
            if (users++ > 0) return
            this.context = app
            watchHeat(app)
            watchWifi(app)
        } else {
            if (users == 0 || --users > 0) return
            stopWatching(app)
        }
    }

    /** The share now steps down if the phone is already hot or saving (asked by each share at its start). */
    val steppedDown: Boolean get() = stepped

    private fun changed() {
        val now = hot || saver || low
        if (now == stepped) return
        stepped = now
        val why = when {
            hot -> Tr.t("Your phone is warm, so sharing is lighter until it cools down.")
            saver -> Tr.t("Battery Saver is on, so sharing is lighter.")
            low -> Tr.t("Your battery is low, so the stream is lighter to last longer.")
            else -> ""
        }
        AppLog.i(TAG, "step down $now (hot $hot, saver $saver, low battery $low, long stream $longStream)")
        onStepDown?.invoke(now, why)
    }

    private fun watchHeat(context: Context) {
        val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val listener = PowerManager.OnThermalStatusChangedListener { status ->
                thermal = status
                hot = hotAt(status)
                changed()
            }
            power.addThermalStatusListener(context.mainExecutor, listener)
            thermalListener = listener
            thermal = power.currentThermalStatus
            hot = hotAt(thermal)
        }
        saver = power.isPowerSaveMode
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context, i: Intent) {
                saver = power.isPowerSaveMode
                changed()
            }
        }
        context.registerReceiver(receiver, IntentFilter(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED))
        saverReceiver = receiver
        changed()
    }

    private fun watchWifi(context: Context) {
        val connectivity = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                wifiOn = true
                main.removeCallbacks(leftWifi)
            }

            override fun onLost(network: Network) {
                wifiOn = false
                main.removeCallbacks(leftWifi)
                main.postDelayed(leftWifi, LEFT_WIFI_MS)
            }
        }
        try {
            connectivity.registerNetworkCallback(
                NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI).build(), callback,
            )
            wifiCallback = callback
        } catch (e: Exception) {
            AppLog.w(TAG, "can't watch Wi-Fi: $e")
        }
    }

    private fun stopWatching(context: Context) {
        val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            (thermalListener as? PowerManager.OnThermalStatusChangedListener)?.let { power.removeThermalStatusListener(it) }
        }
        thermalListener = null
        saverReceiver?.let { try { context.unregisterReceiver(it) } catch (_: Exception) {} }
        saverReceiver = null
        lowReceiver?.let { try { context.unregisterReceiver(it) } catch (_: Exception) {} }
        lowReceiver = null
        low = false
        thermal = 0
        wifiCallback?.let {
            try {
                (context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager).unregisterNetworkCallback(it)
            } catch (_: Exception) {}
        }
        wifiCallback = null
        main.removeCallbacks(leftWifi)
        wifiOn = true
        hot = false
        saver = false
        stepped = false
    }

    // Battery (for phone.status) -------------------------------------------------------------------------------

    /** Battery news while the app is connected to SprigCast (Android's own battery broadcast; no polling). */
    @Synchronized
    fun battery(context: Context, on: Boolean) {
        val app = context.applicationContext
        batteryReceiver?.let { try { app.unregisterReceiver(it) } catch (_: Exception) {} }
        batteryReceiver = null
        if (!on) return
        lastPct = -1
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context, i: Intent) {
                val level = i.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
                val scale = i.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
                if (level < 0 || scale <= 0) return
                val pct = level * 100 / scale
                val status = i.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
                val charging = status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL
                if (pct == lastPct && charging == lastCharging) return
                lastPct = pct
                lastCharging = charging
                onBattery?.invoke(pct, charging)
            }
        }
        app.registerReceiver(receiver, IntentFilter(Intent.ACTION_BATTERY_CHANGED)) // sticky: answers at once too
        batteryReceiver = receiver
    }

    // Wi-Fi hint -----------------------------------------------------------------------------------------------

    /** {ghz, rssi} of the Wi-Fi now, or null when not on Wi-Fi. Band and strength need no location permission. */
    @Suppress("DEPRECATION")
    fun wifi(context: Context): Map<String, Any>? {
        val connectivity = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val caps = connectivity.getNetworkCapabilities(connectivity.activeNetwork) ?: return null
        if (!caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) return null
        val info = (context.applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager).connectionInfo
            ?: return null
        val mhz = info.frequency
        val ghz = when {
            mhz in 2400..2500 -> 2.4
            mhz in 4900..5900 -> 5.0
            mhz >= 5925 -> 6.0
            else -> 0.0
        }
        return mapOf("ghz" to ghz, "rssi" to info.rssi)
    }
}

/**
 * Why the app closed last time (Android 11+ ApplicationExitInfo): a crash, a freeze (ANR) or Android closing it for
 * memory. Each one is told once (the newest seen is kept), so the app can say so honestly and offer to send the log.
 */
object LastExit {
    private const val PREFS = "last_exit"
    private const val IMPORTANCE_SERVICE = android.app.ActivityManager.RunningAppProcessInfo.IMPORTANCE_SERVICE

    fun read(context: Context): Map<String, Any>? {
        if (android.os.Build.VERSION.SDK_INT < android.os.Build.VERSION_CODES.R) return null
        return try {
            val am = context.getSystemService(Context.ACTIVITY_SERVICE) as android.app.ActivityManager
            val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val seen = prefs.getLong("seen", 0L)
            // newest first. Each one unseen goes in the log: Android also starts the app out of sight (an alert, the
            // Quick Settings tile) and closes it again with nothing written (user's S26, 2027-01-01: twice)
            val exits = am.getHistoricalProcessExitReasons(context.packageName, 0, 6).filter { it.timestamp > seen }
            val exit = exits.firstOrNull() ?: return null
            prefs.edit().putLong("seen", exit.timestamp).apply()
            val clock = java.text.SimpleDateFormat("MM-dd HH:mm:ss", java.util.Locale.US)
            for (e in exits.asReversed()) {
                val at = clock.format(java.util.Date(e.timestamp))
                val words = e.description?.let { " (${it.take(80)})" } ?: ""
                AppLog.i("LastExit", "the app closed at $at: ${said(e.reason)}$words, ${where(e.importance)}, using ${e.rss / 1024} MB")
            }
            // the newest one worth a word (a crash isn't hidden by a quiet tidying-up after it)
            exits.firstNotNullOfOrNull { e ->
                kind(e)?.let { mapOf("kind" to it, "time" to e.timestamp, "detail" to (e.description ?: "")) }
            }
        } catch (e: Exception) {
            null
        }
    }

    /** What the streamer is told, or null: closed by hand, updated, or Android tidying up is nothing to say. */
    private fun kind(exit: android.app.ApplicationExitInfo): String? = when (exit.reason) {
        android.app.ApplicationExitInfo.REASON_CRASH, android.app.ApplicationExitInfo.REASON_CRASH_NATIVE -> "crash"
        android.app.ApplicationExitInfo.REASON_ANR -> "freeze"
        // out of sight, Android tidies any app away: no fault, and nothing was cut short (user's S26, 2027-01-02)
        android.app.ApplicationExitInfo.REASON_LOW_MEMORY -> if (exit.importance < IMPORTANCE_SERVICE) "memory" else null
        else -> null
    }

    private fun where(importance: Int): String = when {
        importance <= android.app.ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND -> "on screen"
        importance <= android.app.ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND_SERVICE -> "streaming or sharing out of sight"
        importance < IMPORTANCE_SERVICE -> "partly in use"
        else -> "in the background"
    }

    private fun said(reason: Int): String = when (reason) {
        android.app.ApplicationExitInfo.REASON_CRASH, android.app.ApplicationExitInfo.REASON_CRASH_NATIVE -> "crash"
        android.app.ApplicationExitInfo.REASON_ANR -> "freeze"
        android.app.ApplicationExitInfo.REASON_LOW_MEMORY -> "Android needed the memory"
        android.app.ApplicationExitInfo.REASON_USER_REQUESTED -> "closed by hand"
        android.app.ApplicationExitInfo.REASON_EXIT_SELF -> "closed itself"
        android.app.ApplicationExitInfo.REASON_PERMISSION_CHANGE -> "a permission changed"
        android.app.ApplicationExitInfo.REASON_EXCESSIVE_RESOURCE_USAGE -> "Android said it used too much"
        else -> "Android's reason $reason"
    }
}
