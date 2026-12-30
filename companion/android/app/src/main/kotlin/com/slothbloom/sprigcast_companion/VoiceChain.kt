package com.slothbloom.sprigcast_companion

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.floor
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sinh
import kotlin.math.tanh

/**
 * A voice for Go Live (user 2026-12-29): the PC's voice recipes (core/voices.py) run on the phone's mic. The pitch and
 * formant shift ([VoiceShift]), then the blocks, then some of the original mixed back in, then the level. The blocks
 * are the PC's names with the PC's numbers, each made here to do what its FFmpeg filter does on the PC. Blocks the
 * phone can't run (robot, whisper, shift, clean, de_ess) are left out of a recipe; Dart only offers voices without
 * them. Mono, 48 kHz, samples from -1 to 1.
 */
class VoiceChain private constructor(
    private val shift: VoiceShift?,
    private val blocks: List<Block>,
    private val mix: Float,
    private val level: Float,
) {
    companion object {
        const val RATE = 48000
        val RUNS = setOf(
            "low_cut", "high_cut", "band", "tone", "echo", "chorus", "flanger", "phaser", "vibrato", "tremolo",
            "drive", "crunch", "buzz", "shift", "compress", "limit", "level",
        )

        /** The recipe from Dart ({pitch, formant, mix, level, blocks}), or null for none or nothing to do. */
        fun from(recipe: Map<*, *>?): VoiceChain? {
            if (recipe == null) return null
            fun num(m: Map<*, *>, key: String, usual: Double, low: Double, high: Double): Double {
                val v = (m[key] as? Number)?.toDouble() ?: return usual
                return if (v.isFinite()) v.coerceIn(low, high) else usual
            }
            fun list(m: Map<*, *>, key: String, usual: Double, low: Double, high: Double): DoubleArray {
                val raw = m[key] as? List<*> ?: return doubleArrayOf(usual)
                val out = raw.mapNotNull { (it as? Number)?.toDouble()?.takeIf { d -> d.isFinite() }?.coerceIn(low, high) }
                return (if (out.isEmpty()) listOf(usual) else out.take(4)).toDoubleArray()
            }
            val pitch = num(recipe, "pitch", 0.0, -24.0, 24.0)
            val formant = num(recipe, "formant", 0.0, -12.0, 12.0)
            val shift = if (abs(pitch) > 0.01 || abs(formant) > 0.01) VoiceShift().apply { set(pitch, formant) } else null
            val blocks = mutableListOf<Block>()
            for (b in (recipe["blocks"] as? List<*>).orEmpty().take(8)) {
                val m = b as? Map<*, *> ?: continue
                val block: Block? = when (m["block"]) {
                    "low_cut" -> Biquad.highPass(num(m, "hz", 100.0, 20.0, 2000.0))
                    "high_cut" -> Biquad.lowPass(num(m, "hz", 4000.0, 200.0, 20000.0))
                    "band" -> Biquad.band(num(m, "hz", 1000.0, 100.0, 8000.0), num(m, "octaves", 2.0, 0.3, 6.0))
                    "tone" -> Biquad.peak(num(m, "hz", 1000.0, 40.0, 16000.0), num(m, "q", 1.0, 0.3, 4.0),
                        num(m, "db", 0.0, -12.0, 12.0))
                    "echo" -> {
                        val d = list(m, "delays", 120.0, 1.0, 2000.0)
                        val k = list(m, "decays", 0.4, 0.0, 0.95)
                        val n = min(d.size, k.size)
                        Echo(d.copyOf(n), k.copyOf(n), num(m, "in_gain", 0.8, 0.0, 1.0), num(m, "out_gain", 0.6, 0.0, 1.0))
                    }
                    "chorus" -> {
                        val d = list(m, "delays", 30.0, 1.0, 100.0)
                        val k = list(m, "decays", 0.4, 0.0, 1.0)
                        val s = list(m, "speeds", 0.3, 0.05, 10.0)
                        val p = list(m, "depths", 2.0, 0.1, 10.0)
                        val n = minOf(d.size, k.size, s.size, p.size)
                        Chorus(d.copyOf(n), k.copyOf(n), s.copyOf(n), p.copyOf(n),
                            num(m, "in_gain", 0.6, 0.0, 1.0), num(m, "out_gain", 0.9, 0.0, 1.0))
                    }
                    "flanger" -> Flanger(num(m, "delay", 2.0, 0.0, 30.0), num(m, "depth", 3.0, 0.0, 10.0),
                        num(m, "speed", 0.5, 0.1, 10.0), num(m, "regen", 0.0, -95.0, 95.0))
                    "phaser" -> Phaser(num(m, "speed", 0.5, 0.1, 2.0), num(m, "decay", 0.5, 0.0, 0.99))
                    "vibrato" -> Vibrato(num(m, "hz", 5.0, 0.1, 20.0), num(m, "depth", 0.3, 0.0, 1.0))
                    "tremolo" -> Tremolo(num(m, "hz", 5.0, 0.1, 40.0), num(m, "depth", 0.5, 0.0, 1.0))
                    "drive" -> Drive(m["kind"] as? String ?: "tanh", num(m, "amount", 2.0, 0.01, 3.0),
                        num(m, "push", 1.0, 0.25, 4.0), num(m, "after", 1.0, 0.25, 4.0))
                    "crunch" -> Crunch(num(m, "bits", 8.0, 1.0, 24.0), num(m, "samples", 1.0, 1.0, 250.0),
                        num(m, "mix", 0.5, 0.0, 1.0), m["soft"] != false)
                    "buzz" -> Buzz(num(m, "hz", 160.0, 1.0, 2000.0), num(m, "depth", 0.45, 0.0, 1.0))
                    "shift" -> Shift(num(m, "hz", 100.0, -1000.0, 1000.0))
                    "compress" -> Compress(num(m, "threshold", 0.1, 0.001, 1.0), num(m, "ratio", 3.0, 1.0, 20.0),
                        num(m, "attack", 10.0, 0.01, 2000.0), num(m, "release", 150.0, 0.01, 9000.0),
                        num(m, "makeup", 2.0, 1.0, 64.0))
                    "limit" -> Limit(num(m, "level", 0.9, 0.0625, 1.0))
                    "level" -> Gain(num(m, "gain", 1.0, 0.0, 4.0))
                    else -> null // one the phone can't run: left out
                }
                if (block != null) blocks.add(block)
            }
            val mix = num(recipe, "mix", 0.0, 0.0, 1.0).toFloat()
            val level = num(recipe, "level", 1.0, 0.25, 4.0).toFloat()
            if (shift == null && blocks.isEmpty() && abs(level - 1f) < 0.005f) return null
            return VoiceChain(shift, blocks, mix, level)
        }
    }

    /** Samples later than they came in (only the shift waits). */
    val latency: Int get() = if (shift != null) VoiceShift.LATENCY else 0

    private val dry = FloatArray(VoiceShift.LATENCY + 4096)
    private var dryAt = 0

    /** [n] samples of [x], in place. */
    fun process(x: FloatArray, n: Int) {
        if (mix > 0f) { // the original, as late as the shifted voice
            for (i in 0 until n) dry[(dryAt + i) % dry.size] = x[i]
        }
        shift?.process(x, n)
        for (b in blocks) b.run(x, n)
        val wait = latency
        for (i in 0 until n) {
            var v = x[i]
            if (mix > 0f) {
                val d = dry[((dryAt + i - wait) % dry.size + dry.size) % dry.size]
                v = v * (1f - mix) + d * mix
            }
            x[i] = v * level
        }
        dryAt = (dryAt + n) % dry.size
    }

    // Blocks -------------------------------------------------------------------------------------------------------

    abstract class Block {
        abstract fun run(x: FloatArray, n: Int)
    }

    /** RBJ biquads, as FFmpeg's highpass, lowpass, bandpass and equalizer. */
    class Biquad(private val b0: Double, private val b1: Double, private val b2: Double, private val a1: Double,
                 private val a2: Double) : Block() {
        private var x1 = 0.0; private var x2 = 0.0; private var y1 = 0.0; private var y2 = 0.0
        companion object {
            private fun w(hz: Double) = 2 * PI * min(hz, RATE * 0.45) / RATE
            fun highPass(hz: Double): Biquad {
                val w = w(hz); val c = cos(w); val alpha = sin(w) / (2 * 0.707); val a0 = 1 + alpha
                return Biquad((1 + c) / 2 / a0, -(1 + c) / a0, (1 + c) / 2 / a0, -2 * c / a0, (1 - alpha) / a0)
            }
            fun lowPass(hz: Double): Biquad {
                val w = w(hz); val c = cos(w); val alpha = sin(w) / (2 * 0.707); val a0 = 1 + alpha
                return Biquad((1 - c) / 2 / a0, (1 - c) / a0, (1 - c) / 2 / a0, -2 * c / a0, (1 - alpha) / a0)
            }
            /** Band-pass with a 0 dB top, [octaves] wide. */
            fun band(hz: Double, octaves: Double): Biquad {
                val w = w(hz); val c = cos(w); val s = sin(w)
                val alpha = s * sinh(ln(2.0) / 2 * octaves * w / s)
                val a0 = 1 + alpha
                return Biquad(alpha / a0, 0.0, -alpha / a0, -2 * c / a0, (1 - alpha) / a0)
            }
            fun peak(hz: Double, q: Double, db: Double): Biquad {
                val w = w(hz); val c = cos(w); val alpha = sin(w) / (2 * q); val a = 10.0.pow(db / 40)
                val a0 = 1 + alpha / a
                return Biquad((1 + alpha * a) / a0, -2 * c / a0, (1 - alpha * a) / a0, -2 * c / a0, (1 - alpha / a) / a0)
            }
        }
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                val v = x[i].toDouble()
                val y = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
                x2 = x1; x1 = v; y2 = y1; y1 = y
                x[i] = y.toFloat()
            }
        }
    }

    /** A ring of past samples, read back at any (fractional) distance. */
    class Past(longest: Int) {
        private val ring = FloatArray(Integer.highestOneBit(max(longest, 2) * 2))
        private val mask = ring.size - 1
        private var at = 0
        fun push(v: Float) { ring[at] = v; at = (at + 1) and mask }
        /** The sample [back] samples ago (1 = the one just pushed). */
        fun get(back: Int): Float = ring[(at - back) and mask]
        fun get(back: Double): Float {
            val whole = floor(back).toInt()
            val t = (back - whole).toFloat()
            return get(whole) * (1 - t) + get(whole + 1) * t
        }
    }

    /** FFmpeg aecho: the input, plus copies of it later and quieter (no feedback). */
    class Echo(delaysMs: DoubleArray, private val decays: DoubleArray, private val inGain: Double,
               private val outGain: Double) : Block() {
        private val taps = IntArray(delaysMs.size) { max(1, (delaysMs[it] * RATE / 1000).roundToInt()) }
        private val past = Past((taps.maxOrNull() ?: 1) + 1)
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                past.push(x[i])
                var out = x[i] * inGain
                for (k in taps.indices) out += past.get(taps[k] + 1) * decays[k]
                x[i] = (out * outGain).toFloat()
            }
        }
    }

    /** FFmpeg chorus: copies a little later, each moved back and forth by its own slow wave. */
    class Chorus(delaysMs: DoubleArray, private val decays: DoubleArray, private val speeds: DoubleArray,
                 depthsMs: DoubleArray, private val inGain: Double, private val outGain: Double) : Block() {
        private val delays = DoubleArray(delaysMs.size) { delaysMs[it] * RATE / 1000 }
        private val depths = DoubleArray(depthsMs.size) { depthsMs[it] * RATE / 1000 }
        private val past = Past(((delays.maxOrNull() ?: 1.0) + (depths.maxOrNull() ?: 1.0) + 4).toInt())
        private var t = 0L
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                past.push(x[i])
                var out = x[i] * inGain
                val secs = t.toDouble() / RATE
                for (k in delays.indices) {
                    val back = delays[k] + depths[k] * (0.5 + 0.5 * sin(2 * PI * speeds[k] * secs))
                    out += past.get(max(1.0, back)) * decays[k]
                }
                x[i] = (out * outGain).toFloat()
                t++
            }
        }
    }

    /** FFmpeg flanger: one copy swept a few ms back and forth, fed back by [regen] percent (its usual width 71). */
    class Flanger(delayMs: Double, depthMs: Double, private val speed: Double, regen: Double) : Block() {
        private val base = delayMs * RATE / 1000
        private val depth = depthMs * RATE / 1000
        private val back = regen / 100
        private val wet = 0.71 / 1.71
        private val dry = 1 / 1.71 * (1 - abs(back))
        private val past = Past((base + depth + 4).toInt())
        private var t = 0L
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                val lag = 1.0 + base + depth * (0.5 + 0.5 * sin(2 * PI * speed * t / RATE))
                val late = past.get(lag)
                past.push((x[i] + late * back).toFloat())
                x[i] = (dry * x[i] + wet * late).toFloat()
                t++
            }
        }
    }

    /** FFmpeg aphaser: a short delay line whose length sweeps, fed back by [decay]. */
    class Phaser(private val speed: Double, private val decay: Double) : Block() {
        private val most = 3.0 * RATE / 1000 // aphaser's usual delay 3 ms
        private val past = Past(most.toInt() + 4)
        private var t = 0L
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                val tri = 1 - abs(((t * speed / RATE) % 1.0) * 2 - 1) // triangle wave, aphaser's usual
                val late = past.get(1.0 + most * tri)
                val v = x[i] * 0.4 + late * decay
                past.push(v.toFloat())
                x[i] = (v * 0.74).toFloat()
                t++
            }
        }
    }

    /** FFmpeg vibrato: the pitch wobbled, by a delay of up to 5 ms swept with a sine. */
    class Vibrato(private val hz: Double, private val depth: Double) : Block() {
        private val most = RATE * 0.005
        private val past = Past(most.toInt() + 4)
        private var t = 0L
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                past.push(x[i])
                val lag = 1.0 + most * depth * (0.5 + 0.5 * sin(2 * PI * hz * t / RATE))
                x[i] = past.get(lag)
                t++
            }
        }
    }

    /** FFmpeg tremolo: the loudness wobbled. */
    class Tremolo(private val hz: Double, private val depth: Double) : Block() {
        private var t = 0L
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                val g = 1 - depth * (0.5 + 0.5 * sin(2 * PI * hz * t / RATE))
                x[i] = (x[i] * g).toFloat()
                t++
            }
        }
    }

    /** volume, asoftclip, volume. */
    class Drive(private val kind: String, private val amount: Double, private val push: Double,
                private val after: Double) : Block() {
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                val v = x[i] * push
                val y = when (kind) {
                    "atan" -> 2 / PI * atan(v * amount)
                    "hard" -> v.coerceIn(-1.0, 1.0)
                    else -> tanh(v * amount)
                }
                x[i] = (y * after).toFloat()
            }
        }
    }

    /** FFmpeg acrusher: fewer steps of loudness and fewer samples, part mixed in. */
    class Crunch(bits: Double, samples: Double, private val mix: Double, private val soft: Boolean) : Block() {
        private val steps = 2.0.pow(bits - 1)
        private val hold = samples.roundToInt().coerceAtLeast(1)
        private var held = 0f
        private var count = 0
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                if (count == 0) {
                    val v = x[i].toDouble()
                    held = if (soft) { // log mode: finer steps for quiet sounds
                        val s = if (v < 0) -1.0 else 1.0
                        val l = ln(1 + abs(v) * 255) / ln(256.0)
                        val q = Math.round(l * steps) / steps
                        (s * (exp(q * ln(256.0)) - 1) / 255).toFloat()
                    } else (Math.round(v * steps) / steps).toFloat()
                }
                count = (count + 1) % hold
                x[i] = (x[i] * (1 - mix) + held * mix).toFloat()
            }
        }
    }

    /** The PC's aeval buzz: the voice times a fast wave. */
    class Buzz(private val hz: Double, private val depth: Double) : Block() {
        private var t = 0L
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                x[i] = (x[i] * ((1 - depth) + depth * sin(2 * PI * hz * t / RATE))).toFloat()
                t++
            }
        }
    }

    /**
     * FFmpeg afreqshift: every part of the voice moved up (or down) by the same [hz], which makes it sound strange
     * rather than higher. Two chains of all-pass steps give the voice and a copy 90 degrees apart (Niemitalo's
     * coefficients), then they're turned against a wave at [hz].
     */
    class Shift(private val hz: Double) : Block() {
        private val a = doubleArrayOf(0.6923878, 0.9360654322959, 0.9882295226860, 0.9987488452737).map { it * it }
        private val b = doubleArrayOf(0.4021921162426, 0.8561710882420, 0.9722909545651, 0.9952884791278).map { it * it }
        private val ax1 = DoubleArray(4); private val ax2 = DoubleArray(4)
        private val ay1 = DoubleArray(4); private val ay2 = DoubleArray(4)
        private val bx1 = DoubleArray(4); private val bx2 = DoubleArray(4)
        private val by1 = DoubleArray(4); private val by2 = DoubleArray(4)
        private var late = 0.0
        private var phase = 0.0

        private fun chain(v0: Double, k: List<Double>, x1: DoubleArray, x2: DoubleArray, y1: DoubleArray,
                          y2: DoubleArray): Double {
            var v = v0
            for (i in 0 until 4) {
                val y = k[i] * (v + y2[i]) - x2[i]
                x2[i] = x1[i]; x1[i] = v; y2[i] = y1[i]; y1[i] = y
                v = y
            }
            return v
        }

        override fun run(x: FloatArray, n: Int) {
            val step = 2 * PI * hz / RATE
            for (i in 0 until n) {
                val v = x[i].toDouble()
                // the a chain runs one sample behind the b chain, as the coefficients expect; turning with + moves
                // the voice up for a positive hz (it moved down, with a mirror tone, before 12-30)
                val re = late
                val im = chain(v, b, bx1, bx2, by1, by2)
                late = chain(v, a, ax1, ax2, ay1, ay2)
                x[i] = (re * cos(phase) + im * sin(phase)).toFloat()
                phase += step
                if (phase > 2 * PI) phase -= 2 * PI else if (phase < -2 * PI) phase += 2 * PI
            }
        }
    }

    /** FFmpeg acompressor, simply: a level follower, the part over [threshold] turned down by [ratio]. */
    class Compress(private val threshold: Double, private val ratio: Double, attackMs: Double, releaseMs: Double,
                   private val makeup: Double) : Block() {
        private val up = 1 - exp(-1000 / (attackMs * RATE))
        private val down = 1 - exp(-1000 / (releaseMs * RATE))
        private var env = 0.0
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                val a = abs(x[i].toDouble())
                env += (a - env) * (if (a > env) up else down)
                val g = if (env > threshold) (threshold * (env / threshold).pow(1 / ratio)) / env else 1.0
                x[i] = (x[i] * g * makeup).toFloat()
            }
        }
    }

    /** FFmpeg alimiter, simply: quick down, slow back up, never over [level]. */
    class Limit(private val level: Double) : Block() {
        private var g = 1.0
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) {
                val a = abs(x[i] * g)
                if (a > level) g = level / abs(x[i].toDouble()) else g += (1 - g) * 0.0005
                x[i] = (x[i] * g).toFloat()
            }
        }
    }

    class Gain(private val gain: Double) : Block() {
        override fun run(x: FloatArray, n: Int) {
            for (i in 0 until n) x[i] = (x[i] * gain).toFloat()
        }
    }
}
