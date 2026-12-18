package com.slothbloom.sprigcast_companion

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Dead zones (user 2026-12-18, "all 5"): which network the phone uses now, watched while a phone stream is live.
 *
 * - [online] is false while the phone has no network at all; a place that lost its connection then waits for one
 *   instead of using up its tries ([waitForSignal]).
 * - When signal comes back (or the phone moves to another network, Wi-Fi to mobile data), waiting places wake at once
 *   ([nap] returns early) and [onChange] tells live places their old connection is dead, so they reconnect now
 *   instead of writing into a socket that only times out minutes later.
 */
object NetWatch {
    private const val TAG = "NetWatch"
    private val lock = Object()
    private var callback: ConnectivityManager.NetworkCallback? = null
    @Volatile private var network: Network? = null
    @Volatile private var users = 0

    /** The phone has a network now (true until Android says otherwise). */
    @Volatile var online = true
        private set

    /** Called on a worker thread of Android's when the network the phone uses is lost or replaced. */
    val onChange = CopyOnWriteArrayList<() -> Unit>()

    @Synchronized
    fun start(context: Context) {
        if (users++ > 0) return
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return
        val cb = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(n: Network) {
                val was = network
                network = n
                val back = !online
                online = true
                if (back) AppLog.i(TAG, "signal back")
                if (was != null && was != n) {
                    AppLog.i(TAG, "moved to another network")
                    changed()
                }
                synchronized(lock) { lock.notifyAll() }
            }

            override fun onLost(n: Network) {
                if (network != null && n != network) return
                network = null
                online = false
                AppLog.i(TAG, "no signal")
                changed()
            }
        }
        try {
            cm.registerDefaultNetworkCallback(cb)
            callback = cb
        } catch (e: Exception) {
            AppLog.w(TAG, "can't watch the network: $e")
        }
    }

    @Synchronized
    fun stop(context: Context) {
        if (users == 0 || --users > 0) return
        callback?.let {
            try {
                (context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager).unregisterNetworkCallback(it)
            } catch (_: Exception) {}
        }
        callback = null
        network = null
        online = true
        synchronized(lock) { lock.notifyAll() }
    }

    private fun changed() {
        for (f in onChange) try { f() } catch (_: Exception) {}
    }

    /** Waits up to [ms], or less if signal comes back or the network changes. False if interrupted. */
    fun nap(ms: Long): Boolean = try {
        synchronized(lock) { lock.wait(ms) }
        true
    } catch (_: InterruptedException) {
        false
    }

    /** While there's no signal, waits for it (checking [keepOn] every few seconds). False if it stopped meanwhile. */
    fun waitForSignal(keepOn: () -> Boolean): Boolean {
        while (!online) {
            if (!keepOn() || !nap(5_000)) return false
        }
        return keepOn()
    }
}
