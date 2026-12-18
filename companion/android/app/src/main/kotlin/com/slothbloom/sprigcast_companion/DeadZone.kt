package com.slothbloom.sprigcast_companion

import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaMuxer
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.ParcelFileDescriptor
import android.os.StatFs
import android.provider.MediaStore
import java.io.File
import java.nio.ByteBuffer
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Dead zones on the phone alone (user 2026-12-18: "these should be implemented not the home base since most might
 * not use the program on pc"). PhoneLive runs the rules; this file has the two pieces it needs:
 *
 * - [card]: the "Lost Signal · Back Soon" picture viewers see while the upload is stuck (sent at ~150 kbps).
 * - [GapRecorder]: while a dead zone lasts, a second encoder records the real picture (full quality) with the
 *   stream's own sound into Movies/SprigCast on the phone, so the part viewers missed is kept for clips.
 */
object DeadZone {
    /** The card, drawn once at the stream's size: Night Canopy, "LOST SIGNAL" big, "Back Soon" under it. */
    fun card(width: Int, height: Int): Bitmap {
        val b = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val c = Canvas(b)
        c.drawColor(Color.rgb(0x0A, 0x0E, 0x0C)) // Night Canopy
        val short = minOf(width, height).toFloat()
        val big = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.WHITE
            textSize = short * 0.13f
            textAlign = Paint.Align.CENTER
            typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
        }
        val small = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.rgb(0xB8, 0xE9, 0x86) // lime, the Chat job colour
            textSize = short * 0.075f
            textAlign = Paint.Align.CENTER
            typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
        }
        val mid = height / 2f
        c.drawText("LOST SIGNAL", width / 2f, mid - short * 0.01f, big)
        c.drawText("Back Soon", width / 2f, mid + short * 0.11f, small)
        return b
    }
}

/**
 * One clip of a dead zone: its own H.264 encoder (the stream's full size and chosen rate, fed by [LiveGl.gap]) and
 * the stream's AAC sound ([sound]), in an MP4 saved to Movies/SprigCast. Started when a dead zone begins, finished a
 * few seconds after it ends. Never runs between dead zones, so the phone only encodes twice while it must.
 */
