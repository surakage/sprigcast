package com.slothbloom.sprigcast_companion

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.BitmapDrawable
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.text.style.ImageSpan
import android.text.style.StyleSpan
import android.util.LruCache
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors
import kotlin.math.abs

/**
 * The chat bubble over games (Petal companion-ui-3 "bubble"): a lime disc with a pink count of new lines; tap it for
 * a small see-through card with the last lines, drag it anywhere.
 *
 * Only the streamer may see it (user 2026-12-10): it shows ONLY while the screen is shared as "a single app"
 * (Android 14+ app screen sharing captures just that app's window, so this overlay never reaches the stream). With
 * "Entire screen" it stays hidden, because Android would record it. Android doesn't say which one was picked, so:
 *  - With a single app, Android brings the picked app to the front right after "Start" and this app leaves the screen;
 *    with the entire screen, this app stays in front. So "this app is not in front 1.5 s after the share began" =
 *    single app (S25 test 2026-12-10: the old way only knew once the game was hidden, so the bubble came too late).
 *  - MediaProjection's onCapturedContentVisibilityChanged(false) only ever comes for a single app: that proves it too.
 *  - Safety net: if this app comes back in front and the capture still says "visible" a second later, it is the
 *    entire screen (a single app would be hidden behind us), so the bubble goes for the rest of that share.
 *
 * Go Live On Phone draws the stream itself (LiveGl), so there the bubble also shows with the entire screen (user
 * 2026-12-11 "add them for both app and full screen"): LiveGl covers the bubble's spots ([spots]) with a soft blur of
 * the screen, so viewers never read it. [maskable] says the stream can do that; a PC share (DirectScreen) can't.
 */
object ChatBubble {
    private const val TAG = "ChatBubble"
    private val main = Handler(Looper.getMainLooper())

    private var app: Context? = null
    private var wanted = false
    private var sharing = false
    @Volatile private var oneApp = false
    private var entire = false // proven entire screen for this share: never show
    private var front = true // this app's window is in front (MainActivity)
    private var visible = true // MediaProjection's last word on the captured region
    private var shareId = 0
    /** A chat line: name, words, name colour, and emote pictures over the words (from, to, url). */
    data class Line(val user: String, val text: String, val color: Int?, val emotes: List<Triple<Int, Int, String>>)

    private var lines: List<Line> = emptyList()

    /** Go Live On Phone's own drawing covers the bubble in the stream, so it may show with the entire screen too. */
    @Volatile var maskable = false

    /** Where the bubble and its card are on the screen right now: (x0, y0, x1, y1), 0..1 of the screen, top-left. */
    @Volatile var spots: List<FloatArray> = emptyList()
        private set

    // emote pictures (Twitch, 7TV, BetterTTV, FrankerFaceZ, Kick, YouTube), loaded once off the main thread
    private val pictures = LruCache<String, Bitmap>(80)
    private val loading = HashSet<String>()
    private val loader = Executors.newSingleThreadExecutor()

    private fun picture(url: String): Bitmap? {
        pictures.get(url)?.let { return it }
        if (loading.add(url)) {
            loader.execute {
                val got = try {
                    val conn = URL(url).openConnection() as HttpURLConnection
                    conn.connectTimeout = 5000
                    conn.readTimeout = 5000
                    try { conn.inputStream.use { BitmapFactory.decodeStream(it) } } finally { conn.disconnect() }
                } catch (e: Exception) {
                    null
                }
                main.post {
                    if (got != null) pictures.put(url, got)
                    // a picture that won't load stays its word (and isn't asked for again this run)
                    if (got != null) draw()
                }
            }
        }
        return null
    }
    private var unread = 0

    private var disc: View? = null
    private var count: TextView? = null
    private var card: View? = null
    private var cardLines: LinearLayout? = null
    private var x = 0
    private var y = 220

    /** The bubble can work here at all: Android 14+ (single-app sharing). */
    val possible: Boolean get() = Build.VERSION.SDK_INT >= 34

    fun allowed(context: Context): Boolean = Settings.canDrawOverlays(context)

