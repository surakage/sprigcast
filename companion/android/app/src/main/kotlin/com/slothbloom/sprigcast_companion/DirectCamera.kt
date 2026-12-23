package com.slothbloom.sprigcast_companion

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.SurfaceTexture
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.hardware.display.DisplayManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.util.Range
import android.util.Size
import android.view.Surface
import android.view.WindowManager
import io.flutter.view.TextureRegistry
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * The phone's camera (and mic) straight to SprigCast's engine, like DirectScreen does the screen (Hemlock's list,
 * idea 1; PC side Root PR 1590: caps "kinds" has "camera", POST /stream with X-Stream: camera). Lighter on the PC
 * than WebRTC: no browser page per phone leaf, the engine decodes the hardware H.264/HEVC itself.
 *
 * Camera2 -> CameraGl (turned upright, front un-mirrored) -> the encoder's surface + the app's preview texture.
 * Turning the phone reopens the encoder at the new shape in the same stream. Android stops the camera while the app
 * is in the background: the stream stays open, the last picture repeats every second ("paused"), and the camera
 * comes back when the app does.
 */
@SuppressLint("StaticFieldLeak") // only the application context is kept
object DirectCamera {
    private const val TAG = "DirectCamera"

    /** state (live / retrying / paused / ended), note, stopped, forget. */
    var onEvent: ((String, String, Boolean, Boolean) -> Unit)? = null

    private val main = Handler(Looper.getMainLooper())
    private var context: Context? = null
    private var link: DirectLink? = null
    private var gl: CameraGl? = null
    private var preview: TextureRegistry.SurfaceProducer? = null
    private var camera: CameraDevice? = null
    private var session: CameraCaptureSession? = null
    private var cameraThread: HandlerThread? = null
    private var cameraHandler: Handler? = null
    private var encoderSurface: Surface? = null
    private var displays: DisplayManager? = null
    private var displayListener: DisplayManager.DisplayListener? = null
    private var front = false
    private var maxLongSide = 1280
    private var fps = 30
    private var cameraSize = Size(1280, 720)
    private var sensor = 90
    private var rotation = -1
    @Volatile private var running = false

    /** Sending over the USB cable (adb reverse to 127.0.0.1, Root PR 1617): leaving Wi-Fi doesn't matter then. */
    @Volatile private var overUsb = false
    @Volatile private var paused = false

    private fun tell(state: String, note: String, stopped: Boolean = false, forget: Boolean = false) =
        main.post { onEvent?.invoke(state, note, stopped, forget) }

    /** Starts the camera share; answers the preview's Flutter texture id. Camera (and mic) permission already given. */
    @Synchronized
    fun start(
        context: Context, textures: TextureRegistry, url: String, key: String, fingerprint: String?, front: Boolean,
        mic: Boolean, maxLongSide: Int, fps: Int, hevc: Boolean, turnNotes: Boolean = false,
        muted: Boolean = false,
    ): Long {
        stop()
        if (muted) this.muted = true // from the first sound on
        val app = context.applicationContext
        this.context = app
        this.front = front
        this.maxLongSide = maxLongSide
        this.fps = min(fps, 30)
        val id = cameraId(app, front) ?: throw IllegalStateException("no camera")
        pickSize(app, id)
        running = true
        paused = false
        val thread = HandlerThread("SprigCastCamera").apply { start() }
        cameraThread = thread
        cameraHandler = Handler(thread.looper)
        val drawing = CameraGl(cameraSize.width, cameraSize.height)
        gl = drawing
        preview = textures.createSurfaceProducer()
        val direct = DirectLink(TAG, "camera", hevc, { s, n, st, f -> tell(s, n, st, f) }, { main.post { stop() } })
        link = direct
        direct.muted = this.muted
        direct.useTurnNotes(turnNotes)
        openVideo(app)
        overUsb = android.net.Uri.parse(url).host == "127.0.0.1"
        direct.start(url, key, fingerprint)
        if (mic) startMic(direct)
        openCamera(app, id)
        val dm = app.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager
        displayListener = object : DisplayManager.DisplayListener {
            override fun onDisplayAdded(id: Int) {}
            override fun onDisplayRemoved(id: Int) {}
            override fun onDisplayChanged(id: Int) {
                if (running && currentRotation(app) != rotation) openVideo(app)
            }
        }
        dm.registerDisplayListener(displayListener, main)
        displays = dm
        PhoneWatch.sharing(app, true)
        direct.stepDown(PhoneWatch.steppedDown)
        AppLog.i(TAG, "started ${if (front) "front" else "back"} camera ${cameraSize.width}x${cameraSize.height}, mic $mic")
        return preview!!.id()
    }

