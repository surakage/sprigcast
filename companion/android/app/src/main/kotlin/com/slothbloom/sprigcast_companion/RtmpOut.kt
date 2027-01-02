package com.slothbloom.sprigcast_companion

import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URI
import java.security.SecureRandom
import java.util.concurrent.LinkedBlockingDeque
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLSocketFactory
import kotlin.concurrent.thread

/**
 * Go Live On Phone: one place (Twitch, YouTube, Kick or a custom server) the phone streams to by RTMP or RTMPS with
 * the streamer's own key. No SprigCast PC and no relay server in between (user 2026-12-09/10).
 *
 * The phone encodes ONCE (PhoneLive) and hands every place the same FLV tags; each place has its own socket, writer
 * thread and queue, so a slow place drops its own frames (to the next keyframe) without holding up the others.
 * Plain RTMP 1.0 publishing: handshake, connect, releaseStream/FCPublish, createStream, publish, @setDataFrame,
 * then audio and video messages. Timestamps are milliseconds from the stream's start.
 *
 * Dead zones (user 2026-12-18): once a place has been live it never gives up on a lost connection. With no signal at
 * all it waits for the signal (no tries used) and reconnects the moment it's back ([NetWatch]); with signal it tries
 * again after 1, 2, 4 then every 5 s. A new network, or an upload stuck for [STALL_MS], closes the old connection
 * so the place reconnects instead of waiting minutes for it to time out. A place that never went live keeps its
 * [MAX_TRIES] (a wrong server or key shouldn't retry for ever), and a key refused then ends it at once.
 */
