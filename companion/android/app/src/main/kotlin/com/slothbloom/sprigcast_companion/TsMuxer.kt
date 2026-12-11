package com.slothbloom.sprigcast_companion

import java.io.ByteArrayOutputStream

/**
 * A small MPEG-TS packer for the direct stream to SprigCast's engine (the same layout as the iPhone's TSMuxer.swift).
 *
 * One program: H.264 or HEVC video (PID 0x100, carries the clock) and, when there is sound, AAC in ADTS (PID 0x101).
 * PAT and PMT go before every keyframe and at least once a second, so SprigCast can join or rejoin within one keyframe gap (2 s).
 * Times are in 90 kHz ticks. Nothing here touches the network; it only turns frames into 188-byte packets.
 */
class TsMuxer(hasAudio: Boolean, @Volatile var hevc: Boolean = false) {
    companion object {
        const val PACKET = 188
        private const val PAT_PID = 0
        private const val PMT_PID = 0x1000
        const val VIDEO_PID = 0x100
        const val AUDIO_PID = 0x101
        /** Oak's turn notes (engine PR 1609): "SPRG" private PES, 8 bytes: 1, q, mirrored, 0, seq u32 BE. */
        const val TURN_PID = 0x102
        private val RATES = intArrayOf(96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000)

        private val CRC_TABLE = IntArray(256) { i ->
            var c = i shl 24
            repeat(8) { c = if (c and 0x80000000.toInt() != 0) (c shl 1) xor 0x04C11DB7 else c shl 1 }
            c
        }

        fun crc32(data: ByteArray, length: Int = data.size): Int {
            var crc = -1
            for (i in 0 until length) crc = (crc shl 8) xor CRC_TABLE[((crc ushr 24) xor (data[i].toInt() and 0xFF)) and 0xFF]
            return crc
        }

        fun adts(length: Int, sampleRate: Int, channels: Int): ByteArray {
            val full = length + 7
            val rate = RATES.indexOf(sampleRate).let { if (it < 0) 3 else it }
            return byteArrayOf(
                0xFF.toByte(), 0xF1.toByte(), // MPEG-4, no CRC
                ((1 shl 6) or (rate shl 2) or (channels shr 2)).toByte(), // AAC LC
                (((channels and 3) shl 6) or ((full shr 11) and 0x03)).toByte(),
                ((full shr 3) and 0xFF).toByte(),
                (((full and 7) shl 5) or 0x1F).toByte(),
                0xFC.toByte(),
            )
        }

        private fun timestamp(t: Long, prefix: Int): ByteArray {
            val v = t and 0x1FFFFFFFFL
            return byteArrayOf(
                ((prefix shl 4) or ((v shr 29) and 0x0E).toInt() or 1).toByte(),
                ((v shr 22) and 0xFF).toByte(),
                (((v shr 14) and 0xFE) or 1).toByte(),
                ((v shr 7) and 0xFF).toByte(),
                (((v shl 1) and 0xFE) or 1).toByte(),
            )
        }

        private fun pes(streamId: Int, payload: ByteArray, pts: Long, bounded: Boolean): ByteArray {
            val out = ByteArrayOutputStream(payload.size + 14)
            out.write(byteArrayOf(0, 0, 1, streamId.toByte()))
            val rest = 3 + 5 + payload.size
            if (bounded && rest <= 0xFFFF) {
                out.write(rest shr 8)
                out.write(rest and 0xFF)
            } else {
                out.write(0); out.write(0) // unbounded (video)
            }
            out.write(byteArrayOf(0x80.toByte(), 0x80.toByte(), 0x05)) // PTS only
            out.write(timestamp(pts, 0x2))
            out.write(payload)
            return out.toByteArray()
        }
    }

    /** Whether the PMT lists a sound track; changing it bumps the PMT version. */
    var hasAudio: Boolean = hasAudio
        set(value) {
            if (value != field) pmtVersion = (pmtVersion + 1) and 0x1F
            field = value
        }

    private val counters = HashMap<Int, Int>()
    private var pmtVersion = 0
    private var lastTables = Long.MIN_VALUE / 2

