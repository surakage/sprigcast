package com.slothbloom.sprigcast_companion

import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import java.nio.ByteOrder
import java.util.concurrent.Executors

/**
 * The Go Live sound board (user 2026-12-29): sounds tapped on the live screen go into the stream's sound, over the mic
 * and the phone's sound, never ducked and never out of the phone's speaker (so the mic can't pick them up again).
 * Files are read once into memory as 48 kHz stereo (a few recent ones kept), then mixed in block by block.
 */
class SoundPads(private val onChange: (id: String, playing: Boolean, ms: Int) -> Unit) {
    companion object {
        private const val TAG = "SprigCastPads"
        private const val RATE = 48_000
        private const val KEEP = 10 // sounds kept read, the newest
        private const val LONGEST_S = 12 // a longer file is cut here
        private const val AT_ONCE = 6 // sounds playing together
    }

    private class Clip(val left: FloatArray, val right: FloatArray)
    private class Playing(val id: String, val clip: Clip, val volume: Float) { var at = 0 }

    private val reader = Executors.newSingleThreadExecutor { Thread(it, "SprigCastPadsRead") }
    private val clips = object : LinkedHashMap<String, Clip>(16, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Clip>?) = size > KEEP
    }
    private val playing = ArrayList<Playing>()
    private val lock = Any()

    fun play(id: String, path: String, volume: Double) {
        reader.execute {
            val clip = synchronized(lock) { clips[path] } ?: read(path)?.also { synchronized(lock) { clips[path] = it } }
            if (clip == null) {
                onChange(id, false, 0)
                return@execute
            }
            synchronized(lock) {
                playing.removeAll { it.id == id } // tapped again: from the start
                while (playing.size >= AT_ONCE) onChange(playing.removeAt(0).id, false, 0)
                playing.add(Playing(id, clip, volume.coerceIn(0.0, 1.0).toFloat()))
            }
            onChange(id, true, clip.left.size / 48)
        }
    }

    /** One sound, or all of them with null. */
    fun stop(id: String?) {
        val gone = synchronized(lock) {
            val g = playing.filter { id == null || it.id == id }
            playing.removeAll(g.toSet())
            g
        }
        for (p in gone) onChange(p.id, false, 0)
    }

    fun busy(): Boolean = synchronized(lock) { playing.isNotEmpty() }

    /** Adds [n] samples of what's playing to [l] and [r] (16-bit scale); [silent] moves them on without sound. */
    fun mix(l: DoubleArray, r: DoubleArray, n: Int, silent: Boolean) {
        val ended = ArrayList<String>()
        synchronized(lock) {
            if (playing.isEmpty()) return
            val it = playing.iterator()
            while (it.hasNext()) {
                val p = it.next()
                val left = p.clip.left
                val right = p.clip.right
                val g = p.volume * 32767f
                if (!silent) {
                    for (i in 0 until n) {
                        val k = p.at + i
                        if (k >= left.size) break
                        l[i] += left[k] * g
                        r[i] += right[k] * g
                    }
                }
                p.at += n
                if (p.at >= left.size) { it.remove(); ended.add(p.id) }
            }
        }
        for (id in ended) onChange(id, false, 0)
    }

    fun close() {
        stop(null)
        reader.shutdownNow()
        synchronized(lock) { clips.clear() }
    }

    /** The file as 48 kHz stereo floats, or null if the phone can't read it. */
    private fun read(path: String): Clip? {
        val ex = MediaExtractor()
        var codec: MediaCodec? = null
        try {
            ex.setDataSource(path)
            val track = (0 until ex.trackCount).firstOrNull {
                ex.getTrackFormat(it).getString(MediaFormat.KEY_MIME)?.startsWith("audio/") == true
            } ?: return null
            ex.selectTrack(track)
            val format = ex.getTrackFormat(track)
            var rate = format.getInteger(MediaFormat.KEY_SAMPLE_RATE)
            var channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
            codec = MediaCodec.createDecoderByType(format.getString(MediaFormat.KEY_MIME)!!)
            codec.configure(format, null, null, 0)
            codec.start()
            val most = LONGEST_S * 192_000 * 2
            var pcm = ShortArray(rate * channels * 4)
            var count = 0
            val info = MediaCodec.BufferInfo()
            var inDone = false
            var outDone = false
            while (!outDone && count < most) {
                if (!inDone) {
                    val i = codec.dequeueInputBuffer(10_000)
                    if (i >= 0) {
                        val buf = codec.getInputBuffer(i)!!
                        val size = ex.readSampleData(buf, 0)
                        if (size < 0) {
                            codec.queueInputBuffer(i, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                            inDone = true
                        } else {
                            codec.queueInputBuffer(i, 0, size, ex.sampleTime, 0)
                            ex.advance()
                        }
                    }
                }
                val o = codec.dequeueOutputBuffer(info, 10_000)
                if (o == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    rate = codec.outputFormat.getInteger(MediaFormat.KEY_SAMPLE_RATE)
                    channels = codec.outputFormat.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                } else if (o >= 0) {
                    val b = codec.getOutputBuffer(o)
                    if (b != null && info.size > 0) {
                        b.position(info.offset)
                        val s = b.slice().order(ByteOrder.nativeOrder()).asShortBuffer()
                        val got = info.size / 2
                        if (count + got > pcm.size) pcm = pcm.copyOf(maxOf(pcm.size * 2, count + got))
                        s.get(pcm, count, got)
                        count += got
                    }
                    if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) outDone = true
                    codec.releaseOutputBuffer(o, false)
                }
            }
            if (channels < 1 || rate < 8000 || count == 0) return null
            val frames = count / channels
            val outFrames = minOf((frames.toLong() * RATE / rate).toInt(), LONGEST_S * RATE)
            val left = FloatArray(outFrames)
            val right = FloatArray(outFrames)
            val step = rate.toDouble() / RATE
            for (k in 0 until outFrames) { // straight-line in between: plenty for short sounds
                val pos = k * step
                val a = pos.toInt().coerceAtMost(frames - 1)
                val b = (a + 1).coerceAtMost(frames - 1)
                val t = (pos - a).toFloat()
                val la = pcm[a * channels] / 32768f
                val lb = pcm[b * channels] / 32768f
                val ra = if (channels > 1) pcm[a * channels + 1] / 32768f else la
                val rb = if (channels > 1) pcm[b * channels + 1] / 32768f else lb
                left[k] = la + (lb - la) * t
                right[k] = ra + (rb - ra) * t
            }
            return Clip(left, right)
        } catch (e: Exception) {
            AppLog.w(TAG, "sound board: couldn't read a sound: ${e.javaClass.simpleName}")
            return null
        } finally {
            try { codec?.stop() } catch (_: Exception) {}
            try { codec?.release() } catch (_: Exception) {}
            ex.release()
        }
    }
}
