package com.slothbloom.sprigcast_companion

import android.content.Context
import android.media.AudioManager
import android.util.Log

/**
 * The phone stays quiet while its sound goes to SprigCast (user, 2026-12-09: "i dont want to hear it on the phone").
 *
 * Playback capture records from the remote submix at full fixed volume ("Will record from REMOTE_SUBMIX at full
 * fixed volume" in the S25's log), so turning the phone's media volume to 0 quiets the speaker but not the share.
 * The streamer's volume comes back on Stop. ScreenSound's peak log shows whether a phone ever disagrees.
 */
object PhoneQuiet {
    private const val TAG = "PhoneQuiet"
    private var kept = -1

    @Synchronized
    fun quiet(context: Context) {
        if (kept >= 0) return
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        try {
            kept = audio.getStreamVolume(AudioManager.STREAM_MUSIC)
            audio.setStreamVolume(AudioManager.STREAM_MUSIC, 0, 0)
            Log.i(TAG, "phone speaker quiet while sharing (was $kept)")
        } catch (e: Exception) {
            kept = -1
            Log.w(TAG, "couldn't quiet the phone: $e")
        }
    }

    @Synchronized
    fun restore(context: Context) {
        if (kept < 0) return
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        try {
            // only if the streamer didn't turn it up by hand meanwhile
            if (audio.getStreamVolume(AudioManager.STREAM_MUSIC) == 0) audio.setStreamVolume(AudioManager.STREAM_MUSIC, kept, 0)
            Log.i(TAG, "phone volume back to $kept")
        } catch (e: Exception) {
            Log.w(TAG, "couldn't give the volume back: $e")
        }
        kept = -1
    }
}
