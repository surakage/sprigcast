package com.slothbloom.sprigcast_companion

import android.graphics.Bitmap
import android.graphics.SurfaceTexture
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.EGLContext
import android.opengl.EGLDisplay
import android.opengl.EGLExt
import android.opengl.EGLSurface
import android.opengl.GLES11Ext
import android.opengl.GLES20
import android.opengl.GLUtils
import android.os.Handler
import android.os.HandlerThread
import android.view.Surface
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.max
import kotlin.math.min

/**
 * Go Live On Phone's picture: the screen and/or the camera (external OES textures) drawn into the encoder's input
 * surface, and into the app's preview. One GL thread, one shader, no copies through the CPU.
 *
 * - Camera: the camera fills the picture (cropped to its shape), turned upright, the front camera un-mirrored.
 * - Screen: the screen (a VirtualDisplay the encoder's size) fills the picture.
 * - Both (Android only, user 2026-12-10 "if possible and lightweight"): the screen, with the camera as a round face
 *   bubble with a white rim that the streamer drags. Still one encode: the bubble is one more small draw.
 *
 * A picture is drawn when either input has a new frame, at most [fps] times a second.
 */
class LiveGl(private val width: Int, private val height: Int, private val fps: Int) {
    /** Pictures a second drawn now: [fps], or fewer while the phone is warm (PhoneLive.lighter). Fewer pictures cool
     *  the phone more than a smaller one does, and viewers notice them less than a softer picture. */
    @Volatile var drawFps = fps

    private val thread = HandlerThread("SprigCastLiveGl").apply { start() }
    private val handler = Handler(thread.looper)
    private var display: EGLDisplay = EGL14.EGL_NO_DISPLAY
    private var context: EGLContext = EGL14.EGL_NO_CONTEXT
    private var config: EGLConfig? = null
    private var still: EGLSurface = EGL14.EGL_NO_SURFACE
    private var encoder: EGLSurface = EGL14.EGL_NO_SURFACE
    private var preview: EGLSurface = EGL14.EGL_NO_SURFACE
    private var previewWidth = 0
    private var previewHeight = 0
    private var face: EGLSurface = EGL14.EGL_NO_SURFACE

    /** Dead zones (user 2026-12-18): the phone's own copy, the real picture while the stream shows the card. */
    private var keep: EGLSurface = EGL14.EGL_NO_SURFACE
    private var keepWidth = 0
    private var keepHeight = 0

    /** The copy shows the stream's card too (the streamer's own pause or lock: privacy wins over the copy). */
    @Volatile var keepPrivate = false
    private var faceWidth = 0
    private var faceHeight = 0
    private var program = 0
    @Volatile private var released = false
    private var lastDrawNs = 0L

    /** When the next picture is due: paced on a clock, not on the gap since the last one, so 30 fps in makes 24 out
     *  (S25 log 2026-12-17: "24 fps" warm came out 16-19, as every camera frame 33 ms after a kept one was skipped). */
    private var nextDrawNs = 0L

    private class Input(val texture: Int, val st: SurfaceTexture, val surface: Surface) {
        val matrix = FloatArray(16)
        var fresh = false
        var behindCard = false // its newest picture was taken while the stream showed the card
        var w = 0
        var h = 0
    }

    private var screen: Input? = null
    private var camera: Input? = null

    /** Two Cameras (user 2026-12-11): the other camera, drawn as the bubble over [camera]'s full picture. */
    private var second: Input? = null
    @Volatile var secondMirror = true
    @Volatile var secondSensorSideways = true

    /** Camera: quarter turns (degrees) that stand the picture up, and un-mirror (front camera). */
    @Volatile var cameraTurn = 0
    @Volatile var cameraMirror = false

    /** The camera's sensor sits sideways (90 or 270 degrees): its pictures stand tall in the phone's natural hold. */
    @Volatile var cameraSensorSideways = true

    /** The bubble's centre (0..1 of the picture) and size (share of the picture's short side); shown or hidden. */
    @Volatile var bubbleX = 0.18f // top-left under the LIVE chips (Petal golbothlive); the app snaps it to corners
    @Volatile var bubbleY = 0.17f
    @Volatile var bubbleSize = 0.30f
    @Volatile var bubbleOn = true

    /** Whether the stream's picture gets the bubble drawn in (FaceBubble: not when its circle is captured already). */
    @Volatile var bubbleInStream: () -> Boolean = { true }

    /** Privacy: the stream gets the Stand By card ([standBy]), or a plain Night Canopy picture before one is set. */
    @Volatile var paused = false

    /** Below 1: the stream is drawn this much smaller, then filled into the encoder (PhoneLive's network rungs:
     *  480p or 360p looks inside the same 720p stream, so nothing downstream sees a size change). */
    @Volatile var streamScale = 1f
    private var smallFbo = 0
    private var smallTex = 0
    private var smallW = 0
    private var smallH = 0
    private var blitProgram = 0

    /** Go Live's Face tab: beauty looks and face paint, drawn on the camera's picture (FaceFx). */
    val faces = FaceFx()

