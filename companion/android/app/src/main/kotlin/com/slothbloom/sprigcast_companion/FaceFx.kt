package com.slothbloom.sprigcast_companion

import android.graphics.Bitmap
import android.opengl.GLES20
import android.opengl.GLES30
import android.opengl.GLUtils
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.max
import kotlin.math.roundToInt

/**
 * Go Live's Face tab (user 2026-12-29: "beauty filters, and other face filters"): beauty looks and face paint on the
 * camera, with the PC's own face finder and face drawing (cpp/facefx.h, built from native/core). LiveGl owns one;
 * everything here but the settings runs on LiveGl's thread, with its context current.
 *
 * Each new camera picture: the camera drawn upright (turned and mirrored as the stream shows it) into a texture; a
 * small copy of it for the finder (at most [RATE] a second, 480 on its long side, as the PC). The picture shown is the
 * one a moment before it (facefx::Fx::held, 2 pictures at 30 a second): its face has been looked at by then, so the
 * filter is drawn where the face is in that very picture, however fast it moves. LiveGl shows and sends it with its own
 * time ([shownNs]), so the sound stays in step. Nothing of it runs while no look is on, and never for Screen.
 */
class FaceFx {
    // ---- the look (any thread; Dart's whole state each time, PhoneLive.fx)
    @Volatile var smooth = 0f
    @Volatile var eyes = 0f
    @Volatile var under = 0f
    @Volatile var glow = 0f
    @Volatile var makeupOpacity = 1f
    @Volatile var paintOpacity = 1f
    @Volatile var light = 0.4f

    /** A picture on the face map, and its copy for deep skin (or null); made a texture on LiveGl's thread. */
    private class Slot {
        @Volatile var wanted: Pair<Bitmap?, Bitmap?> = null to null
        var shown: Pair<Bitmap?, Bitmap?> = null to null
        var tex = 0
        var deep = false

        fun swap(skin: Float) {
            val want = wanted
            val d = want.second != null && skin < (if (deep) LIGHT_ABOVE else DEEP_BELOW)
            if (want === shown && d == deep) return
            shown = want
            deep = d
            val bitmap = if (d) want.second else want.first
            if (bitmap == null || bitmap.isRecycled) {
                gone()
                return
            }
            if (tex == 0) tex = IntArray(1).also { GLES20.glGenTextures(1, it, 0) }[0]
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, tex)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
            GLUtils.texImage2D(GLES20.GL_TEXTURE_2D, 0, bitmap, 0)
        }

