package com.slothbloom.sprigcast_companion

import android.annotation.SuppressLint
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioPlaybackCaptureConfiguration
import android.media.AudioRecord
import android.media.projection.MediaProjection
import android.os.Build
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

    /** The phone's own sound goes to SprigCast now (Read Chat Aloud then never ducks it). */
    fun sharesSound(): Boolean = input != null

    /** Starts swapping the mic for the phone's sound. False when it can't (older Android, no projection yet). */
    @Synchronized
    fun start(): Boolean {
        if (!supported()) return false
        stop()
        val plugin = FlutterWebRTCPlugin.sharedSingleton ?: return false
        val projection = projection(plugin) ?: return false.also { AppLog.w(TAG, "no screen projection found") }
        val module: JavaAudioDeviceModule = plugin.audioDeviceModule ?: return false
        val audioInput: Any = module.audioInput ?: return false
        if (!setCallback(audioInput, Callback(projection))) return false
        input = audioInput
        AppLog.i(TAG, "phone sound on: swapping WebRTC's mic blocks for the phone's playback")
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

    private class Callback(val projection: MediaProjection) : JavaAudioDeviceModule.AudioBufferCallback {
        private var blocks = 0
        private var peak = 0
        private var empty = 0

        override fun onBuffer(
            buffer: ByteBuffer, audioFormat: Int, channelCount: Int, sampleRate: Int, bytesRead: Int, captureTimeNs: Long,
        ): Long {
            if (audioFormat != AudioFormat.ENCODING_PCM_16BIT) return captureTimeNs
            if (sampleRate != rate || channelCount != channels) open(projection, sampleRate, channelCount)
            val shorts = buffer.duplicate().order(ByteOrder.LITTLE_ENDIAN)
            shorts.position(0)
            val count = bytesRead / 2
            synchronized(lock) {
                for (i in 0 until count) {
                    val sample: Short = if (filled > 0) {
                        val s = ring[readAt]
                        readAt = (readAt + 1) % ring.size
                        filled--
                        s
                    } else {
                        empty++
                        0.toShort()
                    }
                    shorts.putShort(i * 2, sample)
                    peak = maxOf(peak, kotlin.math.abs(sample.toInt()))
                }
            }
            // once every ~5 s (500 blocks of 10 ms): how loud the phone's sound was and how often it ran dry
            if (++blocks % 500 == 0) {
                AppLog.i(TAG, "sent ${blocks} blocks, ${sampleRate} Hz x${channelCount}, peak ${peak}, empty samples ${empty}")
                peak = 0
                empty = 0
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
            AppLog.w(TAG, "playback capture refused: $e")
            return
        }
        capture.startRecording()
        AppLog.i(TAG, "playback capture open: ${sampleRate} Hz x${channelCount}, state ${capture.recordingState}")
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
                    // keep the delay short: past 100 ms of backlog, drop the oldest
                    val most = sampleRate * channelCount / 10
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
        AppLog.w(TAG, "projection: $e")
        null
    }

    private fun setCallback(audioInput: Any, callback: JavaAudioDeviceModule.AudioBufferCallback?): Boolean = try {
        val f = audioInput.javaClass.getDeclaredField("audioBufferCallback")
        f.isAccessible = true
        f.set(audioInput, callback)
        true
    } catch (e: Exception) {
        AppLog.w(TAG, "buffer callback: $e")
        false
    }
}
