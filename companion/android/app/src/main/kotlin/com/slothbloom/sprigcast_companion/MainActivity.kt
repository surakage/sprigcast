package com.slothbloom.sprigcast_companion

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.Build
import android.media.projection.MediaProjectionManager
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private var consentResult: MethodChannel.Result? = null

    private var shareAction: ((String) -> Unit)? = null
    private var cardPress: ((String) -> Unit)? = null
    private var homeWatch: HomeWatch? = null
    private var alertsChannel: MethodChannel? = null

    /** The app was swiped away: the notifications' buttons act by themselves (Stop) instead of asking a closed app. */
    override fun cleanUpFlutterEngine(flutterEngine: FlutterEngine) {
        if (ShareService.onAction === shareAction) ShareService.onAction = null // not a newer screen's
        if (LiveCard.onPress === cardPress) LiveCard.onPress = null
        homeWatch?.stop()
        homeWatch = null
        Alerts.detach(alertsChannel)
        super.cleanUpFlutterEngine(flutterEngine)
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        AppLog.attach(MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/appLog"))
        // the PC's alerts with the app closed (Alerts.kt); a press that started the app waits for Dart's "ready"
        alertsChannel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/alerts").also {
            Alerts.attach(this, it)
        }
        Alerts.pressed(this, intent)
        ReadAloud.attach(applicationContext, MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/readAloud"))
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/signIn").setMethodCallHandler { call, result ->
            when (call.method) {
                "start" -> { SignInService.start(applicationContext, call.argument<String>("place") ?: Tr.t("Your Account")); result.success(true) }
                "stop" -> { SignInService.stop(applicationContext); result.success(true) }
                // done: the app back over the sign-in page (CLEAR_TOP drops the Custom Tab above it in this task)
                "front" -> {
                    SignInService.done(applicationContext, call.argument<String>("place") ?: SignInService.place)
                    try {
                        startActivity(
                            Intent(this, MainActivity::class.java)
                                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP),
                        )
                        AppLog.i("SprigCastSignIn", "back to the app")
                    } catch (e: Exception) {
                        AppLog.w("SprigCastSignIn", "couldn't come back to the front: ${e.message}")
                    }
                    result.success(true)
                }
                else -> result.notImplemented()
            }
        }
        PopupQuiet.restore(applicationContext) // closed mid-share last time: the streamer's pop-ups come back
        // The phone's own sound with a shared screen (ScreenSound.kt): start after the screen share is running.
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/screen_sound").setMethodCallHandler { call, result ->
            when (call.method) {
                "supported" -> result.success(ScreenSound.supported())
                "start" -> {
                    val on = ScreenSound.start()
                    if (on) PhoneQuiet.quiet(applicationContext)
                    result.success(on)
                }
                "stop" -> {
                    ScreenSound.stop()
                    PhoneQuiet.restore(applicationContext)
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
        // The screen straight to SprigCast's engine (DirectScreen.kt): consent, then start once the foreground
        // service runs (Android 14+ wants the service after the "Start now" yes and before the capture).
        cameraChannel(flutterEngine)
        deviceChannel(flutterEngine)
        shareServiceChannel(flutterEngine)
        bubbleChannel(flutterEngine)
        phoneLiveChannel(flutterEngine)
        liveCardChannel(flutterEngine)
        // a tab the notification or the Quick Settings tile asked for: Dart asks "wanted" at start, "open" after
        val open = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/open")
        openChannel = open
        intent?.getStringExtra("open")?.let { openWanted = it }
        open.setMethodCallHandler { call, result ->
            if (call.method == "wanted") {
                result.success(openWanted)
                openWanted = null
            } else {
                result.notImplemented()
            }
        }
        // SprigCast PCs on the home network (PcFinder.kt), same call as the iPhone's (Hawthorn)
        val find = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/find")
        find.setMethodCallHandler { call, result ->
            when (call.method) {
                "browse" -> PcFinder.browse(
                    applicationContext,
                    (call.argument<Int>("timeoutMs") ?: 3000).toLong(),
                    call.argument<String>("id") ?: "",
                ) { result.success(it) }
                // "network" {online} each time the phone joins, leaves or switches networks (HomeWatch.kt)
                "watch" -> {
                    homeWatch?.stop()
                    homeWatch = if (call.argument<Boolean>("on") == true) {
                        HomeWatch(applicationContext) { online -> find.invokeMethod("network", mapOf("online" to online)) }
                    } else {
                        null
                    }
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
        PhoneWatch.onStepDown = { on, why ->
            DirectScreen.lighter(on, why)
            DirectCamera.lighter(on, why)
            PhoneLive.lighter(on, PhoneWatch.hot)
        }
        PhoneWatch.onLeftWifi = {
            DirectScreen.leftWifi()
            DirectCamera.leftWifi()
        }
        val direct = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/direct")
        DirectScreen.onEvent = { state, note, stopped, forget ->
            direct.invokeMethod("event", mapOf("state" to state, "note" to note, "stopped" to stopped, "forget" to forget))
        }
        direct.setMethodCallHandler { call, result ->
            when (call.method) {
                "consent" -> {
                    consentResult?.success(false)
                    consentResult = result
                    val sound = call.argument<Boolean>("sound") == true
                    // the phone's sound (when on), and on Android 13+ the share's notification with Mute and Stop:
                    // a no to either is fine, the screen still goes
                    val missing = listOfNotNull(
                        Manifest.permission.RECORD_AUDIO.takeIf { sound && checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED },
                        if (Build.VERSION.SDK_INT >= 33) Manifest.permission.POST_NOTIFICATIONS.takeIf { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED } else null,
                    )
                    if (missing.isNotEmpty()) {
                        requestPermissions(missing.toTypedArray(), ASK_SOUND)
                    } else {
                        askScreen()
                    }
                }
                "start" -> result.success(
                    DirectScreen.start(
                        applicationContext,
                        url = call.argument<String>("url") ?: "",
                        key = call.argument<String>("key") ?: "",
                        fingerprint = call.argument<String>("fingerprint"),
                        sound = call.argument<Boolean>("sound") == true &&
                            checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED,
                        maxLongSide = call.argument<Int>("maxLongSide") ?: 1920,
                        fps = call.argument<Int>("fps") ?: 30,
                        hevc = call.argument<Boolean>("hevc") == true,
                    ),
                )
                "stop" -> {
                    DirectScreen.stop()
                    result.success(null)
                }
                "pause" -> {
                    DirectScreen.pause(call.argument<Boolean>("on") == true)
                    result.success(null)
                }
                "mute" -> {
                    DirectScreen.muted = call.argument<Boolean>("on") == true
                    result.success(null)
                }
                "keyframe" -> {
                    DirectScreen.keyframe()
                    result.success(null)
                }
                "health" -> {
                    DirectScreen.health(call.argument<Int>("behindMs") ?: 0)
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
    }

    /** The tab a notification or the Quick Settings tile asked for ("screen"), until Dart reads it. */
    private var openWanted: String? = null
    private var openChannel: MethodChannel? = null

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (Alerts.pressed(this, intent)) return
        intent.getStringExtra("open")?.let { tab ->
            val d = openChannel
            if (d != null) d.invokeMethod("open", tab) else openWanted = tab
        }
    }

    private fun bubbleChannel(flutterEngine: FlutterEngine) {
        // The chat bubble over games (ChatBubble.kt): shown only while the share is a single app
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/bubble").setMethodCallHandler { call, result ->
            when (call.method) {
                "state" -> result.success(ChatBubble.state(applicationContext))
                "allow" -> {
                    ChatBubble.askAllow(this)
                    result.success(null)
                }
                "want" -> {
                    ChatBubble.want(applicationContext, call.argument<Boolean>("on") == true)
                    result.success(null)
                }
                "lines" -> {
                    val raw = call.argument<List<Map<String, Any?>>>("lines") ?: emptyList()
                    val lines = raw.map { l ->
                        ChatBubble.Line(
                            l["user"] as? String ?: "",
                            l["text"] as? String ?: "",
                            (l["color"] as? Number)?.toInt(),
                            ((l["emotes"] as? List<*>) ?: emptyList<Any>()).mapNotNull { e ->
                                val m = e as? Map<*, *> ?: return@mapNotNull null
                                val from = (m["from"] as? Number)?.toInt() ?: return@mapNotNull null
                                val to = (m["to"] as? Number)?.toInt() ?: return@mapNotNull null
                                val url = m["url"] as? String ?: return@mapNotNull null
                                Triple(from, to, url)
                            },
                            l["platform"] as? String ?: "",
                        )
                    }
                    ChatBubble.lines(lines, (call.argument<Number>("added") ?: 0).toInt(), call.argument<Boolean>("fresh") == true)
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
    }

    private fun shareServiceChannel(flutterEngine: FlutterEngine) {
        // The screen share's foreground service (ShareService.kt) with Mute and Stop in its notification
        val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/shareService")
        val action: (String) -> Unit = { what -> channel.invokeMethod("action", what) }
        shareAction = action
        ShareService.onAction = action
        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "start" -> {
                    readShare(call)
                    ShareService.withScreen = true
                    ShareService.withCamera = false
                    ShareService.withMic = false
                    ShareService.title = Tr.t("Sharing Your Screen")
                    ShareService.start(applicationContext) { result.success(it) }
                }
                "update" -> {
                    readShare(call)
                    ShareService.update(applicationContext)
                    result.success(null)
                }
                "stop" -> {
                    ShareService.stop(applicationContext)
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
    }

    /** The lock screen card while live (LiveCard.kt), same calls as the iPhone's. */
    private fun liveCardChannel(flutterEngine: FlutterEngine) {
        val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/liveCard")
        val press: (String) -> Unit = { name -> channel.invokeMethod("press", mapOf("name" to name)) }
        cardPress = press
        LiveCard.onPress = press
        channel.setMethodCallHandler { call, result ->
            fun word(key: String) = call.argument<String>(key) ?: ""
            when (call.method) {
                "supported" -> result.success(mapOf("card" to LiveCard.allowed(applicationContext), "buttons" to true))
                "allow" -> {
                    if (Build.VERSION.SDK_INT >= 33 &&
                        checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                    ) {
                        cardAsk?.success(false)
                        cardAsk = result
                        requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), ASK_CARD)
                    } else {
                        result.success(LiveCard.allowed(applicationContext))
                    }
                }
                "show" -> result.success(
                    LiveCard.show(
                        applicationContext,
                        LiveCard.Words(
                            title = word("title"),
                            line = word("line"),
                            staleLine = word("staleLine"),
                            startedAt = call.argument<Number>("startedAt")?.toLong() ?: 0L,
                            muted = call.argument<Boolean>("muted") == true,
                            standBy = call.argument<Boolean>("standBy") == true,
                            muteWord = word("muteWord"),
                            clipWord = word("clipWord"),
                            standByWord = word("standByWord"),
                        ),
                    ),
                )
                "end" -> {
                    LiveCard.end(applicationContext)
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
    }

    private var cardAsk: MethodChannel.Result? = null

    private fun readShare(call: io.flutter.plugin.common.MethodCall) {
        call.argument<String>("line")?.let { ShareService.line = it }
        call.argument<Number>("liveSince")?.let { ShareService.liveSince = it.toLong() }
        call.argument<Boolean>("sound")?.let { ShareService.sound = it }
        call.argument<Boolean>("muted")?.let { ShareService.muted = it }
        call.argument<Boolean>("locked")?.let { ShareService.locked = it }
    }

    private var cameraCall: Pair<io.flutter.plugin.common.MethodCall, MethodChannel.Result>? = null
    private var liveAsk: MethodChannel.Result? = null

    /**
     * Go Live On Phone (PhoneLive.kt): "allow" asks for the camera/mic/notifications it needs; "start" runs the
     * foreground service with the right types, then streams; events go back as "event" {type, ...}.
     */
    private fun phoneLiveChannel(flutterEngine: FlutterEngine) {
        val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/phoneLive")
        PhoneLive.onEvent = { type, data -> channel.invokeMethod("event", data + mapOf("type" to type)) }
        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "allow" -> {
                    val camera = call.argument<Boolean>("camera") == true
                    val missing = listOfNotNull(
                        Manifest.permission.CAMERA.takeIf { camera && checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED },
                        Manifest.permission.RECORD_AUDIO.takeIf { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED },
                        if (Build.VERSION.SDK_INT >= 33) Manifest.permission.POST_NOTIFICATIONS.takeIf { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED } else null,
                    )
                    if (missing.isEmpty()) {
                        result.success(liveAllowed(camera))
                    } else {
                        liveAsk?.success(false)
                        liveAsk = result
                        liveAskCamera = camera
                        requestPermissions(missing.toTypedArray(), ASK_LIVE)
                    }
                }
                // Screen/Both: the service with the camera and mic BEFORE Android's share picker, while the app is in
                // front. "A single app" jumps to that app at once, and Android refuses a camera or mic service
                // started from behind (S25 2026-12-11: "Starting FGS with type microphone ... requires ...").
                "prestart" -> {
                    val source = call.argument<String>("source") ?: "camera"
                    val mic = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                    val cam = source != "screen" && checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
                    if (!mic && !cam) {
                        result.success(false)
                        return@setMethodCallHandler
                    }
                    ShareService.withScreen = false
                    ShareService.withCamera = cam
                    ShareService.withMic = mic
                    ShareService.title = Tr.t("Live From Your Phone")
                    ShareService.line = Tr.t("Starting…")
                    ShareService.sound = false
                    ShareService.start(applicationContext) { ok ->
                        AppLog.i("SprigCastLive", "live: service ready before the share picker: $ok")
                        result.success(ok)
                    }
                }
                "start" -> {
                    val source = call.argument<String>("source") ?: "camera"
                    val mic = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                    if (source != "screen" && checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
                        result.error("camera", Tr.t("The camera isn't allowed for SprigCast Companion."), null)
                        return@setMethodCallHandler
                    }
                    ShareService.withScreen = source != "camera" && source != "cameras"
                    ShareService.withCamera = source != "screen"
                    ShareService.withMic = mic
                    ShareService.title = Tr.t("Live From Your Phone")
                    ShareService.line = call.argument<String>("line") ?: Tr.t("Live")
                    ShareService.liveSince = System.currentTimeMillis()
                    ShareService.sound = false
                    ShareService.start(applicationContext) { ok ->
                        if (!ok) {
                            result.error("service", Tr.t("Android didn't let the stream run. Try again."), null)
                            return@start
                        }
                        val engine = flutterEngine
                        try {
                            @Suppress("UNCHECKED_CAST")
                            val places = (call.argument<List<Map<String, String>>>("places") ?: emptyList())
                            val id = PhoneLive.start(
                                applicationContext, engine.renderer, places, source,
                                width = call.argument<Int>("width") ?: 1280,
                                height = call.argument<Int>("height") ?: 720,
                                fps = call.argument<Int>("fps") ?: 30,
                                kbps = call.argument<Int>("kbps") ?: 4500,
                                front = call.argument<Boolean>("front") != false,
                                mic = mic && call.argument<Boolean>("mic") != false,
                                longStream = call.argument<Boolean>("longStream") == true,
                                keepDeadZones = call.argument<Boolean>("keepDeadZones") != false,
                            )
                            result.success(mapOf("textureId" to id, "faceOverlay" to PhoneLive.faceOverlay))
                        } catch (e: Exception) {
                            ShareService.stop(applicationContext)
                            result.error("start", e.message ?: Tr.t("The stream didn't start."), null)
                        }
                    }
                }
                "stop" -> {
                    val summary = PhoneLive.stop()
                    ShareService.stop(applicationContext)
                    result.success(summary)
                }
                "mute" -> {
                    PhoneLive.mute(call.argument<Boolean>("on") == true)
                    result.success(null)
                }
                "effects" -> result.success(PhoneLive.effects(call.argument<String>("source") ?: "camera"))
                "fx" -> {
                    PhoneLive.fx(call.arguments as? Map<*, *> ?: emptyMap<String, Any?>())
                    result.success(null)
                }
                "soundPlay" -> {
                    val id = call.argument<String>("id")
                    val path = call.argument<String>("path")
                    if (id != null && path != null) PhoneLive.soundPlay(id, path, call.argument<Double>("volume") ?: 1.0)
                    result.success(null)
                }
                "soundStop" -> {
                    PhoneLive.soundStop(call.argument<String>("id"))
                    result.success(null)
                }
                "lockCard" -> {
                    val rgba = call.argument<ByteArray>("rgba")
                    if (rgba != null) PhoneLive.lockCard(rgba, call.argument<Int>("width") ?: 0, call.argument<Int>("height") ?: 0)
                    result.success(null)
                }
                "deadZoneCard" -> {
                    val rgba = call.argument<ByteArray>("rgba")
                    if (rgba != null) PhoneLive.deadZoneCard(rgba, call.argument<Int>("width") ?: 0, call.argument<Int>("height") ?: 0)
                    result.success(null)
                }
                "lock" -> {
                    PhoneLive.lock(call.argument<Boolean>("on") == true, "app")
                    result.success(PhoneLive.locked)
                }
                "flip" -> {
                    PhoneLive.flip()
                    result.success(null)
                }
                "bubble" -> {
                    PhoneLive.bubble(call.argument<Double>("x"), call.argument<Double>("y"), call.argument<Boolean>("show"))
                    result.success(null)
                }
                "pause" -> {
                    PhoneLive.pause(call.argument<Boolean>("on") == true)
                    result.success(null)
                }
                "standBy" -> {
                    val rgba = call.argument<ByteArray>("rgba")
                    if (rgba != null) PhoneLive.standBy(rgba, call.argument<Int>("width") ?: 0, call.argument<Int>("height") ?: 0)
                    result.success(null)
                }
                // Two Cameras is offered only on phones that can run a back and a front camera at once
                "twoCameras" -> result.success(PhoneLive.twoCameras(applicationContext) != null)
                "network" -> {
                    // Go Live setup's network test: Wi-Fi, mobile data or cable (mobile gets gentler settings)
                    val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as android.net.ConnectivityManager
                    val caps = cm.activeNetwork?.let { cm.getNetworkCapabilities(it) }
                    result.success(
                        when {
                            caps == null -> "none"
                            caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_WIFI) -> "wifi"
                            caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_ETHERNET) -> "ethernet"
                            caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_CELLULAR) -> "mobile"
                            else -> ""
                        }
                    )
                }
                "status" -> {
                    // the Ready Check: battery, charging, battery heat and Battery Saver
                    val i = registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
                    val bm = getSystemService(Context.BATTERY_SERVICE) as android.os.BatteryManager
                    val plugged = (i?.getIntExtra(android.os.BatteryManager.EXTRA_PLUGGED, 0) ?: 0) != 0
                    val power = getSystemService(Context.POWER_SERVICE) as android.os.PowerManager
                    result.success(mapOf(
                        "battery" to bm.getIntProperty(android.os.BatteryManager.BATTERY_PROPERTY_CAPACITY),
                        "charging" to plugged,
                        "heat" to (i?.getIntExtra(android.os.BatteryManager.EXTRA_TEMPERATURE, 0) ?: 0) / 10.0,
                        "saver" to power.isPowerSaveMode,
                    ))
                }
                else -> result.notImplemented()
            }
        }
    }

    private var liveAskCamera = false

    private fun liveAllowed(camera: Boolean): Map<String, Boolean> = mapOf(
        "camera" to (!camera || checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED),
        "mic" to (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED),
    )

    /** The camera (and mic, when on) are asked for first; a no to the camera answers error "camera" (WebRTC then). */
    private fun startCamera(call: io.flutter.plugin.common.MethodCall, result: MethodChannel.Result) {
        val mic = call.argument<Boolean>("audio") != false
        val missing = listOfNotNull(
            Manifest.permission.CAMERA.takeIf { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED },
            Manifest.permission.RECORD_AUDIO.takeIf { mic && checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED },
        )
        if (missing.isNotEmpty() && cameraCall == null) {
            cameraCall = call to result
            requestPermissions(missing.toTypedArray(), ASK_CAMERA)
            return
        }
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            result.error("camera", Tr.t("The camera isn't allowed for SprigCast Companion."), null)
            return
        }
        val engine = flutterEngine
        if (engine == null) {
            result.error("start", "not ready", null)
            return
        }
        try {
            val id = DirectCamera.start(
                applicationContext,
                engine.renderer,
                url = call.argument<String>("url") ?: "",
                key = call.argument<String>("key") ?: "",
                fingerprint = call.argument<String>("fingerprint"),
                front = call.argument<Boolean>("front") == true,
                mic = mic && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED,
                maxLongSide = call.argument<Int>("maxLongSide") ?: 1920,
                fps = call.argument<Int>("fps") ?: 30,
                hevc = call.argument<String>("video") == "hevc",
                turnNotes = call.argument<Boolean>("rotation") == true,
                muted = call.argument<Boolean>("muted") == true,
            )
            result.success(mapOf("textureId" to id))
        } catch (e: Exception) {
            DirectCamera.stop()
            result.error("start", "$e", null)
        }
    }

    override fun onResume() {
        super.onResume()
        DirectCamera.resume()
        PhoneLive.resumed()
        ChatBubble.front(true)
        SignInService.clearDone(applicationContext)
    }

    override fun onPause() {
        super.onPause()
        ChatBubble.front(false)
    }

    private fun deviceChannel(flutterEngine: FlutterEngine) {
        // The phone's own state for SprigCast and the app (PhoneWatch.kt): battery news while connected, Wi-Fi hint.
        val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/device")
        PhoneWatch.onBattery = { pct, charging ->
            channel.invokeMethod("battery", mapOf("pct" to pct, "charging" to charging))
        }
        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "language" -> {
                    Tr.set(applicationContext, call.argument<String>("code") ?: "en")
                    result.success(null)
                }
                "battery" -> {
                    PhoneWatch.battery(applicationContext, call.argument<Boolean>("on") == true)
                    result.success(null)
                }
                "wifi" -> result.success(PhoneWatch.wifi(applicationContext))
                "lastExit" -> result.success(LastExit.read(applicationContext))
                "popupsAllowed" -> result.success(PopupQuiet.allowed(applicationContext))
                "askPopups" -> {
                    PopupQuiet.ask(this)
                    result.success(null)
                }
                "popups" -> result.success(
                    if (call.argument<Boolean>("hide") == true) PopupQuiet.quiet(applicationContext)
                    else { PopupQuiet.restore(applicationContext); true },
                )
                else -> result.notImplemented()
            }
        }
    }

    private fun cameraChannel(flutterEngine: FlutterEngine) {
        // The camera straight to SprigCast's engine (DirectCamera.kt), same calls as the iPhone (Hawthorn):
        // start -> {textureId}, flip, stop; events {state, note, stopped, forget}.
        val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/directCamera")
        DirectCamera.onEvent = { state, note, stopped, forget ->
            channel.invokeMethod("event", mapOf("state" to state, "note" to note, "stopped" to stopped, "forget" to forget))
        }
        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "start" -> startCamera(call, result)
                "flip" -> {
                    DirectCamera.flip()
                    result.success(null)
                }
                "pause" -> {
                    DirectCamera.pause(call.argument<Boolean>("on") == true)
                    result.success(null)
                }
                "mute" -> {
                    DirectCamera.mute(call.argument<Boolean>("on") == true)
                    result.success(null)
                }
                "keyframe" -> {
                    DirectCamera.keyframe()
                    result.success(null)
                }
                "health" -> {
                    DirectCamera.health(call.argument<Int>("behindMs") ?: 0)
                    result.success(null)
                }
                "stop" -> {
                    DirectCamera.stop()
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
    }

    private fun askScreen() {
        val manager = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        @Suppress("DEPRECATION")
        startActivityForResult(manager.createScreenCaptureIntent(), ASK_SCREEN)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == Alerts.ASK) Alerts.asked(this)
        if (requestCode == ASK_SOUND) askScreen() // no sound is fine: the screen goes without it
        if (requestCode == ASK_CARD) {
            cardAsk?.success(LiveCard.allowed(applicationContext))
            cardAsk = null
        }
        if (requestCode == ASK_LIVE) {
            liveAsk?.success(liveAllowed(liveAskCamera))
            liveAsk = null
        }
        if (requestCode == ASK_CAMERA) {
            val waiting = cameraCall ?: return
            startCamera(waiting.first, waiting.second)
            cameraCall = null
        }
    }

    @Deprecated("startActivityForResult is what MediaProjection's prompt still uses here")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != ASK_SCREEN) return
        val yes = resultCode == RESULT_OK && data != null
        DirectScreen.consentCode = resultCode
        DirectScreen.consentData = if (yes) data else null
        consentResult?.success(yes)
        consentResult = null
    }

    companion object {
        private const val ASK_SOUND = 4101
        private const val ASK_SCREEN = 4102
        private const val ASK_CAMERA = 4103
        private const val ASK_LIVE = 4104
        private const val ASK_CARD = 4105
    }
}
