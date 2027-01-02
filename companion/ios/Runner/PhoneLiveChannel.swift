// SprigCast Companion: Go Live On Phone, iPhone side of channel "sprigcast/phoneLive" (Dart: Briar's
// companion/lib/golive/phone_live.dart; Android: PhoneLive.kt).
//
//   allow {camera}  -> {camera, mic}           asks iOS for the camera (Camera only) and the mic
//   status          -> {battery, charging, heat, saver}   heat in rough degrees (iOS only gives four steps)
//   start {source "camera"|"screen", width, height, fps, kbps, front, mic, line, places:[{name, server, key}]}
//                   -> {textureId}              the camera preview, or -1 for Screen
//   stop            -> {seconds, dropped, averageKbps, hottest, places}
//   mute {on}, pause {on} (viewers see a dark picture, the sound goes on), flip (Camera), bubble (Android only)
//   effects {source} -> {voice, sounds, beauty, face: Bool, blocks: [voice blocks this phone can run]}
//   fx {voice, beauty, face}   the whole state each time (null: off); voice = a recipe as the PC's voices.py, beauty
//                   and face = PhoneFace.set (PhoneFx.swift)
//   soundPlay {id, path, volume} -> Bool, soundStop {id} ({}: all)   the sound board (Camera)
//   network         -> "wifi" | "mobile" | "ethernet" | "none"   (for the network test before Go Live)
// Events to Dart: "event" {type: place|stats|stepdown|ended|sound {id, playing, ms}|face {seen}, ...}.
//
// Camera runs here in the app. Screen runs in the ScreenShare extension (only it can see the whole screen): the
// app saves the plan to the App Group, opens the Start Broadcast sheet and answers at once; the extension streams
// and its events come back through PhoneLiveBridge. If the sheet is closed without starting, Dart gets "ended".
// iOS can't film the camera from the extension, so there's no Both (screen + face bubble) on iPhone.
import AVFoundation
import CoreImage
import Flutter
import Network
import UIKit

final class PhoneLiveChannel {
  private static var channel: FlutterMethodChannel?
  private static var textures: FlutterTextureRegistry?
  private static var camera: PhoneLiveCamera?
  /// The newest Stand By card, kept across streams (Dart sends one after each start and each pause end).
  private static var standBy: CIImage?
  /// The Technical Difficulties card for the native away pause (Dart sends it at Go Live start: "standByAway").
  private static var standByAway: CIImage?
  /// The Privacy Lock card ("lockCard"): shown while locked, never replaced by Stand By or away cards.
  private static var lockCard: CIImage?
  /// The newest voice recipe (Dart "fx"), kept so a stream never starts with the plain voice before Dart's own fx.
  private static var voiceRecipe: [String: Any]?
  /// The Face tab's newest look, kept the same way.
  private static var beauty: [String: Any]?
  private static var face: [String: Any]?
  // Screen mode (the extension streams)
  private static var screenOn = false
  private static var screenStarted: Date?  // the sheet was opened; nil once the extension spoke
  private static var lastSeq = 0
  private static var lastStats: [String: Any] = [:]
  private static var kbpsSum = 0, kbpsCount = 0
  private static var hottest = 0.0
  private static var sheetSeen = false
  private static var sheetGoneAt: Date?
  private static var watchTimer: Timer?

