package com.slothbloom.sprigcast_companion

import android.graphics.SurfaceTexture
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.EGLContext
import android.opengl.EGLDisplay
import android.opengl.EGLExt
import android.opengl.EGLSurface
import android.opengl.GLES11Ext
import android.opengl.GLES20
import android.opengl.Matrix
import android.os.Handler
import android.os.HandlerThread
import android.util.Log
import android.view.Surface
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * Draws each camera picture (an external OES texture) into the encoder's input surface, turned upright for how the
 * phone is held, and into the app's preview. One GL thread, one small shader; no copies through the CPU.
 *
 * Camera2 hands a SurfaceTexture pictures already turned to the phone's natural (upright) orientation, and the front
 * camera mirrored like a mirror; here they are turned for the phone's current rotation and the front camera is
 * un-mirrored, so SprigCast gets what the camera sees (the leaf has its own Hang/mirror).
 */
class CameraGl(cameraWidth: Int, cameraHeight: Int) : SurfaceTexture.OnFrameAvailableListener {
    private val thread = HandlerThread("SprigCastCameraGl").apply { start() }
    private val handler = Handler(thread.looper)
    private var display: EGLDisplay = EGL14.EGL_NO_DISPLAY
    private var context: EGLContext = EGL14.EGL_NO_CONTEXT
    private var config: EGLConfig? = null
    private var still: EGLSurface = EGL14.EGL_NO_SURFACE
    private var encoder: EGLSurface = EGL14.EGL_NO_SURFACE
    private var encoderWidth = 0
    private var encoderHeight = 0
    private var preview: EGLSurface = EGL14.EGL_NO_SURFACE
    private var previewWidth = 0
    private var previewHeight = 0
    private var program = 0
    private var texture = 0
    private val texMatrix = FloatArray(16)
    private val mvp = FloatArray(16)
    private val quad: FloatBuffer = floats(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f)
    private val uv: FloatBuffer = floats(0f, 0f, 1f, 0f, 0f, 1f, 1f, 1f)
    @Volatile private var released = false
    @Volatile private var turn = 0
    @Volatile private var mirror = false

    lateinit var cameraTexture: SurfaceTexture
        private set
    lateinit var cameraSurface: Surface
        private set

    init {
        sync {
            setUp()
            cameraTexture = SurfaceTexture(texture).apply {
                setDefaultBufferSize(cameraWidth, cameraHeight)
                setOnFrameAvailableListener(this@CameraGl, handler)
            }
            cameraSurface = Surface(cameraTexture)
        }
    }

    /** The camera picture's size changed (front/back flip). */
    fun cameraSize(width: Int, height: Int) = sync { cameraTexture.setDefaultBufferSize(width, height) }

    @Volatile private var previewTurn = 0

    /**
     * [degrees]: turn counter-clockwise to make the picture upright (for the encoder); [previewDegrees]: the same for
     * the preview (differs when SprigCast turns the pictures itself); [mirrored]: un-mirror (front camera).
     */
    fun look(degrees: Int, mirrored: Boolean, previewDegrees: Int = degrees) {
        turn = degrees
        previewTurn = previewDegrees
        mirror = mirrored
    }

    private val previewMvp = FloatArray(16)

    /** Where the encoder wants its pictures (null: none, while it is reopened). */
    fun encoder(surface: Surface?, width: Int, height: Int) = sync {
        if (encoder != EGL14.EGL_NO_SURFACE) {
            EGL14.eglMakeCurrent(display, still, still, context)
            EGL14.eglDestroySurface(display, encoder)
            encoder = EGL14.EGL_NO_SURFACE
        }
        if (surface != null) {
            encoder = window(surface)
            encoderWidth = width
            encoderHeight = height
        }
    }

    /** The app's preview (a Flutter texture's surface; null: none). */
    fun preview(surface: Surface?, width: Int, height: Int) = sync {
        if (preview != EGL14.EGL_NO_SURFACE) {
            EGL14.eglMakeCurrent(display, still, still, context)
            EGL14.eglDestroySurface(display, preview)
            preview = EGL14.EGL_NO_SURFACE
        }
        if (surface != null && surface.isValid) {
            preview = window(surface)
            previewWidth = width
            previewHeight = height
        }
    }