    /** Opens Android's "Display over other apps" page for this app. */
    fun askAllow(context: Context) {
        val i = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:${context.packageName}"))
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(i)
    }

    fun state(context: Context): Map<String, Any> = mapOf(
        "possible" to possible, "allowed" to allowed(context), "sharing" to sharing, "oneApp" to oneApp,
        "showing" to (disc != null), "masked" to maskable,
    )

    fun want(context: Context, on: Boolean) = main.post {
        app = context.applicationContext
        wanted = on
        refresh()
    }

    /** A screen share began or ended (DirectScreen). A new share starts as "entire screen" until Android says else. */
    fun sharing(context: Context, on: Boolean) = main.post {
        app = context.applicationContext
        sharing = on
        oneApp = false
        entire = false
        visible = true
        val id = ++shareId
        refresh()
        if (on) main.postDelayed({
            if (id == shareId && sharing && !front && !entire && !oneApp) {
                oneApp = true
                AppLog.i(TAG, "the picked app came to the front: a single app, the bubble may show")
                refresh()
            }
        }, 1500)
    }

    /** This app's window came to the front or left it (MainActivity onResume/onPause). */
    fun front(on: Boolean) = main.post {
        front = on
        if (on && sharing && oneApp) {
            val id = shareId
            main.postDelayed({
                // Still "visible" with this app on top: the capture is the whole screen, not the app behind us
                if (id == shareId && sharing && front && visible && oneApp) {
                    oneApp = false
                    entire = true
                    AppLog.i(TAG, "the capture stays visible with this app on top: entire screen, the bubble stays hidden")
                    refresh()
                }
            }, 1000)
        }
    }

    /** True once this share is known to be a single app (DirectScreen's stop note). */
    val singleApp: Boolean get() = oneApp

    /** The share ended (DirectScreen.stop): the bubble goes. */
    fun ended() = main.post {
        sharing = false
        oneApp = false
        maskable = false
        shareId++
        refresh()
    }

    /** MediaProjection's visibility news for the captured region (Android 14+). */
    fun captured(isVisible: Boolean) = main.post {
        visible = isVisible
        if (!isVisible && sharing && !oneApp) {
            entire = false
            oneApp = true
            AppLog.i(TAG, "the share is a single app: the bubble may show")
            refresh()
        }
    }

    /**
     * The last lines (name, words, name colour) and how many came since the last call. [fresh]: a new list (another
     * chat, e.g. the phone's own Twitch account after the PC's), so the count starts again.
     */
    fun lines(next: List<Line>, added: Int, fresh: Boolean = false) = main.post {
        lines = next.takeLast(KEEP)
        if (fresh) unread = 0
        if (card == null) unread += added
        draw()
    }

    private const val KEEP = 40 // lines the card keeps (it scrolls, user 2026-12-11 "i cant scroll")

    /** Go Live On Phone's stream covers the bubble ([on]), so it shows with the entire screen too. */
    fun covered(context: Context, on: Boolean) = main.post {
        app = context.applicationContext
        maskable = on
        if (on) AppLog.i(TAG, "the stream covers the bubble: it shows with one app or the entire screen")
        refresh()
    }

    /** The screen turned: the spots are worked out again. */
    fun relook() = main.post { measure() }

    /** Works out [spots] from the bubble's and card's windows, with a small margin (their shadows, a moving drag). */
    private fun measure() {
        val c = app
        val views = listOfNotNull(disc, card)
        if (c == null || views.isEmpty() || Build.VERSION.SDK_INT < 30) {
            spots = emptyList()
            return
        }
        val wm = c.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val b = wm.currentWindowMetrics.bounds
        val sw = b.width().toFloat().coerceAtLeast(1f)
        val sh = b.height().toFloat().coerceAtLeast(1f)
        val pad = dp(c, 8f)
        val at = IntArray(2)
        spots = views.map { v ->
            v.getLocationOnScreen(at)
            floatArrayOf(
                (at[0] - pad) / sw, (at[1] - pad) / sh, (at[0] + v.width + pad) / sw, (at[1] + v.height + pad) / sh,
            )
        }
    }

