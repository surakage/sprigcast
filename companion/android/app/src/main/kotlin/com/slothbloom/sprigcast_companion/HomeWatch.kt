package com.slothbloom.sprigcast_companion

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.os.Handler
import android.os.Looper

/**
 * Tells the app when the phone's network really changed (joined, left or switched), so a lost link to SprigCast tries
 * again at once instead of at the end of its wait. The same call as the iPhone's (Hawthorn). Android reports a switch
 * as a loss and a gain; a change counts once it has stayed the same for half a second.
 */
class HomeWatch(context: Context, private val changed: (Boolean) -> Unit) {
    private val main = Handler(Looper.getMainLooper())
    private val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
    private var now: Network? = null
    private var told: Network? = null
    private val tell = Runnable {
        if (now != told) {
            told = now
            changed(now != null)
        }
    }

    private val callback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) = settle { now = network }

        override fun onLost(network: Network) = settle { if (now == network) now = null }
    }

    init {
        try {
            now = cm?.activeNetwork
            told = now
            cm?.registerDefaultNetworkCallback(callback)
        } catch (e: Exception) {
            AppLog.w("HomeWatch", "can't watch the network: $e")
        }
    }

    private fun settle(change: () -> Unit) {
        main.post {
            change()
            main.removeCallbacks(tell)
            main.postDelayed(tell, 500)
        }
    }

    fun stop() {
        try {
            cm?.unregisterNetworkCallback(callback)
        } catch (_: Exception) {} // never registered
        main.removeCallbacksAndMessages(null)
    }
}