  static func register(messenger: FlutterBinaryMessenger, textures: FlutterTextureRegistry) {
    let channel = FlutterMethodChannel(name: "sprigcast/phoneLive", binaryMessenger: messenger)
    Self.channel = channel
    Self.textures = textures
    CFNotificationCenterAddObserver(
      CFNotificationCenterGetDarwinNotifyCenter(), nil,
      { _, _, _, _, _ in DispatchQueue.main.async { PhoneLiveChannel.pump() } },
      PhoneLiveBridge.eventNote as CFString, nil, .deliverImmediately)
    // Screen: the mic level from the extension (about 10 a second) for the live screen's meter
    CFNotificationCenterAddObserver(
      CFNotificationCenterGetDarwinNotifyCenter(), nil,
      { _, _, _, _, _ in
        let level = UserDefaults(suiteName: PhoneLiveBridge.group)?.float(forKey: "goLiveMicLevel") ?? 0
        DispatchQueue.main.async {
          guard PhoneLiveChannel.screenOn else { return }
          PhoneLiveChannel.channel?.invokeMethod("event", arguments: ["type": "level", "level": Double(level)])
        }
      }, "com.slothbloom.sprigcast.golive.level" as CFString, nil, .deliverImmediately)
    // Darwin notes can be missed while the app sleeps in the background: catch up when it comes back
    NotificationCenter.default.addObserver(
      forName: UIApplication.didBecomeActiveNotification, object: nil, queue: .main) { _ in pump() }
    channel.setMethodCallHandler { call, result in
      let args = call.arguments as? [String: Any] ?? [:]
      switch call.method {
      case "allow":
        allow(camera: (args["camera"] as? Bool) ?? true, result)
      case "status":
        reattachScreen()
        UIDevice.current.isBatteryMonitoringEnabled = true
        let level = UIDevice.current.batteryLevel
        var status: [String: Any] = [
          "battery": level < 0 ? -1 : Int((level * 100).rounded()),
          "charging": UIDevice.current.batteryState == .charging || UIDevice.current.batteryState == .full,
          "heat": PhoneLiveStream.heatC(),
          "saver": ProcessInfo.processInfo.isLowPowerModeEnabled,
        ]
        // a Screen stream still running in the extension after iOS closed and reopened the app: its last stats
        // ({seconds, fps, kbps, places...}); Dart opens the live page again. Missing = nothing live.
        if screenOn, let live = PhoneLiveBridge.liveScreen() { status["screenLive"] = live }
        result(status)
      case "start":
        start(args, result)
      case "stop":
        result(stop())
      case "mute":
        let on = (args["on"] as? Bool) ?? false
        camera?.stream.setMuted(on)
        if screenOn { PhoneLiveBridge.setControl(mute: on) }
        result(nil)
      case "pause":
        let on = (args["on"] as? Bool) ?? false
        if !on {
          camera?.away = false
          camera?.stream.setCard(Self.standBy)  // back from an away pause: the streamer's own card again
        }
        if !on { camera?.forgetKept() }
        camera?.stream.setPaused(on)
        if screenOn { PhoneLiveBridge.setControl(pause: on) }
        result(nil)
      case "standBy":
        // the Stand By card (Dart draws it): raw RGBA, top row first; the stream shows it while the camera is paused
        if let data = args["rgba"] as? FlutterStandardTypedData, let w = args["width"] as? Int, let h = args["height"] as? Int,
          let card = PhoneLiveStream.card(rgba: data.data, width: w, height: h)
        {
          Self.standBy = card
          camera?.stream.setCard(card)
        }
        result(nil)
      case "lock":
        // Privacy Lock: card + silence until lock {on:false}; the away pause and its return never unlock it
        let on = (args["on"] as? Bool) ?? false
        if !on { camera?.stream.setCard(Self.standBy) }  // the streamer's own Stand By card again
        if !on { camera?.forgetKept() }
        camera?.stream.setLocked(on)
        if screenOn { PhoneLiveBridge.setControl(lock: on) }
        result(on)
      case "lockCard":
        // the Privacy Lock card (Dart draws it at start and after each unlock); shown only while locked
        if let data = args["rgba"] as? FlutterStandardTypedData, let w = args["width"] as? Int, let h = args["height"] as? Int,
          let card = PhoneLiveStream.card(rgba: data.data, width: w, height: h)
        {
          Self.lockCard = card
          camera?.stream.setLockCard(card)
          PhoneLiveBridge.saveLockCard(rgba: data.data, width: w, height: h)  // for a Screen stream's extension
        }
        result(nil)
      case "standByAway":
        if let data = args["rgba"] as? FlutterStandardTypedData, let w = args["width"] as? Int, let h = args["height"] as? Int,
          let card = PhoneLiveStream.card(rgba: data.data, width: w, height: h)
        {
          Self.standByAway = card
          camera?.awayCard = card
          // the Privacy Break card is resent on each mic change: if the away pause is on now, the latest goes out
          if camera?.away == true { camera?.stream.setCard(card) }
        }
        result(nil)
      case "flip":
        if let camera {
          camera.flip()
          result(nil)
        } else {
          result(FlutterError(code: "unsupported", message: "Only the camera can flip.", details: nil))
        }
      case "effects":
        // Screen runs in the extension, which has none of these
        let own = (args["source"] as? String) != "screen"
        let faces = own && PhoneFace.can
        result(["voice": own, "sounds": own, "beauty": faces, "face": faces, "blocks": PhoneVoice.blocks] as [String: Any])
      case "fx":
        // the whole state comes at every step of a slider: only what changed goes on
        let voice = args["voice"] as? [String: Any]
        if !same(voice, Self.voiceRecipe) {
          Self.voiceRecipe = voice
          camera?.setVoice(voice)
        }
        let beauty = args["beauty"] as? [String: Any], face = args["face"] as? [String: Any]
        if !same(beauty, Self.beauty) || !same(face, Self.face) {
          Self.beauty = beauty
          Self.face = face
          camera?.setFace(beauty: beauty, face: face)
        }
        result(nil)
      case "soundPlay":
        guard let id = args["id"] as? String, let path = args["path"] as? String else { return result(false) }
        let answer = { (ok: Bool) in
          if !ok { event(["type": "sound", "id": id, "playing": false]) }  // Dart lit the pad already
          DispatchQueue.main.async { result(ok) }
        }
        guard let camera else { return answer(false) }
        camera.playSound(id: id, path: path, volume: (args["volume"] as? NSNumber)?.floatValue ?? 1, answer)
      case "soundStop":
        camera?.stopSound(args["id"] as? String)
        result(nil)
      case "bubble":
        result(nil)  // Android only (no Both on iPhone)
      case "network":
        network(result)
      default:
        result(FlutterMethodNotImplemented)
      }
    }
  }

  private static func same(_ a: [String: Any]?, _ b: [String: Any]?) -> Bool {
    a.map { $0 as NSDictionary } == b.map { $0 as NSDictionary }
  }

  static func event(_ e: [String: Any]) {
    DispatchQueue.main.async { channel?.invokeMethod("event", arguments: e) }
  }