        fun gone() {
            if (tex != 0) GLES20.glDeleteTextures(1, intArrayOf(tex), 0)
            tex = 0
            shown = null to null
        }
    }

    /** Told (on LiveGl's thread) when the face is found or lost, once the change has held [LOST_MS]. */
    @Volatile var onSeen: ((Boolean) -> Unit)? = null
    private var seen: Boolean? = null
    private var lostSinceMs = 0L

    private val makeup = Slot()
    private val filter = Slot()

    /** A beauty look's makeup (under the filter), plain and for deep skin. */
    fun makeup(plain: Bitmap?, deep: Bitmap?) {
        makeup.wanted = plain to deep
    }

    /** The filter's face paint, plain and for deep skin. */
    fun paint(plain: Bitmap?, deep: Bitmap?) {
        filter.wanted = plain to deep
    }

    /** A fruit to become (the PC's Critter Faces fruit): its pictures, a turn and nod each, and how it's laid out. */
    class FruitPicture(val bitmap: Bitmap, val yaw: Int, val nod: Int, val left: Float, val right: Float)

    /** meta: box w, h, fit, tall, face x, y, body, skin r, g, b (0..1), turn most (nativeFruit). */
    class FruitLook(val id: String, val meta: FloatArray, val pictures: List<FruitPicture>)

    @Volatile var fruit: FruitLook? = null
    private var fruitShown: FruitLook? = null
    private var fruitTex = IntArray(0)

    private fun swapFruit() {
        val want = fruit
        if (want === fruitShown) return
        fruitShown = want
        if (fruitTex.isNotEmpty()) GLES20.glDeleteTextures(fruitTex.size, fruitTex, 0)
        fruitTex = IntArray(0)
        if (want == null || want.pictures.isEmpty()) {
            nativeFruit(handle, IntArray(0), null, null)
            return
        }
        fruitTex = IntArray(want.pictures.size).also { GLES20.glGenTextures(it.size, it, 0) }
        val info = FloatArray(want.pictures.size * 4)
        want.pictures.forEachIndexed { i, p ->
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, fruitTex[i])
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
            if (!p.bitmap.isRecycled) GLUtils.texImage2D(GLES20.GL_TEXTURE_2D, 0, p.bitmap, 0)
            info[i * 4] = p.yaw.toFloat()
            info[i * 4 + 1] = p.nod.toFloat()
            info[i * 4 + 2] = p.left
            info[i * 4 + 3] = p.right
        }
        nativeFruit(handle, fruitTex, want.meta, info)
        AppLog.i(TAG, "face: fruit ${want.id} (${want.pictures.size} pictures)")
    }

    /**
     * A critter's ears and mane (the PC's _ears and _prop), drawn under its paint. earMeta: w, h, pivot x, y, box h,
     * side, size, spread, lift for each ear; maneMeta: w, h, eye x, eye y, gap, snug (nativeCritter).
     */
    class CritterLook(
        val id: String, val ears: List<Bitmap>, val earMeta: FloatArray, val mane: Bitmap?, val maneMeta: FloatArray?,
        val bounce: Float, val flick: Boolean,
    )

    @Volatile var critter: CritterLook? = null
    private var critterShown: CritterLook? = null
    private var critterTex = IntArray(0)

    private fun upload(tex: Int, bitmap: Bitmap) {
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, tex)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
        if (!bitmap.isRecycled) GLUtils.texImage2D(GLES20.GL_TEXTURE_2D, 0, bitmap, 0)
    }

    private fun swapCritter() {
        val want = critter
        if (want === critterShown) return
        critterShown = want
        if (critterTex.isNotEmpty()) GLES20.glDeleteTextures(critterTex.size, critterTex, 0)
        critterTex = IntArray(0)
        if (want == null) {
            nativeCritter(handle, null, null, 0, null, 0f, false)
            return
        }
        val all = want.ears + listOfNotNull(want.mane)
        critterTex = IntArray(all.size).also { GLES20.glGenTextures(it.size, it, 0) }
        all.forEachIndexed { i, b -> upload(critterTex[i], b) }
        val ears = critterTex.copyOf(want.ears.size)
        val mane = if (want.mane != null) critterTex.last() else 0
        nativeCritter(handle, ears, want.earMeta, mane, want.maneMeta, want.bounce, want.flick)
        AppLog.i(TAG, "face: critter ${want.id} (${want.ears.size} ears${if (want.mane != null) ", a mane" else ""})")
    }

    /** Anything to draw: a touch-up, a paint, a critter or a fruit. */
    val wanted: Boolean
        get() = smooth > 0f || eyes > 0f || under > 0f || glow > 0f ||
            makeup.wanted.first != null || filter.wanted.first != null || fruit != null || critter != null

    // ---- LiveGl's thread
    private var handle = 0L
    private var w = 0
    private var h = 0

    /** A camera picture kept until its face is known, and when LiveGl took it. */
    private class Kept(val tex: Int, val fbo: Int) {
        var ns = 0L
    }

    private val kept = ArrayDeque<Kept>() // oldest first
    private val spare = ArrayList<Kept>()
    private var from = 0 // the camera and the way it's turned, as LiveGl names it: another one starts again
    private var gapS = 1.0 / 30 // the usual seconds between pictures
    private var back = 0 // how many pictures back the shown one is
    private var backNew = 0
    private var backSinceNs = 0L

    /** When LiveGl took the picture [frame] gave back last (its own nanoTime). */
    var shownNs = 0L
        private set
    private var outFbo = 0
    private var outTex = 0
    private var lookFbo = 0
    private var lookTex = 0
    private var lw = 0
    private var lh = 0
    private var pixels: ByteBuffer? = null
    private var blit = 0
    private var drawnSaid = -1
    private var sinceMs = 0L // the filter was turned on, or its face was lost
    private var lastSaidMs = 0L
    private var lastErrorMs = 0L

    /** Back to the plain state LiveGl draws in: no vertex buffer or array, no program, the first texture unit. */
    private fun rest() {
        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0)
        GLES30.glBindVertexArray(0)
        GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, 0)
        GLES20.glUseProgram(0)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glDisable(GLES20.GL_BLEND)
    }

    /** The size of the upright camera picture drawn into (its long side at most [longest]). */
    fun sizeFor(uprightW: Int, uprightH: Int, longest: Int): Pair<Int, Int> {
        val k = minOf(1f, longest.toFloat() / max(1, max(uprightW, uprightH)))
        return max(16, (uprightW * k).roundToInt() and 1.inv()) to max(16, (uprightH * k).roundToInt() and 1.inv())
    }

    /** The held pictures go (a filter turned off, another camera or size): none of them is shown again. */
    private fun drop() {
        for (k in kept + spare) {
            GLES20.glDeleteFramebuffers(1, intArrayOf(k.fbo), 0)
            GLES20.glDeleteTextures(1, intArrayOf(k.tex), 0)
        }
        kept.clear()
        spare.clear()
    }

    /** The next picture starts afresh: none taken before it is shown (coming back from Stand By or a locked phone). */
    fun forgetHeld() = drop()

    /** Nothing is on: what only a look needs is let go (LiveGl calls it for each picture without one). */
    fun off() {
        if (kept.isEmpty() && spare.isEmpty() && outTex == 0) return
        drop()
        if (outTex != 0) GLES20.glDeleteTextures(2, intArrayOf(outTex, lookTex), 0)
        if (outFbo != 0) GLES20.glDeleteFramebuffers(2, intArrayOf(outFbo, lookFbo), 0)
        outTex = 0; lookTex = 0; outFbo = 0; lookFbo = 0; w = 0; h = 0
        pixels = null
        makeup.gone()
        filter.gone()
        swapFruit()
        swapCritter()
        drawnSaid = -1
        sinceMs = 0L
        lostSinceMs = 0L
        seen = null
        rest()
        AppLog.i(TAG, "face: off, its pictures let go")
    }

    /** How many pictures back to show, from the camera's own pace; a change has to last a second. */
    private fun howFarBack(ns: Long) {
        val want = nativeHeld(handle, gapS)
        if (back != 0 && want == back) {
            backSinceNs = 0L
            return
        }
        if (back != 0 && (want != backNew || backSinceNs == 0L)) {
            backNew = want
            backSinceNs = ns
            return
        }
        if (back != 0 && ns - backSinceNs < 1_000_000_000L) return
        back = want
        backSinceNs = 0L
        AppLog.i(TAG, "face: shown %d pictures back (%.0f ms; a picture each %.0f ms, look took %.0f ms)".format(
            back, back * gapS * 1000, gapS * 1000, nativeLookMs(handle)))
    }

    /**
     * One new camera picture, taken at [ns]. [source]: which camera it is and the way it's turned. [drawCamera] draws
     * the camera upright into the bound framebuffer (w x h, its first row the picture's top). The texture to show in its
     * place, from the picture of [shownNs], or 0 (nothing on, or this phone can't).
     */
    fun frame(width: Int, height: Int, source: Int, ns: Long, drawCamera: () -> Unit): Int {
        if (!wanted || !ready()) return 0
        if (sinceMs == 0L) sinceMs = System.currentTimeMillis()
        if (width != w || height != h) size(width, height)
        val last = kept.lastOrNull()
        if (last != null) {
            val gap = (ns - last.ns) / 1e9
            if (source != from || gap > 0.3 || gap <= 0) drop() else gapS += (gap - gapS) * 0.05
        }
        if (source != from) nativeStartAgain(handle, ns / 1e9) // the face was somewhere else in the other view
        from = source
        howFarBack(ns)
        // the camera, upright, in place of the oldest picture once enough are held
        while (kept.size > back) spare.add(kept.removeFirst())
        val now = spare.removeLastOrNull() ?: texture(0, w, h).let { Kept(it, framebuffer(0, it)) }
        while (spare.isNotEmpty()) spare.removeAt(spare.size - 1).let {
            GLES20.glDeleteFramebuffers(1, intArrayOf(it.fbo), 0)
            GLES20.glDeleteTextures(1, intArrayOf(it.tex), 0)
        }
        now.ns = ns
        kept.addLast(now)
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, now.fbo)
        GLES20.glViewport(0, 0, w, h)
        drawCamera()
        // a small copy for the finder, now and then
        if (nativeDue(handle, ns / 1e9, RATE)) {
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, lookFbo)
            GLES20.glViewport(0, 0, lw, lh)
            copy(now.tex)
            val buf = pixels ?: ByteBuffer.allocateDirect(lw * lh * 4).order(ByteOrder.nativeOrder()).also { pixels = it }
            buf.position(0)
            GLES20.glReadPixels(0, 0, lw, lh, GLES20.GL_RGBA, GLES20.GL_UNSIGNED_BYTE, buf)
            nativeOffer(handle, buf, lw, lh, ns / 1e9)
        }
        // the picture held longest, with the face drawn on it where it is in it
        val shown = kept.first()
        shownNs = shown.ns
        val skin = nativeSkin(handle)
        makeup.swap(skin)
        filter.swap(skin)
        swapFruit()
        swapCritter()
        var drawn = 0
        if (nativeSeen(handle, shown.ns / 1e9)) {
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, outFbo)
            GLES20.glViewport(0, 0, w, h)
            copy(shown.tex)
            drawn = nativeDraw(
                handle, shown.tex, w, h, shown.ns / 1e9, smooth, eyes, under, glow, makeup.tex, makeupOpacity, filter.tex,
                paintOpacity, light,
            )
        }
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
        // the face drawing leaves its vertex buffer bound: LiveGl's (and copy's) vertices come from the app's memory,
        // and with a buffer bound they'd be read from it instead, so every later picture came out black, even with
        // the filter off or the other camera (user, S26 2027-01-01: "it goes black")
        rest()
        val glError = GLES20.glGetError()
        val nowMs = System.currentTimeMillis()
        if (drawn > 0) {
            lostSinceMs = 0L
            if (seen != true) { seen = true; onSeen?.invoke(true) }
        } else {
            if (lostSinceMs == 0L) lostSinceMs = nowMs
            if (seen != false && nowMs - lostSinceMs >= LOST_MS) { seen = false; onSeen?.invoke(false) }
        }
        say(drawn > 0, nowMs)
        if (glError != GLES20.GL_NO_ERROR && nowMs - lastErrorMs > 3000) {
            lastErrorMs = nowMs
            AppLog.w(TAG, "face: drawing left GL error 0x${Integer.toHexString(glError)} (${w}x$h)")
        }
        return if (drawn > 0) outTex else shown.tex
    }

    /**
     * The log's word on the face: the first one drawn at once, with how long it really took (a limit of one line in 3 s
     * used to make every filter look 3 s late: S26 logs 2027-01-01); a face that comes and goes, at most every 3 s.
     */
    private fun say(on: Boolean, nowMs: Long) {
        val word = if (on) 1 else 0
        if (word == drawnSaid) return
        if (!on && nowMs - lostSinceMs < LOST_MS) return
        if (!on && lastSaidMs != 0L && nowMs - lastSaidMs < 3000) return
        if (on) {
            val bright = (nativeDim(handle) * 100).toInt()
            val dim = if (bright < 100) ", drawn $bright% bright for a dim room" else ""
            AppLog.i(
                TAG,
                "face: on the face after %d ms (look took %.0f ms%s)".format(nowMs - sinceMs, nativeLookMs(handle), dim),
            )
        } else {
            sinceMs = lostSinceMs
            AppLog.i(TAG, "face: no face seen")
        }
        drawnSaid = word
        lastSaidMs = nowMs
    }

    fun release() {
        if (handle != 0L) {
            nativeReleaseGl(handle)
            nativeFree(handle)
            handle = 0L
        }
        drop()
        back = 0
        val textures = intArrayOf(outTex, lookTex).filter { it != 0 }.toIntArray()
        if (textures.isNotEmpty()) GLES20.glDeleteTextures(textures.size, textures, 0)
        val fbos = intArrayOf(outFbo, lookFbo).filter { it != 0 }.toIntArray()
        if (fbos.isNotEmpty()) GLES20.glDeleteFramebuffers(fbos.size, fbos, 0)
        if (blit != 0) GLES20.glDeleteProgram(blit)
        makeup.gone()
        filter.gone()
        if (fruitTex.isNotEmpty()) GLES20.glDeleteTextures(fruitTex.size, fruitTex, 0)
        fruitTex = IntArray(0)
        fruitShown = null
        if (critterTex.isNotEmpty()) GLES20.glDeleteTextures(critterTex.size, critterTex, 0)
        critterTex = IntArray(0)
        critterShown = null
        outTex = 0; lookTex = 0; outFbo = 0; lookFbo = 0; blit = 0; w = 0; h = 0
    }

    private fun ready(): Boolean {
        if (!available || !es3) return false
        if (handle == 0L) handle = nativeNew()
        return handle != 0L
    }

    private fun size(width: Int, height: Int) {
        w = width
        h = height
        val k = minOf(1f, LOOK_SIDE.toFloat() / max(w, h))
        lw = max(16, (w * k).roundToInt())
        lh = max(16, (h * k).roundToInt())
        pixels = null
        drop()
        outTex = texture(outTex, w, h)
        lookTex = texture(lookTex, lw, lh)
        outFbo = framebuffer(outFbo, outTex)
        lookFbo = framebuffer(lookFbo, lookTex)
    }

    private fun texture(old: Int, width: Int, height: Int): Int {
        val id = if (old != 0) old else IntArray(1).also { GLES20.glGenTextures(1, it, 0) }[0]
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, id)
        if (width > 0) {
            GLES20.glTexImage2D(GLES20.GL_TEXTURE_2D, 0, GLES20.GL_RGBA, width, height, 0, GLES20.GL_RGBA, GLES20.GL_UNSIGNED_BYTE, null)
        }
        for ((k, v) in listOf(
            GLES20.GL_TEXTURE_MIN_FILTER to GLES20.GL_LINEAR, GLES20.GL_TEXTURE_MAG_FILTER to GLES20.GL_LINEAR,
            GLES20.GL_TEXTURE_WRAP_S to GLES20.GL_CLAMP_TO_EDGE, GLES20.GL_TEXTURE_WRAP_T to GLES20.GL_CLAMP_TO_EDGE,
        )) GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, k, v)
        return id
    }

    private fun framebuffer(old: Int, tex: Int): Int {
        val id = if (old != 0) old else IntArray(1).also { GLES20.glGenFramebuffers(1, it, 0) }[0]
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, id)
        GLES20.glFramebufferTexture2D(GLES20.GL_FRAMEBUFFER, GLES20.GL_COLOR_ATTACHMENT0, GLES20.GL_TEXTURE_2D, tex, 0)
        return id
    }

    /** [tex] over the whole bound framebuffer, row for row (its first row stays the first). */
    private fun copy(tex: Int) {
        if (blit == 0) blit = program()
        GLES20.glDisable(GLES20.GL_BLEND)
        GLES20.glDisable(GLES20.GL_SCISSOR_TEST)
        GLES20.glUseProgram(blit)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, tex)
        GLES30.glBindVertexArray(0)
        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0) // (its vertices are in the app's memory)
        val pos = GLES20.glGetAttribLocation(blit, "aPos")
        val uv = GLES20.glGetAttribLocation(blit, "aUv")
        GLES20.glEnableVertexAttribArray(pos)
        GLES20.glVertexAttribPointer(pos, 2, GLES20.GL_FLOAT, false, 0, FULL)
        GLES20.glEnableVertexAttribArray(uv)
        GLES20.glVertexAttribPointer(uv, 2, GLES20.GL_FLOAT, false, 0, UV)
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
    }

    private fun program(): Int {
        fun shader(type: Int, source: String) = GLES20.glCreateShader(type).also {
            GLES20.glShaderSource(it, source)
            GLES20.glCompileShader(it)
        }
        return GLES20.glCreateProgram().also {
            GLES20.glAttachShader(it, shader(GLES20.GL_VERTEX_SHADER, COPY_VERTEX))
            GLES20.glAttachShader(it, shader(GLES20.GL_FRAGMENT_SHADER, COPY_FRAGMENT))
            GLES20.glLinkProgram(it)
        }
    }

    companion object {
        private const val TAG = "FaceFx"
        const val RATE = 15.0 // looks a second (the PC's Critter Faces asks 10 to 30)
        const val LOOK_SIDE = 480 // the PC's faces_due: smaller copies shook more in dim rooms
        const val LOST_MS = 400L // a missed look or two isn't a lost face
        const val DEEP_BELOW = 0.5f // the PC's DEEP_BELOW: deep skin takes the "@deep" paints
        const val LIGHT_ABOVE = 0.57f // ...until it's well past it: whiskers went black and white by turns at the line

        /** Set by LiveGl: its context is OpenGL ES 3 (the face shaders need it). */
        @Volatile var es3 = false

        /** The native part loaded (false on a phone where it can't: the Face tab is then hidden). */
        val available: Boolean by lazy {
            try {
                System.loadLibrary("sprigfaces")
                true
            } catch (e: Throwable) {
                AppLog.w(TAG, "face: not on this phone ($e)")
                false
            }
        }

        private val FULL = floats(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f)
        private val UV = floats(0f, 0f, 1f, 0f, 0f, 1f, 1f, 1f)

        private const val COPY_VERTEX = """
            attribute vec4 aPos;
            attribute vec2 aUv;
            varying vec2 vUv;
            void main() { gl_Position = aPos; vUv = aUv; }
        """
        private const val COPY_FRAGMENT = """
            precision mediump float;
            varying vec2 vUv;
            uniform sampler2D uSampler;
            void main() { gl_FragColor = vec4(texture2D(uSampler, vUv).rgb, 1.0); }
        """

        private fun floats(vararg v: Float) =
            ByteBuffer.allocateDirect(v.size * 4).order(ByteOrder.nativeOrder()).asFloatBuffer().apply {
                put(v)
                position(0)
            }

        @JvmStatic private external fun nativeNew(): Long
        @JvmStatic private external fun nativeFree(fx: Long)
        @JvmStatic private external fun nativeDue(fx: Long, time: Double, rate: Double): Boolean
        @JvmStatic private external fun nativeOffer(fx: Long, rgba: ByteBuffer, w: Int, h: Int, time: Double)
        @JvmStatic private external fun nativeDraw(
            fx: Long, camera: Int, w: Int, h: Int, time: Double, smooth: Float, eyes: Float, under: Float, glow: Float,
            makeup: Int, makeupOpacity: Float, paint: Int, opacity: Float, light: Float,
        ): Int
        @JvmStatic private external fun nativeCritter(
            fx: Long, ears: IntArray?, earMeta: FloatArray?, mane: Int, maneMeta: FloatArray?, bounce: Float, flick: Boolean,
        )
        @JvmStatic private external fun nativeFruit(fx: Long, textures: IntArray, meta: FloatArray?, pictures: FloatArray?)
        @JvmStatic private external fun nativeSkin(fx: Long): Float

        @JvmStatic private external fun nativeDim(fx: Long): Float
        @JvmStatic private external fun nativeLookMs(fx: Long): Double
        @JvmStatic private external fun nativeStartAgain(fx: Long, time: Double)
        @JvmStatic private external fun nativeHeld(fx: Long, gap: Double): Int
        @JvmStatic private external fun nativeSeen(fx: Long, time: Double): Boolean
        @JvmStatic private external fun nativeReleaseGl(fx: Long)
    }
}
