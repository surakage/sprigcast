package com.slothbloom.sprigcast_companion

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.SurfaceTexture
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.TotalCaptureResult
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioPlaybackCaptureConfiguration
import android.media.AudioRecord
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaRecorder
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.util.Range
import android.util.Size
import android.view.Surface
import android.view.WindowManager
import io.flutter.view.TextureRegistry
import kotlin.concurrent.thread
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Go Live On Phone (user 2026-12-09/10): the phone streams by itself to up to 3 places (Twitch, YouTube, Kick, or a
 * custom server) with the streamer's own keys. No SprigCast PC, no relay server, no accounts.
 *
 * One H.264 encode and one AAC encode, shared by every place (RtmpOut each). The picture comes from LiveGl:
 * Camera, Screen, or Both (screen with a round face bubble, Android only). Sound: the mic for Camera; the phone's
 * own sound mixed with the mic for Screen and Both.
 *
 * Accurate words (project rule): the live screen says "Weak" and the quality steps down only when a place really
 * drops frames; it steps back up after 15 calm seconds, longer each time a climb doesn't hold.
 */
object PhoneLive {
    private const val TAG = "PhoneLive"
    private val main = Handler(Looper.getMainLooper())

    /** Events for Dart: ("stats", map), ("place", map), ("stepdown", map), ("level", {level 0-1}), ("ended", map). */
    var onEvent: ((String, Map<String, Any?>) -> Unit)? = null

    @Volatile var running = false; private set
    private var appContext: Context? = null
    private var gl: LiveGl? = null
    private var video: MediaCodec? = null
    private var videoSurface: Surface? = null
    private var audio: MediaCodec? = null
    private var outs: List<RtmpOut> = emptyList()
    private var projection: MediaProjection? = null
    private var virtualDisplay: VirtualDisplay? = null
    private var camera: CameraDevice? = null
    private var session: CameraCaptureSession? = null

    /** Two Cameras (user 2026-12-11 "show the front and back camera at the same time"): the bubble's camera. */
    private val camerasOnly get() = source == "camera" || source == "cameras"
    private var secondCamera: CameraDevice? = null
    private var secondSession: CameraCaptureSession? = null
    private var cameraThread: HandlerThread? = null
    private var preview: TextureRegistry.SurfaceProducer? = null
    private var mic: AudioRecord? = null
    @Volatile private var phoneSound: AudioRecord? = null

    /** The phone's own sound goes into this stream now (Read Chat Aloud then never ducks it). */
    fun sharesSound(): Boolean = phoneSound != null
    private var soundThread: Thread? = null
    private var videoThread: Thread? = null
    private var statsTimer: Runnable? = null

    private var source = "camera"
    private var width = 1280
    private var height = 720
    private var fps = 30

    /** 30 when a 60 fps camera stream had to run at 30 (no 60 fps camera mode), else 0. */
    private var cameraFpsNote = 0

