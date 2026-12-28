package com.slothbloom.sprigcast_companion

import android.media.AudioRecord
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaCodecList
import android.media.MediaFormat
import android.os.Build
import android.os.Bundle
import android.view.Surface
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

/**
 * One direct stream to a leaf (Oak's direct path, the same rules as DirectScreen): a hardware H.264/HEVC encoder fed
 * through its input surface, optional AAC from an AudioRecord, both packed in MPEG-TS and sent as one long chunked
 * POST to the leaf's /stream with X-Stream: [kind]. Used by DirectCamera; DirectScreen keeps its own copy of these
 * pieces until the camera has been proven on a phone (then the screen moves onto this too).
 *
 * - Wi-Fi can't keep up (more than ~300 ms waiting): older pictures are dropped, a keyframe is asked for and the
 *   bitrate steps down; it creeps back up while things are calm.
 * - A dropped connection is tried again (1, 2, 4, 8 s) while capture keeps running; ~1 minute of no SprigCast ends it.
 * - 401/404/new certificate: the link is dead (SprigCast reset, leaf deleted), ends with forget.
 */
class DirectLink(
    private val tag: String,
    private val kind: String,
    hevc: Boolean,
    /** state, note, stopped, forget (called on a worker thread). */
    private val tell: (String, String, Boolean, Boolean) -> Unit,
    /** The link ended for good (no more retries); the owner stops its capture. */
    private val ended: () -> Unit,
) {
    private class Chunk(val bytes: ByteArray, val video: Boolean, val key: Boolean, val at: Long = System.nanoTime())

    /** From the start: the encoder and sound threads run before the link connects (pictures wait for it). */
    @Volatile var running = true
        private set

    /** Privacy Pause: the sound goes on as silence, so SprigCast's mixer doesn't see the phone leave. */
    @Volatile var silent = false
    @Volatile var useHevc = hevc && hardwareHevc()
        private set
    private val queue = LinkedBlockingDeque<Chunk>()
    private val muxLock = Object()
    private val mux = TsMuxer(false, useHevc)
    @Volatile private var connected = false

    /** Mute: the sound goes as silence, pictures keep going. */
    @Volatile var muted = false
    @Volatile private var connectedOnce = false
    @Volatile private var waitKey = true
    @Volatile private var bitrate = 0
    private var target = 0
    private var lastDrop = 0L
    private var lastRaise = 0L
    private var config: ByteArray? = null
    private val baseUs = System.nanoTime() / 1000
    @Volatile private var video: MediaCodec? = null
    private var videoThread: Thread? = null
    private var sendThread: Thread? = null
    private var audioThread: Thread? = null
    @Volatile private var soundRecord: AudioRecord? = null

    var width = 0
        private set
    var height = 0
        private set

    fun start(url: String, key: String, fingerprint: String?) {
        val thread = Thread({ sendLoop(url, key, fingerprint) }, "SprigCastDirect-$kind")
        thread.start()
        sendThread = thread
    }

    fun stop() {
        running = false
        connected = false
        sendThread?.interrupt()
        sendThread = null
        soundRecord?.let { try { it.stop() } catch (_: Exception) {} }
        soundRecord = null
        audioThread?.interrupt()
        audioThread = null
        closeVideo()
        queue.clear()
    }

    // Video ----------------------------------------------------------------------------------------------------

    /**
     * (Re)opens the encoder at [w]x[h] and answers its input surface (draw pictures into it). The same stream goes
     * on: the next keyframe carries the new size. [repeatUs]: a still picture is sent again after this long.
     */
    @Synchronized
    fun openVideo(w: Int, h: Int, fps: Int, repeatUs: Long): Surface {
        closeVideo()
        width = w / 2 * 2
        height = h / 2 * 2
        val codec = try {
            if (useHevc) encoder(true, fps, repeatUs) else null
        } catch (e: Exception) {
            AppLog.w(tag, "HEVC encoder refused, using H.264: $e")
            null
        } ?: run {
            if (useHevc) {
                useHevc = false
                synchronized(muxLock) { mux.hevc = false }
                bitrate = 0
            }
            encoder(false, fps, repeatUs)
        }
        val surface = codec.createInputSurface()
        codec.start()
        video = codec
        config = null
        waitKey = true
        val thread = Thread({ drainVideo(codec) }, "SprigCastDirectVideo-$kind")
        thread.start()
        videoThread = thread
        AppLog.i(tag, "$kind ${width}x$height at $fps fps, ${if (useHevc) "HEVC" else "H.264"} ${bitrate / 1000} kbps")
        return surface
    }

    @Synchronized
    fun closeVideo() {
        val codec = video ?: return
        video = null
        videoThread?.interrupt()
        videoThread = null
        try { codec.signalEndOfInputStream() } catch (_: Exception) {}
        try { codec.stop() } catch (_: Exception) {}
        codec.release()
    }

    private fun encoder(hevc: Boolean, fps: Int, repeatUs: Long): MediaCodec {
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
            setLong(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER, repeatUs)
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

    private fun drainVideo(codec: MediaCodec) {
        val info = MediaCodec.BufferInfo()
        while (running && video === codec && !Thread.currentThread().isInterrupted) {
            val index = try {
                codec.dequeueOutputBuffer(info, 20_000)
            } catch (e: IllegalStateException) {
                return
            }
            if (index < 0) continue
            val buffer = try { codec.getOutputBuffer(index) } catch (_: IllegalStateException) { return }
            if (buffer != null && info.size > 0) {
                val bytes = ByteArray(info.size)
                buffer.position(info.offset)
                buffer.get(bytes)
                if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) {
                    config = bytes
                } else {
                    val key = info.flags and MediaCodec.BUFFER_FLAG_KEY_FRAME != 0
                    val conf = config
                    val unit = if (key && conf != null && !startsWithHeaders(bytes)) conf + bytes else bytes
                    sendVideo(unit, info.presentationTimeUs, key)
                }
            }
            try { codec.releaseOutputBuffer(index, false) } catch (_: IllegalStateException) { return }
        }
    }

    /** Whether the access unit already opens with its headers (H.264 SPS, NAL 7; HEVC VPS, NAL 32). */
    private fun startsWithHeaders(b: ByteArray): Boolean {
        var i = 0
        while (i + 4 < b.size && i < 64) {
            if (b[i].toInt() == 0 && b[i + 1].toInt() == 0 && (b[i + 2].toInt() == 1 || (b[i + 2].toInt() == 0 && b[i + 3].toInt() == 1))) {
                val at = if (b[i + 2].toInt() == 1) i + 3 else i + 4
                return if (useHevc) ((b[at].toInt() shr 1) and 0x3F) == 32 else (b[at].toInt() and 0x1F) == 7
            }
            i++
        }
        return false
    }

    private fun ticks(us: Long): Long = max(0L, us - baseUs) * 9 / 100 + 90_000 // 90 kHz, one second in hand

    /** Turn notes (engine reads "SPRG", caps "rotation": ["sprg1"]): pictures keep one shape, the PC turns them. */
    val turnNotes: Boolean get() = mux.turnNotes

    fun useTurnNotes(on: Boolean) = synchronized(muxLock) { mux.turnNotes = on }

    @Volatile private var turn = 0
    @Volatile private var turnChanged = true

    /** Quarter turns clockwise that stand the pictures upright from now on. */
    fun turn(q: Int) {
        if (q == turn && !turnChanged) return
        turn = q
        turnChanged = true
    }

    private fun sendVideo(unit: ByteArray, us: Long, key: Boolean) {
        if (!connected || (waitKey && !key)) return
        if (key) waitKey = false
        val note = if (key || turnChanged) turn else null
        turnChanged = false
        val bytes = synchronized(muxLock) { mux.video(unit, ticks(us), key, note) }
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
            AppLog.i(tag, "SprigCast ${behindMs} ms behind: ${bitrate / 1000} kbps")
        } else if (behindMs < 100 && bitrate < target) {
            if (++lowTimes >= 3) {
                lowTimes = 0
                setBitrate(min(target, (bitrate * 1.1).toInt()))
            }
        }
    }

    // Sound ----------------------------------------------------------------------------------------------------

    /** AAC from [record] (already built, 16-bit PCM at [rate] Hz, [channels]); takes ownership of it. */
    fun startSound(record: AudioRecord, rate: Int, channels: Int): Boolean {
        val codec = try {
            MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC).apply {
                configure(
                    MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, rate, channels).apply {
                        setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
                        setInteger(MediaFormat.KEY_BIT_RATE, 64_000 * channels)
                        setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 1024 * channels * 2 * 2)
                    },
                    null, null, MediaCodec.CONFIGURE_FLAG_ENCODE,
                )
                start()
            }
        } catch (e: Exception) {
            AppLog.w(tag, "no AAC encoder: $e")
            record.release()
            return false
        }
        synchronized(muxLock) { mux.hasAudio = true }
        try {
            record.startRecording()
        } catch (e: Exception) {
            AppLog.w(tag, "sound didn't start: $e")
            record.release()
            codec.release()
            synchronized(muxLock) { mux.hasAudio = false }
            return false
        }
        soundRecord = record
        val level = SoundLevel(rate * channels * 2 / 10) { tell("level", "%.3f".format(java.util.Locale.ROOT, it), false, false) }
        val thread = Thread({
            val pcm = ByteArray(1024 * channels * 2) // one AAC frame of samples
            val info = MediaCodec.BufferInfo()
            try {
                while (running && !Thread.currentThread().isInterrupted) {
                    val got = record.read(pcm, 0, pcm.size)
                    if (got > 0 && silent) java.util.Arrays.fill(pcm, 0, got, 0.toByte())
                    if (got <= 0) {
                        if (soundRecord !== record) break
                        if (got < 0) Thread.sleep(20) // the mic went away: no spinning on it
                        continue
                    }
                    if (muted) java.util.Arrays.fill(pcm, 0, got, 0.toByte())
                    val us = System.nanoTime() / 1000 - got.toLong() * 1_000_000 / (rate * channels * 2)
                    val inIndex = codec.dequeueInputBuffer(10_000)
                    if (inIndex >= 0) {
                        codec.getInputBuffer(inIndex)?.apply { clear(); put(pcm, 0, got) }
                        codec.queueInputBuffer(inIndex, 0, got, us, 0)
                    }
                    level.look(pcm, got)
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
                }
            } catch (e: Exception) {
                AppLog.w(tag, "sound stopped: $e")
            } finally {
                if (soundRecord === record) soundRecord = null
                try { record.stop() } catch (_: Exception) {}
                record.release()
                try { codec.stop() } catch (_: Exception) {}
                codec.release()
            }
        }, "SprigCastDirectSound-$kind")
        thread.start()
        audioThread = thread
        AppLog.i(tag, "$kind sound on (AAC $rate Hz, $channels ch)")
        return true
    }

    // Sending --------------------------------------------------------------------------------------------------

    private class StopSharing(message: String, val forget: Boolean = false) : Exception(message)

    /**
     * 503 + Retry-After from SprigCast (Root PR 1793): nothing in the PC is showing this leaf right now (e.g. after a
     * SprigCast restart), so it isn't taking pictures. Wait that long and look again: not a lost link, not one of
     * the 10 tries, and nothing is sent meanwhile (Dew 2026-12-12: 79 MB sent to nobody in 13 minutes).
     */
    private class NobodyWatching(val seconds: Long) : Exception("nobody is showing this leaf")

    private fun sendLoop(url: String, key: String, fingerprint: String?) {
        var wait = 1L
        var tries = 0
        while (running && !Thread.currentThread().isInterrupted) {
            val note = try {
                send(url, key, fingerprint)
                null
            } catch (e: StopSharing) {
                if (running) {
                    tell("ended", e.message ?: if (kind == "camera") Tr.t("SprigCast stopped taking the camera.") else Tr.t("SprigCast stopped taking the screen."), false, e.forget)
                    ended()
                }
                return
            } catch (e: InterruptedException) {
                return
            } catch (e: NobodyWatching) {
                AppLog.i(tag, "SprigCast isn't showing this leaf: waiting ${e.seconds} s")
                tell("waiting", Tr.t("SprigCast isn't showing this sprig right now. Waiting…"), false, false)
                tries = 0
                wait = 1
                try { Thread.sleep(e.seconds * 1000) } catch (_: InterruptedException) { return }
                continue
            } catch (e: Exception) {
                AppLog.w(tag, "link lost: $e")
                Tr.t("Lost SprigCast. Trying again…")
            }
            if (!running) return
            if (connectedOnce) { tries = 0; connectedOnce = false }
            if (++tries > 10) {
                tell("ended", Tr.t("SprigCast hasn't answered for a minute, so sharing stopped. Tap Start to try again."), false, false)
                ended()
                return
            }
            tell("retrying", note ?: Tr.t("Lost SprigCast. Trying again…"), false, false)
            try { Thread.sleep(wait * 1000) } catch (_: InterruptedException) { return }
            wait = min(wait * 2, 8)
        }
    }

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
        connection.setRequestProperty("X-Stream", kind)
        connection.setRequestProperty("Content-Type", "video/mp2t")
        val out: OutputStream = try {
            connection.outputStream
        } catch (e: IOException) {
            val code = try { connection.responseCode } catch (_: Exception) { 0 }
            refused(code, connection)
            if (e is javax.net.ssl.SSLPeerUnverifiedException || e.cause is java.security.cert.CertificateException) {
                throw StopSharing(Tr.t("This PC's camera link changed since you connected. Link the sprig again."), forget = true)
            }
            throw e
        }
        queue.clear()
        connected = true
        connectedOnce = true
        askKeyframe()
        tell("live", "Live in SprigCast", false, false)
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

    private fun behind(now: Long) {
        queue.clear()
        askKeyframe()
        if (now - lastDrop > 2_000_000_000L) {
            setBitrate(max(1_000_000, (bitrate * 0.7).toInt()))
            AppLog.i(tag, "behind: dropped to ${bitrate / 1000} kbps")
        }
        lastDrop = now
    }

    private fun calm(now: Long) {
        if (bitrate >= target || now - lastDrop < 10_000_000_000L || now - lastRaise < 10_000_000_000L) return
        lastRaise = now
        setBitrate(min(target, (bitrate * 1.15).toInt()))
    }

    companion object {
        private const val BEHIND_NS = 300_000_000L

        /** A hardware HEVC encoder (software HEVC would cost the phone more than it saves). */
        fun hardwareHevc(): Boolean = try {
            MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.any { info ->
                info.isEncoder && info.supportedTypes.any { it.equals(MediaFormat.MIMETYPE_VIDEO_HEVC, true) } &&
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) info.isHardwareAccelerated
                    else !info.name.startsWith("OMX.google.") && !info.name.startsWith("c2.android.")
            }
        } catch (_: Exception) {
            false
        }

        /** Only the leaf's own certificate (the one the phone kept when it first connected). */
        fun pinned(fingerprint: String?): javax.net.ssl.SSLSocketFactory {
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
}
