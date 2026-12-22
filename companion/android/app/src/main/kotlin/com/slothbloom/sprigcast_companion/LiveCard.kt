package com.slothbloom.sprigcast_companion

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.os.Build
import android.os.Handler
import android.os.Looper

/**
 * The lock screen card while SprigCast on the PC is live (lib/live_card.dart, same calls as the iPhone's
 * LiveCardChannel.swift): the timer, where, who's watching, and Mute, Clip and Stand By. When this phone is the one
 * streaming, its own notification (ShareService.kt) carries the words and buttons instead, so there's never two.
 */
object LiveCard {
    private const val CHANNEL = "liveCard"
    private const val ID = 4460
    const val ACTION = "com.slothbloom.sprigcast_companion.LIVE_CARD"

    /** Nothing new from the app for this long: only the "open to refresh" line shows. */
    private const val STALE_MS = 90_000L

    /** The app closed for good while live: the card doesn't stay all night. */
    private const val GONE_MS = 15 * 60_000L

    /** "mute", "clip" or "standBy": the app does it. */
    var onPress: ((String) -> Unit)? = null

    class Words(
        val title: String,
        val line: String,
        val staleLine: String,
        val startedAt: Long,
        val muted: Boolean,
        val standBy: Boolean,
        val muteWord: String,
        val clipWord: String,
        val standByWord: String,
    )

    @Volatile private var up: Words? = null
    private val main = Handler(Looper.getMainLooper())

    fun allowed(context: Context): Boolean =
        context.getSystemService(NotificationManager::class.java)?.areNotificationsEnabled() == true

    fun show(context: Context, words: Words): Boolean {
        val app = context.applicationContext
        if (PhoneLive.running) {
            take(app)
            ShareService.live = words
            ShareService.update(app)
            return true
        }
        if (!allowed(app)) return false
        up = words
        post(app, words, false)
        main.removeCallbacksAndMessages(null)
        main.postDelayed({ up?.let { post(app, it, true) } }, STALE_MS)
        return true
    }

    fun end(context: Context) {
        ShareService.live = null
        take(context.applicationContext)
    }

    private fun take(app: Context) {
        up = null
        main.removeCallbacksAndMessages(null)
        app.getSystemService(NotificationManager::class.java)?.cancel(ID)
    }

    private fun post(app: Context, w: Words, stale: Boolean) {
        val manager = app.getSystemService(NotificationManager::class.java) ?: return
        if (Build.VERSION.SDK_INT >= 26) {
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL, Tr.t("Live Controls"), NotificationManager.IMPORTANCE_LOW).apply {
                    description = Tr.t("Shows on your lock screen while you're live, with Mute, Clip and Stand By.")
                    setShowBadge(false)
                    lockscreenVisibility = Notification.VISIBILITY_PUBLIC
                },
            )
        }
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(app, CHANNEL).setTimeoutAfter(GONE_MS)
        else @Suppress("DEPRECATION") Notification.Builder(app)
        b.setSmallIcon(R.drawable.ic_sprout)
            .setColor(0xFF2FAE66.toInt())
            .setContentTitle(if (stale) w.staleLine else w.title)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setCategory(Notification.CATEGORY_STATUS)
        if (!stale) {
            b.setContentText(w.line)
            if (w.startedAt > 0) b.setWhen(w.startedAt).setShowWhen(true).setUsesChronometer(true)
        } else {
            b.setShowWhen(false)
        }
        app.packageManager.getLaunchIntentForPackage(app.packageName)?.let {
            b.setContentIntent(PendingIntent.getActivity(app, 10, it, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
        }
        buttons(app, w).forEach { b.addAction(it) }
        try {
            manager.notify(ID, b.build())
        } catch (e: Exception) {
            AppLog.w("SprigCastCard", "no live card: $e")
        }
    }

    /** Mute, Clip, Stand By: only the ones with a word. */
    fun buttons(context: Context, w: Words): List<Notification.Action> = listOfNotNull(
        if (w.muteWord.isEmpty()) null
        else action(context, if (w.muted) R.drawable.ic_mic else R.drawable.ic_mic_off, w.muteWord, "mute", 11),
        if (w.clipWord.isEmpty()) null else action(context, R.drawable.ic_sprout, w.clipWord, "clip", 12),
        if (w.standByWord.isEmpty()) null else action(context, R.drawable.ic_sprout, w.standByWord, "standBy", 13),
    )

    private fun action(context: Context, icon: Int, title: String, what: String, code: Int): Notification.Action {
        val intent = Intent(context, LiveCardPress::class.java).setAction(ACTION).putExtra("what", what)
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        return Notification.Action.Builder(
            Icon.createWithResource(context, icon), title, PendingIntent.getBroadcast(context, code, intent, flags),
        ).build()
    }

    fun pressed(context: Context, what: String) {
        val app = onPress
        if (app != null) app(what) else take(context.applicationContext) // the app is closed: nothing can answer it
    }
}

/** A press on the card, with the phone still locked. */
class LiveCardPress : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == LiveCard.ACTION) intent.getStringExtra("what")?.let { LiveCard.pressed(context, it) }
    }
}