  /// The way the phone is online now: one look at the network path, then the watcher stops (nothing keeps running).
  private static func network(_ result: @escaping FlutterResult) {
    let monitor = NWPathMonitor()
    var answered = false
    monitor.pathUpdateHandler = { path in
      monitor.cancel()
      let kind: String
      if path.status != .satisfied {
        kind = "none"
      } else if path.usesInterfaceType(.wifi) {
        kind = "wifi"
      } else if path.usesInterfaceType(.cellular) {
        kind = "mobile"
      } else if path.usesInterfaceType(.wiredEthernet) {
        kind = "ethernet"
      } else {
        kind = path.isExpensive ? "mobile" : "wifi"  // a hotspot or other link: judge by cost
      }
      DispatchQueue.main.async {
        guard !answered else { return }
        answered = true
        result(kind)
      }
    }
    monitor.start(queue: DispatchQueue(label: "sprigcast.golive.network"))
  }

  // MARK: allow / start / stop

  private static func allow(camera wantCamera: Bool, _ result: @escaping FlutterResult) {
    let mic = {
      AVCaptureDevice.requestAccess(for: .audio) { micOK in
        let cameraOK = AVCaptureDevice.authorizationStatus(for: .video) == .authorized
        DispatchQueue.main.async { result(["camera": cameraOK, "mic": micOK]) }
      }
    }
    if wantCamera {
      AVCaptureDevice.requestAccess(for: .video) { _ in mic() }
    } else {
      mic()
    }
  }

  private static func start(_ args: [String: Any], _ result: @escaping FlutterResult) {
    // a Screen stream from before iOS closed the app is still going: never start a second one over it
    reattachScreen()
    if screenOn, PhoneLiveBridge.liveScreen() != nil {
      PhoneLog.write("go live: start refused, a screen stream is still running")
      return result(
        FlutterError(
          code: "live", message: "Your screen is still streaming. End that stream first.",
          details: PhoneLiveBridge.liveScreen()))
    }
    _ = stop()
    guard let plan = PhoneLivePlan(args) else {
      return result(FlutterError(code: "bad", message: "Pick a place with a stream key first.", details: nil))
    }
    let source = (args["source"] as? String) ?? "camera"
    PhoneLog.write("go live: starting (\(source)) to \(plan.places.map(\.name).joined(separator: ", "))")
    if source == "screen" {
      PhoneLiveBridge.clearEvents()
      PhoneLiveBridge.clearControl()
      if !plan.mic { PhoneLiveBridge.setControl(mute: true) }
      guard plan.save(group: PhoneLiveBridge.group) else {
        return result(FlutterError(code: "screen", message: "Couldn't hand the stream to the screen share.", details: nil))
      }
      lastSeq = 0
      lastStats = [:]
      kbpsSum = 0
      kbpsCount = 0
      hottest = 0
      screenOn = true
      screenStarted = Date()
      sheetSeen = false
      sheetGoneAt = nil
      ShareChannel.openPicker(mic: true)  // the streamer turns the mic on in the sheet
      watchSheet()
      result(["textureId": -1])
      return
    }
    guard let textures else { return result(FlutterError(code: "camera", message: "No preview.", details: nil)) }
    let cam = PhoneLiveCamera(plan: plan, front: (args["front"] as? Bool) ?? true, textures: textures)
    camera = cam
    if let standBy = Self.standBy { cam.stream.setCard(standBy) }
    cam.awayCard = Self.standByAway
    if let lockCard = Self.lockCard { cam.stream.setLockCard(lockCard) }
    cam.setVoice(Self.voiceRecipe)
    cam.setFace(beauty: Self.beauty, face: Self.face)
    cam.begin { id, error in
      if let error {
        if camera === cam { camera = nil }
        result(FlutterError(code: "camera", message: error, details: nil))
      } else {
        result(["textureId": id])
      }
    }
  }

  private static func stop() -> [String: Any] {
    if let camera {
      Self.camera = nil
      return camera.stop()
    }
    guard screenOn else { return [:] }
    screenOn = false
    watchTimer?.invalidate()
    watchTimer = nil
    PhoneLiveBridge.notify(PhoneLiveBridge.stopNote)
    PhoneLivePlan.clear(group: PhoneLiveBridge.group)  // not started yet: the extension mustn't pick it up later
    // the extension's own summary comes later than Dart waits; this one is from its last numbers
    return [
      "seconds": lastStats["seconds"] ?? 0, "dropped": lastStats["dropped"] ?? 0,
      "averageKbps": kbpsCount > 0 ? kbpsSum / kbpsCount : 0, "hottest": hottest,
      "places": lastStats["places"] ?? [],
    ]
  }

  /// iOS closed the app in the background while the extension kept streaming the screen (iPad test 2026-12-15):
  /// the fresh app takes the stream back, so stop, mute, pause and lock reach the extension and its events reach Dart.
  private static func reattachScreen() {
    guard !screenOn, camera == nil, let stats = PhoneLiveBridge.liveScreen() else { return }
    screenOn = true
    screenStarted = nil
    sheetSeen = true
    lastSeq = PhoneLiveBridge.events().compactMap { $0["seq"] as? Int }.max() ?? 0  // only new events from here
    lastStats = stats
    kbpsSum = 0
    kbpsCount = 0
    hottest = (stats["heat"] as? Double) ?? 0
    PhoneLog.write("go live: the screen stream was still running after the app reopened (\((stats["seconds"] as? Int) ?? 0) s in); taken back")
  }