class RtmpOut(
    val name: String,
    private val server: String,
    private val key: String,
    private val onState: (RtmpOut, String, String) -> Unit, // (this, state, words)
) {
    private class Tag(val type: Int, val ms: Int, val body: ByteArray, val key: Boolean, val header: Boolean) {
        val at = System.nanoTime()
    }

    private val queue = LinkedBlockingDeque<Tag>()
    @Volatile private var running = false
    @Volatile private var live = false
    @Volatile var dropped = 0L; private set
    private var dropLoggedNs = 0L
    private var dropsUnlogged = 0L
    @Volatile var sentBytes = 0L; private set
    @Volatile var state = "connecting"; private set
    private var waitKey = true
    private var headers = mutableListOf<Tag>() // metadata + sequence headers: sent again after every reconnect
    private var worker: Thread? = null
    @Volatile private var socket: Socket? = null

    /** This place has been live at least once this stream: from then on it keeps trying through dead zones. */
    @Volatile var everLive = false; private set

    /** The phone lost or changed its network: the connection it had is dead, so it reconnects now. */
    private val netChanged: () -> Unit = { if (live) kick("the phone's network changed") }

    fun start() {
        running = true
        NetWatch.onChange.add(netChanged)
        worker = thread(name = "SprigCastRtmp-$name") { loop() }
    }

    /** Closes the connection so the worker reconnects (a write stuck in a dead zone ends at once). */
    fun kick(why: String) {
        val s = socket ?: return
        AppLog.i(TAG, "$name: reconnecting ($why)")
        // closed with a reset, not a goodbye queued behind the stuck upload: a server that hears it lets go of the
        // stream at once. Twitch and Kick otherwise held it ~30 s and refused every new try meanwhile (log 12-31)
        try { s.setSoLinger(true, 0) } catch (_: Exception) {}
        try { s.close() } catch (_: Exception) {}
    }

    fun stop() {
        running = false
        NetWatch.onChange.remove(netChanged)
        state = "stopped" // Hold to End: closed now, whatever the worker was doing
        try { socket?.close() } catch (_: Exception) {}
        worker?.interrupt()
    }

    /** Metadata and the codec headers: sent first on every connection. */
    @Synchronized
    fun header(type: Int, body: ByteArray) {
        headers.removeAll { it.type == type } // one metadata, one video header, one audio header
        headers.add(Tag(type, 0, body, key = false, header = true))
        if (live) queue.add(Tag(type, 0, body, key = false, header = true))
    }

    /**
     * Dead zones, main place first (user 2026-12-18): while the upload is stuck, the places after the main one get
     * sound only, so the phone's whole upload goes to the main place. They stay connected (viewers there keep hearing
     * the streamer) and pick the picture back up at the next keyframe once [hold] ends.
     */
    @Volatile var held = false; private set

    fun hold(on: Boolean) {
        if (held == on) return
        synchronized(this) {
            held = on
            if (on) {
                queue.removeIf { it.type == 9 && !it.header }
                waitKey = true
            }
        }
        AppLog.i(TAG, "$name: ${if (on) "held (sound only) while the main place catches up" else "picture back"}")
    }

    /** An audio (8) or video (9) tag body. Video waits for a keyframe after a connect or a drop. */
    fun add(type: Int, ms: Int, body: ByteArray, key: Boolean) {
        if (!live) return
        if (type == 9) {
            if (held) return // dead zone: this place gets sound only for now (not a loss: nothing was promised)
            if (waitKey && !key) {
                // not a loss: the place (just connected, or after a drop that was already counted) waits for a
                // keyframe. Counting these made every stream "drop" ~80 frames a place at the start and step down
                // to 720p (S25 2026-12-11)
                return
            }
            if (key) waitKey = false
        }
        queue.add(Tag(type, ms, body, key, header = false))
    }

    /** How far behind this place is (the oldest waiting tag's age). */
    fun behindMs(): Long {
        val first = queue.peekFirst() ?: return 0
        return (System.nanoTime() - first.at) / 1_000_000
    }

    /** The server turned the key itself away (not a lost connection): Dart says New Key Needed. */
    @Volatile var refused = false; private set

    private fun say(s: String, words: String) {
        state = s
        onState(this, s, words)
    }

    private fun loop() {
        var tries = 0
        var lostNs = 0L // when this place last dropped while live (0: it hasn't)
        var heldSaid = false
        while (running) {
            try {
                say("connecting", Tr.t("Connecting"))
                connect()
                step = ""
                if (lostNs != 0L) {
                    AppLog.i(TAG, "$name: live again ${(System.nanoTime() - lostNs) / 1_000_000} ms after the drop ($tries refused)")
                    lostNs = 0L
                }
                heldSaid = false
                tries = 0
                everLive = true
                say("live", Tr.t("Live"))
                send()
            } catch (e: Exception) {
                val wasLive = live
                live = false
                if (!running) break
                if (wasLive) lostNs = System.nanoTime()
                // the server still holds the stream that dropped: it closes each new one as it starts publishing
                val stillHeld = everLive && lostNs != 0L && e is java.io.EOFException && step == "starting the stream" &&
                    System.nanoTime() - lostNs < 90_000_000_000L
                if (stillHeld && !heldSaid) {
                    heldSaid = true
                    AppLog.w(TAG, "$name: the server still holds the dropped stream ${(System.nanoTime() - lostNs) / 1_000_000} ms after the drop; it refuses new ones until it lets go")
                }
                val words = if (stillHeld) Tr.t("{0} is letting go of the last connection. Back in about 30 s.", name) else refusal(e)
                AppLog.w(TAG, "$name: $e${if (step.isEmpty()) "" else " (while $step)"}")
                // once live, the key was right: a server that still holds the dropped connection answers "already
                // publishing" (BadName) for a while, so it is tried again like any other drop
                if (wrongKey(e) && !everLive) {
                    refused = true
                    say("failed", words)
                    running = false
                    break
                }
                if (everLive) {
                    // dead zone: keep trying for as long as the streamer stays live
                    if (!NetWatch.online) {
                        say("retrying", Tr.t("No signal. Back on as soon as it returns"))
                        if (!NetWatch.waitForSignal { running }) break
                        continue
                    }
                    tries++
                    say("retrying", if (stillHeld) words else Tr.t("{0} Trying again", words))
                    if (!NetWatch.nap(if (tries <= 3) 1_000L shl (tries - 1) else 5_000L)) break
                    continue
                }
                tries++
                if (tries > MAX_TRIES) {
                    say("failed", words)
                    running = false
                    break
                }
                say("retrying", Tr.t("{0} Trying again ({1} of {2})", words, tries, MAX_TRIES))
                try { Thread.sleep(minOf(30_000L, 2_000L * tries)) } catch (_: InterruptedException) { break }
            } finally {
                try { socket?.close() } catch (_: Exception) {}
                socket = null
            }
        }
        live = false
        if (state != "failed") say("stopped", Tr.t("Stopped"))
    }

    private fun wrongKey(e: Exception): Boolean {
        val m = "${e.message}"
        return m.contains("BadName") || m.contains("Publish.Denied") || m.contains("rejected")
    }

    private fun refusal(e: Exception): String = when {
        wrongKey(e) && !everLive -> Tr.t("Wrong key? {0} turned the stream away.", name)
        e is java.net.UnknownHostException -> Tr.t("No internet, or {0}'s server can't be found.", name)
        e is java.net.SocketTimeoutException -> Tr.t("{0} isn't answering.", name)
        else -> Tr.t("Lost {0}.", name)
    }

    // Connecting ----------------------------------------------------------------------------------------------

    private lateinit var out: OutputStream
    private lateinit var input: DataInputStream
    private var outChunk = 128
    private var inChunk = 128
    private var streamId = 0
    private val inMessages = HashMap<Int, InMessage>()

    private class InMessage(var type: Int = 0, var length: Int = 0, var ts: Int = 0, var stream: Int = 0) {
        var data = ByteArrayOutputStream()
    }

    /** How far the last connection attempt got, for the log (never the server's address or the key). */
    @Volatile private var step = ""

    private fun connect() {
        val uri = URI(server.trim().trimEnd('/'))
        val tls = uri.scheme.equals("rtmps", ignoreCase = true)
        val port = if (uri.port > 0) uri.port else if (tls) 443 else 1935
        // some servers want a sign-in word behind the app's name (rtmp://host/app?token=…)
        val app = uri.path.orEmpty().trim('/') + (uri.rawQuery?.let { "?$it" } ?: "")
        val tcUrl = "${uri.scheme}://${uri.host}${if (uri.port > 0) ":${uri.port}" else ""}/$app"
        step = "reaching the server"
        val plain = Socket()
        socket = plain // from the start, so a stop or a failed secure handshake closes it too
        plain.connect(InetSocketAddress(uri.host, port), 10_000)
        if (tls) step = "secure handshake"
        val s = if (tls) {
            ((SSLSocketFactory.getDefault() as SSLSocketFactory).createSocket(plain, uri.host, port, true)
                as javax.net.ssl.SSLSocket).also { it.soTimeout = 15_000; it.startHandshake() }
        } else {
            plain
        }
        s.tcpNoDelay = true
        s.soTimeout = 15_000
        s.sendBufferSize = 512 * 1024
        socket = s
        out = s.getOutputStream().buffered(64 * 1024)
        input = DataInputStream(BufferedInputStream(s.getInputStream()))
        outChunk = 128
        inChunk = 128
        inMessages.clear()
        step = "RTMP handshake"
        handshake()
        step = "signing in"
        setChunkSize(4096)
        command(3, 0, "connect", 1.0, mapOf(
            "app" to app, "type" to "nonprivate", "flashVer" to "FMLE/3.0 (compatible; FMSc/1.0)", "tcUrl" to tcUrl,
        ))
        waitFor("_result", 1.0)
        step = "starting the stream"
        command(3, 0, "releaseStream", 2.0, null, key)
        command(3, 0, "FCPublish", 3.0, null, key)
        command(3, 0, "createStream", 4.0, null)
        streamId = (waitFor("_result", 4.0).getOrNull(3) as? Double)?.toInt() ?: 1
        command(4, streamId, "publish", 5.0, null, key, "live")
        waitFor("onStatus", null)
        synchronized(this) {
            queue.clear()
            waitKey = true
            for (h in headers) queue.add(Tag(h.type, 0, h.body, key = false, header = true))
            live = true
        }
        s.soTimeout = 0
        thread(name = "SprigCastRtmpRead-$name") { readAfterPublish(s) }
    }

    private fun handshake() {
        val c1 = ByteArray(1536)
        SecureRandom().nextBytes(c1)
        for (i in 0 until 8) c1[i] = 0
        out.write(3)
        out.write(c1)
        out.flush()
        val s0 = input.readUnsignedByte()
        if (s0 != 3) throw IllegalStateException("not an RTMP server ($s0)")
        val s1 = ByteArray(1536)
        input.readFully(s1)
        out.write(s1) // C2 echoes S1
        out.flush()
        input.readFully(ByteArray(1536)) // S2
    }

    private fun setChunkSize(size: Int) {
        val b = byteArrayOf((size shr 24 and 0x7F).toByte(), (size shr 16).toByte(), (size shr 8).toByte(), size.toByte())
        writeMessage(2, 1, 0, 0, b)
        outChunk = size
        out.flush()
    }

    private fun command(csid: Int, stream: Int, name: String, txn: Double, obj: Map<String, Any?>?, vararg rest: Any?) {
        val a = Amf()
        a.string(name)
        a.number(txn)
        if (obj == null) a.nul() else a.obj(obj)
        for (r in rest) a.any(r)
        writeMessage(csid, 20, stream, 0, a.bytes())
        out.flush()
    }

    /** Reads messages until the command [name] (with [txn] when given); "_error" or a refused onStatus throws. */
    private fun waitFor(name: String, txn: Double?): List<Any?> {
        val until = System.currentTimeMillis() + 15_000
        while (System.currentTimeMillis() < until) {
            val m = readMessage() ?: continue
            if (m.type != 20) continue
            val values = Amf.read(m.data.toByteArray())
            val cmd = values.getOrNull(0) as? String ?: continue
            if (cmd == "_error") throw IllegalStateException("rejected: ${values.getOrNull(3)}")
            if (cmd == "onStatus") {
                val info = values.getOrNull(3) as? Map<*, *>
                val code = "${info?.get("code")}"
                if (info?.get("level") == "error" || code.contains("Denied") || code.contains("BadName")) {
                    throw IllegalStateException("rejected: $code")
                }
            }
            if (cmd == name && (txn == null || values.getOrNull(1) == txn)) return values
        }
        throw java.net.SocketTimeoutException("no answer to $name")
    }

    /** One whole message, or null for a protocol message handled here. */
    private fun readMessage(): InMessage? {
        val b0 = input.readUnsignedByte()
        val fmt = b0 shr 6
        var csid = b0 and 0x3F
        if (csid == 0) csid = 64 + input.readUnsignedByte()
        else if (csid == 1) csid = 64 + input.readUnsignedByte() + input.readUnsignedByte() * 256
        val m = inMessages.getOrPut(csid) { InMessage() }
        if (fmt <= 2) {
            var ts = read24()
            if (fmt <= 1) {
                m.length = read24()
                m.type = input.readUnsignedByte()
            }
            if (fmt == 0) m.stream = Integer.reverseBytes(input.readInt())
            if (ts == 0xFFFFFF) ts = input.readInt()
            m.ts = ts
        }
        val left = m.length - m.data.size()
        val take = minOf(left, inChunk)
        val part = ByteArray(take)
        input.readFully(part)
        m.data.write(part)
        if (m.data.size() < m.length) return null
        val done = InMessage(m.type, m.length, m.ts, m.stream).also { it.data = m.data }
        m.data = ByteArrayOutputStream()
        val d = done.data.toByteArray()
        when (done.type) {
            1 -> inChunk = ((d[0].toInt() and 0x7F) shl 24) or ((d[1].toInt() and 0xFF) shl 16) or
                ((d[2].toInt() and 0xFF) shl 8) or (d[3].toInt() and 0xFF)
            4 -> if (d.size >= 6 && d[1].toInt() == 6) { // ping request: answer with a ping response
                synchronized(out) {
                    writeMessage(2, 4, 0, 0, byteArrayOf(0, 7, d[2], d[3], d[4], d[5]))
                    out.flush()
                }
            }
        }
        return if (done.type == 1 || done.type == 4 || done.type == 5 || done.type == 6 || done.type == 3) null else done
    }

    private fun read24(): Int =
        (input.readUnsignedByte() shl 16) or (input.readUnsignedByte() shl 8) or input.readUnsignedByte()

    /** After publish the server only sends small notes (pings, acks, errors); read them so the socket never fills. */
    private fun readAfterPublish(s: Socket) {
        try {
            while (running && socket === s) {
                val m = readMessage() ?: continue
                if (m.type == 20) {
                    val values = Amf.read(m.data.toByteArray())
                    if (values.getOrNull(0) == "onStatus") {
                        val code = "${(values.getOrNull(3) as? Map<*, *>)?.get("code")}"
                        AppLog.i(TAG, "$name: $code")
                        if (code.contains("Unpublish") || code.contains("Denied")) s.close()
                    }
                }
            }
        } catch (_: Exception) {
            // the writer notices the closed socket
        }
    }

    // Sending -------------------------------------------------------------------------------------------------

    private fun send() {
        while (running) {
            val t = queue.poll(500, TimeUnit.MILLISECONDS) ?: continue
            // Fallen behind (slow upload): drop video to the next keyframe; sound keeps flowing
            if (!t.header && t.type == 9 && (System.nanoTime() - t.at) / 1_000_000 > BEHIND_MS) {
                synchronized(this) { waitKey = true }
                val kept = ArrayList<Tag>()
                var gone = 1
                while (true) {
                    val n = queue.pollFirst() ?: break
                    if (n.type == 9 && !n.header) gone++ else kept.add(n)
                }
                for (k in kept) if (k.type != 9) queue.add(k)
                dropped += gone
                // when and how far behind, at most every 5 s (log 2026-12-17: only minute totals, so a burst's
                // cause could only be guessed)
                val now = System.nanoTime()
                dropsUnlogged += gone
                if (now - dropLoggedNs > 5_000_000_000L) {
                    AppLog.i(TAG, "$name: upload ${(now - t.at) / 1_000_000} ms behind, dropped $dropsUnlogged video frames to the next keyframe")
                    dropLoggedNs = now
                    dropsUnlogged = 0
                }
                continue
            }
            synchronized(out) {
                writeMessage(if (t.type == 9) 6 else if (t.type == 8) 4 else 5, t.type, streamId, t.ms, t.body)
                if (queue.isEmpty()) out.flush()
            }
            sentBytes += t.body.size
        }
    }

    /** One message, chunked: a full (type 0) header, then type-3 headers for the rest. */
    private fun writeMessage(csid: Int, type: Int, stream: Int, ms: Int, body: ByteArray) {
        val ext = ms >= 0xFFFFFF
        val ts = if (ext) 0xFFFFFF else ms
        out.write(csid and 0x3F)
        write24(ts)
        write24(body.size)
        out.write(type)
        out.write(stream and 0xFF); out.write(stream shr 8 and 0xFF); out.write(stream shr 16 and 0xFF); out.write(stream shr 24 and 0xFF)
        if (ext) writeInt(ms)
        var at = 0
        while (at < body.size) {
            if (at > 0) {
                out.write(0xC0 or (csid and 0x3F))
                if (ext) writeInt(ms)
            }
            val n = minOf(outChunk, body.size - at)
            out.write(body, at, n)
            at += n
        }
    }

    private fun write24(v: Int) {
        out.write(v shr 16 and 0xFF); out.write(v shr 8 and 0xFF); out.write(v and 0xFF)
    }

    private fun writeInt(v: Int) {
        out.write(v shr 24 and 0xFF); out.write(v shr 16 and 0xFF); out.write(v shr 8 and 0xFF); out.write(v and 0xFF)
    }

    companion object {
        private const val TAG = "RtmpOut"
        private const val MAX_TRIES = 10
        const val BEHIND_MS = 2_000L

        /** An upload stuck this long (nothing leaving, signal bars or not) is a dead zone: reconnect. */
        const val STALL_MS = 8_000L
    }
}