class GapRecorder(
    private val context: Context,
    private val width: Int,
    private val height: Int,
    private val kbps: Int,
    private val fps: Int,
) {
    private var codec: MediaCodec? = null
    private var thread: Thread? = null
    private var muxer: MediaMuxer? = null
    private var pfd: ParcelFileDescriptor? = null
    private var uri: Uri? = null
    private var file: File? = null
    private var videoTrack = -1
    private var audioTrack = -1
    @Volatile private var started = false
    @Volatile private var stopping = false
    private val lock = Object()
    private var wrote = 0L

    /** Where the clip went, for the log and the summary ("Movies/SprigCast/…"). */
    var name = ""
        private set

    /** Makes the encoder and the file; returns the surface LiveGl draws the real picture into, or null. */
    fun start(): android.view.Surface? {
        if (freeBytes() < 1_000_000_000L) {
            AppLog.i(TAG, "dead zone clip skipped: under 1 GB free on the phone")
            return null
        }
        return try {
            name = "SprigCast Dead Zone ${SimpleDateFormat("yyyy-MM-dd HH.mm.ss", Locale.US).format(Date())}.mp4"
            val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height).apply {
                setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
                setInteger(MediaFormat.KEY_BIT_RATE, kbps * 1000)
                setInteger(MediaFormat.KEY_FRAME_RATE, fps)
                setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2)
            }
            val c = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
            c.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            val surface = c.createInputSurface()
            open()
            c.start()
            codec = c
            thread = Thread({ drain(c) }, "SprigCastDeadZoneClip").apply { start() }
            AppLog.i(TAG, "dead zone clip recording: $name (${width}x$height, $kbps kbps)")
            surface
        } catch (e: Exception) {
            AppLog.w(TAG, "dead zone clip not recorded: $e")
            close(keep = false)
            null
        }
    }

    private fun open() {
        if (Build.VERSION.SDK_INT >= 29) {
            val values = ContentValues().apply {
                put(MediaStore.Video.Media.DISPLAY_NAME, name)
                put(MediaStore.Video.Media.MIME_TYPE, "video/mp4")
                put(MediaStore.Video.Media.RELATIVE_PATH, "${Environment.DIRECTORY_MOVIES}/SprigCast")
                put(MediaStore.Video.Media.IS_PENDING, 1)
            }
            val u = context.contentResolver.insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, values)
                ?: throw IllegalStateException("no room in Movies")
            uri = u
            val p = context.contentResolver.openFileDescriptor(u, "rw") ?: throw IllegalStateException("can't open the clip")
            pfd = p
            muxer = MediaMuxer(p.fileDescriptor, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
        } else {
            // before Android 10: the app's own Movies folder (no storage permission needed)
            val dir = File(context.getExternalFilesDir(Environment.DIRECTORY_MOVIES), "SprigCast").apply { mkdirs() }
            val f = File(dir, name)
            file = f
            muxer = MediaMuxer(f.path, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
        }
    }

    /** The stream's sound format (its AAC encoder's output format), set once the encoder has said it. */
    @Volatile var soundFormat: MediaFormat? = null

    /** One AAC frame of the stream's sound (from PhoneLive's sound thread). */
    fun sound(bytes: ByteArray, ptsUs: Long) {
        if (!started || audioTrack < 0) return
        synchronized(lock) {
            val m = muxer ?: return
            if (!started) return
            val info = MediaCodec.BufferInfo().apply { set(0, bytes.size, ptsUs, 0) }
            try { m.writeSampleData(audioTrack, ByteBuffer.wrap(bytes), info) } catch (_: Exception) {}
        }
    }

    private fun drain(c: MediaCodec) {
        val info = MediaCodec.BufferInfo()
        while (true) {
            val index = try { c.dequeueOutputBuffer(info, 100_000) } catch (_: IllegalStateException) { break }
            if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                synchronized(lock) {
                    val m = muxer ?: return
                    videoTrack = m.addTrack(c.outputFormat)
                    soundFormat?.let { f -> audioTrack = try { m.addTrack(f) } catch (_: Exception) { -1 } }
                    m.start()
                    started = true
                }
                continue
            }
            if (index < 0) {
                if (stopping && index == MediaCodec.INFO_TRY_AGAIN_LATER) break
                continue
            }
            val buffer = c.getOutputBuffer(index)
            if (buffer != null && info.size > 0 && info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0 && started) {
                synchronized(lock) {
                    try {
                        muxer?.writeSampleData(videoTrack, buffer, info)
                        wrote++
                    } catch (_: Exception) {}
                }
            }
            val end = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
            try { c.releaseOutputBuffer(index, false) } catch (_: IllegalStateException) { break }
            if (end) break
        }
    }

    /** Ends the clip (LiveGl must already have let go of its surface). Returns true when a clip was saved. */
    fun finish(): Boolean {
        val c = codec ?: return false.also { close(keep = false) }
        stopping = true
        try { c.signalEndOfInputStream() } catch (_: Exception) {}
        try { thread?.join(3_000) } catch (_: InterruptedException) {}
        try { c.stop() } catch (_: Exception) {}
        try { c.release() } catch (_: Exception) {}
        codec = null
        val keep = wrote > 0
        close(keep)
        if (keep) AppLog.i(TAG, "dead zone clip saved: Movies/SprigCast/$name ($wrote pictures)")
        return keep
    }

    private fun close(keep: Boolean) {
        var ok = keep
        synchronized(lock) {
            started = false
            try { muxer?.stop() } catch (_: Exception) { ok = false }
            try { muxer?.release() } catch (_: Exception) {}
            muxer = null
        }
        try { pfd?.close() } catch (_: Exception) {}
        pfd = null
        uri?.let { u ->
            try {
                if (ok) {
                    context.contentResolver.update(u, ContentValues().apply { put(MediaStore.Video.Media.IS_PENDING, 0) }, null, null)
                } else {
                    context.contentResolver.delete(u, null, null)
                }
            } catch (_: Exception) {}
        }
        uri = null
        file?.let { if (!ok) it.delete() }
        file = null
    }

    private fun freeBytes(): Long = try {
        StatFs(Environment.getExternalStorageDirectory().path).availableBytes
    } catch (_: Exception) {
        Long.MAX_VALUE
    }

    companion object {
        private const val TAG = "DeadZone"
    }
}