  /// The camera stream ended by itself (every place turned it away).
  fileprivate static func cameraEnded(_ cam: PhoneLiveCamera) {
    if camera === cam { camera = nil }
  }

  // MARK: Screen: the extension's events, the sheet

  /// Hands Dart every event the extension posted since the last look.
  static func pump() {
    guard screenOn else { return }
    for e in PhoneLiveBridge.events() {
      guard let seq = e["seq"] as? Int, seq > lastSeq else { continue }
      lastSeq = seq
      if screenStarted != nil { closeSheet() }
      screenStarted = nil  // the extension is running
      var out = e
      out.removeValue(forKey: "seq")
      let type = e["type"] as? String
      if type == "stats" {
        lastStats = out
        if let k = out["kbps"] as? Int, k > 0 {
          kbpsSum += k
          kbpsCount += 1
        }
        hottest = max(hottest, (out["heat"] as? Double) ?? 0)
      }
      if type == "ended" {
        screenOn = false
        watchTimer?.invalidate()
        watchTimer = nil
        lastStats = out
      }
      event(out)
    }
  }

  /// Every second while the sheet may be up: a sheet closed without starting = "ended" (as the Screen tab does).
  private static var sheetClosedForThem = false

  /// Sharing has started: close iOS's Start Broadcast sheet for the streamer (iOS 26 leaves it up), so it isn't
  /// left over the screen viewers see.
  private static func closeSheet() {
    guard !sheetClosedForThem else { return }
    let window = UIApplication.shared.connectedScenes.compactMap({ ($0 as? UIWindowScene)?.keyWindow }).first
    guard let sheet = window?.rootViewController?.presentedViewController else { return }
    sheetClosedForThem = true
    sheet.dismiss(animated: true)
    PhoneLog.write("go live: sharing started, closed the Start Broadcast sheet")
  }

  private static func watchSheet() {
    watchTimer?.invalidate()
    sheetClosedForThem = false
    watchTimer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { timer in
      pump()
      guard screenOn, let since = screenStarted else { return timer.invalidate() }
      let window = UIApplication.shared.connectedScenes.compactMap({ ($0 as? UIWindowScene)?.keyWindow }).first
      if window?.rootViewController?.presentedViewController != nil {
        sheetSeen = true
        sheetGoneAt = nil
        // sharing has started: close iOS's sheet for the streamer, so it isn't left over the screen viewers see
        if UIScreen.main.isCaptured { closeSheet() }
        return
      }
      let gone = sheetGoneAt ?? Date()
      sheetGoneAt = gone
      // the sheet closed 3 s ago and nothing started (or it never showed within 15 s)
      let unused = sheetSeen ? Date().timeIntervalSince(gone) > 3 : Date().timeIntervalSince(since) > 15
      if unused, !UIScreen.main.isCaptured {
        PhoneLog.write("go live: the Start Broadcast sheet was closed without starting")
        timer.invalidate()
        screenOn = false
        PhoneLivePlan.clear(group: PhoneLiveBridge.group)
        event(["type": "ended", "why": "Screen sharing didn't start.", "seconds": 0, "cancelled": true])
      }
    }
  }
}