    @Synchronized
    fun stop() {
        if (!running && link == null) return
        running = false
        muted = false
        context?.let { PhoneWatch.sharing(it, false) }
        displayListener?.let { l -> displays?.unregisterDisplayListener(l) }
        displayListener = null
        closeCamera()
        link?.stop()
        link = null
        gl?.encoder(null, 0, 0)
        gl?.preview(null, 0, 0)
        gl?.release()
        gl = null
        encoderSurface?.release()
        encoderSurface = null
        preview?.release()
        preview = null
        cameraThread?.quitSafely()
        cameraThread = null
        cameraHandler = null
        AppLog.i(TAG, "stopped")
    }

    /** Back/front while sending: the same stream goes on with the other camera. */
    @Synchronized
    fun flip() {
        val app = context ?: return
        if (!running) return
        val id = cameraId(app, !front) ?: return
        front = !front
        closeCamera()
        pickSize(app, id)
        gl?.cameraSize(cameraSize.width, cameraSize.height)
        openVideo(app) // the picture's shape can differ between the cameras
        openCamera(app, id)
    }

    fun keyframe() = link?.keyframe()

    /** Mute the mic: silence goes instead, the camera keeps going. */
    fun mute(on: Boolean) {
        muted = on
        link?.muted = on
    }
    @Volatile private var muted = false

    fun leftWifi() {
        if (!running || overUsb) return
        stop()
        tell("ended", PhoneWatch.LEFT_WIFI_NOTE)
    }

    fun lighter(on: Boolean, why: String) {
        val direct = link ?: return
        direct.stepDown(on)
        if (running && !paused) tell("live", if (on) why else Tr.t("Live in SprigCast"))
    }

    fun health(behindMs: Int) = link?.health(behindMs)

    /** Privacy Pause: a dark picture and silence go to SprigCast; the link and the camera stay up. */
    fun pause(on: Boolean) {
        gl?.paused = on
        link?.silent = on
        link?.keyframe() // the PC shows the change at once
    }

    /** The app is back in front: a camera Android stopped in the background comes back. */
    @Synchronized
    fun resume() {
        val app = context ?: return
        if (!running) return
        preview?.let { p -> gl?.preview(p.surface, previewWidth, previewHeight) }
        if (!paused) return
        paused = false
        cameraId(app, front)?.let { openCamera(app, it) }
    }

    // Camera ---------------------------------------------------------------------------------------------------

    private fun cameraId(context: Context, front: Boolean): String? {
        val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val want = if (front) CameraCharacteristics.LENS_FACING_FRONT else CameraCharacteristics.LENS_FACING_BACK
        return manager.cameraIdList.firstOrNull { manager.getCameraCharacteristics(it).get(CameraCharacteristics.LENS_FACING) == want }
            ?: manager.cameraIdList.firstOrNull()
    }

    /** The biggest 16:9 picture the camera gives a SurfaceTexture with its long side at most [maxLongSide]. */
    private fun pickSize(context: Context, id: String) {
        val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val info = manager.getCameraCharacteristics(id)
        sensor = info.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 90
        val sizes = info.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
            ?.getOutputSizes(SurfaceTexture::class.java)?.toList().orEmpty()
        fun long(s: Size) = max(s.width, s.height)
        fun wide(s: Size) = abs(long(s).toDouble() / min(s.width, s.height) - 16.0 / 9) < 0.02
        val fits = sizes.filter { long(it) <= maxLongSide }
        cameraSize = fits.filter(::wide).maxByOrNull { it.width * it.height }
            ?: fits.maxByOrNull { it.width * it.height }
            ?: sizes.minByOrNull { it.width * it.height }
            ?: Size(1280, 720)
    }

