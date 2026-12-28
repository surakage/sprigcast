package com.slothbloom.sprigcast_companion

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioPlaybackCaptureConfiguration
import android.media.AudioRecord
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaCodecList
import android.media.MediaFormat
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.DisplayMetrics
import android.view.Surface
import android.view.WindowManager
import java.io.IOException
import java.io.OutputStream
import java.net.URL
import java.security.MessageDigest
import java.security.cert.X509Certificate
import java.util.concurrent.LinkedBlockingDeque
import java.util.concurrent.TimeUnit
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * The phone's screen straight to SprigCast's engine, no WebRTC (Oak's direct stream, 2026-12-09):
 * MediaProjection -> VirtualDisplay -> hardware H.264 (MediaCodec), the phone's own sound -> AAC, both packed in
 * MPEG-TS (TsMuxer) and sent as one long chunked POST to the leaf's /stream, over the same pinned https link.
 *
 * - A still screen still sends pictures (the encoder repeats the last one), so SprigCast never blanks it.
 * - Turning the phone restarts the encoder at the new shape in the same stream (new SPS/PPS on a keyframe).
 * - When Wi-Fi can't keep up (more than ~300 ms waiting to go), older pictures are dropped, the next keyframe is
 *   asked for and the bitrate steps down; it creeps back up while things are calm.
 * - A dropped connection is tried again (1, 2, 4, 8 s) while the screen capture keeps running.
 */
object DirectScreen {
    private const val TAG = "DirectScreen"
    private const val BEHIND_NS = 300_000_000L

    // Set by MainActivity once the streamer says yes to Android's "Start now".
    var consentCode: Int = 0
    var consentData: Intent? = null

    /** Tells Dart what happened: state live / retrying / ended, with a note for the streamer. */
    var onEvent: ((String, String, Boolean, Boolean) -> Unit)? = null

    private class Chunk(val bytes: ByteArray, val video: Boolean, val key: Boolean, val at: Long = System.nanoTime())

    @Volatile private var running = false

    /** Sending over the USB cable (adb reverse to 127.0.0.1, Root PR 1617): leaving Wi-Fi doesn't matter then. */
    @Volatile private var overUsb = false
    private var projection: MediaProjection? = null
    private var display: VirtualDisplay? = null
    private var video: MediaCodec? = null
    private var videoThread: Thread? = null
    private var audioThread: Thread? = null
    @Volatile private var soundRecord: AudioRecord? = null

    /** The phone's own sound goes to SprigCast now (Read Chat Aloud then never ducks it). */
    fun sharesSound(): Boolean = soundRecord != null
    private var inputSurface: Surface? = null
    /** HEVC when SprigCast's caps offer "mpegts-hevc" and the phone has a hardware HEVC encoder: lighter, ~60% bitrate. */
    @Volatile private var useHevc = false
    private var sendThread: Thread? = null
    private var displayListener: DisplayManager.DisplayListener? = null
    private var displays: DisplayManager? = null
    @Volatile private var connected = false
    private val queue = LinkedBlockingDeque<Chunk>()
    private val muxLock = Object()
    private var mux = TsMuxer(false)
    @Volatile private var waitKey = true
    @Volatile private var bitrate = 0
    private var target = 0
    private var lastDrop = 0L
    private var lastRaise = 0L
    private var config: ByteArray? = null
    private var width = 0
    private var height = 0
    private var rotation = -1
    /** Android 14+: the shared content's own size (a single app keeps its window size, not the screen's). */
    @Volatile private var contentSize: Pair<Int, Int>? = null
    @Volatile private var holdUntilNs = 0L
    private const val TURN_HOLD_MS = 450L
    private var baseUs = 0L
    private val main = Handler(Looper.getMainLooper())

    /** Mute from the app or the notification: the phone's sound goes as silence, the screen keeps going. */
    @Volatile var muted = false
    private var quietContext: Context? = null

    private fun tell(state: String, note: String, stopped: Boolean = false, forget: Boolean = false) =
        main.post { onEvent?.invoke(state, note, stopped, forget) }

    /** Starts sharing; the foreground service must already run. False when there's no "Start now" yes. */
    @Synchronized
    fun start(
        context: Context, url: String, key: String, fingerprint: String?, sound: Boolean, maxLongSide: Int, fps: Int,
        hevc: Boolean = false,
    ): Boolean {
        stop()
        val data = consentData ?: return false
        val manager = context.getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val p = try {
            manager.getMediaProjection(consentCode, data)
        } catch (e: Exception) {
            AppLog.w(TAG, "no projection: $e"); null
        } ?: return false
        consentData = null // each yes is good for one share
        projection = p
        running = true
        holdUntilNs = 0L
        contentSize = null
        baseUs = System.nanoTime() / 1000
        ChatBubble.sharing(context, true)
        p.registerCallback(object : MediaProjection.Callback() {
            // Android 14+: a single app shared from here is out of sight at first (false); the entire screen never is
            override fun onCapturedContentVisibilityChanged(isVisible: Boolean) {
                ChatBubble.captured(isVisible)
            }

            // Android 14+: the shared content changed size. A single app that turns does NOT turn the screen
            // we were sized from, so without this it stays sideways inside the old portrait box.
            override fun onCapturedContentResize(w: Int, h: Int) {
                if (!running || w <= 0 || h <= 0) return
                val before = contentSize
                contentSize = Pair(w, h)
                AppLog.i(TAG, "shared content now ${w}x$h")
                if (before != null && (w > h) == (width > height)) return // same shape: nothing to redo
                if (before == null && (w > h) == (width > height)) return // first report matches what we opened
                turn(context)
            }

            override fun onStop() {
                if (running) {
                    // A single-app share ends when that app closes (many games close on Back)
                    val note = if (ChatBubble.singleApp) {
                        Tr.t("The shared app closed, so Android ended the share. Leave it with Home, not Back, to keep sharing.")
                    } else {
                        Tr.t("Android stopped the screen share.")
                    }
                    stop()
                    tell("ended", note, stopped = true)
                }
            }
        }, main)
        useHevc = hevc && hardwareHevc()
        mux = TsMuxer(false, useHevc)
        pauseContext = context.applicationContext
        pauseMax = maxLongSide
        pauseFps = fps
        paused = false
        openVideo(context, maxLongSide, fps)
        val dm = context.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager
        displayListener = object : DisplayManager.DisplayListener {
            override fun onDisplayAdded(id: Int) {}
            override fun onDisplayRemoved(id: Int) {}
            override fun onDisplayChanged(id: Int) {
                // A single app with a size report follows that (above), not the screen's turn
                if (running && contentSize == null && currentRotation(context) != rotation) turn(context)
            }
        }
        dm.registerDisplayListener(displayListener, main)
        displays = dm
        quietContext = context.applicationContext
        if (sound && Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && startSound(p)) PhoneQuiet.quiet(context)
        overUsb = android.net.Uri.parse(url).host == "127.0.0.1"
        startSending(url, key, fingerprint)
        PhoneWatch.sharing(context, true)
        stepDown(PhoneWatch.steppedDown)
        AppLog.i(TAG, "started ${if (useHevc) "HEVC" else "H.264"} ${width}x$height at $fps fps, ${bitrate / 1000} kbps, sound $sound")
        return true
    }

    /**
     * The turn animation draws the picture sideways inside the old shape: send nothing until it settles, then
     * a fresh keyframe at the new size (the PC keeps showing the last picture).
     */
    private fun turn(context: Context) {
        holdUntilNs = System.nanoTime() + TURN_HOLD_MS * 1_000_000
        openVideo(context, pauseMax, pauseFps)
        main.postDelayed({ freshPicture(3) }, TURN_HOLD_MS)
    }

    /**
     * After a turn the new encoder only gets a picture when the screen draws again, so a still screen froze on
     * the PC until it was touched. Move the display off and back onto the encoder's surface (Android draws the
     * screen into it again) and ask for a keyframe; try again if none went out.
     */
    private fun freshPicture(tries: Int) {
        if (!running || tries <= 0) return
        askKeyframe()
        if (!paused) {
            val d = display
            val surface = inputSurface
            if (d != null && surface != null) {
                try {
                    d.surface = null
                    d.surface = surface
                } catch (e: Exception) {
                    AppLog.w(TAG, "redraw after turn: $e")
                }
            }
        }
        main.postDelayed({ if (running && waitKey && connected) freshPicture(tries - 1) }, 700)
    }

    @Synchronized
    fun stop() {
        muted = false
        ChatBubble.ended()
        if (!running && projection == null) return
        running = false
        displayListener?.let { l -> displays?.unregisterDisplayListener(l) }
        displayListener = null
        connected = false
        sendThread?.interrupt()
        // the phone-sound recorder stops before the capture it reads from goes away (else AudioFlinger errors)
        soundRecord?.let { try { it.stop() } catch (_: Exception) {} }
        soundRecord = null
        audioThread?.interrupt()
        videoThread?.interrupt()
        display?.release()
        display = null
        closeVideo()
        try { projection?.stop() } catch (_: Exception) {}
        projection = null
        queue.clear()
        quietContext?.let { PhoneQuiet.restore(it) }
        quietContext?.let { PhoneWatch.sharing(it, false) }
        stepDown(false)
        AppLog.i(TAG, "stopped")
    }

    // Privacy Pause (a text, a bank app): the screen leaves the virtual display and a "paused" card is drawn on the
    // encoder's surface instead (the encoder repeats it); the phone's sound goes as silence. Resuming opens a fresh
    // encoder surface (a canvas-drawn surface can't be handed back to the display), at the same size.
    @Volatile private var paused = false
    private var pauseContext: Context? = null
    private var pauseMax = 1280
    private var pauseFps = 30

    @Synchronized
    fun pause(on: Boolean) {
        if (!running || on == paused) return
        paused = on
        if (on) {
            display?.surface = null
            // the card can't be drawn where the screen was (some phones): a fresh encoder gets it, else SprigCast would
            // keep the last real picture
            if (!paintPaused()) pauseContext?.let { openVideo(it, pauseMax, pauseFps) }
        } else {
            val ctx = pauseContext ?: return
            openVideo(ctx, pauseMax, pauseFps)
        }
        askKeyframe()
        AppLog.i(TAG, if (on) "privacy pause" else "resumed")
    }

    /** False when the card couldn't be drawn. */
    private fun paintPaused(): Boolean {
        val surface = inputSurface ?: return false
        return try {
            val canvas = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) surface.lockHardwareCanvas() else surface.lockCanvas(null)
            canvas.drawColor(android.graphics.Color.rgb(0x0A, 0x0E, 0x0C))
            val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
                color = android.graphics.Color.rgb(0xE3, 0xEB, 0xE6)
                textAlign = android.graphics.Paint.Align.CENTER
                textSize = min(width, height) / 14f
                typeface = android.graphics.Typeface.DEFAULT_BOLD
            }
            canvas.drawText(Tr.t("Screen paused"), width / 2f, height / 2f, paint)
            surface.unlockCanvasAndPost(canvas)
            true
        } catch (e: Exception) {
            AppLog.w(TAG, "pause card: $e")
            false
        }
    }

    /** Wi-Fi has been gone for 3 s (PhoneWatch): stop with a clear note instead of a minute of retries. */
    fun leftWifi() {
        if (!running || overUsb) return
        stop()
        tell("ended", PhoneWatch.LEFT_WIFI_NOTE)
    }

    /** Lighter or back to normal; the note says why while it's lighter. */
    fun lighter(on: Boolean, why: String) {
        stepDown(on)
        if (running && connected) tell("live", if (on) why else Tr.t("Live in SprigCast"))
    }

    // Video ----------------------------------------------------------------------------------------------------

    @Suppress("DEPRECATION")
    private fun currentRotation(context: Context): Int =
        (context.getSystemService(Context.WINDOW_SERVICE) as WindowManager).defaultDisplay.rotation

    @Suppress("DEPRECATION")
    private fun screenSize(context: Context): Triple<Int, Int, Int> {
        val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val metrics = DisplayMetrics()
        wm.defaultDisplay.getRealMetrics(metrics)
        return Triple(metrics.widthPixels, metrics.heightPixels, metrics.densityDpi)
    }

    /** (Re)opens the encoder at the screen's shape now; the VirtualDisplay moves to its new surface. */
    @Synchronized
    private fun openVideo(context: Context, maxLongSide: Int, fps: Int) {
        val p = projection ?: return
        rotation = currentRotation(context)
        val (screenW, screenH, dpi) = screenSize(context)
        val (sw, sh) = contentSize ?: Pair(screenW, screenH)
        val scale = min(1.0, maxLongSide.toDouble() / max(sw, sh))
        width = ((sw * scale).roundToInt() / 2) * 2
        height = ((sh * scale).roundToInt() / 2) * 2
        closeVideo()
        val codec = try {
            if (useHevc) encoder(true, fps) else null
        } catch (e: Exception) {
            AppLog.w(TAG, "HEVC encoder refused, using H.264: $e")
            null
        } ?: run {
            if (useHevc) {
                useHevc = false
                mux.hevc = false
                bitrate = 0
            }
            encoder(false, fps)
        }
        val surface: Surface = codec.createInputSurface()
        val old = inputSurface
        inputSurface = surface
        codec.start()
        video = codec
        config = null
        waitKey = true
        val d = display
        if (d == null) {
            display = p.createVirtualDisplay("SprigCast", width, height, dpi, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, surface, null, null)
        } else {
            d.resize(width, height, dpi)
            d.surface = if (paused) null else surface
        }
        if (old !== surface) old?.release() // the display has moved off it
        val thread = Thread({ drainVideo(codec) }, "SprigCastDirectVideo")
        thread.start()
        videoThread = thread
        if (paused) paintPaused() // turned while paused: the card at the new shape
        AppLog.i(TAG, "screen ${width}x$height (rotation $rotation)")
    }

    /** A configured (not started) video encoder at the current size, fps and bitrate. Throws if it won't open. */
    private fun encoder(hevc: Boolean, fps: Int): MediaCodec {
        val mime = if (hevc) MediaFormat.MIMETYPE_VIDEO_HEVC else MediaFormat.MIMETYPE_VIDEO_AVC
        val full = (width.toLong() * height * fps / 10).toInt().coerceIn(1_500_000, 8_000_000)
        target = if (hevc) (full * 6 / 10).coerceAtLeast(1_000_000) else full
        if (cut) target = target * 6 / 10
        if (bitrate == 0 || bitrate > target) bitrate = target
        val format = MediaFormat.createVideoFormat(mime, width, height).apply {
            setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
            setInteger(MediaFormat.KEY_BIT_RATE, bitrate)
            setInteger(MediaFormat.KEY_FRAME_RATE, fps)
            setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2)
            setInteger(MediaFormat.KEY_BITRATE_MODE, MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_VBR)
            // a still screen gives no new pictures: repeat the last one every 500 ms so SprigCast keeps showing it
            // (same as the iPhone; SprigCast holds the last picture for 2 s, so 2 per second is plenty)
            setLong(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER, 500_000L)
            if (hevc) {
                setInteger(MediaFormat.KEY_PROFILE, MediaCodecInfo.CodecProfileLevel.HEVCProfileMain)
            } else {
                setInteger(MediaFormat.KEY_PROFILE, MediaCodecInfo.CodecProfileLevel.AVCProfileBaseline) // no B-frames
                setInteger(MediaFormat.KEY_LEVEL, MediaCodecInfo.CodecProfileLevel.AVCLevel41)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                // say the colours in the stream (Oak PR 1611): HD BT.709, TV (limited) range, so the PC reads them
                // exactly instead of guessing (washed-out or crushed pictures)
                setInteger(MediaFormat.KEY_COLOR_STANDARD, MediaFormat.COLOR_STANDARD_BT709)
                setInteger(MediaFormat.KEY_COLOR_RANGE, MediaFormat.COLOR_RANGE_LIMITED)
                setInteger(MediaFormat.KEY_COLOR_TRANSFER, MediaFormat.COLOR_TRANSFER_SDR_VIDEO)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                setInteger(MediaFormat.KEY_MAX_B_FRAMES, 0) // the engine's player wants pictures in order
                setInteger(MediaFormat.KEY_PREPEND_HEADER_TO_SYNC_FRAMES, 1)
            }
        }
        val codec = MediaCodec.createEncoderByType(mime)
        try {
            codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        } catch (e: Exception) {
            codec.release()
            throw e
        }
        return codec
    }

    /** A hardware HEVC encoder (software HEVC would cost the phone more than it saves). */
    private fun hardwareHevc(): Boolean = try {
        MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.any { info ->
            info.isEncoder && info.supportedTypes.any { it.equals(MediaFormat.MIMETYPE_VIDEO_HEVC, true) } &&
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) info.isHardwareAccelerated
                else !info.name.startsWith("OMX.google.") && !info.name.startsWith("c2.android.")
        }
    } catch (_: Exception) {
        false
    }

    private fun closeVideo() {
        val codec = video ?: return
        video = null
        videoThread?.interrupt()
        videoThread = null
        try { codec.signalEndOfInputStream() } catch (_: Exception) {}
        try { codec.stop() } catch (_: Exception) {}
        codec.release()
        if (display == null) releaseSurface()
    }

    private fun releaseSurface() {
        inputSurface?.release()
        inputSurface = null
    }

    private fun drainVideo(codec: MediaCodec) {
        val info = MediaCodec.BufferInfo()
        while (running && video === codec && !Thread.currentThread().isInterrupted) {
            val index = try {
                codec.dequeueOutputBuffer(info, 20_000)
            } catch (e: IllegalStateException) {
                return
            }
            if (index < 0) continue
            val buffer = codec.getOutputBuffer(index)
            if (buffer != null && info.size > 0) {
                val bytes = ByteArray(info.size)
                buffer.position(info.offset)
                buffer.get(bytes)
                if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) {
                    config = bytes
                } else {
                    val key = info.flags and MediaCodec.BUFFER_FLAG_KEY_FRAME != 0
                    val conf = config
                    val unit = if (key && conf != null && !startsWithSps(bytes)) conf + bytes else bytes
                    sendVideo(unit, info.presentationTimeUs, key)
                }
            }
            try { codec.releaseOutputBuffer(index, false) } catch (_: IllegalStateException) { return }
        }
    }

    /** Whether the access unit already opens with its headers (H.264 SPS, NAL 7; HEVC VPS, NAL 32). */
    private fun startsWithSps(b: ByteArray): Boolean {
        var i = 0
        while (i + 4 < b.size && i < 64) {
            if (b[i].toInt() == 0 && b[i + 1].toInt() == 0 && (b[i + 2].toInt() == 1 || (b[i + 2].toInt() == 0 && b[i + 3].toInt() == 1))) {
                val at = if (b[i + 2].toInt() == 1) i + 3 else i + 4
                return if (mux.hevc) ((b[at].toInt() shr 1) and 0x3F) == 32 else (b[at].toInt() and 0x1F) == 7
            }
            i++
        }
        return false
    }

    private fun ticks(us: Long): Long = max(0L, us - baseUs) * 9 / 100 + 90_000 // 90 kHz, one second in hand

    private fun sendVideo(unit: ByteArray, us: Long, key: Boolean) {
        if (System.nanoTime() < holdUntilNs) {
            waitKey = true // after the turn settles, start again on a keyframe
            return
        }
        if (!connected || (waitKey && !key)) return
        if (key) waitKey = false
        val bytes = synchronized(muxLock) { mux.video(unit, ticks(us), key) }
        queue.add(Chunk(bytes, video = true, key = key))
    }

    private fun askKeyframe() {
        waitKey = true
        try {
            video?.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0) })
        } catch (_: Exception) {}
    }

    private fun setBitrate(next: Int) {
        if (next == bitrate) return
        bitrate = next
        try {
            video?.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_VIDEO_BITRATE, next) })
        } catch (_: Exception) {}
    }



    @Volatile private var cut = false

    /** Hot phone or Battery Saver (PhoneWatch): about 40% less bitrate until it passes. */
    fun stepDown(on: Boolean) {
        if (on == cut) return
        cut = on
        if (on) {
            target = target * 6 / 10
            setBitrate(min(bitrate, target))
        } else {
            target = target * 10 / 6 // calm() climbs back up to it
        }
    }

    // SprigCast's own word (Root: phone.keyframe / phone.health on the Control API socket) -----------------------

    /** The engine just opened this stream: a keyframe now, so the picture shows at once. */
    fun keyframe() {
        try {
            video?.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0) })
        } catch (_: Exception) {}
    }

    @Volatile private var lowTimes = 0
    @Volatile private var lastCut = 0L

    /** How far behind SprigCast is: past 500 ms the bitrate drops 25% (not below 40%), three calm reads raise 10%. */
    fun health(behindMs: Int) {
        val now = System.nanoTime()
        if (behindMs > 500) {
            lowTimes = 0
            if (now - lastCut < 2_000_000_000L) return
            lastCut = now
            setBitrate(max(target * 4 / 10, (bitrate * 0.75).toInt()))
            AppLog.i(TAG, "SprigCast ${behindMs} ms behind: ${bitrate / 1000} kbps")
        } else if (behindMs < 100 && bitrate < target) {
            if (++lowTimes >= 3) {
                lowTimes = 0
                setBitrate(min(target, (bitrate * 1.1).toInt()))
            }
        }
    }

    // Sound ----------------------------------------------------------------------------------------------------

    @SuppressLint("MissingPermission") // RECORD_AUDIO is asked for with the "Start now" prompt (MainActivity)
    private fun startSound(p: MediaProjection): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return false
        val rate = 48_000
        val channels = 2
        val record = try {
            val capture = AudioPlaybackCaptureConfiguration.Builder(p)
                .addMatchingUsage(AudioAttributes.USAGE_MEDIA)
                .addMatchingUsage(AudioAttributes.USAGE_GAME)
                .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN)
                .build()
            AudioRecord.Builder()
                .setAudioFormat(
                    AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(rate)
                        .setChannelMask(AudioFormat.CHANNEL_IN_STEREO).build(),
                )
                .setBufferSizeInBytes(max(AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_STEREO, AudioFormat.ENCODING_PCM_16BIT), rate * channels * 2 / 5))
                .setAudioPlaybackCaptureConfig(capture)
                .build()
        } catch (e: Exception) {
            AppLog.w(TAG, "phone sound refused: $e")
            return false
        }
        val codec = try {
            MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC).apply {
                configure(
                    MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, rate, channels).apply {
                        setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
                        setInteger(MediaFormat.KEY_BIT_RATE, 128_000)
                        setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 1024 * channels * 2 * 2)
                    },
                    null, null, MediaCodec.CONFIGURE_FLAG_ENCODE,
                )
                start()
            }
        } catch (e: Exception) {
            AppLog.w(TAG, "no AAC encoder: $e")
            record.release()
            return false
        }
        synchronized(muxLock) { mux.hasAudio = true }
        record.startRecording()
        soundRecord = record
        val level = SoundLevel(rate * channels * 2 / 10) { tell("level", "%.3f".format(java.util.Locale.ROOT, it)) }
        val thread = Thread({
            val pcm = ByteArray(1024 * channels * 2) // one AAC frame of samples
            val info = MediaCodec.BufferInfo()
            var peak = 0
            var frames = 0
            try {
                while (running && !Thread.currentThread().isInterrupted) {
                    val got = record.read(pcm, 0, pcm.size)
                    if (got <= 0) {
                        if (soundRecord !== record) break
                        if (got < 0) Thread.sleep(20) // the sound went away: no spinning on it
                        continue
                    }
                    if (paused || muted) java.util.Arrays.fill(pcm, 0, got, 0.toByte()) else headroom(pcm, got)
                    val us = System.nanoTime() / 1000 - got.toLong() * 1_000_000 / (rate * channels * 2)
                    val inIndex = codec.dequeueInputBuffer(10_000)
                    if (inIndex >= 0) {
                        codec.getInputBuffer(inIndex)?.apply { clear(); put(pcm, 0, got) }
                        codec.queueInputBuffer(inIndex, 0, got, us, 0)
                    }
                    level.look(pcm, got)
                    for (i in 0 until got / 2 step 64) peak = max(peak, kotlin.math.abs(((pcm[i * 2 + 1].toInt() shl 8) or (pcm[i * 2].toInt() and 0xFF)).toShort().toInt()))
                    while (true) {
                        val out = codec.dequeueOutputBuffer(info, 0)
                        if (out < 0) break
                        if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0 && info.size > 0) {
                            val aac = ByteArray(info.size)
                            codec.getOutputBuffer(out)?.apply { position(info.offset); get(aac) }
                            if (connected && !waitKey) {
                                val bytes = synchronized(muxLock) { mux.audio(aac, ticks(info.presentationTimeUs), rate, channels) }
                                queue.add(Chunk(bytes, video = false, key = false))
                            }
                        }
                        codec.releaseOutputBuffer(out, false)
                    }
                    if (++frames % 235 == 0) { // ~5 s
                        AppLog.i(TAG, "phone sound peak $peak")
                        peak = 0
                    }
                }
            } catch (e: Exception) {
                AppLog.w(TAG, "phone sound stopped: $e")
            } finally {
                if (soundRecord === record) soundRecord = null
                try { record.stop() } catch (_: Exception) {}
                record.release()
                try { codec.stop() } catch (_: Exception) {}
                codec.release()
            }
        }, "SprigCastDirectSound")
        thread.start()
        audioThread = thread
        AppLog.i(TAG, "phone sound on (AAC $rate Hz stereo)")
        return true
    }

    /**
     * About -3 dB in place, so loud games don't hit the top before the AAC encoder (peaks reached 32,657 of 32,767
     * on the S25). SprigCast's own Phone Screen strip has the volume to bring it back up.
     */
    private fun headroom(pcm: ByteArray, size: Int) {
        var i = 0
        while (i + 1 < size) {
            val s = ((pcm[i + 1].toInt() shl 8) or (pcm[i].toInt() and 0xFF)).toShort().toInt()
            val q = s * 23 / 32 // 0.72
            pcm[i] = (q and 0xFF).toByte()
            pcm[i + 1] = ((q shr 8) and 0xFF).toByte()
            i += 2
        }
    }

    // Sending --------------------------------------------------------------------------------------------------

    private fun startSending(url: String, key: String, fingerprint: String?) {
        val thread = Thread({
            var wait = 1L
            var tries = 0
            while (running && !Thread.currentThread().isInterrupted) {
                val note = try {
                    send(url, key, fingerprint)
                    null
                } catch (e: StopSharing) {
                    if (running) {
                        main.post { stop() }
                        tell("ended", e.message ?: Tr.t("SprigCast stopped taking the screen."), forget = e.forget)
                    }
                    return@Thread
                } catch (e: InterruptedException) {
                    return@Thread
                } catch (e: NobodyWatching) {
                    AppLog.i(TAG, "SprigCast isn't showing this leaf: waiting ${e.seconds} s")
                    tell("waiting", Tr.t("SprigCast isn't showing this sprig right now. Waiting…"))
                    tries = 0
                    wait = 1
                    try { Thread.sleep(e.seconds * 1000) } catch (_: InterruptedException) { return@Thread }
                    continue
                } catch (e: Exception) {
                    AppLog.w(TAG, "link lost: $e")
                    Tr.t("Lost SprigCast. Trying again…")
                }
                if (!running) return@Thread
                if (connectedOnce) { tries = 0; connectedOnce = false }
                // about a minute of no SprigCast: stop capturing the screen for nothing (was retrying forever)
                if (++tries > 10) {
                    main.post { stop() }
                    tell("ended", Tr.t("SprigCast hasn't answered for a minute, so sharing stopped. Tap Start to try again."))
                    return@Thread
                }
                tell("retrying", note ?: Tr.t("Lost SprigCast. Trying again…"))
                try { Thread.sleep(wait * 1000) } catch (_: InterruptedException) { return@Thread }
                wait = min(wait * 2, 8)
            }
        }, "SprigCastDirectSend")
        thread.start()
        sendThread = thread
    }

    /** Stop for good. [forget]: the link itself is dead (SprigCast reset, leaf deleted, phone forgotten). */
    private class StopSharing(message: String, val forget: Boolean = false) : Exception(message)

    /**
     * 503 + Retry-After from SprigCast (Root PR 1793): nothing in the PC is showing this leaf right now (e.g. after a
     * SprigCast restart), so it isn't taking pictures. Wait that long and look again: not a lost link, not one of
     * the 10 tries, and nothing is sent meanwhile (Dew 2026-12-12: 79 MB sent to nobody in 13 minutes).
     */
    private class NobodyWatching(val seconds: Long) : Exception("nobody is showing this leaf")

    @Volatile private var connectedOnce = false

    private fun refused(code: Int, connection: HttpsURLConnection? = null) {
        if (code == 503) {
            val after = connection?.getHeaderField("Retry-After")?.trim()?.toLongOrNull() ?: 15
            throw NobodyWatching(after.coerceIn(5, 120))
        }
        if (code == 401) throw StopSharing(Tr.t("SprigCast forgot this phone. Connect the sprig again."), forget = true)
        if (code == 404) throw StopSharing(Tr.t("This sprig isn't in SprigCast anymore. Link it again."), forget = true)
    }

    private fun send(url: String, key: String, fingerprint: String?) {
        val target = URL(url.trimEnd('/') + "/stream")
        val connection = target.openConnection() as HttpsURLConnection
        connection.sslSocketFactory = pinned(fingerprint)
        connection.setHostnameVerifier { host, _ -> host == target.host }
        connection.requestMethod = "POST"
        connection.doOutput = true
        connection.connectTimeout = 5000
        connection.setChunkedStreamingMode(16 * 1024)
        connection.setRequestProperty("X-Key", key)
        connection.setRequestProperty("X-Stream", "screen")
        connection.setRequestProperty("Content-Type", "video/mp2t")
        val out: OutputStream = try {
            connection.outputStream
        } catch (e: IOException) {
            val code = try { connection.responseCode } catch (_: Exception) { 0 }
            refused(code, connection)
            if (e is javax.net.ssl.SSLPeerUnverifiedException || e.cause is java.security.cert.CertificateException) {
                // a new certificate: SprigCast was reinstalled or reset, so this link can't be trusted any more
                throw StopSharing(Tr.t("This PC's camera link changed since you connected. Link the sprig again."), forget = true)
            }
            throw e
        }
        queue.clear()
        connected = true
        connectedOnce = true
        askKeyframe()
        tell("live", "Live in SprigCast")
        try {
            while (running) {
                val chunk = queue.poll(500, TimeUnit.MILLISECONDS) ?: continue
                val now = System.nanoTime()
                if (now - chunk.at > BEHIND_NS) {
                    behind(now)
                    continue
                }
                try {
                    out.write(chunk.bytes)
                    if (queue.isEmpty()) out.flush()
                } catch (e: IOException) {
                    // SprigCast may have ended the stream with an answer (503: nobody is showing the leaf)
                    refused(try { connection.responseCode } catch (_: Exception) { 0 }, connection)
                    throw e
                }
                calm(now)
            }
            out.close() // ends the chunked body: SprigCast sees a clean stop
            refused(connection.responseCode, connection)
        } finally {
            connected = false
            connection.disconnect()
        }
    }

    /** Wi-Fi can't keep up: drop what's waiting, start again from a keyframe, and ask for less. */
    private fun behind(now: Long) {
        queue.clear()
        askKeyframe()
        if (now - lastDrop > 2_000_000_000L) {
            setBitrate(max(1_000_000, (bitrate * 0.7).toInt()))
            AppLog.i(TAG, "behind: dropped to ${bitrate / 1000} kbps")
        }
        lastDrop = now
    }

    /** Calm for 10 s: give a little back. */
    private fun calm(now: Long) {
        if (bitrate >= target || now - lastDrop < 10_000_000_000L || now - lastRaise < 10_000_000_000L) return
        lastRaise = now
        setBitrate(min(target, (bitrate * 1.15).toInt()))
    }

    /** Only the leaf's own certificate (the one the phone kept when it first connected). */
    private fun pinned(fingerprint: String?): javax.net.ssl.SSLSocketFactory {
        val trust = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) {}
            override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
                val seen = MessageDigest.getInstance("SHA-256").digest(chain[0].encoded).joinToString("") { "%02x".format(it) }
                if (fingerprint.isNullOrEmpty() || seen != fingerprint.lowercase()) {
                    throw java.security.cert.CertificateException("not this PC's certificate")
                }
            }
            override fun getAcceptedIssuers(): Array<X509Certificate> = arrayOf()
        }
        return SSLContext.getInstance("TLS").apply { init(null, arrayOf(trust), null) }.socketFactory
    }
}