    fun release() {
        if (released) return
        sync {
            released = true
            cameraTexture.setOnFrameAvailableListener(null)
            EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
            for (s in listOf(encoder, preview, still)) if (s != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(display, s)
            encoder = EGL14.EGL_NO_SURFACE
            preview = EGL14.EGL_NO_SURFACE
            still = EGL14.EGL_NO_SURFACE
            cameraSurface.release()
            cameraTexture.release()
            EGL14.eglDestroyContext(display, context)
            EGL14.eglTerminate(display)
        }
        thread.quitSafely()
    }

    /** Privacy Pause: the stream gets a plain dark picture (Night Canopy) instead of the camera. */
    @Volatile var paused = false

    override fun onFrameAvailable(st: SurfaceTexture) {
        if (released) return
        try {
            EGL14.eglMakeCurrent(display, still, still, context)
            st.updateTexImage()
            st.getTransformMatrix(texMatrix)
            Matrix.setIdentityM(mvp, 0)
            Matrix.rotateM(mvp, 0, turn.toFloat(), 0f, 0f, 1f)
            if (mirror) Matrix.scaleM(mvp, 0, -1f, 1f, 1f)
            Matrix.setIdentityM(previewMvp, 0)
            Matrix.rotateM(previewMvp, 0, previewTurn.toFloat(), 0f, 0f, 1f)
            if (mirror) Matrix.scaleM(previewMvp, 0, -1f, 1f, 1f)
            if (encoder != EGL14.EGL_NO_SURFACE) {
                if (paused) {
                    EGL14.eglMakeCurrent(display, encoder, encoder, context)
                    GLES20.glViewport(0, 0, encoderWidth, encoderHeight)
                    GLES20.glClearColor(0.039f, 0.055f, 0.047f, 1f) // #0A0E0C
                    GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
                } else {
                    draw(encoder, encoderWidth, encoderHeight, mvp)
                }
                // the same clock as the sound (System.nanoTime), not the camera's own (which may count sleep)
                EGLExt.eglPresentationTimeANDROID(display, encoder, System.nanoTime())
                EGL14.eglSwapBuffers(display, encoder)
            }
            if (preview != EGL14.EGL_NO_SURFACE) {
                draw(preview, previewWidth, previewHeight, previewMvp)
                if (!EGL14.eglSwapBuffers(display, preview)) {
                    // the preview went away (app in the background); the stream goes on without it
                    EGL14.eglMakeCurrent(display, still, still, context)
                    EGL14.eglDestroySurface(display, preview)
                    preview = EGL14.EGL_NO_SURFACE
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "draw failed: $e")
        }
    }

    private fun draw(surface: EGLSurface, width: Int, height: Int, matrix: FloatArray) {
        EGL14.eglMakeCurrent(display, surface, surface, context)
        GLES20.glViewport(0, 0, width, height)
        GLES20.glClearColor(0f, 0f, 0f, 1f)
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
        GLES20.glUseProgram(program)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, texture)
        GLES20.glUniformMatrix4fv(GLES20.glGetUniformLocation(program, "uTex"), 1, false, texMatrix, 0)
        GLES20.glUniformMatrix4fv(GLES20.glGetUniformLocation(program, "uMvp"), 1, false, matrix, 0)
        val pos = GLES20.glGetAttribLocation(program, "aPos")
        val tex = GLES20.glGetAttribLocation(program, "aUv")
        GLES20.glEnableVertexAttribArray(pos)
        GLES20.glVertexAttribPointer(pos, 2, GLES20.GL_FLOAT, false, 0, quad)
        GLES20.glEnableVertexAttribArray(tex)
        GLES20.glVertexAttribPointer(tex, 2, GLES20.GL_FLOAT, false, 0, uv)
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
    }

    private fun setUp() {
        display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
        val version = IntArray(2)
        check(EGL14.eglInitialize(display, version, 0, version, 1)) { "no EGL" }
        val attributes = intArrayOf(
            EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8, EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8,
            EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT,
            EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT or EGL14.EGL_PBUFFER_BIT,
            EGL_RECORDABLE_ANDROID, 1, // the encoder's surface takes these
            EGL14.EGL_NONE,
        )
        val configs = arrayOfNulls<EGLConfig>(1)
        val count = IntArray(1)
        check(EGL14.eglChooseConfig(display, attributes, 0, configs, 0, 1, count, 0) && count[0] > 0) { "no EGL config" }
        config = configs[0]
        context = EGL14.eglCreateContext(display, config, EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE), 0)
        still = EGL14.eglCreatePbufferSurface(display, config, intArrayOf(EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE), 0)
        EGL14.eglMakeCurrent(display, still, still, context)
        program = program(VERTEX, FRAGMENT)
        val ids = IntArray(1)
        GLES20.glGenTextures(1, ids, 0)
        texture = ids[0]
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, texture)
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
    }

    private fun window(surface: Surface): EGLSurface =
        EGL14.eglCreateWindowSurface(display, config, surface, intArrayOf(EGL14.EGL_NONE), 0)

    private fun program(vertex: String, fragment: String): Int {
        fun shader(type: Int, source: String): Int = GLES20.glCreateShader(type).also {
            GLES20.glShaderSource(it, source)
            GLES20.glCompileShader(it)
        }
        return GLES20.glCreateProgram().also {
            GLES20.glAttachShader(it, shader(GLES20.GL_VERTEX_SHADER, vertex))
            GLES20.glAttachShader(it, shader(GLES20.GL_FRAGMENT_SHADER, fragment))
            GLES20.glLinkProgram(it)
        }
    }

    /** Runs [block] on the GL thread and waits for it. */
    private fun sync(block: () -> Unit) {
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
        if (!done.await(3, TimeUnit.SECONDS)) throw IllegalStateException("camera drawing didn't answer")
        error?.let { throw it }
    }

    companion object {
        private const val TAG = "CameraGl"
        private const val EGL_RECORDABLE_ANDROID = 0x3142

        private const val VERTEX = """
            attribute vec4 aPos;
            attribute vec2 aUv;
            uniform mat4 uTex;
            uniform mat4 uMvp;
            varying vec2 vUv;
            void main() {
                gl_Position = uMvp * aPos;
                vUv = (uTex * vec4(aUv, 0.0, 1.0)).xy;
            }
        """

        private const val FRAGMENT = """
            #extension GL_OES_EGL_image_external : require
            precision mediump float;
            varying vec2 vUv;
            uniform samplerExternalOES uSampler;
            void main() {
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