    private fun fpsRange(context: Context, id: String): Range<Int>? {
        val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val ranges = manager.getCameraCharacteristics(id).get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES)
            ?: return null
        // steady at the asked fps when the camera can; else the range that reaches it with the highest floor
        return ranges.firstOrNull { it.lower == fps && it.upper == fps }
            ?: ranges.filter { it.upper == fps }.maxByOrNull { it.lower }
            ?: ranges.filter { it.upper <= fps }.maxByOrNull { it.upper }
    }

    @SuppressLint("MissingPermission") // MainActivity asks for the camera before starting
    private fun openCamera(context: Context, id: String) {
        val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val handler = cameraHandler ?: return
        val range = fpsRange(context, id)
        try {
            manager.openCamera(id, object : CameraDevice.StateCallback() {
                override fun onOpened(device: CameraDevice) {
                    if (!running) {
                        device.close()
                        return
                    }
                    camera = device
                    val target = gl?.cameraSurface ?: return
                    @Suppress("DEPRECATION") // the SessionConfiguration form needs API 28; this works on all
                    device.createCaptureSession(listOf(target), object : CameraCaptureSession.StateCallback() {
                        override fun onConfigured(s: CameraCaptureSession) {
                            if (camera !== device) return
                            session = s
                            try {
                                val request = device.createCaptureRequest(CameraDevice.TEMPLATE_RECORD).apply {
                                    addTarget(target)
                                    range?.let { set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, it) }
                                    set(CaptureRequest.CONTROL_MODE, CaptureRequest.CONTROL_MODE_AUTO)
                                }
                                s.setRepeatingRequest(request.build(), null, handler)
                                if (paused) {
                                    paused = false
                                    tell("live", Tr.t("Live in SprigCast"))
                                }
                            } catch (e: Exception) {
                                AppLog.w(TAG, "camera request failed: $e")
                            }
                        }

                        override fun onConfigureFailed(s: CameraCaptureSession) {
                            AppLog.w(TAG, "camera session refused")
                            cameraLost()
                        }
                    }, handler)
                }

                override fun onDisconnected(device: CameraDevice) {
                    device.close()
                    if (camera === device) camera = null
                    cameraLost()
                }

                override fun onError(device: CameraDevice, error: Int) {
                    AppLog.w(TAG, "camera error $error")
                    device.close()
                    if (camera === device) camera = null
                    cameraLost()
                }
            }, handler)
        } catch (e: Exception) {
            AppLog.w(TAG, "camera didn't open: $e")
            cameraLost()
        }
    }

    /** Android took the camera (background, another app): keep the stream, repeat the last picture, wait. */
    private fun cameraLost() {
        if (!running || paused) return
        paused = true
        tell("paused", Tr.t("The camera paused while the app is in the background. Open the app to bring it back."))
    }

    private fun closeCamera() {
        try { session?.close() } catch (_: Exception) {}
        session = null
        try { camera?.close() } catch (_: Exception) {}
        camera = null
    }

    // Picture --------------------------------------------------------------------------------------------------

    private var previewWidth = 0
    private var previewHeight = 0

    @Suppress("DEPRECATION")
    private fun currentRotation(context: Context): Int =
        (context.getSystemService(Context.WINDOW_SERVICE) as WindowManager).defaultDisplay.rotation

    /** (Re)opens the encoder for how the phone is held now: upright = tall picture, sideways = wide. */
    @Synchronized
    private fun openVideo(context: Context) {
        val direct = link ?: return
        val drawing = gl ?: return
        rotation = currentRotation(context)
        val long = max(cameraSize.width, cameraSize.height)
        val short = min(cameraSize.width, cameraSize.height)
        val sideways = rotation == Surface.ROTATION_90 || rotation == Surface.ROTATION_270
        val (w, h) = if (sideways) long to short else short to long
        if (direct.turnNotes) {
            // SprigCast turns the pictures itself (turn notes): they keep the phone's upright shape, the encoder never
            // restarts on a turn, and the note says how many quarter turns clockwise stand them up
            if (encoderSurface == null || direct.width != short / 2 * 2 || direct.height != long / 2 * 2) {
                drawing.encoder(null, 0, 0)
                val old = encoderSurface
                val surface = direct.openVideo(short, long, fps, 1_000_000L)
                encoderSurface = surface
                old?.release()
                drawing.encoder(surface, direct.width, direct.height)
            }
            direct.turn((4 - rotation) % 4)
            drawing.look(0, front, rotation * 90)
        } else {
            drawing.encoder(null, 0, 0)
            val old = encoderSurface
            val surface = direct.openVideo(w, h, fps, 1_000_000L) // a still or paused camera: once a second
            encoderSurface = surface
            old?.release()
            drawing.look(rotation * 90, front)
            drawing.encoder(surface, direct.width, direct.height)
        }
        // the preview: same shape, smaller (it's only for the phone's own screen)
        val scale = min(1.0, 640.0 / max(w, h))
        previewWidth = (w * scale).toInt() / 2 * 2
        previewHeight = (h * scale).toInt() / 2 * 2
        preview?.let { p ->
            p.setSize(previewWidth, previewHeight)
            drawing.preview(p.surface, previewWidth, previewHeight)
        }
        tell("size", "${w}x$h")
    }

    // Mic ------------------------------------------------------------------------------------------------------

    @SuppressLint("MissingPermission") // MainActivity asks for the mic before starting when it's on
    private fun startMic(direct: DirectLink) {
        val rate = 48_000
        val record = try {
            AudioRecord(
                MediaRecorder.AudioSource.CAMCORDER, rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
                max(AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), rate * 2 / 5),
            )
        } catch (e: Exception) {
            AppLog.w(TAG, "no mic: $e")
            return
        }
        if (record.state != AudioRecord.STATE_INITIALIZED) {
            record.release()
            AppLog.w(TAG, "mic refused")
            return
        }
        direct.startSound(record, rate, 1)
    }
}
