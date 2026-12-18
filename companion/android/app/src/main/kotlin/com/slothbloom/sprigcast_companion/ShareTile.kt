package com.slothbloom.sprigcast_companion

import android.annotation.SuppressLint
import android.app.PendingIntent
import android.graphics.drawable.Icon
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService

/**
 * Quick Settings tile "SprigCast Share" (Petal's companion-ui-2 "shade"): on while the screen goes to SprigCast;
 * a tap then stops it. Off, a tap opens the app on the Screen tab (Android needs the app's own "Start now" ask
 * for a new share, so the tile can't start one by itself).
 */
class ShareTile : TileService() {
    override fun onStartListening() {
        Tr.load(applicationContext)
        super.onStartListening()
        show()
    }

    override fun onClick() {
        super.onClick()
        if (ShareService.running) {
            ShareService.act(this, "stop")
            return
        }
        val open = packageManager.getLaunchIntentForPackage(packageName)?.apply { putExtra("open", "screen") } ?: return
        open.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(PendingIntent.getActivity(this, 3, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
        } else {
            @SuppressLint("StartActivityAndCollapseDeprecated")
            @Suppress("DEPRECATION")
            startActivityAndCollapse(open)
        }
    }

    private fun show() {
        val tile = qsTile ?: return
        val on = ShareService.running
        tile.state = if (on) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        tile.label = Tr.t("SprigCast Share")
        tile.icon = Icon.createWithResource(this, R.drawable.ic_share_screen)
        if (Build.VERSION.SDK_INT >= 29) tile.subtitle = if (on) (if (ShareService.muted) Tr.t("On · Muted") else Tr.t("On")) else Tr.t("Off")
        tile.updateTile()
    }
}
