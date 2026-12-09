package com.slothbloom.sprigcast_companion

import android.annotation.SuppressLint
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioPlaybackCaptureConfiguration
import android.media.AudioRecord
import android.media.projection.MediaProjection
import android.os.Build
import android.util.Log
import com.cloudwebrtc.webrtc.FlutterWebRTCPlugin
import org.webrtc.audio.JavaAudioDeviceModule
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * The phone's own sound (games, videos, music) with a shared screen, Android 10 and later.
 *
 * The screen share sends one audio track that WebRTC fills from the mic. While this runs, each block WebRTC reads is
 * swapped for the same amount of the phone's playback sound (AudioPlaybackCapture on the screen share's own
 * MediaProjection, so there is no second "Start now" prompt). The mic is never sent while the screen is shared.
 * Apps that opt out of being recorded (some banking and video apps) stay silent; that is Android's rule.
 *
 * flutter_webrtc doesn't offer either hook, so two private fields are reached by name: the screen capturer's
 * MediaProjection and the audio input's buffer callback. Both classes are kept whole by flutter_webrtc's own
 * ProGuard rules. If a newer flutter_webrtc renames them, start() returns false and the screen goes without sound.
 */
object ScreenSound {
    private const val TAG = "ScreenSound"

    @Volatile private var record: AudioRecord? = null
    @Volatile private var reader: Thread? = null
    private var input: Any? = null // org.webrtc.audio.WebRtcAudioRecord
    private var ring = ShortArray(0)
    private var readAt = 0
    private var writeAt = 0
    private var filled = 0
    private val lock = Object()
    @Volatile private var rate = 0
    @Volatile private var channels = 0

    fun supported(): Boolean = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q

    /** Starts swapping the mic for the phone's sound. False when it can't (older Android, no projection yet). */
    @Synchronized
    fun start(): Boolean {
        if (!supported()) return false
        stop()
        val plugin = FlutterWebRTCPlugin.sharedSingleton ?: return false
        val projection = projection(plugin) ?: return false.also { Log.w(TAG, "no screen projection found") }
        val module: JavaAudioDeviceModule = plugin.audioDeviceModule ?: return false
        val audioInput: Any = module.audioInput ?: return false
        if (!setCallback(audioInput, Callback(projection))) return false
        input = audioInput
        Log.i(TAG, "phone sound on: swapping WebRTC's mic blocks for the phone's playback")
        return true
    }

    @Synchronized
    fun stop() {
        input?.let { setCallback(it, null) }
        input = null
        reader?.interrupt()
        reader = null
        record?.let {
            try { it.stop() } catch (_: Exception) {}
            it.release()
        }
        record = null
        rate = 0
        channels = 0
    }

    /**
     * The capture and WebRTC run on two clocks that drift a little apart, so the ring would slowly run dry (a short
     * gap, heard as a click or "static" every few seconds) or slowly fill up. Instead the ring is kept near [target]:
     * it starts once that much is waiting, and each 10 ms block repeats or skips one sample frame when the fill wanders
     * off, which no one can hear. If it still runs dry, the sound fades out instead of cutting, and waits to refill.
     */
    private class Callback(val projection: MediaProjection) : JavaAudioDeviceModule.AudioBufferCallback {
        private var blocks = 0
        private var peak = 0
        private var empty = 0
        private var stretched = 0
        private var primed = false
        private var last = ShortArray(2)

        override fun onBuffer(
            buffer: ByteBuffer, audioFormat: Int, channelCount: Int, sampleRate: Int, bytesRead: Int, captureTimeNs: Long,
        ): Long {
            if (audioFormat != AudioFormat.ENCODING_PCM_16BIT) return captureTimeNs
            if (sampleRate != rate || channelCount != channels) {
                open(projection, sampleRate, channelCount)
                primed = false
            }
            val shorts = buffer.duplicate().order(ByteOrder.LITTLE_ENDIAN)
            shorts.position(0)
            val ch = maxOf(1, channelCount)
            if (last.size != ch) last = ShortArray(ch)
            val frames = bytesRead / 2 / ch
            val target = sampleRate * ch / 25 // 40 ms
            synchronized(lock) {
                if (!primed && filled >= target) primed = true
                // one frame of drift each block: repeat one when low, skip one when high
                var repeatAt = -1
                if (primed && filled < target / 2) { repeatAt = frames / 2; stretched++ }
                if (primed && filled > target * 2 && filled >= (frames + 1) * ch) {
                    readAt = (readAt + ch) % ring.size
                    filled -= ch
                    stretched++
                }
                for (f in 0 until frames) {
                    val fresh = primed && f != repeatAt && filled >= ch
                    if (primed && !fresh && f != repeatAt) {
                        // ran dry: fade out the rest of the block from the last sound, then wait to refill
                        primed = false
                        empty += (frames - f) * ch
                    }
                    for (c in 0 until ch) {
                        val sample: Short = when {
                            fresh -> {
                                val s = ring[readAt]
                                readAt = (readAt + 1) % ring.size
                                filled--
                                s
                            }
                            f == repeatAt && primed -> last[c]
                            else -> (last[c] * 7 / 8).toShort()
                        }
                        last[c] = sample
                        shorts.putShort((f * ch + c) * 2, sample)
                        peak = maxOf(peak, kotlin.math.abs(sample.toInt()))
                    }
                }
            }
            // once every ~5 s (500 blocks of 10 ms): how loud, how often it ran dry, how often it was nudged
            if (++blocks % 500 == 0) {
                Log.i(
                    TAG,
                    "sent ${blocks} blocks, ${sampleRate} Hz x${channelCount}, peak ${peak}, " +
                        "empty samples ${empty}, nudged ${stretched}",
                )
                peak = 0
                empty = 0
                stretched = 0
            }
            return captureTimeNs
        }
    }