    /** Whether the PMT lists the turn notes stream (set before the first picture; changing it bumps the version). */
    var turnNotes: Boolean = false
        set(value) {
            if (value != field) pmtVersion = (pmtVersion + 1) and 0x1F
            field = value
        }

    private var turnSeq = 0L

    /**
     * One video access unit (Annex B; on keyframes it already carries SPS/PPS). [turn]: quarter turns clockwise that
     * stand this picture upright; a note goes before it (after the tables) with the same PTS (on each turn and each
     * keyframe, so a late joiner knows too).
     */
    fun video(annexB: ByteArray, pts: Long, keyframe: Boolean, turn: Int? = null): ByteArray {
        val out = ByteArrayOutputStream(annexB.size + annexB.size / 184 * 4 + 4 * PACKET)
        // the tables before every keyframe and at least once a second (Root PR 1642: a PC that missed part of the
        // stream finds the program again sooner)
        if (keyframe || pts - lastTables >= 90_000L || pts < lastTables) {
            out.write(table(PAT_PID, patSection()))
            out.write(table(PMT_PID, pmtSection()))
            lastTables = pts
        }
        if (turn != null && turnNotes) {
            val seq = turnSeq++ and 0xFFFFFFFFL
            val note = byteArrayOf(
                1, (turn and 3).toByte(), 0, 0,
                (seq shr 24).toByte(), (seq shr 16).toByte(), (seq shr 8).toByte(), seq.toByte(),
            )
            packetize(out, TURN_PID, pes(0xBD, note, pts, bounded = true), null, false)
        }
        // access unit delimiter first, as the engine's parser likes
        val aud = if (hevc) byteArrayOf(0, 0, 0, 1, 0x46, 0x01, 0x50) else byteArrayOf(0, 0, 0, 1, 0x09, 0xF0.toByte())
        val au = ByteArray(aud.size + annexB.size)
        aud.copyInto(au)
        annexB.copyInto(au, aud.size)
        // the clock runs a little behind the pictures so the decoder always has them in time
        val pcr = if (pts >= 9000) pts - 9000 else 0
        packetize(out, VIDEO_PID, pes(0xE0, au, pts, bounded = false), pcr, keyframe)
        return out.toByteArray()
    }

    /** One raw AAC frame (without ADTS); the ADTS header is added here. */
    fun audio(aac: ByteArray, pts: Long, sampleRate: Int, channels: Int): ByteArray {
        val frame = adts(aac.size, sampleRate, channels) + aac
        val out = ByteArrayOutputStream(frame.size + 2 * PACKET)
        packetize(out, AUDIO_PID, pes(0xC0, frame, pts, bounded = true), null, false)
        return out.toByteArray()
    }

    // Tables ---------------------------------------------------------------------------------------------------

    private fun patSection(): ByteArray = section(
        0x00,
        byteArrayOf(
            0x00, 0x01, // transport_stream_id 1
            0xC1.toByte(), // version 0, current
            0x00, 0x00, // section 0 of 0
            0x00, 0x01, // program 1
            (0xE0 or (PMT_PID shr 8)).toByte(), (PMT_PID and 0xFF).toByte(),
        ),
    )

    private fun pmtSection(): ByteArray {
        val body = ByteArrayOutputStream()
        body.write(byteArrayOf(0x00, 0x01, (0xC1 or (pmtVersion shl 1)).toByte(), 0x00, 0x00))
        body.write(byteArrayOf((0xE0 or (VIDEO_PID shr 8)).toByte(), (VIDEO_PID and 0xFF).toByte())) // PCR PID
        body.write(byteArrayOf(0xF0.toByte(), 0x00)) // no program descriptors
        body.write(byteArrayOf((if (hevc) 0x24 else 0x1B).toByte(), (0xE0 or (VIDEO_PID shr 8)).toByte(), (VIDEO_PID and 0xFF).toByte(), 0xF0.toByte(), 0x00))
        if (hasAudio) {
            body.write(byteArrayOf(0x0F, (0xE0 or (AUDIO_PID shr 8)).toByte(), (AUDIO_PID and 0xFF).toByte(), 0xF0.toByte(), 0x00))
        }
        if (turnNotes) {
            // private data, registration descriptor "SPRG" so the engine knows what it is
            body.write(byteArrayOf(0x06, (0xE0 or (TURN_PID shr 8)).toByte(), (TURN_PID and 0xFF).toByte(), 0xF0.toByte(), 0x06))
            body.write(byteArrayOf(0x05, 0x04, 'S'.code.toByte(), 'P'.code.toByte(), 'R'.code.toByte(), 'G'.code.toByte()))
        }
        return section(0x02, body.toByteArray())
    }