/** AMF0: just what RTMP publishing needs (numbers, booleans, strings, objects, null, ECMA arrays). */
class Amf {
    private val b = ByteArrayOutputStream()

    fun bytes(): ByteArray = b.toByteArray()

    fun number(v: Double) {
        b.write(0)
        val bits = java.lang.Double.doubleToLongBits(v)
        for (i in 7 downTo 0) b.write((bits shr (i * 8)).toInt() and 0xFF)
    }

    fun bool(v: Boolean) { b.write(1); b.write(if (v) 1 else 0) }

    fun string(v: String) {
        val s = v.toByteArray()
        b.write(2); b.write(s.size shr 8 and 0xFF); b.write(s.size and 0xFF); b.write(s)
    }

    fun nul() = b.write(5)

    private fun key(k: String) {
        val s = k.toByteArray()
        b.write(s.size shr 8 and 0xFF); b.write(s.size and 0xFF); b.write(s)
    }

    fun obj(m: Map<String, Any?>) {
        b.write(3)
        for ((k, v) in m) { key(k); any(v) }
        b.write(0); b.write(0); b.write(9)
    }

    fun ecma(m: Map<String, Any?>) {
        b.write(8)
        val n = m.size
        b.write(n shr 24 and 0xFF); b.write(n shr 16 and 0xFF); b.write(n shr 8 and 0xFF); b.write(n and 0xFF)
        for ((k, v) in m) { key(k); any(v) }
        b.write(0); b.write(0); b.write(9)
    }