    /** The playback capture at WebRTC's own rate and channel count, read on its own thread into a 1 s ring. */
    @SuppressLint("MissingPermission") // RECORD_AUDIO: granted for the mic track the screen share sends
    private fun open(projection: MediaProjection, sampleRate: Int, channelCount: Int) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return
        record?.let {
            try { it.stop() } catch (_: Exception) {}
            it.release()
        }
        reader?.interrupt()
        rate = sampleRate
        channels = channelCount
        synchronized(lock) {
            ring = ShortArray(sampleRate * channelCount)
            readAt = 0
            writeAt = 0
            filled = 0
        }
        val config = AudioPlaybackCaptureConfiguration.Builder(projection)
            .addMatchingUsage(AudioAttributes.USAGE_MEDIA)
            .addMatchingUsage(AudioAttributes.USAGE_GAME)
            .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN)
            .build()
        val mask = if (channelCount == 2) AudioFormat.CHANNEL_IN_STEREO else AudioFormat.CHANNEL_IN_MONO
        val format = AudioFormat.Builder()
            .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
            .setSampleRate(sampleRate)
            .setChannelMask(mask)
            .build()
        val minimum = AudioRecord.getMinBufferSize(sampleRate, mask, AudioFormat.ENCODING_PCM_16BIT)
        val capture = try {
            AudioRecord.Builder()
                .setAudioFormat(format)
                .setBufferSizeInBytes(maxOf(minimum, sampleRate * channelCount / 5 * 2))
                .setAudioPlaybackCaptureConfig(config)
                .build()
        } catch (e: Exception) {
            Log.w(TAG, "playback capture refused: $e")
            return
        }
        capture.startRecording()
        Log.i(TAG, "playback capture open: ${sampleRate} Hz x${channelCount}, state ${capture.recordingState}")
        record = capture
        val thread = Thread({
            val chunk = ShortArray(sampleRate * channelCount / 100) // 10 ms
            while (!Thread.currentThread().isInterrupted && record === capture) {
                val got = capture.read(chunk, 0, chunk.size)
                if (got <= 0) continue
                synchronized(lock) {
                    for (i in 0 until got) {
                        ring[writeAt] = chunk[i]
                        writeAt = (writeAt + 1) % ring.size
                        if (filled < ring.size) filled++ else readAt = (readAt + 1) % ring.size
                    }
                    // safety net only (the reader keeps it near 40 ms): past 250 ms of backlog, drop the oldest
                    val most = sampleRate * channelCount / 4
                    while (filled > most) {
                        readAt = (readAt + 1) % ring.size
                        filled--
                    }
                }
            }
        }, "SprigCastScreenSound")
        thread.isDaemon = true
        thread.start()
        reader = thread
    }

    // Private fields, reached by name -------------------------------------------------------------------------

    private fun field(target: Any, name: String): Any? {
        var type: Class<*>? = target.javaClass
        while (type != null) {
            try {
                val f = type.getDeclaredField(name)
                f.isAccessible = true
                return f.get(target)
            } catch (_: NoSuchFieldException) {
                type = type.superclass
            }
        }
        return null
    }

    /** plugin.methodCallHandler.getUserMediaImpl.mVideoCapturers[*].capturer.mediaProjection */
    private fun projection(plugin: FlutterWebRTCPlugin): MediaProjection? = try {
        val handler = field(plugin, "methodCallHandler")
        val media = handler?.let { field(it, "getUserMediaImpl") }
        val capturers = media?.let { field(it, "mVideoCapturers") } as? Map<*, *>
        capturers?.values?.firstNotNullOfOrNull { info ->
            val capturer = info?.let { field(it, "capturer") }
            capturer?.let { field(it, "mediaProjection") } as? MediaProjection
        }
    } catch (e: Exception) {
        Log.w(TAG, "projection: $e")
        null
    }

    private fun setCallback(audioInput: Any, callback: JavaAudioDeviceModule.AudioBufferCallback?): Boolean = try {
        val f = audioInput.javaClass.getDeclaredField("audioBufferCallback")
        f.isAccessible = true
        f.set(audioInput, callback)
        true
    } catch (e: Exception) {
        Log.w(TAG, "buffer callback: $e")
        false
    }
}