    /** table_id, section_length, body, CRC-32 */
    private fun section(tableId: Int, body: ByteArray): ByteArray {
        val length = body.size + 4
        val s = ByteArray(3 + body.size + 4)
        s[0] = tableId.toByte()
        s[1] = (0xB0 or ((length shr 8) and 0x0F)).toByte()
        s[2] = (length and 0xFF).toByte()
        body.copyInto(s, 3)
        val crc = crc32(s, 3 + body.size)
        s[3 + body.size] = (crc ushr 24).toByte()
        s[4 + body.size] = (crc ushr 16).toByte()
        s[5 + body.size] = (crc ushr 8).toByte()
        s[6 + body.size] = crc.toByte()
        return s
    }

    private fun table(pid: Int, section: ByteArray): ByteArray {
        val packet = ByteArray(PACKET) { 0xFF.toByte() }
        header(pid, start = true, adaptation = false).copyInto(packet)
        packet[4] = 0 // pointer_field
        section.copyInto(packet, 5)
        return packet
    }

    // Packets --------------------------------------------------------------------------------------------------

    private fun packetize(out: ByteArrayOutputStream, pid: Int, pes: ByteArray, pcr: Long?, randomAccess: Boolean) {
        var at = 0
        var first = true
        while (at < pes.size) {
            // adaptation field contents (after its length byte), or null for none
            var field: ByteArray? = null
            if (first && (pcr != null || randomAccess)) {
                var flags = 0
                if (randomAccess) flags = flags or 0x40
                if (pcr != null) flags = flags or 0x10
                field = if (pcr != null) {
                    val base = pcr and 0x1FFFFFFFFL
                    byteArrayOf(
                        flags.toByte(),
                        ((base shr 25) and 0xFF).toByte(), ((base shr 17) and 0xFF).toByte(),
                        ((base shr 9) and 0xFF).toByte(), ((base shr 1) and 0xFF).toByte(),
                        (((base and 1) shl 7) or 0x7E).toByte(), 0x00,
                    )
                } else byteArrayOf(flags.toByte())
            }
            val left = pes.size - at
            var room = 184 - (field?.let { 1 + it.size } ?: 0)
            if (left < room) {
                // the last piece: stuff the adaptation field so the payload ends the packet exactly
                val stuffing = room - left
                field = when {
                    field != null -> field + ByteArray(stuffing) { 0xFF.toByte() }
                    stuffing == 1 -> ByteArray(0) // just the length byte (0)
                    else -> byteArrayOf(0x00) + ByteArray(stuffing - 2) { 0xFF.toByte() }
                }
                room = left
            }
            out.write(header(pid, start = first, adaptation = field != null))
            if (field != null) {
                out.write(field.size)
                out.write(field)
            }
            out.write(pes, at, room)
            at += room
            first = false
        }
    }

    private fun header(pid: Int, start: Boolean, adaptation: Boolean): ByteArray {
        val cc = counters[pid] ?: 0
        counters[pid] = (cc + 1) and 0x0F
        var control = 0x10 // payload
        if (adaptation) control = control or 0x20
        return byteArrayOf(
            0x47,
            ((if (start) 0x40 else 0) or ((pid shr 8) and 0x1F)).toByte(),
            (pid and 0xFF).toByte(),
            (control or cc).toByte(),
        )
    }
}