    /** The fastest steady frame rate the front or back camera offers. */
    private fun cameraMaxFps(context: Context, front: Boolean): Int = try {
        val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val want = if (front) CameraCharacteristics.LENS_FACING_FRONT else CameraCharacteristics.LENS_FACING_BACK
        val id = manager.cameraIdList.firstOrNull { manager.getCameraCharacteristics(it).get(CameraCharacteristics.LENS_FACING) == want }
            ?: manager.cameraIdList.firstOrNull()
        if (id == null) 30 else manager.getCameraCharacteristics(id)
            .get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES).orEmpty()
            .filter { it.lower == it.upper }.maxOfOrNull { it.upper } ?: 30
    } catch (_: Exception) { 30 }
    private var targetKbps = 4500
    private var kbps = 4500
    private var front = true
    @Volatile var micOn = true
    private var baseNs = 0L
    private var startedAt = 0L
    private var lastStepNs = 0L
    private var calmSinceNs = 0L

    /** Since when the real picture has been on stream without a break (now, while the camera is paused or the dead
     *  zone card shows): only calm with the real picture says anything about the upload. */
    private var pictureSinceNs = 0L

    /**
     * Calm seconds needed before climbing a rung. S26 2026-12-13 (driving, mobile data): every 15 s it climbed back
     * to 720p, fell behind within seconds and dropped back to 360p, again and again (12,000 frames dropped). A climb
     * that fails inside a minute doubles the wait (15 -> 30 -> 60 -> 120 -> 240 s); 5 steady minutes bring it back.
     */
    private var climbWaitS = 15
    private var lastUpNs = 0L
    private var lastDropped = 0L
    private var weak = false
    private var watchingNet = false
    private var mostKbps = 0
    private var sumKbps = 0L
    private var kbpsSamples = 0
    private var lastSent = 0L
    private var lastFrames = 0L
    private var hottest = 0.0
    private var lastMinuteLog = 0

    /** Bytes sent and pictures made at the last minute line: that line gives the minute's averages, not one second's. */
    private var minuteSent = 0L
    private var minuteFrames = 0L
    private var minuteNs = 0L
    private val minuteDropped = HashMap<String, Long>()
    private val minuteUse = MinuteUse()

    /**
     * Starts streaming. [places]: maps with name, server, key. [source]: camera, screen or both (screen and both
     * need the "Start now" yes first: DirectScreen.consentData). Answers the preview's Flutter texture id (camera
     * and both), or -1. Throws with plain words when something can't start.
     */
    @SuppressLint("MissingPermission")
    @Synchronized
    fun start(
        context: Context, textures: TextureRegistry, places: List<Map<String, String>>, source: String,
        width: Int, height: Int, fps: Int, kbps: Int, front: Boolean, mic: Boolean, longStream: Boolean = false,
        keepDeadZones: Boolean = true,
    ): Long {
        stop()
        val app = context.applicationContext
        appContext = app
        this.source = source
        this.fps = fps
        this.front = front
        targetKbps = kbps
        this.kbps = kbps
        // Honest 60 (S26 2026-12-13: 720p60 picked, the camera sent 30 at the 60 fps rate): a camera stream runs at
        // 60 only when that camera has a 60 fps mode; otherwise 30 at the 30 fps rate, and the live screen says so
        if (fps > 30 && (source == "camera" || source == "cameras")) {
            val can = if (source == "cameras") 30 else cameraMaxFps(app, front)
            if (can < fps) {
                this.fps = 30
                targetKbps = min(kbps, kbps * 2 / 3)
                this.kbps = targetKbps
                AppLog.i(TAG, "live: this camera tops out at $can fps; streaming 30 fps at ${this.kbps} kbps")
                cameraFpsNote = 30
            } else {
                cameraFpsNote = 0
            }
        } else {
            cameraFpsNote = 0
        }
        micOn = mic
        bubbleWanted = true
        // Screen: always wide like the places' players; the shared app or screen sits in it as big as it fits
        // (user 2026-12-10: a game shared upright-started came out tiny inside a tall stream).
        val sideways = true // user 2026-12-10: every Go Live stream is one landscape box; the picture fits inside
        val long = max(width, height)
        val short = min(width, height)
        this.width = if (sideways) long else short
        this.height = if (sideways) short else long
        baseNs = System.nanoTime()
        startedAt = System.currentTimeMillis()
        lastStepNs = baseNs
        calmSinceNs = baseNs
        pictureSinceNs = baseNs
        lastDeadEndNs = 0L
        deadAgain = false
        climbWaitS = 15
        lastUpNs = 0L
        lastDropped = 0
        weak = false
        rung = 0
        lighterOn = false
        lighterHot = false
        slowTicks = 0
        wasLive = false
        mostKbps = 0
        sumKbps = 0
        kbpsSamples = 0
        lastSent = 0
        lastFrames = 0
        minuteSent = 0
        minuteFrames = 0
        minuteNs = 0
        minuteDropped.clear()
        minuteUse.clear()
        userPaused = false
        deadZone = false
        calmTicks = 0
        deadZones.clear()
        keptCopies = 0
        soundKbps = 128
        this.keepDeadZones = keepDeadZones
        hottest = 0.0
        running = true
        if (!watchingNet) { NetWatch.start(app); watchingNet = true } // dead zones: places wait for the signal
        try {
            val drawing = LiveGl(this.width, this.height, this.fps)
            gl = drawing
            putFace(drawing)
            drawing.faces.onSeen = { seen -> main.post { onEvent?.invoke("face", mapOf("seen" to seen)) } }
            standByCard?.let { try { drawing.standBy(it) } catch (_: Exception) {} }
            outs = places.map { p ->
                RtmpOut(p["name"] ?: "Place", p["server"] ?: "", p["key"] ?: "") { o, state, words ->
                    // a place that just connected waits for a keyframe: ask for one now, not at the next 2 s mark
                    if (state == "live") try {
                        video?.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0) })
                    } catch (_: Exception) {}
                    main.post { onEvent?.invoke("place", mapOf("name" to o.name, "state" to state, "words" to words, "refused" to o.refused)) }
                }
            }
            openVideo()
            if (!camerasOnly) openScreen(app)
            // Both: the face bubble floats over every app where the streamer can see and drag it
            faceOverlay = source == "both" && FaceBubble.show(app, drawing, drawing.bubbleX, drawing.bubbleY)
            if (faceOverlay) drawing.bubbleInStream = { ChatBubble.singleApp }
            var textureId = -1L
            if (source != "screen") {
                openCamera(app)
                val p = textures.createSurfaceProducer()
                preview = p
                val scale = min(1.0, 640.0 / max(this.width, this.height))
                val pw = (this.width * scale).toInt() / 2 * 2
                val ph = (this.height * scale).toInt() / 2 * 2
                p.setSize(pw, ph)
                // Both: the preview shows the bubble's camera alone (the screen is the phone itself)
                drawing.preview(p.surface, pw, ph)
                textureId = p.id()
            }
            if (source == "camera" || source == "cameras") followTurns(app)
            openSound(app)
            for (o in outs) {
                o.header(18, Flv.metadata(this.width, this.height, this.fps, this.kbps, 128))
                o.start()
            }
            PhoneWatch.sharing(app, true)
            PhoneWatch.longStream = longStream
            stats()
            AppLog.i(TAG, "live: $source ${this.width}x${this.height} at ${this.fps} fps, ${this.kbps} kbps, ${outs.size} places")
            if (cameraFpsNote > 0) onEvent?.invoke("cameraFps", mapOf("fps" to cameraFpsNote))
            return textureId
        } catch (e: Exception) {
            AppLog.w(TAG, "didn't start: $e")
            stop()
            throw e
        }
    }

    @Synchronized
    fun stop(): Map<String, Any?> {
        val summary = summary()
        if (!running && gl == null) return summary
        statsTimer?.let { main.removeCallbacks(it) }
        statsTimer = null
        // stop drawing into the encoder first: a swap into a codec that already stopped can hang the GL thread. The
        // video reader keeps emptying the encoder until then (S25 2026-12-11: with running off first, the last swap
        // waited on a full encoder and Hold to End took 3 s)
        try { gl?.encoder(null) } catch (e: Exception) { AppLog.w(TAG, "encoder surface not let go: $e") }
        if (deadZone) {
            deadZones.add(((deadSinceNs - baseNs) / 1_000_000_000L).toInt() to ((System.nanoTime() - deadSinceNs) / 1_000_000_000L).toInt())
            deadZone = false
        }
        stopKeep("stream ended")
        running = false
        locked = false
        ShareService.locked = false
        for (o in outs) o.stop()
        if (watchingNet) { appContext?.let { NetWatch.stop(it) }; watchingNet = false }
        // the summary's places as they ended (it was read while they were still live)
        val ended = summary + ("places" to outs.map { mapOf("name" to it.name, "state" to it.state, "dropped" to it.dropped) }) +
            ("deadZones" to deadZoneList())
        outs = emptyList()
        closeCameras()
        cameraThread?.quitSafely()
        cameraThread = null
        displayListener?.let { l ->
            try { (appContext?.getSystemService(Context.DISPLAY_SERVICE) as? DisplayManager)?.unregisterDisplayListener(l) } catch (_: Exception) {}
        }
        displayListener = null
        contentSize = null
        if (!camerasOnly) ChatBubble.ended()
        if (faceOverlay) FaceBubble.hide()
        faceOverlay = false
        try { virtualDisplay?.release() } catch (_: Exception) {}
        virtualDisplay = null
        try { projection?.stop() } catch (_: Exception) {}
        projection = null
        for (r in listOfNotNull(mic, phoneSound)) {
            try { r.stop() } catch (_: Exception) {}
            r.release()
        }
        mic = null
        phoneSound = null
        try { noise?.release() } catch (_: Exception) {}
        noise = null
        try { echo?.release() } catch (_: Exception) {}
        echo = null
        soundThread?.interrupt()
        soundThread = null
        pads.stop(null)
        voice = VoiceChain.from(voiceRecipe) // the voice stays for the next stream, from a clean start
        for (c in listOfNotNull(video, audio)) {
            try { c.stop() } catch (_: Exception) {}
            try { c.release() } catch (_: Exception) {}
        }
        video = null
        audio = null
        try { gl?.release() } catch (e: Exception) { AppLog.w(TAG, "drawing not released: $e") }
        gl = null
        // a face filter's pictures (up to 8 MB) are read again at the next start, not held while the app is out of sight
        pictures.clear()
        critters.clear()
        fruits.clear()
        videoSurface?.release()
        videoSurface = null
        preview?.release()
        preview = null
        PhoneWatch.longStream = false
        appContext?.let { PhoneWatch.sharing(it, false) }
        AppLog.i(TAG, "stopped")
        return ended
    }

    fun summary(): Map<String, Any?> = mapOf(
        "seconds" to if (startedAt > 0) ((System.currentTimeMillis() - startedAt) / 1000).toInt() else 0,
        "dropped" to outs.sumOf { it.dropped },
        "averageKbps" to if (kbpsSamples > 0) (sumKbps / kbpsSamples).toInt() else 0,
        "hottest" to hottest,
        "places" to outs.map { mapOf("name" to it.name, "state" to it.state, "dropped" to it.dropped) },
        "deadZones" to deadZoneList(),
        "keptCopies" to keptCopies,
    )

    /** 5: each dead zone for Stream Ended: when (seconds in) and how long. Time only, never where. */
    private fun deadZoneList(): List<Map<String, Int>> = deadZones.map { (at, secs) -> mapOf("at" to at, "seconds" to secs) }

    fun mute(on: Boolean) {
        micOn = !on
    }

    // Fun on Go Live (user 2026-12-29: "beauty filters, and other face filters along with a voice changer n a sound
    // board"). Dart sends the whole state each time ([fx]), so a restart, flip or resume puts it all back.

    /** What this phone can do on Go Live; Dart hides the rest. */
    fun effects(source: String): Map<String, Any> {
        val faces = source != "screen" && FaceFx.available // the camera's picture only (Screen and Both: no)
        return mapOf("voice" to true, "sounds" to true, "beauty" to faces, "face" to faces, "blocks" to VoiceChain.RUNS.toList())
    }

    // The Face tab: the touch-up ({smooth, eyes, under, glow}, 0..1, with its makeup: {makeup, makeupDeep: asset
    // names, makeupOpacity}) and the filter's face paint ({paint, deep: asset names,
    // opacity, light}), kept here so a stream that starts later, or starts again, gets them too.
    @Volatile private var beauty: Map<*, *>? = null
    @Volatile private var face: Map<*, *>? = null
    private val pictures = HashMap<String, Bitmap?>()
    private val picturesOn = HashSet<String>() // those the look on now uses (putFace)

    private fun picture(asset: String?): Bitmap? {
        if (asset.isNullOrEmpty()) return null
        picturesOn += asset
        return pictures.getOrPut(asset) {
            try {
                val key = io.flutter.FlutterInjector.instance().flutterLoader().getLookupKeyForAsset(asset)
                appContext?.assets?.open(key)?.use { BitmapFactory.decodeStream(it) }
            } catch (e: Exception) {
                AppLog.w(TAG, "face: picture not read ($asset): $e")
                null
            }
        }
    }

    private fun putFace(drawing: LiveGl) {
        picturesOn.clear()
        val fx = drawing.faces
        val b = beauty
        fun n(m: Map<*, *>?, k: String) = ((m?.get(k) as? Number)?.toFloat() ?: 0f).coerceIn(0f, 1f)
        fx.smooth = n(b, "smooth")
        fx.eyes = n(b, "eyes")
        fx.under = n(b, "under")
        fx.glow = n(b, "glow")
        fx.makeupOpacity = if (b == null) 1f else ((b["makeupOpacity"] as? Number)?.toFloat() ?: 1f).coerceIn(0f, 1f)
        fx.makeup(picture(b?.get("makeup") as? String), picture(b?.get("makeupDeep") as? String))
        val f = face
        fx.paintOpacity = if (f == null) 1f else ((f["opacity"] as? Number)?.toFloat() ?: 1f).coerceIn(0f, 1f)
        fx.light = if (f == null) 0.4f else ((f["light"] as? Number)?.toFloat() ?: 0.4f).coerceIn(0f, 2f)
        fx.paint(picture(f?.get("paint") as? String), picture(f?.get("deep") as? String))
        fx.fruit = fruit(f?.get("fruit") as? Map<*, *>)
        fx.critter = critter(f?.get("critter") as? Map<*, *>)
        pictures.keys.retainAll(picturesOn) // what isn't on any more is let go
    }

    // A critter's ears and mane, read once and kept while it's on (each one tried used to stay, 2 to 8 MB of memory)
    private val critters = HashMap<String, FaceFx.CritterLook?>()

    private fun critter(m: Map<*, *>?): FaceFx.CritterLook? {
        val id = m?.get("id") as? String
        critters.keys.retainAll(setOfNotNull(id))
        if (m == null || id == null) return null
        return critters.getOrPut(id) {
            try {
                fun num(v: Any?) = (v as? Number)?.toFloat() ?: 0f
                fun pair(q: Map<*, *>, k: String) = (q[k] as? List<*>)?.map { num(it) } ?: listOf(0f, 0f)
                val ears = ArrayList<Bitmap>()
                val meta = ArrayList<Float>()
                for (e in (m["ears"] as? List<*>).orEmpty()) {
                    val q = e as? Map<*, *> ?: continue
                    val bitmap = picture(q["file"] as? String) ?: continue
                    val pivot = pair(q, "pivot")
                    ears += bitmap
                    meta += listOf(
                        num(q["w"]), num(q["h"]), pivot[0], pivot[1], num(q["boxH"]), num(q["side"]), num(q["size"]),
                        num(q["spread"]), num(q["lift"]),
                    )
                }
                val mm = m["mane"] as? Map<*, *>
                val mane = mm?.let { picture(it["file"] as? String) }
                val maneMeta = if (mane != null && mm != null) {
                    val eyes = pair(mm, "eyes")
                    floatArrayOf(num(mm["w"]), num(mm["h"]), eyes[0], eyes[1], num(mm["gap"]), num(mm["snug"]).takeIf { it > 0f } ?: 1f)
                } else null
                if (ears.isEmpty() && mane == null) null
                else FaceFx.CritterLook(id, ears, meta.toFloatArray(), mane, maneMeta, (m["bounce"] as? Number)?.toFloat() ?: 3f, m["flick"] == true)
            } catch (e: Exception) {
                AppLog.w(TAG, "face: critter $id not read: $e")
                null
            }
        }
    }

    // A fruit's pictures, read once and kept while it's on (about 8 MB of memory: each one tried used to stay)
    private val fruits = HashMap<String, FaceFx.FruitLook?>()

    private fun fruit(m: Map<*, *>?): FaceFx.FruitLook? {
        val id = m?.get("id") as? String
        fruits.keys.retainAll(setOfNotNull(id))
        if (m == null || id == null) return null
        return fruits.getOrPut(id) {
            try {
                fun num(v: Any?) = (v as? Number)?.toFloat() ?: 0f
                fun pair(k: String) = (m[k] as? List<*>)?.map { num(it) } ?: listOf(0f, 0f)
                val box = pair("box")
                val face = pair("face")
                val skin = (m["skin"] as? String)?.removePrefix("#")?.toLongOrNull(16) ?: 0xFFFFFFL
                val meta = floatArrayOf(
                    box[0], box[1], num(m["fit"]), num(m["tall"]), face[0], face[1], num(m["body"]),
                    ((skin shr 16) and 255) / 255f, ((skin shr 8) and 255) / 255f, (skin and 255) / 255f,
                    (m["turnMost"] as? Number)?.toFloat() ?: 90f,
                )
                val pics = (m["pictures"] as? List<*>).orEmpty().mapNotNull { p ->
                    val q = p as? Map<*, *> ?: return@mapNotNull null
                    val bitmap = picture(q["file"] as? String) ?: return@mapNotNull null
                    val row = (q["row"] as? List<*>)?.map { num(it) }
                    FaceFx.FruitPicture(
                        bitmap, (q["yaw"] as? Number)?.toInt() ?: 0, (q["nod"] as? Number)?.toInt() ?: 0,
                        row?.getOrNull(0) ?: -1f, row?.getOrNull(1) ?: -1f,
                    )
                }
                if (pics.isEmpty()) {
                    // (none of its pictures are in the app: they were left out of pubspec.yaml's folders once)
                    AppLog.w(TAG, "face: fruit $id has none of its pictures in the app, so it isn't drawn")
                    null
                } else FaceFx.FruitLook(id, meta, pics)
            } catch (e: Exception) {
                AppLog.w(TAG, "face: fruit $id not read: $e")
                null
            }
        }
    }

    @Volatile private var voice: VoiceChain? = null
    @Volatile private var voiceRecipe: Map<*, *>? = null
    private val pads = SoundPads { id, playing, ms ->
        main.post { onEvent?.invoke("sound", mapOf("id" to id, "playing" to playing, "ms" to ms)) }
    }

    fun fx(state: Map<*, *>) {
        val newBeauty = state["beauty"] as? Map<*, *>
        val newFace = state["face"] as? Map<*, *>
        if (newBeauty != beauty || newFace != face) {
            beauty = newBeauty
            face = newFace
            gl?.let { putFace(it) }
            AppLog.i(TAG, "live: face ${if (newBeauty == null) "no beauty" else "beauty on"}, ${newFace?.get("paint") ?: "no paint"}")
        }
        val recipe = state["voice"] as? Map<*, *>
        if (recipe != voiceRecipe) {
            voiceRecipe = recipe
            voice = VoiceChain.from(recipe) // a new one starts clean; the sound thread picks it up at the next block
            AppLog.i(TAG, if (voice == null) "live: voice off" else "live: voice on")
        }
    }

    fun soundPlay(id: String, path: String, volume: Double) = pads.play(id, path, volume)

    fun soundStop(id: String?) = pads.stop(id)

    /**
     * Privacy Lock (user 2026-12-15: "one button that locks everything instantly"): viewers get the Stand By card
     * (or a plain picture) and silence from the mic and the phone's sound, while every place stays connected. Only
     * an unlock in the app ends it: leaving the app, coming back, a camera loss or a reconnect never do. Unlocking
     * puts back the pause the streamer had before (a muted mic stays muted: [micOn] is never touched).
     */
    @Volatile var locked = false; private set
    private var pausedBeforeLock = false

    fun lock(on: Boolean, from: String) {
        if (!running) return
        if (locked != on) {
            if (on) {
                pausedBeforeLock = userPaused // the dead zone card isn't the streamer's pause
                locked = true
                if (userPaused) showCard() else pause(true)
            } else {
                locked = false
                if (!pausedBeforeLock) pause(false) else showCard()
            }
            AppLog.i(TAG, "live: privacy lock ${if (on) "on" else "off"} (from the $from)")
            ShareService.locked = on
            appContext?.let { ShareService.update(it) }
        }
        main.post { onEvent?.invoke("locked", mapOf("on" to on, "from" to from)) }
    }

    fun bubble(x: Double?, y: Double?, show: Boolean?) {
        val g = gl ?: return
        if (!faceOverlay) { // the floating circle sets its own spot
            x?.let { g.bubbleX = it.toFloat() }
            y?.let { g.bubbleY = it.toFloat() }
        }
        show?.let { bubbleWanted = it; g.bubbleOn = it; if (faceOverlay) FaceBubble.visible(it) }
    }

    /** The Stand By card shown while the camera is paused (raw RGBA from Dart's stand_by.dart). Kept for the next
     *  start too, so the first pause never waits. */
    private var standByCard: android.graphics.Bitmap? = null

    fun standBy(rgba: ByteArray, w: Int, h: Int) {
        if (w <= 0 || h <= 0 || rgba.size < w * h * 4) return
        val bitmap = android.graphics.Bitmap.createBitmap(w, h, android.graphics.Bitmap.Config.ARGB_8888)
        bitmap.copyPixelsFromBuffer(java.nio.ByteBuffer.wrap(rgba)) // ARGB_8888 is RGBA byte order in memory
        standByCard?.recycle()
        standByCard = bitmap
        if (locked) return // the Privacy Lock card stays until the unlock
        if (deadZone && !userPaused) return // the dead zone card stays; this one shows at the streamer's next pause
        try { gl?.standBy(bitmap) } catch (e: Exception) { AppLog.w(TAG, "live: stand by card not set: $e") }
    }

    /** The Privacy Lock card (Dart's privacy_card.dart, drawn ahead): "PRIVACY LOCK ON · Stream Is Fine". */
    private var lockCard: android.graphics.Bitmap? = null

    fun lockCard(rgba: ByteArray, w: Int, h: Int) {
        if (w <= 0 || h <= 0 || rgba.size < w * h * 4) return
        val bitmap = android.graphics.Bitmap.createBitmap(w, h, android.graphics.Bitmap.Config.ARGB_8888)
        bitmap.copyPixelsFromBuffer(java.nio.ByteBuffer.wrap(rgba))
        lockCard?.recycle()
        lockCard = bitmap
        if (locked) try { gl?.standBy(bitmap) } catch (_: Exception) {}
    }

    /** The streamer's own pause (Stand By, Privacy Break, or the lock's): the dead zone card never counts as one. */
    private var userPaused = false

    fun pause(on: Boolean) {
        if (!on && locked) return // only an unlock brings the picture back
        if (userPaused == on) return
        userPaused = on
        if (on) pads.stop(null) // Stand By ends the sounds (both phones)
        if (deadZone && on) AppLog.i(TAG, "live: paused during a dead zone (the streamer's card takes over)")
        showCard()
    }

    /**
     * Puts the right picture in the stream: the lock card, the streamer's Stand By card, the dead zone card, or the
     * camera. The phone's own preview keeps the camera whatever the stream shows.
     */
    private fun showCard() {
        val g = gl ?: return
        val was = g.paused
        val card = when {
            locked -> lockCard
            userPaused -> standByCard
            deadZone -> deadCard ?: standByCard
            else -> null
        }
        val on = locked || userPaused || deadZone
        card?.let { try { g.standBy(it) } catch (e: Exception) { AppLog.w(TAG, "live: card not set: $e") } }
        g.paused = on
        g.keepPrivate = locked || userPaused // a dead zone copy never keeps what a privacy card hides
        applyRung() // a still card goes out light; the picture's own rate comes back with the camera
        if (was == on) return
        // a fresh keyframe each way (user 2026-12-10: pausing froze and stuttered on stream): after seconds of a
        // flat picture the encoder's next change would otherwise ride on tiny P-frames until the next keyframe
        try {
            video?.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0) })
        } catch (_: Exception) {}
        AppLog.i(TAG, "live: camera ${if (on) "paused" else "back"}${if (on && !userPaused && !locked) " (dead zone card)" else ""}")
        if (on) {
            pausedAt = System.currentTimeMillis()
        } else if (source != "screen") {
            // user 2026-12-11: after a long pause with the app in the background the camera came back frozen until
            // a flip. Android takes the camera away from background apps (often with no callback we can trust), so
            // a pause that lasted a while, or a camera we know is gone, opens it again (the same as a flip, same side).
            val away = System.currentTimeMillis() - pausedAt
            if (camerasGone() || away > 5_000) {
                AppLog.i(TAG, "live: camera opened again after ${away / 1000} s paused (had camera ${camera != null}, session ${session != null})")
                reopenCamera()
            }
        }
    }

    private var pausedAt = 0L

    /** The app came back to the front: a camera that Android closed while we were away opens again. */
    fun resumed() {
        if (!running || source == "screen" || gl?.paused == true) return
        if (camerasGone()) {
            AppLog.i(TAG, "live: camera was closed while the app was away, opening it again")
            reopenCamera()
        }
    }

    @Synchronized
    private fun reopenCamera() {
        val app = appContext ?: return
        if (!running) return
        closeCameras()
        try { openCamera(app) } catch (e: Exception) { AppLog.w(TAG, "live: camera not opened again: $e") }
    }

    @Synchronized
    fun flip() {
        val app = appContext ?: return
        if (!running || source == "screen") return
        front = !front // Two Cameras: the other camera fills the picture, this one goes in the bubble
        closeCameras()
        openCamera(app)
    }

    /** Battery Saver or heat (PhoneWatch): a lighter stream while it lasts. */
    fun lighter(on: Boolean, hot: Boolean = false) {
        if (!running) return
        lighterOn = on
        lighterHot = on && hot
        // warm: fewer pictures first (60 -> 30, 30 -> 24), with a gentler bitrate cut than Battery Saver's
        gl?.drawFps = if (lighterHot) (if (fps > 30) 30 else min(fps, 24)) else fps
        applyRung()
        AppLog.i(TAG, "live: ${if (on) "lighter (${if (hot) "phone warm" else if (PhoneWatch.low) "battery low" else "Battery Saver"})" else "full quality again"}, ${gl?.drawFps ?: fps} fps, sending $kbps kbps")
        // the live screen says why the quality is lower, for as long as it is (S26 log 2026-12-11)
        onEvent?.invoke("lighter", mapOf("on" to on, "why" to if (!on) "" else if (hot) "hot" else if (PhoneWatch.low) "battery" else "saver", "fps" to (gl?.drawFps ?: fps)))
        gl?.bubbleOn = bubbleWanted && !on // the bubble's camera is the warmest part: off while the phone is hot
    }

    private var bubbleWanted = true

    /** Both: the face bubble is FaceBubble's floating circle (the app shows no drag picture). */
    var faceOverlay = false
        private set

    /** The battery's temperature (°C), the closest thing to "how hot is the phone" every Android has. */
    private fun batteryTemp(): Double {
        val i = appContext?.registerReceiver(null, android.content.IntentFilter(android.content.Intent.ACTION_BATTERY_CHANGED))
        return (i?.getIntExtra(android.os.BatteryManager.EXTRA_TEMPERATURE, 0) ?: 0) / 10.0
    }

    private fun batteryPct(): Int {
        val bm = appContext?.getSystemService(Context.BATTERY_SERVICE) as? android.os.BatteryManager ?: return -1
        return bm.getIntProperty(android.os.BatteryManager.BATTERY_PROPERTY_CAPACITY)
    }

    // Video ----------------------------------------------------------------------------------------------------

    private fun openVideo() {
        val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height).apply {
            setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
            setInteger(MediaFormat.KEY_BIT_RATE, kbps * 1000)
            setInteger(MediaFormat.KEY_FRAME_RATE, fps)
            setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2) // every place asks for 2 s keyframes
            setInteger(MediaFormat.KEY_BITRATE_MODE, MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR)
            setLong(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER, 1_000_000L / fps * 2) // a still screen keeps ticking
            setInteger(MediaFormat.KEY_PROFILE, MediaCodecInfo.CodecProfileLevel.AVCProfileHigh)
            setInteger(MediaFormat.KEY_LEVEL, MediaCodecInfo.CodecProfileLevel.AVCLevel41)
            if (Build.VERSION.SDK_INT >= 29) setInteger(MediaFormat.KEY_MAX_B_FRAMES, 0)
        }
        val codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
        try {
            codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        } catch (e: Exception) {
            // some encoders refuse High: Main is fine everywhere
            format.setInteger(MediaFormat.KEY_PROFILE, MediaCodecInfo.CodecProfileLevel.AVCProfileMain)
            codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        }
        val surface = codec.createInputSurface()
        codec.start()
        video = codec
        videoSurface = surface
        gl?.encoder(surface)
        videoThread = Thread({ drainVideo(codec) }, "SprigCastLiveVideo").apply { start() }
    }

    private fun drainVideo(codec: MediaCodec) {
        val info = MediaCodec.BufferInfo()
        while (running) {
            val index = try { codec.dequeueOutputBuffer(info, 100_000) } catch (_: IllegalStateException) { return }
            if (index < 0) continue
            val buffer = codec.getOutputBuffer(index)
            if (buffer != null && info.size > 0) {
                val bytes = ByteArray(info.size)
                buffer.position(info.offset)
                buffer.get(bytes)
                if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) {
                    Flv.avcHeader(bytes)?.let { h -> for (o in outs) o.header(9, h) }
                } else {
                    val key = info.flags and MediaCodec.BUFFER_FLAG_KEY_FRAME != 0
                    val ms = ms(info.presentationTimeUs)
                    val tag = Flv.avcFrame(bytes, key)
                    for (o in outs) o.add(9, ms, tag, key)
                }
            }
            try { codec.releaseOutputBuffer(index, false) } catch (_: IllegalStateException) { return }
        }
    }

    private fun ms(us: Long): Int = max(0L, (us * 1000 - baseNs) / 1_000_000).toInt()

    // Network rungs --------------------------------------------------------------------------------------------

    /** How many distinct rungs this stream has (a 480p or 360p start has fewer; none repeats or goes above it). */
    private val RUNGS get() = rungs().size
    private var rung = 0
    private var lighterOn = false
    private var lighterHot = false
    private var slowTicks = 0
    private var wasLive = false

    /** A rung's (picture scale, kbps): the chosen quality, 70% of it, 480p at 1.5 Mbps, 360p at 0.8 Mbps (each
     *  never above the rung before it). The picture scale draws the stream smaller and fills the encoder from that,
     *  so the places keep one size (no new stream header, nothing for a player to trip on) while the encoder spends
     *  its bits on a softer picture, which looks far better than blocky 720p at the same rate. */
    private fun rungs(): List<Pair<Float, Int>> {
        val short = min(width, height).toFloat()
        // Battery Saver or heat lowers the top first, and every rung below counts from that top, so each step
        // down is a real cut (a 70% rung under a 60% cap sent the same rate: S26 log 2026-12-11)
        val share = if (lighterHot) 8 else 6 // warm already draws fewer pictures, so it cuts less
        val top = if (lighterOn) min(targetKbps, max(targetKbps * share / 10, 600)) else targetKbps
        val all = listOf(
            1f to top,
            1f to top * 7 / 10,
            min(1f, 480f / short) to min(top * 7 / 10, 1500),
            min(1f, 360f / short) to min(top * 7 / 10, 800),
            // a last rung for a weak upload (log 2026-12-17, three places on mobile data: 0.8 -> 0.6 Mbps was the
            // only step left, and 2-2.5 s upload stalls still dropped 540 frames twice)
            min(1f, 360f / short) to min(top * 7 / 10, 400),
        )
        // each rung a real step down from the one before (a 480p start had two 480p 1.05 Mbps rungs)
        val out = mutableListOf(all[0])
        for (r in all.drop(1)) {
            val last = out.last()
            if (r.first < last.first - 0.01f || r.second < last.second * 9 / 10) out.add(r.first to min(r.second, last.second))
        }
        return out
    }

    private fun rungOf(r: Int): Pair<Float, Int> = rungs().let { it[r.coerceIn(0, it.size - 1)] }

    private fun applyRung() {
        val (scale, rate) = rungOf(rung)
        setKbps(rate)
        gl?.streamScale = scale
    }

    private fun rungLabel(r: Int): String {
        val (scale, rate) = rungOf(r)
        // under 1 Mbps in kbps: two rungs both read "0.4 Mbps" (the step up and the step down looked the same, log 12-31)
        val speed = if (rate < 1000) "$rate kbps" else "${"%.1f".format(rate / 1000.0)} Mbps"
        return "${(min(width, height) * scale).roundToInt()}p $speed"
    }

    private fun stepTo(next: Int, now: Long, why: String, behind: Long) {
        val up = next < rung
        rung = next
        lastStepNs = now
        applyRung()
        AppLog.i(TAG, "live: network rung $next of ${RUNGS - 1}: ${rungLabel(next)} ($why, behind $behind ms, sending $kbps kbps)")
        onEvent?.invoke("stepdown", mapOf("kbps" to kbps, "up" to up, "label" to rungLabel(next), "why" to why))
    }

    /** While the camera is paused the stream shows a still card: it needs few bits, and the encoder's constant rate
     *  would pad it back up (log 2026-12-17: ~510 kbps a place for a still card, while the phone was out on mobile
     *  data, and both drop bursts came during pauses). */
    private val PAUSED_KBPS = 250

    /** The dead zone card: lighter still, so it gets through the thinnest upload (user 2026-12-18, "all 5"). */
    private val DEAD_KBPS = 150

    /** The upload stuck this long is a dead zone. */
    private const val DEAD_MS = 2_000L

    // Dead zones ------------------------------------------------------------------------------------------------
    //
    // User 2026-12-18 (mobile data, "all 5"): when the upload is stuck past 2 s, viewers get a calm "Lost Signal ·
    // Back Soon" card at 150 kbps instead of a frozen picture (1); the places after the main one get sound only
    // until the main place catches up (2); the sound drops to 64 kbps on the lowest rung and in a dead zone (3);
    // the phone keeps its own copy of the real picture while it lasts (4, [DeadZoneKeep]); and Stream Ended lists
    // them (5). It all ends by itself once the upload has been calm for 5 s.

    @Volatile private var deadZone = false
    private var deadCard: android.graphics.Bitmap? = null
    private var deadSinceNs = 0L

    /** When the last dead zone ended, and whether this one came within a minute of it. One rung down a time took
     *  five dead zones in 82 seconds to get from 720p to 360p (tester log 2026-12-21), so a repeat goes there at once. */
    private var lastDeadEndNs = 0L
    private var deadAgain = false
    private var calmTicks = 0

    /** Each dead zone: (seconds into the stream it began, how long it lasted). */
    private val deadZones = mutableListOf<Pair<Int, Int>>()
    private var keepDeadZones = true
    private var keep: DeadZoneKeep? = null
    private var keepUntilNs = 0L
    private var keptCopies = 0

    /** The sound's rate: 128 kbps, or 64 on the lowest rung and in a dead zone (read by the sound thread). */
    @Volatile private var soundKbps = 128

    /** The dead zone card (Dart's privacy_card.dart, drawn ahead at start). */
    fun deadZoneCard(rgba: ByteArray, w: Int, h: Int) {
        if (w <= 0 || h <= 0 || rgba.size < w * h * 4) return
        val bitmap = android.graphics.Bitmap.createBitmap(w, h, android.graphics.Bitmap.Config.ARGB_8888)
        bitmap.copyPixelsFromBuffer(java.nio.ByteBuffer.wrap(rgba))
        deadCard?.recycle()
        deadCard = bitmap
        if (deadZone && !userPaused && !locked) showCard()
    }

    /** The place everything goes to first in a dead zone: the first one that's live, in the streamer's order. */
    private fun mainPlace(): RtmpOut? = outs.firstOrNull { it.state == "live" } ?: outs.firstOrNull()

    /** The upload as the phone sees it: the least-behind place still getting the picture (a slow server alone
     *  isn't a dead zone; every place stuck is). */
    private fun uploadBehindMs(): Long =
        outs.filter { !it.held && it.state == "live" }.minOfOrNull { it.behindMs() } ?: 0L

    private fun deadZoneTick(now: Long) {
        val live = outs.filter { it.state == "live" }
        val allDown = wasLive && outs.isNotEmpty() && live.isEmpty()
        val behind = uploadBehindMs()
        if (!deadZone) {
            if (wasLive && (allDown || behind > DEAD_MS)) enterDeadZone(now, if (allDown) "no place connected" else "upload $behind ms behind")
        } else {
            calmTicks = if (!allDown && behind < 500 && mainPlace()?.state == "live") calmTicks + 1 else 0
            if (calmTicks >= 5) leaveDeadZone(now)
        }
        // the copy runs on 5 s past the dead zone (the return), and never past 10 minutes or a hot phone
        val k = keep
        if (k != null && ((!deadZone && now > keepUntilNs) || k.tooLong() || lighterOn)) {
            stopKeep(if (lighterOn) "phone warm or Battery Saver" else if (k.tooLong()) "10 minutes kept" else "dead zone over")
        }
        val wantSound = if (deadZone || (RUNGS > 1 && rung == RUNGS - 1)) 64 else 128
        if (wantSound != soundKbps) {
            soundKbps = wantSound
            AppLog.i(TAG, "live: sound $wantSound kbps (${if (wantSound == 64) "weak upload" else "upload back"})")
        }
    }

    private fun enterDeadZone(now: Long, why: String) {
        deadZone = true
        deadSinceNs = now
        deadAgain = lastDeadEndNs > 0 && now - lastDeadEndNs < 60_000_000_000L
        calmTicks = 0
        val main = mainPlace()
        if (outs.size > 1) for (o in outs) o.hold(o !== main)
        AppLog.i(TAG, "live: dead zone ($why): lost signal card at $DEAD_KBPS kbps${if (outs.size > 1) ", ${main?.name} first" else ""}")
        showCard()
        startKeep()
        onEvent?.invoke("deadZone", mapOf("on" to true, "main" to (main?.name ?: "")))
    }

    private fun leaveDeadZone(now: Long) {
        deadZone = false
        val secs = ((now - deadSinceNs) / 1_000_000_000L).toInt()
        val at = ((deadSinceNs - baseNs) / 1_000_000_000L).toInt()
        deadZones.add(at to secs)
        for (o in outs) o.hold(false)
        showCard()
        // the held places pick the picture up at the next keyframe: ask for it now
        try {
            video?.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0) })
        } catch (_: Exception) {}
        keepUntilNs = now + 5_000_000_000L
        lastDeadEndNs = now
        AppLog.i(TAG, "live: dead zone over after $secs s")
        onEvent?.invoke("deadZone", mapOf("on" to false, "seconds" to secs))
    }

    /** 4: the phone's own copy of the real picture while the stream shows the card (off when warm or on Battery
     *  Saver, or with under 1 GB free). */
    private fun startKeep() {
        if (!keepDeadZones || keep != null || lighterOn) return
        val app = appContext ?: return
        val g = gl ?: return
        if (!DeadZoneKeep.roomFor(app)) {
            AppLog.i(TAG, "live: no dead zone copy (under 1 GB free)")
            return
        }
        keep = try {
            DeadZoneKeep(app, width, height, fps, min(targetKbps, 6000), audioFormat).also {
                g.keepPrivate = locked || userPaused
                g.keep(it.surface, width, height)
            }
        } catch (e: Exception) {
            AppLog.w(TAG, "live: no dead zone copy: $e")
            null
        }
    }

    private fun stopKeep(why: String) {
        val k = keep ?: return
        keep = null
        try { gl?.keep(null, 0, 0) } catch (_: Exception) {}
        thread(name = "SprigCastKeepEnd") {
            val saved = k.finish()
            if (saved != null) {
                keptCopies++
                AppLog.i(TAG, "live: dead zone copy saved ($why, ${k.seconds()} s)")
                main.post { onEvent?.invoke("kept", mapOf("seconds" to k.seconds(), "where" to saved)) }
            }
        }
    }

    /** The sound encoder's output format (for the copy's sound track). */
    @Volatile private var audioFormat: MediaFormat? = null

    private fun setKbps(target: Int) {
        val next = when {
            deadZone -> min(target, DEAD_KBPS)
            gl?.paused == true -> min(target, PAUSED_KBPS)
            else -> target
        }
        kbps = next
        try {
            video?.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_VIDEO_BITRATE, next * 1000) })
        } catch (_: Exception) {}
    }

    // Screen ---------------------------------------------------------------------------------------------------

    private fun openScreen(context: Context) {
        val data = DirectScreen.consentData ?: throw IllegalStateException(Tr.t("Android didn't allow screen sharing."))
        val manager = context.getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val p = manager.getMediaProjection(DirectScreen.consentCode, data)
            ?: throw IllegalStateException(Tr.t("Android didn't allow screen sharing."))
        DirectScreen.consentData = null // each yes is good for one share
        projection = p
        contentSize = null
        fitted = null
        ChatBubble.sharing(context, true)
        p.registerCallback(object : MediaProjection.Callback() {
            // Android 14+: a single app is out of sight at first; tells the chat bubble it may show
            override fun onCapturedContentVisibilityChanged(isVisible: Boolean) {
                ChatBubble.captured(isVisible)
            }

            // Android 14+: the shared app's size (and each time it turns)
            override fun onCapturedContentResize(w: Int, h: Int) {
                if (!running || w <= 0 || h <= 0) return
                contentSize = Pair(w, h)
                AppLog.i(TAG, "live: shared content now ${w}x$h")
                refit(w, h)
            }

            override fun onStop() {
                if (running) main.post {
                    val s = stop()
                    onEvent?.invoke("ended", s + mapOf("why" to Tr.t("Android stopped the screen share.")))
                }
            }
        }, main)
        val surface = gl!!.screenSurface()
        screenDpi = context.resources.displayMetrics.densityDpi
        val (sw, sh) = screenNow(context)
        val (fw, fh) = fit(sw, sh)
        gl?.screenSize(fw, fh)
        virtualDisplay = p.createVirtualDisplay(
            "SprigCastLive", fw, fh, screenDpi, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, surface, null, null,
        )
        // the entire screen turning: follow it (a single app with a size report follows that instead)
        val dm = context.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager
        val l = object : DisplayManager.DisplayListener {
            override fun onDisplayAdded(id: Int) {}
            override fun onDisplayRemoved(id: Int) {}
            override fun onDisplayChanged(id: Int) {
                if (!running || id != android.view.Display.DEFAULT_DISPLAY) return
                // Both: the face bubble stays upright as the phone turns (S25 2026-12-11: it stayed sideways)
                if (source == "both") gl?.cameraTurn = rotation(context) * 90
                if (contentSize != null) return
                val (w, h) = screenNow(context)
                refit(w, h)
            }
        }
        displayListener = l
        dm.registerDisplayListener(l, main)
    }

    private var displayListener: DisplayManager.DisplayListener? = null

    /** Camera: the picture stays upright as the phone turns (the stream box doesn't change, the fit does). */
    private fun followTurns(context: Context) {
        val dm = context.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager
        val l = object : DisplayManager.DisplayListener {
            override fun onDisplayAdded(id: Int) {}
            override fun onDisplayRemoved(id: Int) {}
            override fun onDisplayChanged(id: Int) {
                if (!running || id != android.view.Display.DEFAULT_DISPLAY) return
                gl?.cameraTurn = rotation(context) * 90
            }
        }
        displayListener = l
        dm.registerDisplayListener(l, main)
    }
    private var contentSize: Pair<Int, Int>? = null
    private var screenDpi = 320
    private var fitted: Pair<Int, Int>? = null

    @Suppress("DEPRECATION")
    private fun screenNow(context: Context): Pair<Int, Int> {
        val dm = context.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager
        val pt = android.graphics.Point()
        dm.getDisplay(android.view.Display.DEFAULT_DISPLAY)?.getRealSize(pt)
        return if (pt.x > 0 && pt.y > 0) Pair(pt.x, pt.y) else Pair(width, height)
    }

    /** [w]x[h]'s shape, as big as fits in the stream (even sizes). */
    private fun fit(w: Int, h: Int): Pair<Int, Int> {
        val scale = min(width.toDouble() / w, height.toDouble() / h)
        return Pair(max(2, (w * scale).toInt() / 2 * 2), max(2, (h * scale).toInt() / 2 * 2))
    }

    /** The shared picture's shape changed: the VirtualDisplay takes it, so it fills its box with no bars inside. */
    @Synchronized
    private fun refit(w: Int, h: Int) {
        val vd = virtualDisplay ?: return
        val next = fit(w, h)
        if (next == fitted) return
        fitted = next
        AppLog.i(TAG, "live: screen box now ${next.first}x${next.second} in ${width}x$height")
        gl?.screenSize(next.first, next.second)
        try {
            vd.resize(next.first, next.second, screenDpi)
            // no unhook/rehook of the surface here: on the S25 it stopped the screen's first frames for good (Screen
            // streams sent ~0.2 Mbps and Twitch hung up); LiveGl's keepUp re-sends the last picture while it is still
            video?.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0) })
        } catch (e: Exception) {
            AppLog.w(TAG, "live: resize failed: $e")
        }
    }

    // Camera ---------------------------------------------------------------------------------------------------

    @SuppressLint("MissingPermission")
    private fun closeCameras() {
        for (x in listOf(session, secondSession)) try { x?.close() } catch (_: Exception) {}
        session = null
        secondSession = null
        for (x in listOf(camera, secondCamera)) try { x?.close() } catch (_: Exception) {}
        camera = null
        secondCamera = null
    }

    private fun camerasGone(): Boolean =
        camera == null || session == null || (source == "cameras" && (secondCamera == null || secondSession == null))

    /** A back and a front camera this phone can run at the same time (Android 11+), or null. */
    fun twoCameras(context: Context): Pair<String, String>? {
        if (Build.VERSION.SDK_INT < 30) return null
        return try {
            val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
            fun facing(id: String) = manager.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING)
            manager.concurrentCameraIds.firstNotNullOfOrNull { set ->
                val back = set.firstOrNull { facing(it) == CameraCharacteristics.LENS_FACING_BACK }
                val frontId = set.firstOrNull { facing(it) == CameraCharacteristics.LENS_FACING_FRONT }
                if (back != null && frontId != null) back to frontId else null
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun openCamera(context: Context) {
        if (source == "cameras") {
            val pair = twoCameras(context) ?: throw IllegalStateException(Tr.t("This phone can't run two cameras at once."))
            val (back, frontId) = pair
            openCamera(context, if (front) frontId else back, bubble = false)
            openCamera(context, if (front) back else frontId, bubble = true)
            return
        }
        val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val want = if (front) CameraCharacteristics.LENS_FACING_FRONT else CameraCharacteristics.LENS_FACING_BACK
        val id = manager.cameraIdList.firstOrNull { manager.getCameraCharacteristics(it).get(CameraCharacteristics.LENS_FACING) == want }
            ?: manager.cameraIdList.firstOrNull() ?: throw IllegalStateException(Tr.t("No camera found."))
        openCamera(context, id, bubble = false)
    }

    private fun openCamera(context: Context, id: String, bubble: Boolean) {
        val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val info = manager.getCameraCharacteristics(id)
        val sensor = info.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 90
        val isFront = info.get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_FRONT
        // Both / a bubble: a small picture is enough (lighter, cooler); Two Cameras' main one stays at 720p (two
        // cameras at once only promise smaller sizes, and heat); Camera: up to the stream's size
        val maxLong = when {
            source == "both" || bubble -> 640
            source == "cameras" -> min(1280, max(width, height))
            else -> max(width, height)
        }
        val sizes = info.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
            ?.getOutputSizes(SurfaceTexture::class.java)?.toList().orEmpty()
        fun long(s: Size) = max(s.width, s.height)
        fun wide(s: Size) = abs(long(s).toDouble() / min(s.width, s.height) - 16.0 / 9) < 0.02
        val fits = sizes.filter { long(it) <= maxLong }
        val size = fits.filter(::wide).maxByOrNull { it.width * it.height }
            ?: fits.maxByOrNull { it.width * it.height } ?: sizes.minByOrNull { it.width * it.height } ?: Size(1280, 720)
        val camFps = if (bubble || source == "cameras" || source == "both") min(fps, 30) else fps
        val ranges = info.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES).orEmpty()
        val range: Range<Int>? = ranges.firstOrNull { it.lower == camFps && it.upper == camFps }
            ?: ranges.filter { it.upper == camFps }.maxByOrNull { it.lower }
        val drawing = gl ?: return
        val target = if (bubble) {
            drawing.secondSensorSideways = sensor % 180 != 0
            drawing.secondMirror = isFront
            drawing.secondSurface(size.width, size.height)
        } else {
            drawing.cameraSensorSideways = sensor % 180 != 0
            drawing.cameraTurn = rotation(context) * 90
            drawing.cameraMirror = isFront
            drawing.cameraSurface(size.width, size.height)
        }
        val thread = cameraThread ?: HandlerThread("SprigCastLiveCamera").apply { start() }.also { cameraThread = it }
        val handler = Handler(thread.looper)
        manager.openCamera(id, object : CameraDevice.StateCallback() {
            override fun onOpened(device: CameraDevice) {
                if (!running) {
                    device.close()
                    return
                }
                if (bubble) secondCamera = device else camera = device
                @Suppress("DEPRECATION")
                device.createCaptureSession(listOf(target), object : CameraCaptureSession.StateCallback() {
                    override fun onConfigured(s: CameraCaptureSession) {
                        if ((if (bubble) secondCamera else camera) !== device) return
                        if (bubble) secondSession = s else session = s
                        try {
                            val request = device.createCaptureRequest(CameraDevice.TEMPLATE_RECORD).apply {
                                addTarget(target)
                                range?.let { set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, it) }
                                set(CaptureRequest.CONTROL_MODE, CaptureRequest.CONTROL_MODE_AUTO)
                            }
                            val what = if (bubble) "bubble camera" else "camera"
                            AppLog.i(TAG, "live: $what $id opened, ${size.width}x${size.height}, ${range ?: "auto"} fps")
                            var seen = false
                            s.setRepeatingRequest(request.build(), object : CameraCaptureSession.CaptureCallback() {
                                override fun onCaptureCompleted(cs: CameraCaptureSession, r: CaptureRequest, t: TotalCaptureResult) {
                                    if (seen) return
                                    seen = true
                                    AppLog.i(TAG, "live: $what $id first picture")
                                }
                            }, handler)
                        } catch (e: Exception) {
                            AppLog.w(TAG, "camera request failed: $e")
                        }
                    }

                    override fun onConfigureFailed(s: CameraCaptureSession) {
                        AppLog.w(TAG, "camera session refused")
                    }
                }, handler)
            }

            override fun onDisconnected(device: CameraDevice) {
                AppLog.i(TAG, "live: ${if (bubble) "bubble " else ""}camera taken away (app in the background or another app wants it)")
                device.close()
                if (camera === device) camera = null
                if (secondCamera === device) secondCamera = null
            }

            override fun onError(device: CameraDevice, error: Int) {
                AppLog.w(TAG, "${if (bubble) "bubble " else ""}camera error $error")
                device.close()
                if (camera === device) camera = null
                if (secondCamera === device) secondCamera = null
            }
        }, handler)
    }

    @Suppress("DEPRECATION")
    private fun rotation(context: Context): Int =
        (context.getSystemService(Context.WINDOW_SERVICE) as WindowManager).defaultDisplay.rotation

    // Sound ----------------------------------------------------------------------------------------------------

    private const val RATE = 48_000
    private const val BLOCK = 1024 // AAC frame size
    private const val MIC_GAIN = 2.0 // +6 dB: the camcorder mic comes in quiet next to the phone's own sound
    private const val GAME_BASE = 0.5 // -6 dB: all phone sound (game, music, videos) sits under the voice
    // user 2026-12-11 "ducking isnt working when i speak the game should be lower": 18 dB of ducking (was 10),
    // set off by softer speech, and the game waits longer before coming back up
    private const val GAME_DUCKED = 0.063 // about -24 dB while talking (18 dB under GAME_BASE)
    private const val TALK_RMS = 500.0 // about -36 dBFS after the boost: talking, not room noise
    private const val TALK_HOLD_NS = 800_000_000L // stays ducked 0.8 s after the last word
    private const val DUCK_DOWN = 0.004 // per sample at 48 kHz: ~5 ms to duck
    private const val DUCK_UP = 0.00003 // ~700 ms to come back
    // Tap filter (user 2026-12-11 "it hears every tap i make or shuffle with my fingers"): the phone's mic sits
    // under the fingers. A short hop that jumps well over the mic's running level all at once is a tap or rub,
    // not speech (a voice builds up over tens of ms), so it's turned down 18 dB for ~20 ms, even mid-sentence.
    // Build 283 lesson (S25 2026-12-11): jumps alone also caught the start of words (up to 36 a 30 s while talking,
    // "slight cut off when talking"). A tap is also SHORT: it falls ~6 dB within the next two hops; a word keeps going.
    private const val TAP_HOP = 128 // ~2.7 ms
    private const val TAP_JUMP = 31.6 // energy over the running level: ~15 dB
    private const val TAP_ONSET = 10.0 // energy over the hop before: ~10 dB in 2.7 ms
    private const val TAP_FALL = 0.25 // the next two hops are both ~6 dB under it
    private const val TAP_GAIN = 0.125 // -18 dB
    private const val TAP_HOPS = 5 // ~13 ms
    private const val GATE_OPEN_RMS = 300.0 // about -41 dBFS after the boost: even a soft voice opens the gate
    private const val GATE_CLOSED = 0.1 // -20 dB between words, not dead silence
    // with the phone's voice processing: only -10 dB between words (user 2026-12-11 "a lot of background noise"; a
    // full gate there ate soft words on the iPhone)
    private const val GATE_SOFT = 0.32
    private const val CLICK_CREST = 9.0 // peak / average above this = a click or tap, not speech
    private const val GATE_HOLD_NS = 700_000_000L // stays open 0.7 s after the voice (word endings, soft syllables)
    private const val GATE_ATTACK = 0.02 // ~1 ms to open (no clipped first syllable)
    private const val GATE_RELEASE = 0.00005 // ~400 ms to close

    /** An AAC-LC 48 kHz stereo encoder at [kbps] (its header is the same at any rate, so a swap needs no new one). */
    private fun soundCodec(kbps: Int): MediaCodec {
        val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, RATE, 2).apply {
            setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
            setInteger(MediaFormat.KEY_BIT_RATE, kbps * 1000)
            setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, BLOCK * 4 * 2)
        }
        val codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
        codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        codec.start()
        return codec
    }

    @SuppressLint("MissingPermission")
    private fun openSound(context: Context) {
        val codec = soundCodec(128)
        audio = codec
        val minMono = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        // The phone's own voice processing first (the call/video-chat path: noise and echo removal tuned for
        // speech, user 2026-12-10 "i still hear my keyboard"); the plain camcorder mic if a phone refuses it.
        fun open(source: Int): AudioRecord? = try {
            AudioRecord(source, RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, max(minMono, RATE))
                .takeIf { it.state == AudioRecord.STATE_INITIALIZED }
        } catch (e: Exception) {
            AppLog.w(TAG, "mic source $source refused: $e"); null
        }
        mic = open(MediaRecorder.AudioSource.VOICE_COMMUNICATION) ?: open(MediaRecorder.AudioSource.CAMCORDER)
        voiceProcessed = mic?.audioSource == MediaRecorder.AudioSource.VOICE_COMMUNICATION
        mic?.let { m ->
            AppLog.i(TAG, "live: mic ${if (m.audioSource == MediaRecorder.AudioSource.VOICE_COMMUNICATION) "voice processing" else "camcorder"}")
            try {
                if (android.media.audiofx.AcousticEchoCanceler.isAvailable()) {
                    echo = android.media.audiofx.AcousticEchoCanceler.create(m.audioSessionId)?.apply { enabled = true }
                }
            } catch (_: Exception) {}
        }
        val p = projection
        if (p != null && Build.VERSION.SDK_INT >= 29) {
            phoneSound = try {
                val config = AudioPlaybackCaptureConfiguration.Builder(p)
                    .addMatchingUsage(AudioAttributes.USAGE_MEDIA)
                    .addMatchingUsage(AudioAttributes.USAGE_GAME)
                    .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN)
                    .build()
                AudioRecord.Builder()
                    .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(RATE)
                        .setChannelMask(AudioFormat.CHANNEL_IN_STEREO).build())
                    .setBufferSizeInBytes(RATE * 4)
                    .setAudioPlaybackCaptureConfig(config)
                    .build()
                    .takeIf { it.state == AudioRecord.STATE_INITIALIZED }
            } catch (e: Exception) {
                AppLog.w(TAG, "no phone sound: $e"); null
            }
        }
        // the phone's own noise filter on the mic, where it has one (fans, hum, room hiss)
        mic?.let { m ->
            try {
                if (android.media.audiofx.NoiseSuppressor.isAvailable()) {
                    noise = android.media.audiofx.NoiseSuppressor.create(m.audioSessionId)?.apply { enabled = true }
                }
            } catch (e: Exception) {
                AppLog.w(TAG, "no noise filter: $e")
            }
        }
        lowCut = LowCut(RATE, 100.0)
        gateGain = 0.0
        gateOpenNs = 0L
        tapLevel = 1e4; tapPrev = 1e4; tapLeft = 0; tapGain = 1.0; taps = 0
        mic?.startRecording()
        phoneSound?.startRecording()
        soundThread = Thread({ soundLoop(codec) }, "SprigCastLiveSound").apply { start() }
    }

    private var gameGain = GAME_BASE
    private var gateGain = 0.0
    private var gateOpenNs = 0L
    private var noise: android.media.audiofx.NoiseSuppressor? = null
    private var echo: android.media.audiofx.AcousticEchoCanceler? = null
    private var noiseFloor = 200.0 // the room's own level between words (after the boost), learned as it goes
    private var voicedBlocks = 0
    private var voiceProcessed = false
    private var lowCut = LowCut(48_000, 100.0)
    private val micClean = DoubleArray(1024)
    private val micOut = FloatArray(1024)
    private val padL = DoubleArray(1024)
    private val padR = DoubleArray(1024)
    private var voiceNow: VoiceChain? = null
    private val phoneLate = ShortArray(1024 * 2 * 4) // the phone's sound held back while a shifted voice is on
    private var phoneLateAt = 0

    /** A 2nd-order high-pass (RBJ biquad): takes out rumble, bumps and hum under [hz]. */
    private class LowCut(rate: Int, hz: Double) {
        private val b0: Double; private val b1: Double; private val b2: Double
        private val a1: Double; private val a2: Double
        private var x1 = 0.0; private var x2 = 0.0; private var y1 = 0.0; private var y2 = 0.0
        init {
            val w = 2 * Math.PI * hz / rate
            val alpha = Math.sin(w) / (2 * 0.7071)
            val c = Math.cos(w)
            val a0 = 1 + alpha
            b0 = (1 + c) / 2 / a0; b1 = -(1 + c) / a0; b2 = (1 + c) / 2 / a0
            a1 = -2 * c / a0; a2 = (1 - alpha) / a0
        }
        fun next(x: Double): Double {
            val y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            x2 = x1; x1 = x; y2 = y1; y1 = y
            return y
        }
    }
    private var talkHoldNs = 0L
    private var tapLevel = 1e4 // the mic's running energy per sample (after the boost), taps left out
    private var tapPrev = 1e4 // the hop before's energy
    private var tapLeft = 0 // hops still turned down
    private var tapGain = 1.0
    private var taps = 0
    private var lastTapLogNs = 0L

    private val hopEnergy = DoubleArray(16)

    /** Turns down taps and finger rubs in [x] (the first [n] samples, already boosted by [boost]) in place. */
    private fun cutTaps(x: DoubleArray, n: Int, boost: Double) {
        // each hop's energy first: a tap is judged by what comes after it too (the whole block is here)
        val hops = (n + TAP_HOP - 1) / TAP_HOP
        for (k in 0 until hops) {
            val from = k * TAP_HOP
            val end = min(n, from + TAP_HOP)
            var e = 0.0
            for (i in from until end) e += x[i] * x[i]
            hopEnergy[k] = e * boost * boost / (end - from)
        }
        var h = 0
        var k = 0
        while (h < n) {
            val end = min(n, h + TAP_HOP)
            val e = hopEnergy[k]
            // short: the two hops after it are both well down (at the block's end there's nothing to see: not a tap)
            val short = k + 2 < hops && hopEnergy[k + 1] < e * TAP_FALL && hopEnergy[k + 2] < e * TAP_FALL
            val tap = short && e > tapLevel * TAP_JUMP && e > tapPrev * TAP_ONSET && e > GATE_OPEN_RMS * GATE_OPEN_RMS
            if (tap) {
                if (tapLeft == 0) taps++
                tapLeft = TAP_HOPS
            } else {
                // the running level follows speech and the room, never the taps (~100 ms)
                tapLevel += (e - tapLevel) * 0.03
            }
            tapPrev = e
            val to = if (tapLeft > 0) TAP_GAIN else 1.0
            if (tapLeft > 0) tapLeft--
            for (i in h until end) {
                // ~0.3 ms down (the tap's first hop is already caught: the whole block is here), ~3 ms back up
                tapGain += (to - tapGain) * (if (to < tapGain) 0.07 else 0.007)
                x[i] *= tapGain
            }
            h = end
            k++
        }
        val now = System.nanoTime()
        if (taps > 0 && now - lastTapLogNs > 30_000_000_000L) {
            AppLog.i(TAG, "live: turned down $taps taps or finger noises on the mic")
            taps = 0
            lastTapLogNs = now
        }
    }

    /** Rounds off peaks above about -3 dB instead of hard clipping (the mic boost and the mix). */
    private fun soft(x: Double): Int {
        val knee = 23000.0
        val a = Math.abs(x)
        val y = if (a <= knee) a else knee + (32767 - knee) * Math.tanh((a - knee) / (32767 - knee))
        return (if (x < 0) -y else y).toInt().coerceIn(-32768, 32767)
    }

    /**
     * Mixes mic (mono, doubled) and phone sound (stereo) into AAC blocks; the mic is the clock when there is one.
     * The mic sits on top: the phone's sound plays at -6 dB and ducks to about -16 dB while the streamer talks.
     */
    private fun soundLoop(first: MediaCodec) {
        var codec = first
        var codecKbps = 128
        var asc: ByteArray? = null
        val micBuf = ShortArray(BLOCK)
        val phoneBuf = ShortArray(BLOCK * 2)
        val out = ByteArray(BLOCK * 4)
        val info = MediaCodec.BufferInfo()
        var samples = 0L
        var firstNs = 0L
        var peak = 0
        val info2 = MediaCodec.BufferInfo()

        /** Hands every finished AAC frame to the places (and the dead zone copy); true once [c] reached its end. */
        fun drain(c: MediaCodec, i: MediaCodec.BufferInfo): Boolean {
            while (true) {
                val o = c.dequeueOutputBuffer(i, 0)
                if (o == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    audioFormat = c.outputFormat
                    continue
                }
                if (o < 0) return false
                val b = c.getOutputBuffer(o)
                if (b != null && i.size > 0) {
                    val bytes = ByteArray(i.size)
                    b.position(i.offset)
                    b.get(bytes)
                    if (i.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) {
                        // the same header at 64 or 128 kbps: sent again only if a phone's encoder made a new one
                        if (asc == null || !bytes.contentEquals(asc)) for (x in outs) x.header(8, Flv.aacHeader(bytes))
                        asc = bytes
                    } else {
                        val tag = Flv.aacFrame(bytes)
                        val ms = ms(i.presentationTimeUs)
                        for (x in outs) x.add(8, ms, tag, false)
                        keep?.audio(bytes, i.presentationTimeUs)
                    }
                }
                val end = i.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
                c.releaseOutputBuffer(o, false)
                if (end) return true
            }
        }

        var lastLevelNs = 0L
        while (running) {
            val m = mic
            val ph = phoneSound
            var gotMic = 0
            var gotPhone = 0
            try {
                if (m != null) gotMic = m.read(micBuf, 0, BLOCK)
                if (ph != null) {
                    gotPhone = ph.read(phoneBuf, 0, BLOCK * 2, if (m != null) AudioRecord.READ_NON_BLOCKING else AudioRecord.READ_BLOCKING)
                }
            } catch (_: Exception) {
                break
            }
            if ((m == null && ph == null) || gotMic < 0) { // no sound source, or the mic went away
                try { Thread.sleep(BLOCK * 1000L / RATE) } catch (_: InterruptedException) { break } // silence keeps places happy
            }
            if (firstNs == 0L) firstNs = System.nanoTime() - BLOCK * 1_000_000_000L / RATE
            // Mic filters (user 2026-12-10 "so it does not pick up every sound"): low cut under 100 Hz (bumps,
            // hum, wind), then a gate that closes on room noise between words and opens at once for the voice.
            val n = if (micOn && !locked) gotMic.coerceAtMost(BLOCK) else 0
            if (locked) gotPhone = 0 // Privacy Lock: the phone's sound goes as silence too
            var sum = 0.0
            var top = 0.0
            for (i in 0 until BLOCK) {
                val x = if (i < n) lowCut.next(micBuf[i].toDouble()) else 0.0
                micClean[i] = x
                sum += x * x
                if (Math.abs(x) > top) top = Math.abs(x)
            }
            // taps first, so they neither open the gate nor duck the game
            if (n > 0) {
                cutTaps(micClean, n, MIC_GAIN)
                sum = 0.0
                top = 0.0
                for (i in 0 until n) {
                    sum += micClean[i] * micClean[i]
                    if (Math.abs(micClean[i]) > top) top = Math.abs(micClean[i])
                }
            }
            val rms = if (n > 0) Math.sqrt(sum / n) * MIC_GAIN else 0.0
            val nowBlock = System.nanoTime()
            // The gate opens for speech, not for every sound: louder than the room by ~10 dB, steady rather than a
            // spike (a key click's peak is many times its average; a voice's is a few), for 2 blocks in a row (~40 ms,
            // longer than a click). Once open, the voice keeps it open.
            val gateOpen = nowBlock < gateOpenNs
            val threshold = max(GATE_OPEN_RMS, noiseFloor * 2.2) // ~7 dB over the room
            val crest = if (rms > 0) top * MIC_GAIN / rms else 99.0
            val voiced = rms > threshold && (gateOpen || crest < CLICK_CREST)
            voicedBlocks = if (voiced) voicedBlocks + 1 else 0
            if (voiced && (gateOpen || voicedBlocks >= 2 || crest < 4.0)) gateOpenNs = nowBlock + GATE_HOLD_NS
            // the room's level: follows quiet blocks down quickly, creeps up slowly (a fan turning on)
            if (n > 0 && !voiced) noiseFloor = if (rms < noiseFloor) noiseFloor * 0.8 + rms * 0.2 else noiseFloor * 0.995 + rms * 0.005
            // with the phone's voice processing on, it already took the room down: a gate on top eats soft words
            // (iPhone build 7 lesson), so the gate only works on the plain camcorder mic
            val gateTo = if (nowBlock < gateOpenNs) 1.0 else if (voiceProcessed) GATE_SOFT else GATE_CLOSED
            // Ducking (user 2026-12-10 "the mic is always dominant"): is the streamer talking in this block?
            if (rms > TALK_RMS && crest < CLICK_CREST) talkHoldNs = nowBlock + TALK_HOLD_NS
            val duckTo = if (nowBlock < talkHoldNs) GAME_DUCKED else GAME_BASE
            for (i in 0 until BLOCK) {
                val raw = if (i < n) micBuf[i].toInt() else 0
                gateGain += (gateTo - gateGain) * (if (gateTo > gateGain) GATE_ATTACK else GATE_RELEASE)
                micOut[i] = (micClean[i] * MIC_GAIN * gateGain / 32768.0).toFloat()
                if (raw > peak) peak = raw else if (-raw > peak) peak = -raw
            }
            // the voice changer, on the mic only (after the gate, so the room between words stays quiet)
            val v1 = voice
            if (v1 !== voiceNow) { voiceNow = v1; phoneLate.fill(0); phoneLateAt = 0 }
            if (v1 != null && !locked) v1.process(micOut, BLOCK)
            // a shifted voice comes 32 ms late: the phone's own sound waits as long, so they stay together
            val late = v1?.latency ?: 0
            if (late > 0) {
                for (i in 0 until BLOCK * 2) {
                    val k = (phoneLateAt + i) % phoneLate.size
                    val was = phoneLate[(k - late * 2 + phoneLate.size) % phoneLate.size]
                    phoneLate[k] = if (i < gotPhone) phoneBuf[i] else 0
                    phoneBuf[i] = was
                }
                phoneLateAt = (phoneLateAt + BLOCK * 2) % phoneLate.size
                gotPhone = BLOCK * 2
            }
            padL.fill(0.0); padR.fill(0.0)
            pads.mix(padL, padR, BLOCK, locked || userPaused) // Privacy Lock and Stand By keep them quiet
            for (i in 0 until BLOCK) {
                val v = micOut[i] * 32768.0
                // the game slides down fast when talking starts and back up slowly after
                gameGain += (duckTo - gameGain) * (if (duckTo < gameGain) DUCK_DOWN else DUCK_UP)
                val gl = if (i * 2 < gotPhone) phoneBuf[i * 2] * gameGain else 0.0
                val gr = if (i * 2 + 1 < gotPhone) phoneBuf[i * 2 + 1] * gameGain else 0.0
                val cl = soft(v + gl + padL[i])
                val cr = soft(v + gr + padR[i])
                out[i * 4] = cl.toByte(); out[i * 4 + 1] = (cl shr 8).toByte()
                out[i * 4 + 2] = cr.toByte(); out[i * 4 + 3] = (cr shr 8).toByte()
            }
            // the Mic button's level ring: loudest mic sample since the last report, 10 times a second (0 muted)
            val nowNs = System.nanoTime()
            if (nowNs - lastLevelNs >= 100_000_000L) {
                val level = (peak / 32768.0).coerceIn(0.0, 1.0)
                lastLevelNs = nowNs
                peak = 0
                main.post { onEvent?.invoke("level", mapOf("level" to level)) }
            }
            val ptsUs = (firstNs + samples * 1_000_000_000L / RATE) / 1000
            samples += BLOCK
            // 3: 64 kbps on the lowest rung and in a dead zone (user 2026-12-18). Encoders can't change an AAC rate
            // on the fly, so a new one takes over between two blocks; the old one finishes its last frames first.
            val want = soundKbps
            if (want != codecKbps) {
                try {
                    val next = soundCodec(want)
                    val inEnd = codec.dequeueInputBuffer(10_000)
                    if (inEnd >= 0) {
                        codec.queueInputBuffer(inEnd, 0, 0, ptsUs, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                        val until = System.nanoTime() + 200_000_000L
                        while (!drain(codec, info2) && System.nanoTime() < until) Thread.sleep(2)
                    }
                    try { codec.stop() } catch (_: Exception) {}
                    try { codec.release() } catch (_: Exception) {}
                    codec = next
                    audio = next
                    codecKbps = want
                } catch (e: Exception) {
                    if (!running) break
                    AppLog.w(TAG, "live: sound rate not changed: $e")
                    codecKbps = want // don't try again every block
                }
            }
            try {
                val inIndex = codec.dequeueInputBuffer(10_000)
                if (inIndex >= 0) {
                    codec.getInputBuffer(inIndex)?.apply { clear(); put(out) }
                    codec.queueInputBuffer(inIndex, 0, out.size, ptsUs, 0)
                }
                drain(codec, info)
            } catch (_: IllegalStateException) {
                break
            }
        }
    }

    // Numbers --------------------------------------------------------------------------------------------------

    /** Once a second: numbers for the live screen; steps quality down only when a place really drops frames. */
    private fun stats() {
        val tick = object : Runnable {
            override fun run() {
                if (!running) return
                val now = System.nanoTime()
                val sent = outs.sumOf { it.sentBytes }
                val placeKbps = if (outs.isEmpty()) 0 else ((sent - lastSent) * 8 / 1000 / outs.size).toInt()
                lastSent = sent
                val frames = gl?.frames ?: 0
                val shownFps = (frames - lastFrames).toInt()
                lastFrames = frames
                val dropped = outs.sumOf { it.dropped }
                val behind = outs.maxOfOrNull { it.behindMs() } ?: 0
                // user 2026-12-11 (mobile data, dead zones): step down a rung as soon as the upload backs up (not
                // only once frames are lost), in rungs that also lower the picture (720p -> 480p -> 360p), and climb
                // back one rung at a time once the network has been calm for 15 s. Never while the camera is paused
                // or the dead zone card shows: those send 150-250 kbps whatever the rung, so "calm" proves nothing,
                // and the camera came back at up to 3 Mbps into the same weak upload (tester log 2026-12-21). That
                // time doesn't count towards the next climb or the 5 steady minutes either
                // dead zone with signal bars but nothing leaving: a place stuck this long reconnects
                for (o in outs) if (o.state == "live" && o.behindMs() > RtmpOut.STALL_MS) o.kick("upload stuck ${o.behindMs() / 1000} s")
                val placesDown = outs.any { it.state == "retrying" || it.state == "connecting" }
                if (outs.any { it.state == "live" }) wasLive = true
                deadZoneTick(now)
                if (gl?.paused == true || deadZone) pictureSinceNs = now
                slowTicks = if (behind > 700) slowTicks + 1 else 0
                val struggling = dropped > lastDropped || slowTicks >= 2
                if (struggling || (placesDown && wasLive)) calmSinceNs = now
                val steadyNs = now - max(calmSinceNs, pictureSinceNs)
                if (placesDown && wasLive && rung < RUNGS - 1) {
                    // the signal dropped out: come back on the lightest rung, then climb
                    stepTo(RUNGS - 1, now, "lost the connection", behind)
                } else if (struggling && rung < RUNGS - 1 && now - lastStepNs > 3_000_000_000L) {
                    if (lastUpNs > 0 && now - lastUpNs < 60_000_000_000L && climbWaitS < 240) {
                        climbWaitS *= 2
                        AppLog.i(TAG, "live: the last climb didn't hold; next climb waits $climbWaitS s of calm")
                    }
                    lastUpNs = 0L
                    val next = if (deadZone && deadAgain) max(rung + 1, RUNGS - 2) else rung + 1
                    stepTo(next, now, if (next > rung + 1) "dead zones in a row" else if (dropped > lastDropped) "frames dropped" else "upload ${behind} ms behind", behind)
                } else if (!struggling && !placesDown && rung > 0 && behind < 300 &&
                    steadyNs > climbWaitS * 1_000_000_000L && now - lastStepNs > climbWaitS * 1_000_000_000L) {
                    lastUpNs = now
                    stepTo(rung - 1, now, "network calm", behind)
                }
                if (climbWaitS > 15 && steadyNs > 300_000_000_000L) {
                    climbWaitS = 15
                    AppLog.i(TAG, "live: 5 steady minutes; climbs wait 15 s again")
                }
                weak = now - calmSinceNs < 10_000_000_000L || behind > 1000
                lastDropped = dropped
                if (placeKbps > 0) {
                    sumKbps += placeKbps
                    kbpsSamples++
                    mostKbps = max(mostKbps, placeKbps)
                }
                val heat = batteryTemp()
                minuteUse.second(appContext, gl?.faceRunning == true)
                if (heat > hottest) hottest = heat
                val secs = ((System.currentTimeMillis() - startedAt) / 1000).toInt()
                if (secs > 0 && secs % 60 == 0 && secs != lastMinuteLog) {
                    lastMinuteLog = secs
                    // the minute's averages (one second's swung 200-950 with keyframes and pauses), and the target
                    // is the picture's alone: the sound's 128 kbps and the stream's wrapping go on top of it
                    val spanS = if (minuteNs > 0) (now - minuteNs) / 1e9 else 60.0
                    val avgFps = if (spanS > 0) ((frames - minuteFrames) / spanS).roundToInt() else shownFps
                    val avgKbps = if (spanS > 0 && outs.isNotEmpty()) ((sent - minuteSent) * 8 / 1000 / outs.size / spanS).roundToInt() else placeKbps
                    minuteSent = sent
                    minuteFrames = frames
                    minuteNs = now
                    // log 2026-12-17: "dropped 148" on every line hid when they went; say this minute's, by place
                    val fresh = outs.mapNotNull { o ->
                        val d = o.dropped - (minuteDropped[o.name] ?: 0L)
                        minuteDropped[o.name] = o.dropped
                        if (d > 0) "${o.name} $d" else null
                    }
                    val dropNote = if (fresh.isEmpty()) "none dropped this minute" else "dropped this minute: ${fresh.joinToString(", ")}"
                    AppLog.i(TAG, "live: minute ${secs / 60}, battery $heat C, $avgFps fps (aim ${gl?.drawFps ?: fps}), sending $avgKbps kbps a place (picture $kbps + sound $soundKbps), $dropNote (stream total $dropped)${if (deadZone) ", dead zone card" else if (gl?.paused == true) ", camera paused" else ""}, ${minuteUse.take()}")
                }
                onEvent?.invoke("stats", mapOf(
                    "seconds" to ((System.currentTimeMillis() - startedAt) / 1000).toInt(),
                    "fps" to shownFps,
                    "kbps" to placeKbps,
                    "targetKbps" to kbps,
                    "dropped" to dropped,
                    "behindMs" to behind,
                    "health" to if (deadZone) "dead" else if (weak) "weak" else "good",
                    "heat" to heat,
                    "battery" to batteryPct(),
                    "places" to outs.map { mapOf("name" to it.name, "state" to it.state, "dropped" to it.dropped) },
                ))
                main.postDelayed(this, 1000)
            }
        }
        statsTimer = tick
        main.postDelayed(tick, 1000)
    }
}
