package com.slothbloom.sprigcast_companion

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.drawable.Icon
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.service.quicksettings.TileService

/**
 * The screen share's foreground service (Android only lets an app share its screen from one), in place of the
 * flutter_background plugin's, so its notification can carry the share's own buttons (Petal's companion-ui-2
 * "shade"): "Sharing Your Screen", "Phone Screen · On Air in <bloom>" with the share's timer, Mute and Stop.
 * Holds the same Wi-Fi and wake locks the plugin held, so a share with the screen off keeps going.
 */
class ShareService : Service() {
    companion object {
        private const val TAG = "SprigCastShare"
        private const val CHANNEL = "share"
        private const val ID = 4455
        const val ACTION_STOP = "com.slothbloom.sprigcast_companion.STOP_SHARE"
        const val ACTION_MUTE = "com.slothbloom.sprigcast_companion.MUTE_SHARE"
        const val ACTION_LOCK = "com.slothbloom.sprigcast_companion.LOCK_SHARE"

        @Volatile var running = false
            private set

        /** "stop" or "mute" from the notification or the tile; the app's share answers (MainActivity). */
        var onAction: ((String) -> Unit)? = null

        // what the notification says; MainActivity sets these from Dart's update call
        @Volatile var line = "Phone Screen"
        @Volatile var liveSince = 0L
        @Volatile var sound = false
        @Volatile var muted = false

        /** Privacy Lock is on: the notification says so and only the app unlocks (a stray tap in the shade can't). */
        @Volatile var locked = false

        // Go Live On Phone (PhoneLive) runs in this service too: what it uses decides the service's types (Android
        // 14+ checks each: the screen needs the "Start now" yes, the camera and mic need the app in front at start)
        @Volatile var withScreen = true
        @Volatile var withCamera = false
        @Volatile var withMic = false
        @Volatile var title = "Sharing Your Screen"

        /** This phone's own stream: the lock screen card's words and buttons (LiveCard.kt), kept fresh by the app. */
        @Volatile var live: LiveCard.Words? = null

        private var waiting: ((Boolean) -> Unit)? = null
        private val main = Handler(Looper.getMainLooper())

        /** Starts the service; [done] true once it runs in the foreground (false after 5 s, or when refused). */
        fun start(context: Context, done: (Boolean) -> Unit) {
            // already running (Go Live's early start): start again, so it takes the types wanted now (the screen)
            waiting = done
            main.postDelayed({ waiting?.let { waiting = null; it(false) } }, 5000)
            try {
                val intent = Intent(context, ShareService::class.java)
                if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent) else context.startService(intent)
            } catch (e: Exception) {
                AppLog.w(TAG, "share service refused: $e")
                waiting = null
                done(false)
            }
        }