    /** The camera's picture with the face drawn on it, upright (0: none; the camera itself is drawn). */
    private var faceTex = 0
    /** A face filter is being drawn on the camera right now (the live minute's log line counts its seconds). */
    val faceRunning: Boolean get() = faceTex != 0
    private var faceTexW = 0
    private var faceTexH = 0
    private var behindNs = 0L // how far back the shown picture is while a face look holds pictures (FaceFx)
    private var sentNs = 0L // the last picture's time: the encoders only take times that go up
    private var keptNs = 0L
    private var wasPrivate = false // the dead zone copy had the card too at the last picture drawn

    /** The stream shows the card, and keeps it after a pause until the camera's first new picture (never one taken
     *  while paused, nor a dark picture while the camera opens again). A shared screen doesn't wait: a still one may
     *  send nothing new for minutes. */
    private var cardUp = false
    private var cardOffNs = 0L // when the pause ended, as first drawn

    /** The Stand By card (a still 2D texture, drawn into the stream while paused; 0 = none yet). */
    private var card = 0
    private var cardWidth = 0
    private var cardHeight = 0
    private var cardProgram = 0

    /** Set the Stand By card picture (uploaded once; pausing then costs one small draw a frame). */
    fun standBy(bitmap: Bitmap) = sync {
        if (released) return@sync
        EGL14.eglMakeCurrent(display, still, still, context)
        if (card == 0) {
            val ids = IntArray(1)
            GLES20.glGenTextures(1, ids, 0)
            card = ids[0]
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, card)
            for ((k, v) in listOf(
                GLES20.GL_TEXTURE_MIN_FILTER to GLES20.GL_LINEAR, GLES20.GL_TEXTURE_MAG_FILTER to GLES20.GL_LINEAR,
                GLES20.GL_TEXTURE_WRAP_S to GLES20.GL_CLAMP_TO_EDGE, GLES20.GL_TEXTURE_WRAP_T to GLES20.GL_CLAMP_TO_EDGE,
            )) GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, k, v)
        }
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, card)
        GLUtils.texImage2D(GLES20.GL_TEXTURE_2D, 0, bitmap, 0)
        cardWidth = bitmap.width
        cardHeight = bitmap.height
    }

    /** The card, as big as fits (the rest stays Night Canopy). */
    private fun drawCard(w: Int, h: Int) {
        if (card == 0 || cardWidth == 0) return
        val have = cardWidth.toFloat() / max(cardHeight, 1)
        val want = w.toFloat() / h
        val fw = if (have > want) 1f else have / want
        val fh = if (have > want) want / have else 1f
        val x0 = (1 - fw) / 2
        val y0 = (1 - fh) / 2
        GLES20.glUseProgram(cardProgram)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, card)
        val quad = floats(
            x0 * 2 - 1, 1 - (y0 + fh) * 2, (x0 + fw) * 2 - 1, 1 - (y0 + fh) * 2,
            x0 * 2 - 1, 1 - y0 * 2, (x0 + fw) * 2 - 1, 1 - y0 * 2,
        )
        val pos = GLES20.glGetAttribLocation(cardProgram, "aPos")
        val uv = GLES20.glGetAttribLocation(cardProgram, "aUv")
        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0) // vertices from the app's memory (FaceFx)
        GLES20.glEnableVertexAttribArray(pos)
        GLES20.glVertexAttribPointer(pos, 2, GLES20.GL_FLOAT, false, 0, quad)
        GLES20.glEnableVertexAttribArray(uv)
        GLES20.glVertexAttribPointer(uv, 2, GLES20.GL_FLOAT, false, 0, UV)
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
    }

    /** Frames drawn into the encoder (for the live screen's numbers). */
    @Volatile var frames = 0L

    init {
        sync { setUp() }
    }

    /** A surface the screen's VirtualDisplay draws into (the encoder's size). */
    fun screenSurface(): Surface {
        var s: Surface? = null
        sync {
            val i = input(width, height)
            screen = i
            s = i.surface
        }
        return s!!
    }

    /** The screen's VirtualDisplay changed size (it follows the shared app's or screen's shape). */
    fun screenSize(w: Int, h: Int) = sync {
        screen?.let {
            it.st.setDefaultBufferSize(w, h)
            it.w = w
            it.h = h
        }
    }

    /** A surface the camera draws into, at the camera's size. */
    fun cameraSurface(w: Int, h: Int): Surface {
        var s: Surface? = null
        sync {
            camera?.let { old -> old.st.release(); old.surface.release() }
            val i = input(w, h)
            camera = i
            s = i.surface
        }
        return s!!
    }

    /** A surface the second camera (Two Cameras' bubble) draws into, at its size. */
    fun secondSurface(w: Int, h: Int): Surface {
        var s: Surface? = null
        sync {
            second?.let { old -> old.st.release(); old.surface.release() }
            val i = input(w, h)
            second = i
            s = i.surface
        }
        return s!!
    }

    private fun input(w: Int, h: Int): Input {
        val ids = IntArray(1)
        GLES20.glGenTextures(1, ids, 0)
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, ids[0])
        for ((k, v) in listOf(
            GLES20.GL_TEXTURE_MIN_FILTER to GLES20.GL_LINEAR, GLES20.GL_TEXTURE_MAG_FILTER to GLES20.GL_LINEAR,
            GLES20.GL_TEXTURE_WRAP_S to GLES20.GL_CLAMP_TO_EDGE, GLES20.GL_TEXTURE_WRAP_T to GLES20.GL_CLAMP_TO_EDGE,
        )) GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, k, v)
        val st = SurfaceTexture(ids[0]).apply { setDefaultBufferSize(w, h) }
        val i = Input(ids[0], st, Surface(st))
        i.w = w
        i.h = h
        st.setOnFrameAvailableListener({ frame(i) }, handler)
        return i
    }

    fun encoder(surface: Surface?) = sync(quietWhenStopping = surface == null) {
        if (encoder != EGL14.EGL_NO_SURFACE) {
            EGL14.eglMakeCurrent(display, still, still, context)
            EGL14.eglDestroySurface(display, encoder)
            encoder = EGL14.EGL_NO_SURFACE
        }
        if (surface != null) {
            encoder = window(surface)
            handler.removeCallbacks(keepUp)
            handler.postDelayed(keepUp, 1000L / fps)
        }
    }

    fun preview(surface: Surface?, w: Int, h: Int) = sync {
        if (preview != EGL14.EGL_NO_SURFACE) {
            EGL14.eglMakeCurrent(display, still, still, context)
            EGL14.eglDestroySurface(display, preview)
            preview = EGL14.EGL_NO_SURFACE
        }
        if (surface != null && surface.isValid) {
            preview = window(surface)
            previewWidth = w
            previewHeight = h
        }
    }

    /** The dead zone copy's encoder surface (null ends it). */
    fun keep(surface: Surface?, w: Int, h: Int) = sync(quietWhenStopping = surface == null) {
        if (keep != EGL14.EGL_NO_SURFACE) {
            EGL14.eglMakeCurrent(display, still, still, context)
            EGL14.eglDestroySurface(display, keep)
            keep = EGL14.EGL_NO_SURFACE
        }
        if (surface != null && surface.isValid) {
            keep = window(surface)
            keepWidth = w
            keepHeight = h
        }
    }

    /** FaceBubble's floating circle: the camera alone, drawn into it each picture. */
    fun face(surface: Surface?, w: Int, h: Int) = sync {
        if (face != EGL14.EGL_NO_SURFACE) {
            EGL14.eglMakeCurrent(display, still, still, context)
            EGL14.eglDestroySurface(display, face)
            face = EGL14.EGL_NO_SURFACE
        }
        if (surface != null && surface.isValid) {
            face = window(surface)
            faceWidth = w
            faceHeight = h
        }
    }

    fun release() {
        if (released) return
        sync(quietWhenStopping = true) {
            released = true
            try {
                EGL14.eglMakeCurrent(display, still, still, context)
                faces.release()
            } catch (e: Exception) {
                AppLog.w(TAG, "face drawing not let go: $e")
            }
            EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
            for (s in listOf(encoder, preview, face, keep, still)) if (s != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(display, s)
            for (i in listOfNotNull(screen, camera, second)) {
                i.st.setOnFrameAvailableListener(null)
                i.surface.release()
                i.st.release()
            }
            screen = null
            camera = null
            second = null
            EGL14.eglDestroyContext(display, context)
            EGL14.eglTerminate(display)
        }
        thread.quitSafely()
    }

    private fun frame(i: Input) {
        if (released) return
        try {
            EGL14.eglMakeCurrent(display, still, still, context)
            i.st.updateTexImage()
            i.st.getTransformMatrix(i.matrix)
            i.fresh = true
            val now = System.nanoTime()
            if (!paused) {
                i.behindCard = false
                if (i === camera && cardUp) {
                    cardUp = false
                    faces.forgetHeld()
                    faceTex = 0
                    nextDrawNs = now // this one is drawn, whatever the pace says
                    AppLog.i(TAG, "live: the camera's first new picture after the card, ${if (cardOffNs == 0L) 0 else (now - cardOffNs) / 1_000_000} ms after the pause ended")
                }
            }
            val gap = 1_000_000_000L / drawFps
            if (now < nextDrawNs - gap / 4) return // at most drawFps pictures a second
            nextDrawNs = if (now - nextDrawNs > gap) now + gap else nextDrawNs + gap // late: start the clock again
            lastDrawNs = now
            val hidden = keep != EGL14.EGL_NO_SURFACE && keepPrivate
            if (wasPrivate && !hidden) { // the copy gets nothing taken while it was hidden either
                faces.forgetHeld()
                faceTex = 0
            }
            wasPrivate = hidden
            faceFrame(i, now)
            toEncoder(now - behindNs)
            if (keep != EGL14.EGL_NO_SURFACE && now - behindNs > keptNs) {
                keptNs = now - behindNs
                drawAll(keep, keepWidth, keepHeight, stream = keepPrivate)
                EGLExt.eglPresentationTimeANDROID(display, keep, keptNs)
                if (!EGL14.eglSwapBuffers(display, keep)) {
                    EGL14.eglMakeCurrent(display, still, still, context)
                    EGL14.eglDestroySurface(display, keep)
                    keep = EGL14.EGL_NO_SURFACE
                }
            }
            if (preview != EGL14.EGL_NO_SURFACE) {
                // the phone's own view keeps the camera while paused (only the stream gets the plain picture)
                drawAll(preview, previewWidth, previewHeight, stream = false)
                if (!EGL14.eglSwapBuffers(display, preview)) {
                    EGL14.eglMakeCurrent(display, still, still, context)
                    EGL14.eglDestroySurface(display, preview)
                    preview = EGL14.EGL_NO_SURFACE
                }
            }
            val c = camera
            if (face != EGL14.EGL_NO_SURFACE && c != null && c.fresh) {
                EGL14.eglMakeCurrent(display, face, face, context)
                GLES20.glViewport(0, 0, faceWidth, faceHeight)
                GLES20.glClearColor(0f, 0f, 0f, 1f)
                GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
                draw(c, 0f, 0f, 1f, 1f, faceWidth, faceHeight, cameraTurn, cameraMirror, circle = false, natural = cameraSensorSideways)
                if (!EGL14.eglSwapBuffers(display, face)) {
                    EGL14.eglMakeCurrent(display, still, still, context)
                    EGL14.eglDestroySurface(display, face)
                    face = EGL14.EGL_NO_SURFACE
                }
            }
        } catch (e: Exception) {
            AppLog.w(TAG, "draw failed: $e")
        }
    }

    /** The face on the camera's new picture (Camera only: the Screen's bubble keeps the camera as it is). */
    private fun faceFrame(i: Input, now: Long) {
        val c = camera
        if (c == null || !c.fresh || screen != null || !faces.wanted) {
            faceTex = 0
            behindNs = 0L
            faces.off()
            return
        }
        if (i !== c && faceTex != 0) return // (a picture from the other camera: the face drawn last still stands)
        val sideways = (cameraTurn % 180 != 0) != cameraSensorSideways
        val (fw, fh) = faces.sizeFor(if (sideways) c.h else c.w, if (sideways) c.w else c.h, max(width, height))
        EGL14.eglMakeCurrent(display, still, still, context)
        val source = System.identityHashCode(c) * 8 + cameraTurn / 90 * 2 + (if (cameraMirror) 1 else 0)
        faceTex = faces.frame(fw, fh, source, now) {
            GLES20.glClearColor(0f, 0f, 0f, 1f)
            GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
            draw(c, 0f, 0f, 1f, 1f, fw, fh, cameraTurn, cameraMirror, circle = false, natural = cameraSensorSideways, topFirst = true)
        }
        behindNs = if (faceTex != 0) now - faces.shownNs else 0L
        faceTexW = fw
        faceTexH = fh
    }

    /** The face texture (its first row the picture's top) into the rectangle (x0,y0)-(x1,y1), top-left origin. */
    private fun drawFaceTex(x0: Float, y0: Float, x1: Float, y1: Float) {
        GLES20.glUseProgram(cardProgram)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, faceTex)
        val quad = floats(x0 * 2 - 1, 1 - y1 * 2, x1 * 2 - 1, 1 - y1 * 2, x0 * 2 - 1, 1 - y0 * 2, x1 * 2 - 1, 1 - y0 * 2)
        val pos = GLES20.glGetAttribLocation(cardProgram, "aPos")
        val uv = GLES20.glGetAttribLocation(cardProgram, "aUv")
        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0) // vertices from the app's memory (FaceFx)
        GLES20.glEnableVertexAttribArray(pos)
        GLES20.glVertexAttribPointer(pos, 2, GLES20.GL_FLOAT, false, 0, quad)
        GLES20.glEnableVertexAttribArray(uv)
        GLES20.glVertexAttribPointer(uv, 2, GLES20.GL_FLOAT, false, 0, UV)
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
    }

    /**
     * The picture to the encoder with its own time, [at]: a face look shows one from a moment before (FaceFx), and its
     * time goes with it, so the sound stays in step. Not sent if that time was sent already (the first pictures after a
     * look goes on, while they're being held).
     */
    private fun toEncoder(at: Long) {
        if (encoder == EGL14.EGL_NO_SURFACE || at <= sentNs) return
        sentNs = at
        val scale = streamScale
        if (scale < 0.99f) drawSmall(scale) else drawAll(encoder, width, height)
        EGLExt.eglPresentationTimeANDROID(display, encoder, at)
        EGL14.eglSwapBuffers(display, encoder)
        frames++
    }

    /**
     * A still screen gives no new frames (the VirtualDisplay only draws on change), so the stream got almost nothing
     * (S26 2026-12-11: Screen streams averaged 0.03-1.2 Mbps, viewers saw it stall). Past two frame times with no new
     * picture (3/4 of a frame past due), the last one goes to the encoder again, so the stream keeps a steady frame rate.
     */
    private val keepUp = object : Runnable {
        override fun run() {
            if (released) return
            val now = System.nanoTime()
            val gap = 1_000_000_000L / drawFps
            // sent even before the first screen frame (a dark picture), so the place never sees a silent link.
            // (A face look holds pictures: they come first, so a repeat waits that much longer, or those would be late.)
            // On the same clock as new pictures, three quarters of a frame time late (log 2026-12-17: a paused camera that
            // Android took away sent 9-10 fps, as each repeat waited two frame times; now it keeps the aim)
            if (encoder != EGL14.EGL_NO_SURFACE && now >= nextDrawNs + gap * 3 / 4 + behindNs) {
                try {
                    EGL14.eglMakeCurrent(display, still, still, context)
                    lastDrawNs = now
                    nextDrawNs = if (now - nextDrawNs > gap * 3 + behindNs) now + gap else nextDrawNs + gap
                    toEncoder(now - behindNs)
                } catch (e: Exception) {
                    AppLog.w(TAG, "still picture not sent: $e")
                }
            }
            // postDelayed takes milliseconds: gap is nanoseconds, so this ran once and then waited ~9 hours (S26
            // 2026-12-12: 0 fps for 17 min once another app took the camera, Stand By card included)
            // The next look is when a repeat would be due, not every quarter frame: while pictures come by themselves
            // that is about one wake a frame instead of four, for as long as the stream runs
            val due = if (encoder == EGL14.EGL_NO_SURFACE) gap else nextDrawNs + gap * 3 / 4 + behindNs - System.nanoTime()
            handler.postDelayed(this, (due / 1_000_000L + 1).coerceIn(1L, max(1L, gap / 1_000_000L)))
        }
    }

    /** The stream drawn at [scale] into a small picture, then stretched over the whole encoder surface. */
    private fun drawSmall(scale: Float) {
        val sw = max(2, (width * scale).toInt() and 1.inv())
        val sh = max(2, (height * scale).toInt() and 1.inv())
        EGL14.eglMakeCurrent(display, encoder, encoder, context)
        if (smallFbo == 0 || smallW != sw || smallH != sh) {
            if (smallFbo != 0) {
                GLES20.glDeleteFramebuffers(1, intArrayOf(smallFbo), 0)
                GLES20.glDeleteTextures(1, intArrayOf(smallTex), 0)
            }
            val ids = IntArray(1)
            GLES20.glGenTextures(1, ids, 0)
            smallTex = ids[0]
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, smallTex)
            GLES20.glTexImage2D(GLES20.GL_TEXTURE_2D, 0, GLES20.GL_RGBA, sw, sh, 0, GLES20.GL_RGBA, GLES20.GL_UNSIGNED_BYTE, null)
            for ((k, v) in listOf(
                GLES20.GL_TEXTURE_MIN_FILTER to GLES20.GL_LINEAR, GLES20.GL_TEXTURE_MAG_FILTER to GLES20.GL_LINEAR,
                GLES20.GL_TEXTURE_WRAP_S to GLES20.GL_CLAMP_TO_EDGE, GLES20.GL_TEXTURE_WRAP_T to GLES20.GL_CLAMP_TO_EDGE,
            )) GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, k, v)
            GLES20.glGenFramebuffers(1, ids, 0)
            smallFbo = ids[0]
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, smallFbo)
            GLES20.glFramebufferTexture2D(GLES20.GL_FRAMEBUFFER, GLES20.GL_COLOR_ATTACHMENT0, GLES20.GL_TEXTURE_2D, smallTex, 0)
            smallW = sw
            smallH = sh
            if (blitProgram == 0) blitProgram = program(BLIT_VERTEX, CARD_FRAGMENT)
        }
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, smallFbo)
        drawAll(encoder, sw, sh, framebuffer = smallFbo)
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
        GLES20.glDisable(GLES20.GL_BLEND)
        GLES20.glDisable(GLES20.GL_SCISSOR_TEST)
        GLES20.glViewport(0, 0, width, height)
        GLES20.glUseProgram(blitProgram)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, smallTex)
        val pos = GLES20.glGetAttribLocation(blitProgram, "aPos")
        val uv = GLES20.glGetAttribLocation(blitProgram, "aUv")
        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0) // vertices from the app's memory (FaceFx)
        GLES20.glEnableVertexAttribArray(pos)
        GLES20.glVertexAttribPointer(pos, 2, GLES20.GL_FLOAT, false, 0, FULL)
        GLES20.glEnableVertexAttribArray(uv)
        GLES20.glVertexAttribPointer(uv, 2, GLES20.GL_FLOAT, false, 0, UV)
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
    }

    private fun drawAll(surface: EGLSurface, w: Int, h: Int, stream: Boolean = true, framebuffer: Int = 0) {
        EGL14.eglMakeCurrent(display, surface, surface, context)
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, framebuffer)
        GLES20.glViewport(0, 0, w, h)
        GLES20.glClearColor(0.039f, 0.055f, 0.047f, 1f) // Night Canopy #0A0E0C
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
        val s = screen
        val c = camera
        if (stream && paused) {
            cardUp = true
            cardOffNs = 0L
            c?.behindCard = true
            second?.behindCard = true
            drawCard(w, h)
            return
        }
        if (stream && cardUp && s == null) {
            if (cardOffNs == 0L) cardOffNs = System.nanoTime()
            drawCard(w, h)
            return
        }
        if (s != null) {
            // the screen keeps its own shape, as big as fits (a tall app in a wide stream gets dark sides)
            val have = s.w.toFloat() / max(s.h, 1)
            val want = w.toFloat() / h
            val fw = if (have > want) 1f else have / want
            val fh = if (have > want) want / have else 1f
            val sx0 = (1 - fw) / 2
            val sy0 = (1 - fh) / 2
            // user 2026-12-10 "soft blur on the empty spaces": the bars show a blurred, filled copy of the screen.
            // Drawn only inside the bars (scissor), so it costs only those pixels.
            blurredBars(s, fw, fh, w, h, turn = 0, mirror = false, natural = false)
            draw(s, sx0, sy0, sx0 + fw, sy0 + fh, w, h, turn = 0, mirror = false, circle = false, natural = false)
            if (c != null && bubbleOn && c.fresh && !(stream && c.behindCard) && bubbleInStream()) {
                // the bubble sits on the shared picture (its spot and size follow the screen, not the stream's bars)
                val side = bubbleSize * min(fw * w, fh * h)
                val bw = side / w
                val bh = side / h
                val x0 = (sx0 + bubbleX * fw - bw / 2).coerceIn(sx0, sx0 + fw - bw)
                val y0 = (sy0 + bubbleY * fh - bh / 2).coerceIn(sy0, sy0 + fh - bh)
                draw(c, x0, y0, x0 + bw, y0 + bh, w, h, cameraTurn, cameraMirror, circle = true, natural = cameraSensorSideways)
            }
        } else if (c != null && c.fresh) {
            // Camera (user 2026-12-10): the same landscape box as Screen; the camera's own shape fits inside it
            // whichever way the phone is held, with soft blurred sides, so the whole picture is always on stream
            val sideways = (cameraTurn % 180 != 0) != cameraSensorSideways
            val have = (if (sideways) c.h else c.w).toFloat() / max(if (sideways) c.w else c.h, 1)
            val want = w.toFloat() / h
            val fw = if (have > want) 1f else have / want
            val fh = if (have > want) want / have else 1f
            blurredBars(c, fw, fh, w, h, cameraTurn, cameraMirror, cameraSensorSideways)
            val x0 = (1 - fw) / 2
            val y0 = (1 - fh) / 2
            if (faceTex != 0) drawFaceTex(x0, y0, x0 + fw, y0 + fh)
            else draw(c, x0, y0, x0 + fw, y0 + fh, w, h, cameraTurn, cameraMirror, circle = false, natural = cameraSensorSideways)
            val b = second
            if (b != null && bubbleOn && b.fresh && !(stream && b.behindCard)) {
                // Two Cameras: the other camera in the round bubble, placed on the main camera's picture
                val side = bubbleSize * min(fw * w, fh * h)
                val bw = side / w
                val bh = side / h
                val bx = (x0 + bubbleX * fw - bw / 2).coerceIn(x0, x0 + fw - bw)
                val by = (y0 + bubbleY * fh - bh / 2).coerceIn(y0, y0 + fh - bh)
                draw(b, bx, by, bx + bw, by + bh, w, h, cameraTurn, secondMirror, circle = true, natural = secondSensorSideways)
            }
        }
    }

    /** The empty sides around a fitted picture: a blurred, darker, filled copy of it (only those pixels drawn). */
    private fun blurredBars(i: Input, fw: Float, fh: Float, w: Int, h: Int, turn: Int, mirror: Boolean, natural: Boolean) {
        if (fw >= 0.995f && fh >= 0.995f) return
        GLES20.glEnable(GLES20.GL_SCISSOR_TEST)
        val bars = if (fw < 1f) {
            val bw = ((w - fw * w) / 2).toInt() + 1
            listOf(intArrayOf(0, 0, bw, h), intArrayOf(w - bw, 0, bw, h))
        } else {
            val bh = ((h - fh * h) / 2).toInt() + 1
            listOf(intArrayOf(0, 0, w, bh), intArrayOf(0, h - bh, w, bh))
        }
        for (b in bars) {
            GLES20.glScissor(b[0], b[1], b[2], b[3])
            draw(i, 0f, 0f, 1f, 1f, w, h, turn, mirror, circle = false, natural = natural, blur = 0.04f)
        }
        GLES20.glDisable(GLES20.GL_SCISSOR_TEST)
    }

    /**
     * Draws [i] into the rectangle (x0,y0)-(x1,y1) (0..1, top-left origin), cropped to fill it, turned [turn] degrees
     * and un-mirrored when [mirror]; [circle] masks it round with a white rim. [natural]: the texture's own transform
     * already stands the buffer up (a sideways camera sensor), so its shape is the buffer's turned.
     */
    private fun draw(
        i: Input, x0: Float, y0: Float, x1: Float, y1: Float, w: Int, h: Int, turn: Int, mirror: Boolean, circle: Boolean,
        natural: Boolean, blur: Float = 0f, topFirst: Boolean = false,
    ) {
        // the input's upright shape, and how much of it to keep so it fills the rectangle (centre crop)
        val sideways = (turn % 180 != 0) != natural
        val iw = (if (sideways) i.h else i.w).toFloat()
        val ih = (if (sideways) i.w else i.h).toFloat()
        val rw = (x1 - x0) * w
        val rh = (y1 - y0) * h
        val want = rw / rh
        val have = iw / max(ih, 1f)
        val cropX = if (have > want) want / have else 1f
        val cropY = if (have > want) 1f else have / want
        GLES20.glUseProgram(program)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, i.texture)
        GLES20.glUniformMatrix4fv(loc("uTex"), 1, false, i.matrix, 0)
        // the picture turns by +turn (like CameraGl turning its quad), so the sampling turns the other way
        val rad = Math.toRadians(-turn.toDouble())
        val cs = Math.cos(rad).toFloat()
        val sn = Math.sin(rad).toFloat()
        GLES20.glUniformMatrix2fv(loc("uRot"), 1, false, floatArrayOf(cs, sn, -sn, cs), 0)
        GLES20.glUniform2f(loc("uCrop"), cropX, cropY)
        GLES20.glUniform1f(loc("uMirror"), if (mirror) -1f else 1f)
        GLES20.glUniform1f(loc("uCircle"), if (circle) 1f else 0f)
        GLES20.glUniform1f(loc("uBlur"), blur)
        GLES20.glUniform1f(loc("uRim"), if (circle) 3f / max(rw, 1f) else 0f) // a 3 px white rim
        // NDC: y up; our rectangle has y down. topFirst (FaceFx's textures): the picture's top in the first row
        val quad = if (topFirst) floats(
            x0 * 2 - 1, y1 * 2 - 1, x1 * 2 - 1, y1 * 2 - 1,
            x0 * 2 - 1, y0 * 2 - 1, x1 * 2 - 1, y0 * 2 - 1,
        ) else floats(
            x0 * 2 - 1, 1 - y1 * 2, x1 * 2 - 1, 1 - y1 * 2,
            x0 * 2 - 1, 1 - y0 * 2, x1 * 2 - 1, 1 - y0 * 2,
        )
        val pos = GLES20.glGetAttribLocation(program, "aPos")
        val uv = GLES20.glGetAttribLocation(program, "aUv")
        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0) // vertices from the app's memory (FaceFx)
        GLES20.glEnableVertexAttribArray(pos)
        GLES20.glVertexAttribPointer(pos, 2, GLES20.GL_FLOAT, false, 0, quad)
        GLES20.glEnableVertexAttribArray(uv)
        GLES20.glVertexAttribPointer(uv, 2, GLES20.GL_FLOAT, false, 0, UV)
        if (circle) {
            GLES20.glEnable(GLES20.GL_BLEND)
            GLES20.glBlendFunc(GLES20.GL_SRC_ALPHA, GLES20.GL_ONE_MINUS_SRC_ALPHA)
        }
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
        if (circle) GLES20.glDisable(GLES20.GL_BLEND)
    }

    private fun loc(name: String) = GLES20.glGetUniformLocation(program, name)

    private fun setUp() {
        display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
        val version = IntArray(2)
        check(EGL14.eglInitialize(display, version, 0, version, 1)) { "no EGL" }
        // OpenGL ES 3 where the phone has it (the Face tab's shaders need it), else 2 as before
        fun pick(renderable: Int): EGLConfig? {
            val attributes = intArrayOf(
                EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8, EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8,
                EGL14.EGL_RENDERABLE_TYPE, renderable,
                EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT or EGL14.EGL_PBUFFER_BIT,
                EGL_RECORDABLE_ANDROID, 1,
                EGL14.EGL_NONE,
            )
            val configs = arrayOfNulls<EGLConfig>(1)
            val count = IntArray(1)
            return if (EGL14.eglChooseConfig(display, attributes, 0, configs, 0, 1, count, 0) && count[0] > 0) configs[0] else null
        }
        val three = pick(EGL_OPENGL_ES3_BIT)
        if (three != null) {
            config = three
            context = EGL14.eglCreateContext(display, three, EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 3, EGL14.EGL_NONE), 0)
        }
        FaceFx.es3 = context != EGL14.EGL_NO_CONTEXT
        if (context == EGL14.EGL_NO_CONTEXT) {
            config = checkNotNull(pick(EGL14.EGL_OPENGL_ES2_BIT)) { "no EGL config" }
            context = EGL14.eglCreateContext(display, config, EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE), 0)
        }
        still = EGL14.eglCreatePbufferSurface(display, config, intArrayOf(EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE), 0)
        EGL14.eglMakeCurrent(display, still, still, context)
        program = program(VERTEX, FRAGMENT)
        cardProgram = program(CARD_VERTEX, CARD_FRAGMENT)
    }

    private fun window(surface: Surface): EGLSurface =
        EGL14.eglCreateWindowSurface(display, config, surface, intArrayOf(EGL14.EGL_NONE), 0)

    private fun program(vertex: String, fragment: String): Int {
        fun shader(type: Int, source: String): Int = GLES20.glCreateShader(type).also {
            GLES20.glShaderSource(it, source)
            GLES20.glCompileShader(it)
            val ok = IntArray(1)
            GLES20.glGetShaderiv(it, GLES20.GL_COMPILE_STATUS, ok, 0)
            if (ok[0] == 0) AppLog.w(TAG, "shader: ${GLES20.glGetShaderInfoLog(it)}")
        }
        return GLES20.glCreateProgram().also {
            GLES20.glAttachShader(it, shader(GLES20.GL_VERTEX_SHADER, vertex))
            GLES20.glAttachShader(it, shader(GLES20.GL_FRAGMENT_SHADER, fragment))
            GLES20.glLinkProgram(it)
        }
    }

    /**
     * Runs [block] on the GL thread and waits (3 s at most). [quietWhenStopping]: at stream stop a stuck GL thread
     * (e.g. a swap into an encoder that already stopped) must not crash the app (build 230 closed after Hold to End,
     * "drawing didn't answer"): log it, mark released and let the thread go.
     */
    private fun sync(quietWhenStopping: Boolean = false, block: () -> Unit) {
        if (Thread.currentThread() === thread) {
            block()
            return
        }
        val done = CountDownLatch(1)
        var error: Throwable? = null
        handler.post {
            try {
                block()
            } catch (e: Throwable) {
                error = e
            } finally {
                done.countDown()
            }
        }
        if (!done.await(3, TimeUnit.SECONDS)) {
            if (!quietWhenStopping) {
                // never crash the app over it (S25 2026-12-11 closed on coming back during Both); the GL thread
                // carries on with the job when it frees up
                AppLog.w(TAG, "drawing didn't answer within 3 s; carrying on")
                return
            }
            AppLog.w(TAG, "drawing didn't answer within 3 s while stopping; letting it go")
            released = true
            thread.quitSafely()
            return
        }
        error?.let { throw it }
    }

    companion object {
        private const val TAG = "LiveGl"
        private const val EGL_RECORDABLE_ANDROID = 0x3142
        private const val EGL_OPENGL_ES3_BIT = 0x40 // EGL_OPENGL_ES3_BIT_KHR
        private val UV = floats(0f, 0f, 1f, 0f, 0f, 1f, 1f, 1f)
        private val FULL = floats(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f)

        // the small stream picture: drawn the right way up into the texture, so read it straight (no flip)
        private const val BLIT_VERTEX = """
            attribute vec4 aPos;
            attribute vec2 aUv;
            varying vec2 vUv;
            void main() {
                gl_Position = aPos;
                vUv = aUv;
            }
        """

        // the Stand By card: a plain 2D picture (a bitmap's first row is the texture's top: flip v)
        private const val CARD_VERTEX = """
            attribute vec4 aPos;
            attribute vec2 aUv;
            varying vec2 vUv;
            void main() {
                gl_Position = aPos;
                vUv = vec2(aUv.x, 1.0 - aUv.y);
            }
        """

        private const val CARD_FRAGMENT = """
            precision mediump float;
            varying vec2 vUv;
            uniform sampler2D uSampler;
            void main() {
                gl_FragColor = vec4(texture2D(uSampler, vUv).rgb, 1.0);
            }
        """

        // aUv: 0..1 over the rectangle, (0,0) bottom-left. Crop around the centre, turn upright, then the
        // SurfaceTexture's own transform.
        private const val VERTEX = """
            attribute vec4 aPos;
            attribute vec2 aUv;
            uniform mat4 uTex;
            uniform mat2 uRot;
            uniform vec2 uCrop;
            uniform float uMirror;
            varying vec2 vUv;
            varying vec2 vLocal;
            void main() {
                gl_Position = aPos;
                vLocal = aUv;
                vec2 c = (aUv - 0.5) * uCrop;
                // Mirror first, then turn: mirroring after the turn spun the
                // front camera the wrong way (upside down when sideways).
                vec2 m = vec2(c.x * uMirror, c.y);
                vec2 t = uRot * m + 0.5;
                vUv = (uTex * vec4(t, 0.0, 1.0)).xy;
            }
        """

        private const val FRAGMENT = """
            #extension GL_OES_EGL_image_external : require
            precision mediump float;
            varying vec2 vUv;
            varying vec2 vLocal;
            uniform samplerExternalOES uSampler;
            uniform float uCircle;
            uniform float uRim;
            uniform float uBlur;
            void main() {
                if (uBlur > 0.0) {
                    // the soft blurred sides: 17 taps on two rings, a little darker so the picture stands out
                    vec3 c = texture2D(uSampler, vUv).rgb;
                    for (int i = 0; i < 8; i++) {
                        float a = float(i) * 0.785398;
                        vec2 o = vec2(cos(a), sin(a)) * uBlur;
                        c += texture2D(uSampler, vUv + o).rgb + texture2D(uSampler, vUv + o * 0.5).rgb;
                    }
                    gl_FragColor = vec4(c / 17.0 * 0.6, 1.0);
                    return;
                }
                if (uCircle > 0.5) {
                    // the face inside r, a white rim, then a soft shadow out to the quad's edge
                    float d = distance(vLocal, vec2(0.5));
                    float r = 0.46;
                    if (d > 0.5) discard;
                    if (d > r) {
                        float a = 1.0 - (d - r) / (0.5 - r);
                        gl_FragColor = vec4(0.0, 0.0, 0.0, 0.35 * a * a);
                        return;
                    }
                    if (d > r - uRim) { gl_FragColor = vec4(1.0, 1.0, 1.0, 1.0); return; }
                    gl_FragColor = vec4(texture2D(uSampler, vUv).rgb, 1.0);
                    return;
                }
                gl_FragColor = texture2D(uSampler, vUv);
            }
        """

        private fun floats(vararg v: Float): FloatBuffer =
            ByteBuffer.allocateDirect(v.size * 4).order(ByteOrder.nativeOrder()).asFloatBuffer().apply {
                put(v)
                position(0)
            }
    }
}
