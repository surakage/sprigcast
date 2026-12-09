package com.slothbloom.sprigcast_companion

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Log

/**
 * The phone stays quiet while its sound goes to SprigCast (user, 2026-12-09: "i dont want to hear it on the phone").
 *
 * Playback capture records the remote submix at full fixed volume, so media volume 0 quiets the speaker but not the
 * share (S25, 2026-12-09: peaks ~13k sent with the speaker at 0). The volume keys would bring it back, so while
 * sharing any change is put back to 0; the streamer's own volume returns on Stop.
 */
object PhoneQuiet {
    private const val TAG = "PhoneQuiet"
    private const val VOLUME_CHANGED = "android.media.VOLUME_CHANGED_ACTION"
    private var kept = -1
    private var watcher: BroadcastReceiver? = null
    private var restoring = false
    private val main = Handler(Looper.getMainLooper())

    @Synchronized
    fun quiet(context: Context) {
        if (kept >= 0) return
        val app = context.applicationContext
        val audio = app.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        try {
            kept = audio.getStreamVolume(AudioManager.STREAM_MUSIC)
            audio.setStreamVolume(AudioManager.STREAM_MUSIC, 0, 0)
            Log.i(TAG, "phone speaker quiet while sharing (was $kept)")
        } catch (e: Exception) {
            kept = -1
            Log.w(TAG, "couldn't quiet the phone: $e")
            return
        }
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context, intent: Intent) {
                if (restoring || kept < 0) return
                if (intent.getIntExtra("android.media.EXTRA_VOLUME_STREAM_TYPE", -1) != AudioManager.STREAM_MUSIC) return
                // let the key press finish, then hold the speaker at 0 again
                main.postDelayed({
                    if (kept >= 0 && !restoring && audio.getStreamVolume(AudioManager.STREAM_MUSIC) > 0) {
                        try {
                            audio.setStreamVolume(AudioManager.STREAM_MUSIC, 0, 0)
                            Log.i(TAG, "volume key while sharing: speaker back to quiet")
                        } catch (_: Exception) {}
                    }
                }, 150)
            }
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            app.registerReceiver(receiver, IntentFilter(VOLUME_CHANGED), Context.RECEIVER_EXPORTED)
        } else {
            app.registerReceiver(receiver, IntentFilter(VOLUME_CHANGED))
        }
        watcher = receiver
    }

    @Synchronized
    fun restore(context: Context) {
        if (kept < 0) return
        val app = context.applicationContext
        watcher?.let { try { app.unregisterReceiver(it) } catch (_: Exception) {} }
        watcher = null
        val audio = app.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        restoring = true
        try {
            audio.setStreamVolume(AudioManager.STREAM_MUSIC, kept, 0)
            Log.i(TAG, "phone volume back to $kept")
        } catch (e: Exception) {
            Log.w(TAG, "couldn't give the volume back: $e")
        } finally {
            restoring = false
        }
        kept = -1
    }
}
