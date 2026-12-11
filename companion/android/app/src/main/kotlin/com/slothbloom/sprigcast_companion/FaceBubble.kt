package com.slothbloom.sprigcast_companion

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.Outline
import android.graphics.PixelFormat
import android.graphics.Point
import android.graphics.SurfaceTexture
import android.graphics.drawable.GradientDrawable
import android.hardware.display.DisplayManager
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Log
import android.view.Display
import android.view.Gravity
import android.view.MotionEvent
import android.view.Surface
import android.view.TextureView
import android.view.View
import android.view.ViewOutlineProvider
import android.view.WindowManager
import android.widget.FrameLayout
import kotlin.math.min

/**
 * Go Live "Both": the face bubble as a real floating circle on the phone (user 2026-12-10: dragging wasn't smooth, it
 * didn't show outside the app, and where you put it wasn't where it ended up in other apps).
 *
 * The circle shows the camera (LiveGl draws it in) and is dragged by the finger over any app, so what the streamer
 * sees is where it is on stream:
 *  - Entire screen shared: the floating circle is IN the capture, so LiveGl does not draw a second one.
 *  - One app shared: floating windows aren't captured, so LiveGl draws the bubble at the same spot of the picture.
 * Needs "Display over other apps" (the chat bubble asks for the same); without it the old in-app drag is used.
 */
@SuppressLint("StaticFieldLeak")
object FaceBubble {
    private const val TAG = "SprigCastFace"
    private val main = Handler(Looper.getMainLooper())
    private var view: FrameLayout? = null
    private var gl: LiveGl? = null
    private var app: Context? = null
    private var listener: DisplayManager.DisplayListener? = null
    private var fx = 0.18f // centre, 0..1 of the screen
    private var fy = 0.17f

    /** The floating circle is up (LiveGl then draws the bubble only on one-app shares). */
    @Volatile var showing = false
        private set

    fun allowed(context: Context): Boolean = Settings.canDrawOverlays(context)

    /** Shows the circle for [g] at (x, y) of the screen; false when Android doesn't allow floating windows. */
    fun show(context: Context, g: LiveGl, x: Float, y: Float): Boolean {
        val c = context.applicationContext
        if (!allowed(c)) return false
        app = c
        gl = g
        fx = x
        fy = y
        showing = true
        main.post { open(c) }
        return true
    }

    fun hide() {
        showing = false
        main.post {
            val c = app
            listener?.let { l -> (c?.getSystemService(Context.DISPLAY_SERVICE) as? DisplayManager)?.unregisterDisplayListener(l) }
            listener = null
            view?.let { v ->
                try { (c?.getSystemService(Context.WINDOW_SERVICE) as? WindowManager)?.removeView(v) } catch (_: Exception) {}
            }
            view = null
            gl?.face(null, 0, 0)
            gl = null
        }
    }

    /** The Bubble button: hide or show the circle without ending anything. */
    fun visible(on: Boolean) = main.post { view?.visibility = if (on) View.VISIBLE else View.GONE }

    @Suppress("DEPRECATION")
    private fun screen(c: Context): Point {
        val p = Point()
        (c.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager).getDisplay(Display.DEFAULT_DISPLAY)?.getRealSize(p)
        return p
    }

    /** The circle's side: the same share of the screen's short side as LiveGl's bubble. */
    private fun side(c: Context): Int {
        val s = screen(c)
        return (min(s.x, s.y) * (gl?.bubbleSize ?: 0.30f)).toInt()
    }

    private fun params(c: Context, size: Int): WindowManager.LayoutParams {
        val s = screen(c)
        return WindowManager.LayoutParams(
            size, size, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = (fx * s.x - size / 2f).toInt().coerceIn(0, maxOf(0, s.x - size))
            y = (fy * s.y - size / 2f).toInt().coerceIn(0, maxOf(0, s.y - size))
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun open(c: Context) {
        if (!showing || view != null) return
        val wm = c.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val size = side(c)
        val frame = FrameLayout(c)
        val round = object : ViewOutlineProvider() {
            override fun getOutline(v: View, o: Outline) = o.setOval(0, 0, v.width, v.height)
        }
        val camera = TextureView(c).apply {
            outlineProvider = round
            clipToOutline = true
            surfaceTextureListener = object : TextureView.SurfaceTextureListener {
                override fun onSurfaceTextureAvailable(st: SurfaceTexture, w: Int, h: Int) {
                    gl?.face(Surface(st), w, h)
                }

                override fun onSurfaceTextureSizeChanged(st: SurfaceTexture, w: Int, h: Int) {
                    gl?.face(Surface(st), w, h)
                }

                override fun onSurfaceTextureDestroyed(st: SurfaceTexture): Boolean {
                    gl?.face(null, 0, 0)
                    return true
                }

                override fun onSurfaceTextureUpdated(st: SurfaceTexture) {}
            }
            contentDescription = "Your face bubble. Drag to move."
        }
        frame.addView(camera, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        // the white rim, like the stream's
        frame.addView(View(c).apply {
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.TRANSPARENT)
                setStroke(maxOf(3, size / 60), Color.WHITE)
            }
        }, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        val p = params(c, size)
        var downX = 0f
        var downY = 0f
        var startX = 0
        var startY = 0
        frame.setOnTouchListener { _, e ->
            when (e.action) {
                MotionEvent.ACTION_DOWN -> {
                    downX = e.rawX; downY = e.rawY; startX = p.x; startY = p.y
                }
                MotionEvent.ACTION_MOVE -> {
                    val s = screen(c)
                    p.x = (startX + (e.rawX - downX)).toInt().coerceIn(0, maxOf(0, s.x - p.width))
                    p.y = (startY + (e.rawY - downY)).toInt().coerceIn(0, maxOf(0, s.y - p.height))
                    try { wm.updateViewLayout(frame, p) } catch (_: Exception) {}
                    place(c, p)
                }
            }
            true
        }
        try {
            wm.addView(frame, p)
            view = frame
            place(c, p)
        } catch (e: Exception) {
            Log.w(TAG, "can't show the face bubble: $e")
            showing = false
            return
        }
        // the phone turning: keep the same spot (as a share of the screen) and size
        val dm = c.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager
        val l = object : DisplayManager.DisplayListener {
            override fun onDisplayAdded(id: Int) {}
            override fun onDisplayRemoved(id: Int) {}
            override fun onDisplayChanged(id: Int) {
                val v = view ?: return
                if (id != Display.DEFAULT_DISPLAY) return
                val next = params(c, side(c))
                p.width = next.width; p.height = next.height; p.x = next.x; p.y = next.y
                try { wm.updateViewLayout(v, p) } catch (_: Exception) {}
                place(c, p)
            }
        }
        listener = l
        dm.registerDisplayListener(l, main)
    }

    /** Tells LiveGl where the circle sits (its centre, 0..1 of the screen). */
    private fun place(c: Context, p: WindowManager.LayoutParams) {
        val s = screen(c)
        if (s.x <= 0 || s.y <= 0) return
        fx = (p.x + p.width / 2f) / s.x
        fy = (p.y + p.height / 2f) / s.y
        gl?.bubbleX = fx
        gl?.bubbleY = fy
    }
}