/// Go Live On Phone with the camera: films with AVCaptureSession, previews in a Flutter Texture, streams with
/// PhoneLiveStream. Pictures turn with the phone and are fitted into the stream's fixed size.
final class PhoneLiveCamera: NSObject, FlutterTexture, AVCaptureVideoDataOutputSampleBufferDelegate,
  AVCaptureAudioDataOutputSampleBufferDelegate
{
  let stream: PhoneLiveStream
  private let plan: PhoneLivePlan
  private var front: Bool
  private weak var textures: FlutterTextureRegistry?
  private let session = AVCaptureSession()
  private let queue = DispatchQueue(label: "sprigcast.golive.camera", qos: .userInitiated)
  private let audioQueue = DispatchQueue(label: "sprigcast.golive.mic", qos: .userInitiated)
  private var videoInput: AVCaptureDeviceInput?
  private var videoConnection: AVCaptureConnection?
  private var textureId: Int64 = -1  // -1 = none; Flutter can hand out 0 as a real id
  private let previewLock = NSLock()
  private var preview: CVPixelBuffer?
  /// The stream's own picture (landscape box, blurred sides): the live screen draws the texture into a 16:9 box,
  /// so the raw camera (tall when held upright) would be stretched. The raw camera only shows until the first one.
  private var streamPreview: CVPixelBuffer?
  private var observers: [NSObjectProtocol] = []
  private var held: UIDeviceOrientation = .portrait
  private var ended = false
  /// Technical Difficulties card shown by [awayPause] (nil: the Stand By card or the plain picture).
  var awayCard: CIImage?
  /// The leave-the-app pause is on (cleared by Dart's pause {on:false}).
  var away = false
  /// The mic while iOS holds the camera (app off the screen): keeps the stream's sound going, and keeps the app
  /// running (background audio), so the places still get the Stand By card or the last picture.
  private let awayMic = AwayMic()
  private let voice = PhoneVoice()
  private let sounds = PhoneSounds()
  private let face = PhoneFace()

  init(plan: PhoneLivePlan, front: Bool, textures: FlutterTextureRegistry) {
    self.plan = plan
    self.front = front
    self.textures = textures
    stream = PhoneLiveStream(plan: plan, kind: "camera")
    super.init()
    sounds.onChange = { id, playing, ms in
      PhoneLiveChannel.event(["type": "sound", "id": id, "playing": playing, "ms": ms])
    }
    stream.setFx(
      change: { [voice] in voice.run($0) }, forget: { [voice] in voice.forget() },
      sounds: { [sounds] in sounds.mix(into: $0, silent: $1) })
    face.onSeen = { PhoneLiveChannel.event(["type": "face", "seen": $0]) }
    stream.onPreview = { [weak self] picture in
      guard let self else { return }
      self.previewLock.lock()
      self.streamPreview = picture
      self.previewLock.unlock()
      if self.textureId >= 0 { self.textures?.textureFrameAvailable(self.textureId) }
    }
    stream.onEvent = { [weak self] e in
      PhoneLiveChannel.event(e)
      if e["type"] as? String == "ended" {
        DispatchQueue.main.async {
          guard let self else { return }
          self.close()
          PhoneLiveChannel.cameraEnded(self)
        }
      }
    }
  }

  func setVoice(_ recipe: [String: Any]?) {
    stream.onWork { [voice] in voice.set(recipe) }
  }

  /// What a face look kept while the camera was hidden never goes out.
  func forgetKept() { face.forget() }

  func setFace(beauty: [String: Any]?, face look: [String: Any]?) {
    face.set(beauty: beauty, face: look)
  }

  func playSound(id: String, path: String, volume: Float, _ done: @escaping (Bool) -> Void) {
    PhoneSounds.open(id: id, path: path, volume: volume) { [weak self] sound in
      guard let self, let sound else { return done(false) }
      self.stream.onWork { self.sounds.play(sound) }
      done(true)
    }
  }

  /// Nil: every sound.
  func stopSound(_ id: String?) {
    stream.onWork { [sounds] in sounds.stop(id) }
  }

  func begin(_ done: @escaping (Int64, String?) -> Void) {
    AVCaptureDevice.requestAccess(for: .video) { ok in
      guard ok else { return DispatchQueue.main.async { done(0, "SprigCast needs the camera. Allow it in Settings.") } }
      AVCaptureDevice.requestAccess(for: .audio) { _ in
        DispatchQueue.main.async {
          UIDevice.current.beginGeneratingDeviceOrientationNotifications()
          let now = UIDevice.current.orientation
          if now.isPortrait || now.isLandscape { self.held = now }
          self.queue.async {
            if let problem = self.setUp() {
              return DispatchQueue.main.async {
                self.close()  // hands the sound back to other apps
                done(0, problem)
              }
            }
            DispatchQueue.main.async {
              guard self.stream.start() else {
                self.close()
                return done(0, "None of the places has a usable server address.")
              }
              self.textureId = self.textures?.register(self) ?? -1
              self.watch()
              self.queue.async { self.session.startRunning() }
              done(self.textureId, nil)
            }
          }
        }
      }
    }
  }

  /// On [queue]. Nil when ready, else words for the user.
  private func setUp() -> String? {
    // The mic through iOS's own voice processing (as FaceTime does): it takes out keyboard clicks, fans and room
    // noise far better than a gate, and lets Control Center's Mic Mode (Voice Isolation) work for this app.
    let audioSession = AVAudioSession.sharedInstance()
    do {
      try audioSession.setCategory(.playAndRecord, mode: .videoChat, options: [.defaultToSpeaker, .allowBluetooth])
      try audioSession.setActive(true)
      session.automaticallyConfiguresApplicationAudioSession = false
      session.usesApplicationAudioSession = true
      PhoneLog.write("go live: mic with iOS voice processing (video chat mode)")
    } catch {
      PhoneLog.write("go live: voice processing not available (\(error.localizedDescription)), plain mic")
    }
    session.beginConfiguration()
    defer { session.commitConfiguration() }
    session.sessionPreset = max(plan.width, plan.height) > 1280 ? .hd1920x1080 : .hd1280x720
    CameraMultitask.allow(session)
    guard let input = cameraInput(front: front), session.canAddInput(input) else {
      return "This \(CameraMultitask.deviceName)'s camera couldn't open."
    }
    session.addInput(input)
    videoInput = input
    pickMode(input)
    let video = AVCaptureVideoDataOutput()
    video.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
    video.alwaysDiscardsLateVideoFrames = true
    video.setSampleBufferDelegate(self, queue: queue)
    guard session.canAddOutput(video) else { return "This \(CameraMultitask.deviceName)'s camera couldn't open." }
    session.addOutput(video)
    videoConnection = video.connection(with: .video)
    turn()
    if AVCaptureDevice.authorizationStatus(for: .audio) == .authorized, let mic = AVCaptureDevice.default(for: .audio),
      let micInput = try? AVCaptureDeviceInput(device: mic), session.canAddInput(micInput)
    {
      session.addInput(micInput)
      let sound = AVCaptureAudioDataOutput()
      sound.setSampleBufferDelegate(self, queue: audioQueue)
      if session.canAddOutput(sound) { session.addOutput(sound) }
    } else {
      PhoneLog.write("go live: no mic (not allowed), the stream has no voice")
    }
    return nil
  }

  /// After the camera is in the session (inside its configuration): a camera mode at least the stream's size that
  /// films at the stream's fps. The 720p/1080p presets pick a 30 fps mode, so a 60 fps plan ran at 30 (phone log
  /// 2026-12-11). Smallest such mode wins (less to scale), unbinned before binned.
  private func pickMode(_ input: AVCaptureDeviceInput) {
    let device = input.device
    let long = Int32(max(plan.width, plan.height)), short = Int32(min(plan.width, plan.height))
    func size(_ f: AVCaptureDevice.Format) -> CMVideoDimensions { CMVideoFormatDescriptionGetDimensions(f.formatDescription) }
    func films(_ f: AVCaptureDevice.Format, _ fps: Double) -> Bool {
      f.videoSupportedFrameRateRanges.contains { $0.maxFrameRate >= fps && $0.minFrameRate <= fps }
    }
    // the smallest mode that covers the picked size at that rate (360p/480p picks get a light mode too)
    func best(_ fps: Double) -> AVCaptureDevice.Format? {
      device.formats.filter { f in
        let d = size(f)
        return max(d.width, d.height) >= long && min(d.width, d.height) >= short && films(f, fps)
      }.min { a, b in
        let da = size(a), db = size(b)
        let pa = Int(da.width) * Int(da.height), pb = Int(db.width) * Int(db.height)
        if pa != pb { return pa < pb }
        return !a.isVideoBinned && b.isVideoBinned
      }
    }
    var fps = plan.fps
    var mode = best(Double(fps))
    if mode == nil, fps > 30, let slower = best(30) ?? (films(device.activeFormat, 30) ? device.activeFormat : nil) {
      // a 60 pick this camera can't film (often the front one): 30 instead, and the app says so
      PhoneLog.write("go live: this camera can't film \(fps) fps at this size; it runs at 30")
      fps = 30
      mode = slower
      stream.onEvent?(["type": "cameraFps", "fps": 30])
    }
    guard (try? device.lockForConfiguration()) != nil else { return }
    defer { device.unlockForConfiguration() }
    let gap = CMTime(value: 1, timescale: CMTimeScale(fps))
    if let mode {
      session.sessionPreset = .inputPriority
      device.activeFormat = mode
      device.activeVideoMinFrameDuration = gap
      device.activeVideoMaxFrameDuration = gap
      let d = size(mode)
      PhoneLog.write("go live: camera mode \(d.width)x\(d.height) at \(fps) fps")
    } else if films(device.activeFormat, Double(fps)) {
      device.activeVideoMinFrameDuration = gap
      device.activeVideoMaxFrameDuration = gap
    } else {
      PhoneLog.write("go live: this camera has no mode for \(fps) fps; it runs at its own rate")
    }
  }

  private func cameraInput(front: Bool) -> AVCaptureDeviceInput? {
    guard
      let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: front ? .front : .back),
      let input = try? AVCaptureDeviceInput(device: device)
    else { return nil }
    return input
  }

  func flip() {
    queue.async {
      guard let old = self.videoInput, let new = self.cameraInput(front: !self.front) else { return }
      self.session.beginConfiguration()
      self.session.removeInput(old)
      if self.session.canAddInput(new) {
        self.session.addInput(new)
        self.videoInput = new
        self.pickMode(new)
        self.front.toggle()
        self.face.fresh()
      } else {
        self.session.addInput(old)
      }
      self.videoConnection = self.session.outputs.compactMap({ $0.connection(with: .video) }).first
      self.turn()
      self.session.commitConfiguration()
      PhoneLog.write("go live: switched to the \(self.front ? "front" : "back") camera")
    }
  }

  func stop() -> [String: Any] {
    let summary = stream.stop()
    close()
    return summary
  }

  private func close() {
    guard !ended else { return }
    ended = true
    observers.forEach(NotificationCenter.default.removeObserver)
    observers = []
    awayMic.stop()
    face.rest(true)
    queue.async {
      self.session.stopRunning()
      // let music and other apps' sound carry on as before
      try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }
    let id = textureId
    if id >= 0 { textures?.unregisterTexture(id) }
  }

  /// Safety net (user 2026-12-12: "automatic safety precautions so that if someone forgot they are covered"):
  /// once the camera can't run, viewers get the Stand By card (or the plain picture), never the last camera frame,
  /// even if Dart is suspended before its own pause lands. Coming back is Dart's job (its "Camera Back In" count).
  private func awayPause(_ why: String) {
    guard !ended else { return }
    away = true
    if let awayCard { stream.setCard(awayCard) }  // under a Privacy Lock the lock card stays on
    stream.setPaused(true)
    PhoneLog.write("go live: \(why); picture paused until the streamer is back")
  }

  private func watch() {
    let center = NotificationCenter.default
    observers.append(
      center.addObserver(forName: UIDevice.orientationDidChangeNotification, object: nil, queue: .main) {
        [weak self] _ in
        let held = UIDevice.current.orientation  // read on main (off it, it kept saying portrait)
        self?.queue.async { self?.turn(held) }
      })
    observers.append(
      center.addObserver(forName: AVCaptureSession.wasInterruptedNotification, object: session, queue: .main) {
        [weak self] _ in
        self?.awayMic.feeding = true
        self?.awayPause("camera paused by iOS")
      })
    observers.append(
      center.addObserver(forName: AVCaptureSession.interruptionEndedNotification, object: session, queue: .main) {
        [weak self] _ in
        self?.awayMic.feeding = false
        PhoneLog.write("go live: camera back")
      })
    // everything else that can change a stream, as it happens (no names, numbers or keys)
    observers.append(
      center.addObserver(forName: AVAudioSession.routeChangeNotification, object: nil, queue: .main) { note in
        let reason = (note.userInfo?[AVAudioSessionRouteChangeReasonKey] as? UInt).flatMap(AVAudioSession.RouteChangeReason.init)
        guard reason == .newDeviceAvailable || reason == .oldDeviceUnavailable || reason == .override else { return }
        let route = AVAudioSession.sharedInstance().currentRoute
        let mic = route.inputs.first.map { Self.portWord($0.portType) } ?? "none"
        let out = route.outputs.first.map { Self.portWord($0.portType) } ?? "none"
        PhoneLog.write("go live: sound route changed, mic \(mic), sound out \(out)")
      })
    observers.append(
      center.addObserver(forName: AVAudioSession.interruptionNotification, object: nil, queue: .main) { note in
        let began = (note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt) == AVAudioSession.InterruptionType.began.rawValue
        PhoneLog.write(began ? "go live: mic interrupted by iOS (a call, Siri or an alarm)" : "go live: mic interruption over")
      })
    // the mic must start while the app is still in front (iOS won't start recording from the background)
    observers.append(
      center.addObserver(forName: UIApplication.willResignActiveNotification, object: nil, queue: .main) {
        [weak self] _ in
        guard let self, !self.ended else { return }
        let stream = self.stream
        self.awayMic.start { stream.sound($0) }
      })
    observers.append(
      center.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main) {
        [weak self] _ in
        self?.face.rest(true)  // iOS closes an app that draws from the background
        PhoneLog.write("go live: app left the screen (camera stops until it's back)")
        self?.awayPause("app left the screen")
      })
    observers.append(
      center.addObserver(forName: UIApplication.didBecomeActiveNotification, object: nil, queue: .main) {
        [weak self] _ in
        PhoneLog.write("go live: app back on screen")
        self?.face.rest(false)
        self?.awayMic.stop()
        self?.wake()
      })
    // iOS can stop the camera for good while the app is away (or on a camera error): start it again
    observers.append(
      center.addObserver(forName: AVCaptureSession.runtimeErrorNotification, object: session, queue: .main) {
        [weak self] note in
        let code = (note.userInfo?[AVCaptureSessionErrorKey] as? NSError)?.code ?? 0
        PhoneLog.write("go live: camera error \(code), starting it again")
        self?.wake()
      })
    observers.append(
      center.addObserver(forName: UIApplication.didReceiveMemoryWarningNotification, object: nil, queue: .main) { _ in
        PhoneLog.write("go live: iOS says memory is low")
      })
    observers.append(
      center.addObserver(forName: ProcessInfo.thermalStateDidChangeNotification, object: nil, queue: .main) { _ in
        PhoneLog.write("go live: phone heat now \(PhoneLiveStream.heatWord())")
      })
    observers.append(
      center.addObserver(forName: Notification.Name.NSProcessInfoPowerStateDidChange, object: nil, queue: .main) { _ in
        PhoneLog.write("go live: Low Power Mode \(ProcessInfo.processInfo.isLowPowerModeEnabled ? "on" : "off")")
      })
    let route = AVAudioSession.sharedInstance().currentRoute
    PhoneLog.write(
      "go live: mic \(route.inputs.first.map { Self.portWord($0.portType) } ?? "none"), sound out "
        + (route.outputs.first.map { Self.portWord($0.portType) } ?? "none"))
  }

  /// A plain word for an audio port (its kind only, never the device's own name).
  static func portWord(_ port: AVAudioSession.Port) -> String {
    switch port {
    case .builtInMic: return "phone mic"
    case .builtInSpeaker: return "phone speaker"
    case .builtInReceiver: return "earpiece"
    case .headsetMic: return "headset mic"
    case .headphones: return "headphones"
    case .bluetoothHFP: return "Bluetooth (call quality)"
    case .bluetoothA2DP: return "Bluetooth"
    case .bluetoothLE: return "Bluetooth LE"
    case .usbAudio: return "USB audio"
    case .carAudio: return "car"
    case .airPlay: return "AirPlay"
    case .HDMI: return "HDMI"
    case .lineIn: return "line in"
    case .lineOut: return "line out"
    default: return "other"
    }
  }

  /// Back from the background (or a camera error): the camera must run again, and the stream needs a fresh keyframe
  /// (Android froze after pause + minimise until a flip, user 2026-12-11; iOS can leave the session stopped).
  private func wake() {
    queue.async {
      guard !self.ended else { return }
      if !self.session.isRunning {
        self.session.startRunning()
        PhoneLog.write("go live: camera started again (\(self.session.isRunning ? "running" : "still stopped"))")
      }
      self.turn()
      self.stream.keyframeNext()
    }
  }

  /// On [queue]: pictures come upright for the way the phone is held (flat or face-down keeps the last way).
  private func turn(_ now: UIDeviceOrientation? = nil) {
    if let now, now.isPortrait || now.isLandscape { held = now }
    guard let connection = videoConnection, connection.isVideoOrientationSupported else { return }
    let way: AVCaptureVideoOrientation
    switch held {
    case .portraitUpsideDown: way = .portraitUpsideDown
    case .landscapeLeft: way = .landscapeRight  // the device's left is the camera's right
    case .landscapeRight: way = .landscapeLeft
    default: way = .portrait
    }
    if connection.videoOrientation != way {
      connection.videoOrientation = way
      face.fresh()
      PhoneLog.write("go live: camera turned (\(held.isLandscape ? "sideways" : "upright"))")
    }
    if connection.isVideoMirroringSupported {
      connection.automaticallyAdjustsVideoMirroring = false  // setting it by hand needs this off
      connection.isVideoMirrored = false
    }  // viewers see the real way
  }

  func captureOutput(_ output: AVCaptureOutput, didOutput sample: CMSampleBuffer, from connection: AVCaptureConnection) {
    if output is AVCaptureAudioDataOutput {
      stream.sound(sample)
      return
    }
    guard let camera = CMSampleBufferGetImageBuffer(sample) else { return }
    // a face look shows the picture from a moment before, and its own time goes with it, so the sound stays in step
    guard let (pixels, time, drawn) = face.run(camera, time: CMSampleBufferGetPresentationTimeStamp(sample).seconds)
    else { return }
    previewLock.lock()
    preview = pixels
    let own = streamPreview != nil
    previewLock.unlock()
    if textureId >= 0, !own { textures?.textureFrameAvailable(textureId) }
    stream.picture(pixels, orientation: .up, time: time, face: drawn)
  }

  func copyPixelBuffer() -> Unmanaged<CVPixelBuffer>? {
    previewLock.lock()
    defer { previewLock.unlock() }
    return (streamPreview ?? preview).map { Unmanaged.passRetained($0) }
  }
}