    fun any(v: Any?) {
        when (v) {
            null -> nul()
            is String -> string(v)
            is Boolean -> bool(v)
            is Number -> number(v.toDouble())
            is Map<*, *> -> @Suppress("UNCHECKED_CAST") obj(v as Map<String, Any?>)
            else -> string(v.toString())
        }
    }

    companion object {
        /** Reads every value in [data]; objects and ECMA arrays become maps. */
        fun read(data: ByteArray): List<Any?> {
            val r = Reader(data)
            val out = ArrayList<Any?>()
            try {
                while (r.at < data.size) out.add(r.value())
            } catch (_: Exception) {}
            return out
        }
    }

    private class Reader(val d: ByteArray) {
        var at = 0
        fun u8() = d[at++].toInt() and 0xFF
        fun u16() = (u8() shl 8) or u8()
        fun str(n: Int) = String(d, at, n).also { at += n }
        fun props(): Map<String, Any?> {
            val m = LinkedHashMap<String, Any?>()
            while (true) {
                val n = u16()
                if (n == 0) { u8(); return m } // object end (9)
                val k = str(n)
                m[k] = value()
            }
        }
        fun value(): Any? = when (u8()) {
            0 -> { var bits = 0L; repeat(8) { bits = (bits shl 8) or u8().toLong() }; java.lang.Double.longBitsToDouble(bits) }
            1 -> u8() != 0
            2 -> str(u16())
            3 -> props()
            5, 6 -> null
            8 -> { at += 4; props() }
            else -> throw IllegalStateException("amf")
        }
    }
}

