package com.slothbloom.sprigcast_companion

import android.content.ContentValues
import android.content.Context
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaMuxer
import android.os.Build
import android.os.Environment
import android.os.StatFs
import android.provider.MediaStore
import android.view.Surface
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Dead zones, idea 4 (user 2026-12-18 "all 5"): while the stream shows the Lost Signal card, the phone keeps its own
 * copy of the real picture and sound as an MP4, so the streamer has a clean clip of what viewers missed.
 *
 * A second hardware encoder at the stream's size takes LiveGl's real picture (the card when the streamer paused or
 * locked: privacy wins); the sound is the stream's own AAC frames. It runs only during a dead zone and 5 s after,
 * never past 10 minutes, never when the phone is warm or on Battery Saver, and only with 1 GB free. The file goes to
 * Movies/SprigCast (Android 10+, where the Gallery and Files see it), else the app's own Movies folder.
 */
class DeadZoneKeep(
    private val context: Context,
    width: Int,
    height: Int,
    fps: Int,
    kbps: Int,
    audioFormat: MediaFormat?,
) {
    private val codec: MediaCodec
    val surface: Surface
    private val file: File
    private val muxer: MediaMuxer
    private var videoTrack = -1
    private var audioTrack = -1
    private var started = false
    private var firstUs = -1L
    private var lastAudioUs = -1L
    private val startNs = System.nanoTime()
    @Volatile private var running = true
    private val drainer: Thread

    init {
        val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height).apply {
            setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
            setInteger(MediaFormat.KEY_BIT_RATE, kbps * 1000)
            setInteger(MediaFormat.KEY_FRAME_RATE, fps)
            setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2)
        }
        codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
        codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        surface = codec.createInputSurface()
        codec.start()
        val dir = File(context.getExternalFilesDir(Environment.DIRECTORY_MOVIES) ?: context.filesDir, "dead-zones")
        dir.mkdirs()
        file = File(dir, "SprigCast Dead Zone ${SimpleDateFormat("yyyy-MM-dd HH-mm-ss", Locale.US).format(Date())}.mp4")
        muxer = MediaMuxer(file.path, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
        if (audioFormat != null) audioTrack = muxer.addTrack(audioFormat)
        drainer = Thread({ drain() }, "SprigCastKeep").apply { start() }
        AppLog.i(TAG, "dead zone copy started (${width}x$height, $kbps kbps${if (audioFormat == null) ", no sound" else ""})")
    }

    fun seconds(): Int = ((System.nanoTime() - startNs) / 1_000_000_000L).toInt()

    /** The first sample the muxer refused (once it refuses one it stops, and the copy can't close). */
    private var writeError: String? = null

    private fun wrote(e: Exception, what: String) {
        if (writeError == null) writeError = "$what: ${e.javaClass.simpleName}"
    }

    fun tooLong(): Boolean = System.nanoTime() - startNs > MAX_NS

    /** One of the stream's AAC frames (same clock as the picture: System.nanoTime in microseconds). */
    fun audio(bytes: ByteArray, ptsUs: Long) {
        synchronized(this) {
            // no sound before the first picture: its time would be counted from -1, the next sound's from the picture,
            // and the muxer stops for good when time runs backwards (4 copies lost in the tester logs of 2026-12-20/21)
            if (!started || audioTrack < 0 || firstUs < 0 || ptsUs < firstUs || ptsUs <= lastAudioUs) return
            lastAudioUs = ptsUs
            val info = MediaCodec.BufferInfo().apply { set(0, bytes.size, ptsUs - firstUs, MediaCodec.BUFFER_FLAG_KEY_FRAME) }
            try { muxer.writeSampleData(audioTrack, java.nio.ByteBuffer.wrap(bytes), info) } catch (e: Exception) { wrote(e, "sound") }
        }
    }

    private fun drain() {
        val info = MediaCodec.BufferInfo()
        while (true) {
            val index = try { codec.dequeueOutputBuffer(info, 100_000) } catch (_: IllegalStateException) { return }
            if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                synchronized(this) {
                    if (videoTrack < 0) {
                        videoTrack = muxer.addTrack(codec.outputFormat)
                        muxer.start()
                        started = true
                    }
                }
                continue
            }
            if (index < 0) {
                if (!running) return
                continue
            }
            val buffer = codec.getOutputBuffer(index)
            val config = info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0
            if (buffer != null && info.size > 0 && !config) {
                synchronized(this) {
                    if (started) {
                        if (firstUs < 0) firstUs = info.presentationTimeUs
                        if (info.presentationTimeUs >= firstUs) {
                            buffer.position(info.offset)
                            buffer.limit(info.offset + info.size)
                            val out = MediaCodec.BufferInfo().apply { set(info.offset, info.size, info.presentationTimeUs - firstUs, info.flags) }
                            try { muxer.writeSampleData(videoTrack, buffer, out) } catch (e: Exception) { wrote(e, "picture") }
                        }
                    }
                }
            }
            val end = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
            try { codec.releaseOutputBuffer(index, false) } catch (_: IllegalStateException) { return }
            if (end) return
        }
    }

    /** Ends the copy and files it. Answers where it went ("Movies/SprigCast"), or null when nothing was kept. */
    fun finish(): String? {
        try { codec.signalEndOfInputStream() } catch (_: Exception) {}
        running = false
        try { drainer.join(2_000) } catch (_: InterruptedException) {}
        try { codec.stop() } catch (_: Exception) {}
        try { codec.release() } catch (_: Exception) {}
        surface.release()
        val had = synchronized(this) { started && firstUs >= 0 }
        // a copy whose muxer won't close has no index: no player opens it, so it isn't kept (tester log 2026-12-21:
        // "not closed" and then "saved")
        var closed = true
        try { if (started) muxer.stop() } catch (e: Exception) {
            closed = false
            AppLog.w(TAG, "dead zone copy not closed, not kept: $e${if (writeError != null) " (first write error: $writeError)" else ""}")
        }
        try { muxer.release() } catch (_: Exception) {}
        if (!had || !closed || file.length() < 1024) {
            file.delete()
            return null
        }
        if (Build.VERSION.SDK_INT < 29) return "the app's Movies folder"
        return try {
            val values = ContentValues().apply {
                put(MediaStore.Video.Media.DISPLAY_NAME, file.name)
                put(MediaStore.Video.Media.MIME_TYPE, "video/mp4")
                put(MediaStore.Video.Media.RELATIVE_PATH, "${Environment.DIRECTORY_MOVIES}/SprigCast")
                put(MediaStore.Video.Media.IS_PENDING, 1)
            }
            val resolver = context.contentResolver
            val uri = resolver.insert(MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY), values)
                ?: return "the app's Movies folder"
            resolver.openOutputStream(uri)?.use { out -> file.inputStream().use { it.copyTo(out) } }
            values.clear()
            values.put(MediaStore.Video.Media.IS_PENDING, 0)
            resolver.update(uri, values, null, null)
            file.delete()
            "Movies/SprigCast"
        } catch (e: Exception) {
            AppLog.w(TAG, "dead zone copy left in the app's folder: $e")
            "the app's Movies folder"
        }
    }

    companion object {
        private const val TAG = "DeadZoneKeep"
        private const val MAX_NS = 10 * 60 * 1_000_000_000L

        /** At least 1 GB free where the copy is written first. */
        fun roomFor(context: Context): Boolean = try {
            val dir = context.getExternalFilesDir(Environment.DIRECTORY_MOVIES) ?: context.filesDir
            StatFs(dir.path).availableBytes > 1_000_000_000L
        } catch (_: Exception) {
            false
        }
    }
}