/// Go Live, Camera: the mic through AVAudioEngine while the camera session is held by iOS (app off the screen).
/// It only hands sound on while [feeding] (the camera session is interrupted), so the two never double up.
final class AwayMic {
  var feeding = false
  private var engine: AVAudioEngine?

  func start(_ onSound: @escaping (CMSampleBuffer) -> Void) {
    guard engine == nil else { return }
    let engine = AVAudioEngine()
    let input = engine.inputNode
    let format = input.outputFormat(forBus: 0)
    guard format.sampleRate > 0, format.channelCount > 0 else {
      PhoneLog.write("go live: away mic has no input")
      return
    }
    input.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, when in
      guard let self, self.feeding, let sample = Self.sample(buffer, when: when) else { return }
      onSound(sample)
    }
    do {
      try engine.start()
      self.engine = engine
      PhoneLog.write("go live: mic kept on while the app is away")
    } catch {
      input.removeTap(onBus: 0)
      PhoneLog.write("go live: away mic didn't start (\((error as NSError).code))")
    }
  }

  func stop() {
    feeding = false
    guard let engine else { return }
    engine.inputNode.removeTap(onBus: 0)
    engine.stop()
    self.engine = nil
    PhoneLog.write("go live: away mic off")
  }

  /// An AVAudioPCMBuffer as a CMSampleBuffer on the host clock (the same clock as the camera's sound).
  private static func sample(_ buffer: AVAudioPCMBuffer, when: AVAudioTime) -> CMSampleBuffer? {
    var format: CMAudioFormatDescription?
    guard CMAudioFormatDescriptionCreate(
      allocator: nil, asbd: buffer.format.streamDescription, layoutSize: 0, layout: nil,
      magicCookieSize: 0, magicCookie: nil, extensions: nil, formatDescriptionOut: &format) == noErr,
      let format
    else { return nil }
    let rate = buffer.format.sampleRate
    let pts = when.isHostTimeValid
      ? CMClockMakeHostTimeFromSystemUnits(when.hostTime)
      : CMClockGetTime(CMClockGetHostTimeClock())
    var timing = CMSampleTimingInfo(
      duration: CMTime(value: 1, timescale: CMTimeScale(rate)), presentationTimeStamp: pts, decodeTimeStamp: .invalid)
    var sample: CMSampleBuffer?
    guard CMSampleBufferCreate(
      allocator: nil, dataBuffer: nil, dataReady: false, makeDataReadyCallback: nil, refcon: nil,
      formatDescription: format, sampleCount: CMItemCount(buffer.frameLength), sampleTimingEntryCount: 1,
      sampleTimingArray: &timing, sampleSizeEntryCount: 0, sampleSizeArray: nil, sampleBufferOut: &sample) == noErr,
      let sample
    else { return nil }
    guard CMSampleBufferSetDataBufferFromAudioBufferList(
      sample, blockBufferAllocator: nil, blockBufferMemoryAllocator: nil, flags: 0,
      bufferList: buffer.audioBufferList) == noErr
    else { return nil }
    return sample
  }
}