/** FLV tag bodies from MediaCodec's output (Annex-B H.264, raw AAC). */
object Flv {
    /** Splits Annex-B into NAL units (without start codes). */
    fun nals(b: ByteArray): List<ByteArray> {
        val starts = ArrayList<Pair<Int, Int>>() // (start code at, payload at)
        var i = 0
        while (i + 3 <= b.size) {
            if (b[i].toInt() == 0 && b[i + 1].toInt() == 0) {
                if (b[i + 2].toInt() == 1) { starts.add(i to i + 3); i += 3; continue }
                if (i + 4 <= b.size && b[i + 2].toInt() == 0 && b[i + 3].toInt() == 1) { starts.add(i to i + 4); i += 4; continue }
            }
            i++
        }
        if (starts.isEmpty()) return listOf(b)
        return starts.mapIndexed { n, (_, p) ->
            val end = if (n + 1 < starts.size) starts[n + 1].first else b.size
            b.copyOfRange(p, end)
        }
    }

    /** The AVC sequence header tag from the codec config (SPS + PPS), or null when they're missing. */
    fun avcHeader(config: ByteArray): ByteArray? {
        val units = nals(config)
        val sps = units.firstOrNull { it.isNotEmpty() && (it[0].toInt() and 0x1F) == 7 } ?: return null
        val pps = units.firstOrNull { it.isNotEmpty() && (it[0].toInt() and 0x1F) == 8 } ?: return null
        val o = ByteArrayOutputStream()
        o.write(byteArrayOf(0x17, 0, 0, 0, 0))
        o.write(1); o.write(sps[1].toInt()); o.write(sps[2].toInt()); o.write(sps[3].toInt())
        o.write(0xFF) // 4-byte NAL lengths
        o.write(0xE1); o.write(sps.size shr 8); o.write(sps.size and 0xFF); o.write(sps)
        o.write(1); o.write(pps.size shr 8); o.write(pps.size and 0xFF); o.write(pps)
        return o.toByteArray()
    }