    private fun refresh() {
        val c = app ?: return
        val show = wanted && sharing && (oneApp || maskable) && possible && allowed(c)
        if (show && disc == null) open(c) else if (!show && disc != null) close()
    }

    private fun dp(c: Context, v: Float) =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, c.resources.displayMetrics).toInt()

    private fun params(c: Context, w: Int, h: Int) = WindowManager.LayoutParams(
        w, h, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
        WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
        PixelFormat.TRANSLUCENT,
    ).apply {
        gravity = Gravity.TOP or Gravity.START
        x = this@ChatBubble.x
        y = this@ChatBubble.y
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun open(c: Context) {
        val wm = c.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val size = dp(c, 56f)
        val frame = FrameLayout(c)
        val round = ImageView(c).apply {
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.parseColor("#8CBF26")) // Chat's job colour (lime)
                setStroke(dp(c, 1.5f), Color.parseColor("#3D5A08"))
            }
            setImageResource(R.drawable.ic_chat_bubble)
            setColorFilter(Color.parseColor("#16230A"))
            val pad = dp(c, 14f)
            setPadding(pad, pad, pad, pad)
            contentDescription = "Chat bubble. Tap to open, drag to move."
        }
        frame.addView(round, FrameLayout.LayoutParams(size, size))
        val badge = TextView(c).apply {
            setTextColor(Color.WHITE)
            setTypeface(typeface, Typeface.BOLD)
            textSize = 11f
            gravity = Gravity.CENTER
            minWidth = dp(c, 20f)
            setPadding(dp(c, 4f), 0, dp(c, 4f), 0)
            background = GradientDrawable().apply {
                cornerRadius = dp(c, 10f).toFloat()
                setColor(Color.parseColor("#F0477F")) // live pink
            }
            visibility = View.GONE
        }
        frame.addView(badge, FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT, dp(c, 20f), Gravity.TOP or Gravity.END))
        val p = params(c, size + dp(c, 4f), size + dp(c, 4f))
        var downX = 0f
        var downY = 0f
        var moved = false
        frame.setOnTouchListener { _, e ->
            when (e.action) {
                MotionEvent.ACTION_DOWN -> {
                    downX = e.rawX; downY = e.rawY; moved = false
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = e.rawX - downX
                    val dy = e.rawY - downY
                    if (moved || abs(dx) > 12 || abs(dy) > 12) {
                        moved = true
                        p.x = (x + dx).toInt(); p.y = (y + dy).toInt()
                        try { wm.updateViewLayout(frame, p) } catch (_: Exception) {}
                        card?.let { k -> (k.layoutParams as? WindowManager.LayoutParams)?.let { kp -> kp.x = p.x; kp.y = p.y + size + dp(c, 6f); try { wm.updateViewLayout(k, kp) } catch (_: Exception) {} } }
                        main.post { measure() }
                    }
                }
                MotionEvent.ACTION_UP -> {
                    if (moved) {
                        x = p.x; y = p.y
                    } else {
                        toggleCard(c)
                    }
                }
            }
            true
        }
        frame.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ -> measure() }
        try {
            wm.addView(frame, p)
            disc = frame
            count = badge
            draw()
        } catch (e: Exception) {
            AppLog.w(TAG, "can't show the bubble: $e")
        }
    }

    private fun toggleCard(c: Context) {
        val wm = c.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val open = card
        if (open != null) {
            try { wm.removeView(open) } catch (_: Exception) {}
            card = null
            cardLines = null
            scroll = null
            measure()
            return
        }
        unread = 0
        val box = LinearLayout(c).apply {
            orientation = LinearLayout.VERTICAL
            val pad = dp(c, 10f)
            setPadding(pad, pad, pad, pad)
            background = GradientDrawable().apply {
                cornerRadius = dp(c, 14f).toFloat()
                setColor(Color.parseColor("#E60A0E0C")) // Night Canopy, see-through
                setStroke(dp(c, 1f), Color.parseColor("#2A3630"))
            }
        }
        val list = LinearLayout(c).apply { orientation = LinearLayout.VERTICAL }
        // scrolls back through the last lines (user 2026-12-11 "i cant scroll"); at most ~5 lines tall
        val roll = CappedScroll(c, dp(c, 190f)).apply {
            isVerticalScrollBarEnabled = true
            addView(list)
        }
        box.addView(roll)
        box.addView(TextView(c).apply {
            text = "Swipe to Scroll · Tap the Bubble to Close"
            setTextColor(Color.parseColor("#B3E3EBE6"))
            textSize = 11.5f
            setTypeface(typeface, Typeface.BOLD)
            gravity = Gravity.CENTER
            setPadding(0, dp(c, 6f), 0, 0)
        })
        // touchable so it scrolls; touches outside the card still go to the game (not focusable = not modal)
        val p = params(c, dp(c, 260f), WindowManager.LayoutParams.WRAP_CONTENT).apply {
            y = this@ChatBubble.y + dp(c, 62f)
        }
        box.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ -> measure() }
        try {
            wm.addView(box, p)
            card = box
            cardLines = list
            scroll = roll
            draw()
        } catch (e: Exception) {
            AppLog.w(TAG, "can't show the chat card: $e")
        }
    }

    private var scroll: ScrollView? = null

    /** A ScrollView no taller than [most] px. */
    private class CappedScroll(c: Context, private val most: Int) : ScrollView(c) {
        override fun onMeasure(widthSpec: Int, heightSpec: Int) {
            super.onMeasure(widthSpec, MeasureSpec.makeMeasureSpec(most, MeasureSpec.AT_MOST))
        }
    }

    private fun draw() {
        val badge = count ?: return
        badge.text = if (unread > 99) "99+" else "$unread"
        badge.visibility = if (unread > 0 && card == null) View.VISIBLE else View.GONE
        val list = cardLines ?: return
        val c = list.context
        // follows new lines only while it's at the bottom (scrolled up to read = it stays put)
        val roll = scroll
        val atBottom = roll == null || roll.getChildAt(0) == null ||
            roll.scrollY + roll.height >= roll.getChildAt(0).height - dp(c, 24f)
        list.removeAllViews()
        if (lines.isEmpty()) {
            list.addView(TextView(c).apply {
                text = "Chat shows here as it comes in."
                setTextColor(Color.parseColor("#B3E3EBE6"))
                textSize = 13f
            })
        }
        val tall = dp(c, 20f)
        for ((name, words, colour, emotes) in lines) {
            val s = SpannableStringBuilder()
            if (name.isNotEmpty()) {
                s.append(name)
                s.setSpan(StyleSpan(Typeface.BOLD), 0, name.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                s.setSpan(ForegroundColorSpan(colour ?: Color.parseColor("#C79BFF")), 0, name.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                s.append("  ")
            }
            val at = s.length
            s.append(words)
            for ((from, to, url) in emotes) {
                if (from < 0 || to > words.length || from >= to) continue
                val bmp = picture(url) ?: continue
                val d = BitmapDrawable(c.resources, bmp)
                val w = if (bmp.height > 0) tall * bmp.width / bmp.height else tall
                d.setBounds(0, 0, w, tall)
                s.setSpan(ImageSpan(d, ImageSpan.ALIGN_BOTTOM), at + from, at + to, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
            list.addView(TextView(c).apply {
                text = s
                setTextColor(Color.parseColor("#E3EBE6"))
                textSize = 13.5f
                // the whole message (user 2026-12-10: long ones were cut with "…")
                setPadding(0, dp(c, 2f), 0, dp(c, 2f))
            })
        }
        if (atBottom) roll?.let { r -> r.post { r.fullScroll(View.FOCUS_DOWN) } }
    }

    private fun close() {
        val c = app ?: return
        val wm = c.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        card?.let { try { wm.removeView(it) } catch (_: Exception) {} }
        disc?.let { try { wm.removeView(it) } catch (_: Exception) {} }
        card = null
        cardLines = null
        scroll = null
        disc = null
        count = null
        spots = emptyList()
    }
}
