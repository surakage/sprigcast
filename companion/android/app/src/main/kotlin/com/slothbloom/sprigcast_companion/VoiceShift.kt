package com.slothbloom.sprigcast_companion

import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sqrt

/**
 * A voice's pitch and formants moved: the PC engine's voice_shift.h (Oak, PR 2396), one side only (the phone's mic is
 * mono). Pitch-synchronous overlap-add: the voice's puffs (one each time the vocal cords open) are found and played
 * again closer together or further apart (the pitch), each squeezed or stretched (the formants). Sounds with no pitch
 * (s, f, breath) aren't moved, only their formants. 32 ms later than it came in. Keep it the same as voice_shift.h.
 */
class VoiceShift {
    companion object {
        const val RATE = 48000
        const val LATENCY = 1536 // 32 ms
        const val MOST = 24.0 // semitones the pitch moves, either way
        const val MOST_SIZE = 12.0 // ... and the formants
        private const val MOST_AT_ONCE = 256 // the pitch is looked for this often (5 ms)
        private const val KEPT = 8192 // samples, a power of two
        private const val DOWN = 4 // the pitch is looked for at 12 kHz
        private const val LONGEST = RATE / 65 / DOWN
        private const val SHORTEST = RATE / 800 / DOWN
        private const val LOOK = 256 // over 21 ms
        private const val NO_PITCH = 240.0 // puffs of a sound with none: 5 ms
    }

    private class Mark(val at: Double, var period: Double, val voiced: Boolean)

    private val input = FloatArray(KEPT)
    private val output = FloatArray(KEPT)
    private val low = FloatArray(KEPT / DOWN)
    private val marks = ArrayDeque<Mark>()
    private var end = 0L
    private var next = 0.0
    private var period = NO_PITCH
    private var voiced = false
    private var pitch = 1.0
    private var size = 1.0
    private val x = FloatArray(LOOK + LONGEST + 2)
    private val like = FloatArray(LONGEST + 2)

    init { reset() }

    fun set(pitchSemis: Double, formantSemis: Double) {
        pitch = 2.0.pow(pitchSemis.coerceIn(-MOST, MOST) / 12.0)
        size = 2.0.pow(formantSemis.coerceIn(-MOST_SIZE, MOST_SIZE) / 12.0)
    }

    fun reset() {
        input.fill(0f); output.fill(0f); low.fill(0f)
        end = KEPT.toLong()
        next = (end - LATENCY).toDouble()
        marks.clear()
        marks.addLast(Mark((end - LATENCY - NO_PITCH), NO_PITCH, false))
        period = NO_PITCH
        voiced = false
    }

    /** [count] samples of [block], in place. */
    fun process(block: FloatArray, count: Int) {
        var from = 0
        while (from < count) {
            some(block, from, min(MOST_AT_ONCE, count - from))
            from += MOST_AT_ONCE
        }
    }

    private fun slot(at: Long): Int = (at and (KEPT - 1).toLong()).toInt()
    private fun lowSlot(at: Long): Int = (at and (KEPT / DOWN - 1).toLong()).toInt()

    private fun some(block: FloatArray, offset: Int, count: Int) {
        for (i in 0 until count) {
            input[slot(end)] = block[offset + i]
            if (end % DOWN == (DOWN - 1).toLong()) {
                var sum = 0f
                for (k in 0 until 2 * DOWN) sum += input[slot(end - k)]
                low[lowSlot(end / DOWN)] = sum / (2 * DOWN)
            }
            end++
        }
        findPeriod()
        extendMarks()
        val to = end - LATENCY
        val from = to - count
        while (next - half() < to.toDouble()) puff(from)
        for (i in 0 until count) {
            val s = slot(from + i)
            block[offset + i] = output[s]
            output[s] = 0f
        }
    }