    /** A video frame tag: AVCC NAL units, parameter sets and delimiters left out (the header carries them). */
    fun avcFrame(unit: ByteArray, key: Boolean): ByteArray {
        val o = ByteArrayOutputStream(unit.size + 32)
        o.write(byteArrayOf(if (key) 0x17 else 0x27, 1, 0, 0, 0))
        for (n in nals(unit)) {
            if (n.isEmpty()) continue
            val t = n[0].toInt() and 0x1F
            if (t == 7 || t == 8 || t == 9) continue
            o.write(n.size shr 24 and 0xFF); o.write(n.size shr 16 and 0xFF); o.write(n.size shr 8 and 0xFF); o.write(n.size and 0xFF)
            o.write(n)
        }
        return o.toByteArray()
    }

    /** AAC sequence header (AudioSpecificConfig from the codec config). */
    fun aacHeader(asc: ByteArray): ByteArray = byteArrayOf(0xAF.toByte(), 0) + asc

    fun aacFrame(raw: ByteArray): ByteArray = byteArrayOf(0xAF.toByte(), 1) + raw

    fun metadata(width: Int, height: Int, fps: Int, videoKbps: Int, audioKbps: Int): ByteArray {
        val a = Amf()
        a.string("@setDataFrame")
        a.string("onMetaData")
        a.ecma(linkedMapOf(
            "width" to width, "height" to height, "framerate" to fps, "videocodecid" to 7, "videodatarate" to videoKbps,
            "audiocodecid" to 10, "audiodatarate" to audioKbps, "audiosamplerate" to 48000, "audiosamplesize" to 16,
            "stereo" to true, "encoder" to "SprigCast Companion",
        ))
        return a.bytes()
    }
}