        /** Shows the latest words, timer and mute state. */
        fun update(context: Context) {
            if (!running) return
            context.getSystemService(NotificationManager::class.java)?.notify(ID, build(context))
            refreshTile(context)
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, ShareService::class.java))
        }

        /** Stop or Mute pressed while the app's side is gone (closed): Stop still stops the direct share. */
        fun act(context: Context, what: String) {
            // Go Live locks right here, so it works even while the app's side sleeps in the background
            if (what == "lock" && PhoneLive.running) {
                PhoneLive.lock(true, "notification")
                return
            }
            val app = onAction
            if (app != null) {
                app(what)
            } else if (what == "stop") {
                DirectScreen.stop()
                PhoneLive.stop()
                stop(context)
            }
        }

        fun refreshTile(context: Context) {
            try {
                TileService.requestListeningState(context, ComponentName(context, ShareTile::class.java))
            } catch (_: Exception) {}
        }

        private fun build(context: Context): Notification {
            val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(context, CHANNEL)
            else @Suppress("DEPRECATION") Notification.Builder(context)
            val open = context.packageManager.getLaunchIntentForPackage(context.packageName)?.apply {
                putExtra("open", "screen")
            }
            val own = if (PhoneLive.running) live else null
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            b.setSmallIcon(R.drawable.ic_share_screen)
                .setContentTitle(own?.title ?: title)
                .setContentText(if (locked) Tr.t("Privacy Lock On · Open The App To Unlock") else own?.line ?: line)
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setCategory(Notification.CATEGORY_SERVICE)
            if (open != null) b.setContentIntent(PendingIntent.getActivity(context, 0, open, flags))
            if (liveSince > 0) {
                b.setWhen(liveSince).setShowWhen(true).setUsesChronometer(true)
            } else {
                b.setShowWhen(false)
            }
            fun action(icon: Int, title: String, what: String, code: Int) = Notification.Action.Builder(
                Icon.createWithResource(context, icon),
                title,
                PendingIntent.getService(context, code, Intent(context, ShareService::class.java).setAction(what), flags),
            ).build()
            if (own != null && !locked) LiveCard.buttons(context, own).forEach { b.addAction(it) }
            if (own == null && sound) {
                b.addAction(
                    if (muted) action(R.drawable.ic_mic, Tr.t("Unmute"), ACTION_MUTE, 1)
                    else action(R.drawable.ic_mic_off, Tr.t("Mute"), ACTION_MUTE, 1),
                )
            }
            if (!locked) b.addAction(action(R.drawable.ic_lock, Tr.t("Privacy Lock"), ACTION_LOCK, 3))
            // a stream ends in the app, by holding End: never by a stray tap on the lock screen
            if (own == null) b.addAction(action(R.drawable.ic_stop_share, Tr.t("Stop"), ACTION_STOP, 2))
            if (Build.VERSION.SDK_INT >= 31) b.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
            return b.build()
        }
    }

    private var wifi: WifiManager.WifiLock? = null
    private var wake: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                act(this, "stop")
                return START_NOT_STICKY
            }
            ACTION_MUTE -> {
                act(this, "mute")
                return START_NOT_STICKY
            }
            ACTION_LOCK -> {
                act(this, "lock")
                return START_NOT_STICKY
            }
        }
        if (Build.VERSION.SDK_INT >= 26) {
            getSystemService(NotificationManager::class.java)?.createNotificationChannel(
                NotificationChannel(CHANNEL, Tr.t("Screen Sharing"), NotificationManager.IMPORTANCE_LOW).apply {
                    description = Tr.t("Shows while your screen goes to SprigCast, with Mute and Stop.")
                    setShowBadge(false)
                },
            )
        }
        try {
            if (Build.VERSION.SDK_INT >= 30) {
                var types = 0
                if (withScreen) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION
                if (withCamera) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA
                if (withMic) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
                startForeground(ID, build(this), if (types == 0) ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION else types)
            } else if (Build.VERSION.SDK_INT >= 29) {
                startForeground(ID, build(this), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
            } else {
                startForeground(ID, build(this))
            }
        } catch (e: Exception) {
            AppLog.w(TAG, "couldn't run in the foreground: $e")
            waiting?.let { waiting = null; it(false) }
            stopSelf()
            return START_NOT_STICKY
        }
        if (!running) {
            running = true
            locks(true)
            AppLog.i(TAG, "share service on")
        }
        waiting?.let { waiting = null; it(true) }
        refreshTile(this)
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        running = false
        liveSince = 0L
        muted = false
        locked = false
        live = null
        locks(false)
        refreshTile(this)
        AppLog.i(TAG, "share service off")
        super.onDestroy()
    }

    @Suppress("DEPRECATION")
    private fun locks(on: Boolean) {
        if (on) {
            try {
                val mode = if (Build.VERSION.SDK_INT >= 29) WifiManager.WIFI_MODE_FULL_LOW_LATENCY else WifiManager.WIFI_MODE_FULL_HIGH_PERF
                wifi = (applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager)
                    .createWifiLock(mode, "SprigCast:share").apply { setReferenceCounted(false); acquire() }
            } catch (e: Exception) {
                AppLog.w(TAG, "no Wi-Fi lock: $e")
            }
            try {
                wake = (getSystemService(Context.POWER_SERVICE) as PowerManager)
                    .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "SprigCast:share").apply { setReferenceCounted(false); acquire() }
            } catch (e: Exception) {
                AppLog.w(TAG, "no wake lock: $e")
            }
        } else {
            try { wifi?.release() } catch (_: Exception) {}
            try { wake?.release() } catch (_: Exception) {}
            wifi = null
            wake = null
        }
    }
}