    private fun findPeriod() {
        val newest = end / DOWN - 1
        val n = LOOK + LONGEST + 2
        for (i in 0 until n) x[i] = low[lowSlot(newest - (n - 1) + i)]
        val now = n - LOOK // x[now + i] is the newest stretch
        var own = 0f
        for (i in 0 until LOOK) own += x[now + i] * x[now + i]
        if (own < LOOK * 1e-7f) { // about -70 dB: silence
            voiced = false; period = NO_PITCH; return
        }
        var other = 0f
        for (i in 0 until LOOK) { val v = x[now + i - (SHORTEST - 1)]; other += v * v }
        for (lag in SHORTEST - 1..LONGEST + 1) {
            val was = now - lag
            var sum = 0f
            for (i in 0 until LOOK) sum += x[now + i] * x[was + i]
            like[lag] = sum / sqrt(own * max(other, 1e-9f))
            val add = x[was - 1 + (if (lag <= LONGEST) 0 else 1)]
            val drop = x[was + LOOK - 1]
            other += add * add - drop * drop
        }
        fun peak(lag: Int) = like[lag] >= like[lag - 1] && like[lag] >= like[lag + 1]
        // the one before gets a head start: a voice glides, it seldom jumps
        fun worth(lag: Int): Float {
            val off = abs(lag * DOWN / period - 1.0)
            return like[lag] + if (voiced && off < 0.15) 0.08f else 0f
        }
        var best = 0f
        for (lag in SHORTEST..LONGEST) if (peak(lag)) best = max(best, worth(lag))
        var at = 0
        for (lag in SHORTEST..LONGEST) { // the shortest that is nearly as good: not two periods
            if (peak(lag) && worth(lag) >= best * 0.88f) { at = lag; break }
        }
        if (at == 0 || like[at] < (if (voiced) 0.45f else 0.6f)) {
            voiced = false; period = NO_PITCH; return
        }
        val a = like[at - 1]; val b = like[at]; val c = like[at + 1]
        val bend = a - 2f * b + c
        period = (at + if (bend < -1e-6f) 0.5f * (a - c) / bend else 0f).toDouble() * DOWN
        voiced = true
    }

    private fun extendMarks() {
        while (true) {
            val last = marks.last()
            val want = last.at + period
            val reach = if (voiced && last.voiced) (period * 0.2).toInt() else 0
            val side = (period * 0.5).toInt()
            if (want + period + reach + 3 >= end.toDouble()) break
            var at = want
            if (reach > 0) {
                val wasAt = last.at.toLong()
                fun similar(middle: Long, step: Int): Float {
                    var sum = 0f
                    var mine = 1e-9f
                    var k = -side
                    while (k <= side) {
                        val v = input[slot(middle + k)]
                        sum += v * input[slot(wasAt + k)]
                        mine += v * v
                        k += step
                    }
                    return sum / sqrt(mine)
                }
                val middle = want.toLong()
                var bestAt = middle
                var best = -1e9f
                var d = -reach
                while (d <= reach) {
                    val v = similar(middle + d, 4)
                    if (v > best) { best = v; bestAt = middle + d }
                    d += 4
                }
                val coarse = bestAt
                best = -1e9f
                for (dd in -3..3) {
                    val v = similar(coarse + dd, 2)
                    if (v > best) { best = v; bestAt = coarse + dd }
                }
                at = bestAt.toDouble() + (last.at - floor(last.at))
            }
            val m = Mark(at, if (voiced) max(at - last.at, 1.0) else period, voiced)
            if (voiced && !last.voiced) m.period = period
            marks.addLast(m)
        }
        while (marks.size > 2 && marks[1].at < (end - 3 * LATENCY).toDouble()) marks.removeFirst()
    }

    private fun nearest(at: Double): Mark {
        var found = marks.first()
        for (m in marks) if (abs(m.at - at) < abs(found.at - at)) found = m
        return found
    }

    private fun half(): Double = nearest(next).period / size

    private fun puff(from: Long) {
        val m = nearest(next)
        val wide = m.period / size
        val step = if (m.voiced) m.period / pitch else m.period
        val loud = sqrt(min(step / wide, 2.0)).toFloat() // as loud as it came
        val rise = min(wide, max(next - from.toDouble(), 1.0))
        val first = max(from, ceil(next - rise).toLong())
        val last = floor(next + wide).toLong()
        var s = first
        while (s <= last) {
            val off = s.toDouble() - next
            val part = if (off < 0.0) off / rise else off / wide
            val w = loud * (0.5f + 0.5f * cos(part * Math.PI).toFloat())
            val where = m.at + off * size
            val whole = floor(where)
            val i = whole.toLong()
            val t = (where - whole).toFloat()
            val k0 = t * (-0.5f + t * (1f - 0.5f * t))
            val k1 = 1f + t * t * (-2.5f + 1.5f * t)
            val k2 = t * (0.5f + t * (2f - 1.5f * t))
            val k3 = t * t * (-0.5f + 0.5f * t)
            output[slot(s)] += w * (k0 * input[slot(i - 1)] + k1 * input[slot(i)] + k2 * input[slot(i + 1)] +
                k3 * input[slot(i + 2)])
            s++
        }
        next += step
    }
}
