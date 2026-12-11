package com.slothbloom.sprigcast_companion

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder

/**
 * Keeps the app awake while the streamer signs in to Twitch, YouTube or Kick in the browser. Without it the phone
 * freezes the app a few seconds after it leaves the screen (S25, 2026-12-11: sockets aborted, errno 103), so
 * Twitch's "did they say yes?" checks and YouTube/Kick's return to the app's own little page (127.0.0.1) never
 * arrive: a blank page and a sign-in that never finishes. A short service (Android 14+: "shortService", at most
 * about 3 minutes, no special permission) with a quiet "Signing In" notification; it stops as soon as the sign-in
 * ends, or by itself when Android's 3 minutes are up.
 */
class SignInService : Service() {
    companion object {
        private const val TAG = "SprigCastSignIn"
        private const val CHANNEL = "signin"
        private const val ID = 4456
        @Volatile var place = "Your Account"

        fun start(context: Context, place: String) {
            this.place = place
            val intent = Intent(context, SignInService::class.java)
            try {
                if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent) else context.startService(intent)
            } catch (e: Exception) {
                AppLog.w(TAG, "can't keep awake for sign-in: $e")
            }
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, SignInService::class.java))
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (Build.VERSION.SDK_INT >= 26) {
            getSystemService(NotificationManager::class.java)?.createNotificationChannel(
                NotificationChannel(CHANNEL, "Signing In", NotificationManager.IMPORTANCE_LOW).apply {
                    setShowBadge(false)
                },
            )
        }
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, CHANNEL)
        else @Suppress("DEPRECATION") Notification.Builder(this)
        val n = b.setSmallIcon(R.drawable.ic_share_screen)
            .setContentTitle("Signing In to $place")
            .setContentText("Finish in the browser, then come back to SprigCast Companion.")
            .setOngoing(true)
            .build()
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SHORT_SERVICE)
            } else {
                startForeground(ID, n)
            }
            AppLog.i(TAG, "awake for $place sign-in")
        } catch (e: Exception) {
            AppLog.w(TAG, "can't keep awake for sign-in: $e")
            stopSelf()
        }
        return START_NOT_STICKY
    }

    // Android 14+: a short service's time is up (about 3 minutes); the sign-in may still finish if the app is open
    override fun onTimeout(startId: Int) {
        AppLog.i(TAG, "3 minutes up, letting go")
        stopSelf()
    }

    override fun onDestroy() {
        AppLog.i(TAG, "sign-in over, letting go")
        super.onDestroy()
    }
}
