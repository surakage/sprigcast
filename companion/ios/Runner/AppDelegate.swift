import AVFoundation
import Flutter
import ReplayKit
import SafariServices
import StoreKit
import UIKit

@main
@objc class AppDelegate: FlutterAppDelegate, FlutterImplicitEngineDelegate {
  override func application(
    _ application: UIApplication,
    didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
  ) -> Bool {
    return super.application(application, didFinishLaunchingWithOptions: launchOptions)
  }

  func didInitializeImplicitFlutterEngine(_ engineBridge: FlutterImplicitEngineBridge) {
    GeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastStorefront") {
      StorefrontChannel.register(messenger: registrar.messenger())
    }
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastSignIn") {
      SignInChannel.register(messenger: registrar.messenger())
    }
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastShare") {
      ShareChannel.register(messenger: registrar.messenger())
    }
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastDirectCamera") {
      DirectCamera.register(messenger: registrar.messenger(), textures: registrar.textures())
    }
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastPhoneLive") {
      PhoneLiveChannel.register(messenger: registrar.messenger(), textures: registrar.textures())
    }
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastFind") {
      FindChannel.register(messenger: registrar.messenger())
    }
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastLiveCard") {
      LiveCardChannel.register(messenger: registrar.messenger())
    }
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastLogs") {
      LogsChannel.register(messenger: registrar.messenger())
    }
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastDevice") {
      DeviceChannel.register(messenger: registrar.messenger())
    }
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastReadAloud") {
      ReadAloud.shared.register(messenger: registrar.messenger())
    }
  }
}

/// Read Chat Aloud, only into headphones (user 2026-12-12, Briar PR 1782). Channel "sprigcast/readAloud":
///   headphones -> Bool        say {text} -> nil, then "done" when the line ends, fails or is stopped        stop
///   phone -> Dart: "headphones" {on} on every route change.
/// Speaks through the app's own audio session as it is (no switch to voice chat, so the mic is untouched), and goes
/// quiet at once when headphones go. While the screen is being broadcast nothing is spoken: ReplayKit's app sound
/// would carry our own voice into the stream.
/// Louder since 2026-12-17 (user: "way too low", "if listening to something ... i barely hear it"; Android PR 2018):
/// the voice is drawn into buffers and played through our own engine at +9 dB with a peak limiter, other apps' sound
/// is turned down while a line plays and comes back 1.5 s after the last one (not between lines). Go Live's own sound
/// session is left alone (no ducking, plain voice), so nothing the phone streams dips.
final class ReadAloud: NSObject, AVSpeechSynthesizerDelegate {
  static let shared = ReadAloud()
  private var channel: FlutterMethodChannel?
  private let synth = AVSpeechSynthesizer()
  private var lastOn: Bool?
  private var ownSession = false  // we set the sound session for reading (not Go Live's): hand it back after
  private var logged: AVSpeechUtterance?  // a line whose start/end goes in the log (first of a stream, test lines)
  private var started = false
  private var volumeWatch: NSKeyValueObservation?
  private var lastPct: Int?
  private var giveBack: DispatchWorkItem?  // hands the sound back to other apps 1.5 s after the last line
  private var duckLogged = false
  static let holdDuck = 1.5
  static let boostDb: Float = 9
  // our own player: synth.write -> float buffers -> +9 dB -> peak limiter -> out
  private var engine: AVAudioEngine?
  private var player = AVAudioPlayerNode()
  private var playerFormat: AVAudioFormat?
  private var converter: AVAudioConverter?
  private var converterFrom: AVAudioFormat?
  private var lineId = 0  // the line now being drawn; a stop moves it on so late buffers are dropped
  private var loudFailed = false  // the engine or synth.write didn't work once: plain speak from then on
  private var loudPending = false  // a louder line is drawing or playing and hasn't sent "done" yet
  private var loudLines: [AVSpeechUtterance] = []  // lines given to write(): the synth's own callbacks skip them
  private func isLoud(_ u: AVSpeechUtterance) -> Bool { loudLines.contains { $0 === u } }
  private func forgetLoud(_ u: AVSpeechUtterance) { loudLines.removeAll { $0 === u } }

  /// Ends the louder line (once): stopped, finished or gave up.
  private func loudDone() {
    guard loudPending else { return }
    loudPending = false
    done()
  }

  private func stopAll() {
    lineId += 1
    synth.stopSpeaking(at: .immediate)
    player.stop()
    loudDone()
  }

  func register(messenger: FlutterBinaryMessenger) {
    synth.delegate = self
    synth.usesApplicationAudioSession = true
    let channel = FlutterMethodChannel(name: "sprigcast/readAloud", binaryMessenger: messenger)
    self.channel = channel
    channel.setMethodCallHandler { [weak self] call, result in
      guard let self else { return result(nil) }
      switch call.method {
      case "headphones":
        result(Self.headphones())
      case "volume":
        // the phone's volume in percent (what the voice plays at); 0 = silent with no other sign
        result(Self.volumePct())
      case "say":
        let text = (call.arguments as? [String: Any])?["text"] as? String ?? ""
        let log = (call.arguments as? [String: Any])?["log"] as? Bool ?? false
        result(nil)
        guard !text.isEmpty, Self.headphones(), !UIScreen.main.isCaptured else {
          if !text.isEmpty {
            PhoneLog.write(
              "read aloud: skipped (\(UIScreen.main.isCaptured ? "the screen is being shared" : "no headphones"))")
          }
          self.done()
          return
        }
        self.giveBack?.cancel()
        self.giveBack = nil
        let ownSound = self.prepareSession()
        let line = AVSpeechUtterance(string: text)
        if log {
          let session = AVAudioSession.sharedInstance()
          let out = session.currentRoute.outputs.first.map { PhoneLiveCamera.portWord($0.portType) } ?? "none"
          PhoneLog.write(
            "read aloud: line to the voice (volume \(Self.volumePct())%, sound out \(out), "
              + "mode \(session.category == .playAndRecord ? "go live" : "playback"))")
          self.logged = line
          self.started = false
        }
        if ownSound, !self.loudFailed, self.startEngine() {
          self.speakLoud(line)
        } else {
          self.synth.speak(line)
        }
      case "stop":
        self.stopAll()
        result(nil)
      default:
        result(FlutterMethodNotImplemented)
      }
    }
    NotificationCenter.default.addObserver(
      self, selector: #selector(routeChanged), name: AVAudioSession.routeChangeNotification, object: nil)
    // the volume buttons: Dart's switch warns at 0
    lastPct = Self.volumePct()
    volumeWatch = AVAudioSession.sharedInstance().observe(\.outputVolume) { [weak self] _, _ in
      guard let self else { return }
      let pct = Self.volumePct()
      guard pct != self.lastPct else { return }
      self.lastPct = pct
      DispatchQueue.main.async { self.channel?.invokeMethod("volume", arguments: ["pct": pct]) }
    }
  }

  static func volumePct() -> Int { Int((AVAudioSession.sharedInstance().outputVolume * 100).rounded()) }

  /// Headphones of any kind: wired, Bluetooth (A2DP, hands-free, LE) or USB. Not the speaker, AirPlay or a car.
  static func headphones() -> Bool {
    let kinds: Set<AVAudioSession.Port> = [.headphones, .bluetoothA2DP, .bluetoothHFP, .bluetoothLE, .usbAudio]
    return AVAudioSession.sharedInstance().currentRoute.outputs.contains { kinds.contains($0.portType) }
  }

  /// iOS calls these off the main thread; the line and its state live on it.
  @objc private func routeChanged() { DispatchQueue.main.async { self.checkRoute() } }

  /// Other headphones took over mid-line: iOS stops our engine and the rest of the line would never play.
  @objc private func engineChanged() {
    DispatchQueue.main.async {
      guard self.loudPending, self.engine?.isRunning == false else { return }
      self.stopAll()
    }
  }

  private func checkRoute() {
    let on = Self.headphones()
    if !on { stopAll() }
    guard on != lastOn else { return }
    lastOn = on
    channel?.invokeMethod("headphones", arguments: ["on": on])
  }

  /// The app's default sound session is "solo ambient", which the silent switch mutes (user 2026-12-12: "I did
  /// not hear any message read"). Reading uses "playback" (spoken audio, other sound ducked) unless Go Live's
  /// record session is up, which already plays to headphones. Also what lets a line finish with the app away.
  /// True when reading has its own sound session (other apps ducked); false while Go Live owns the sound.
  @discardableResult
  private func prepareSession() -> Bool {
    let session = AVAudioSession.sharedInstance()
    if session.category == .playAndRecord {  // Go Live owns it: no ducking, so nothing streamed dips
      if !duckLogged {
        duckLogged = true
        PhoneLog.write("read aloud: Go Live has the sound, so other sound isn't turned down")
      }
      return false
    }
    do {
      if session.category != .playback || session.mode != .spokenAudio {
        try session.setCategory(.playback, mode: .spokenAudio, options: [.duckOthers, .interruptSpokenAudioAndMixWithOthers])
      }
      try session.setActive(true)
      if !ownSession || !duckLogged {
        duckLogged = true
        PhoneLog.write(
          "read aloud: other sound turned down while reading (other audio "
            + (session.isOtherAudioPlaying ? "playing" : "quiet") + ", phone sound not shared)")
      }
      ownSession = true
      return true
    } catch {
      PhoneLog.write("read aloud: sound session refused (\((error as NSError).code))")
      return false
    }
  }

  private func done() {
    // nothing left to read: give other apps their full sound back, 1.5 s after the last line so it doesn't pump
    if ownSession, !synth.isSpeaking, AVAudioSession.sharedInstance().category != .playAndRecord {
      giveBack?.cancel()
      let work = DispatchWorkItem { [weak self] in
        guard let self, self.ownSession, !self.synth.isSpeaking, !self.loudPending else { return }
        self.ownSession = false
        self.duckLogged = false
        self.player.stop()
        self.engine?.stop()
        DispatchQueue.global(qos: .utility).async {
          try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        }
      }
      giveBack = work
      DispatchQueue.main.asyncAfter(deadline: .now() + Self.holdDuck, execute: work)
    }
    DispatchQueue.main.async { self.channel?.invokeMethod("done", arguments: nil) }
  }

  // MARK: louder voice

  private func startEngine() -> Bool {
    if let engine, engine.isRunning { return true }
    let engine = self.engine ?? AVAudioEngine()
    if self.engine == nil {
      let boost = AVAudioUnitEQ(numberOfBands: 0)
      boost.globalGain = Self.boostDb
      let limiter = AVAudioUnitEffect(
        audioComponentDescription: AudioComponentDescription(
          componentType: kAudioUnitType_Effect, componentSubType: kAudioUnitSubType_PeakLimiter,
          componentManufacturer: kAudioUnitManufacturer_Apple, componentFlags: 0, componentFlagsMask: 0))
      let mono = AVAudioFormat(standardFormatWithSampleRate: 22_050, channels: 1)!
      engine.attach(player)
      engine.attach(boost)
      engine.attach(limiter)
      engine.connect(player, to: boost, format: mono)
      engine.connect(boost, to: limiter, format: mono)
      engine.connect(limiter, to: engine.mainMixerNode, format: mono)
      playerFormat = mono
      self.engine = engine
      NotificationCenter.default.addObserver(
        self, selector: #selector(engineChanged), name: .AVAudioEngineConfigurationChange, object: engine)
    }
    do {
      try engine.start()
      return true
    } catch {
      loudFailed = true
      PhoneLog.write("read aloud: louder voice not available (\((error as NSError).code)), plain voice")
      return false
    }
  }

  /// Draws the line into buffers and plays them through the +9 dB chain. If no sound comes within 2 s (some
  /// voices give nothing to write()), the line is read the plain way instead and the plain way stays.
  private func speakLoud(_ line: AVSpeechUtterance) {
    lineId += 1
    let id = lineId
    loudPending = true
    loudLines.append(line)
    if loudLines.count > 20 { loudLines.removeFirst(loudLines.count - 20) }
    var got = false
    var ended = false
    DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
      guard let self, id == self.lineId, !got else { return }
      self.loudFailed = true
      self.lineId += 1
      self.loudPending = false  // the plain line sends "done" itself
      self.synth.stopSpeaking(at: .immediate)
      PhoneLog.write("read aloud: the voice gave no sound to draw, plain voice from now on")
      let plain = AVSpeechUtterance(string: line.speechString)
      if line === self.logged { self.logged = plain }
      self.synth.speak(plain)
    }
    synth.write(line) { [weak self] buffer in
      guard let self else { return }
      DispatchQueue.main.async {
        guard id == self.lineId, !ended, let pcm = buffer as? AVAudioPCMBuffer else { return }
        if pcm.frameLength == 0 {
          // the last piece: done once everything before it has played
          ended = true
          if !got { return self.loudDone() }
          let silence = AVAudioPCMBuffer(pcmFormat: self.playerFormat!, frameCapacity: 1)!
          silence.frameLength = 1
          self.player.scheduleBuffer(silence, completionCallbackType: .dataPlayedBack) { _ in
            DispatchQueue.main.async {
              guard id == self.lineId else { return }  // stopped: stopAll already said done
              if line === self.logged {
                PhoneLog.write("read aloud: the voice finished (louder)")
                self.logged = nil
              }
              self.loudDone()
            }
          }
          return
        }
        guard let out = self.toPlayer(pcm) else { return }
        if !got {
          got = true
          if line === self.logged { PhoneLog.write("read aloud: the voice started (+\(Int(Self.boostDb)) dB)") }
        }
        self.player.scheduleBuffer(out, completionHandler: nil)
        if !self.player.isPlaying { self.player.play() }
      }
    }
  }

  /// The synth's buffers (often 16-bit, any rate) as the player's 22.05 kHz mono float.
  private func toPlayer(_ pcm: AVAudioPCMBuffer) -> AVAudioPCMBuffer? {
    guard let to = playerFormat else { return nil }
    if pcm.format == to { return pcm }
    if converterFrom != pcm.format {
      converter = AVAudioConverter(from: pcm.format, to: to)
      converterFrom = pcm.format
    }
    guard let converter,
      let out = AVAudioPCMBuffer(
        pcmFormat: to, frameCapacity: AVAudioFrameCount(Double(pcm.frameLength) * to.sampleRate / pcm.format.sampleRate) + 64)
    else { return nil }
    var given = false
    var error: NSError?
    converter.convert(to: out, error: &error) { _, status in
      if given {
        status.pointee = .noDataNow
        return nil
      }
      given = true
      status.pointee = .haveData
      return pcm
    }
    return error == nil && out.frameLength > 0 ? out : nil
  }

  func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didStart utterance: AVSpeechUtterance) {
    if isLoud(utterance) { return }
    if utterance === logged {
      started = true
      PhoneLog.write("read aloud: the voice started")
    }
  }
  func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
    if isLoud(utterance) {
      forgetLoud(utterance)
      return
    }
    if utterance === logged {
      PhoneLog.write(started ? "read aloud: the voice finished" : "read aloud: the line ended without ever playing")
      logged = nil
    }
    done()
  }
  func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
    if isLoud(utterance) {
      forgetLoud(utterance)
      return
    }
    if utterance === logged {
      PhoneLog.write("read aloud: the voice stopped")
      logged = nil
    }
    done()
  }
}

/// Channel "sprigcast/signIn":
///   pageOpen -> Bool: a sign-in page (Safari view) is still up inside the app. iOS doesn't tell Dart when the
///               streamer closes it with Done, so Kick's sign-in kept waiting with its button grey (user 2026-12-23).
///               "resumed" alone can't tell: it also comes after locking the phone with the page still up.
enum SignInChannel {
  static func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/signIn", binaryMessenger: messenger)
    channel.setMethodCallHandler { call, result in
      guard call.method == "pageOpen" else { return result(FlutterMethodNotImplemented) }
      result(pageOpen())
    }
  }

  private static func pageOpen() -> Bool {
    let windows = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap { $0.windows }
    return windows.contains { window in
      var shown = window.rootViewController?.presentedViewController
      while let page = shown {
        if page is SFSafariViewController { return !page.isBeingDismissed }
        shown = page.presentedViewController
      }
      return false
    }
  }
}

/// "install" -> {from: "appstore"|"testflight"|"xcode", version, build, appId, storeUrl, testflightUrl}: where this
/// copy came from, for the update check (user 2026-12-11). iOS apps can't update themselves: an App Store copy
/// checks itunes.apple.com/lookup?bundleId=... (Dart) and the pop-up's Update opens [storeUrl] (the App Store
/// page, Update button); a TestFlight copy is updated by the TestFlight app ([testflightUrl] opens it there).
/// Tells the Dart side which App Store country the phone uses ("USA", "GBR", ...), or nil when
/// unknown (simulator, no App Store account). Apple only allows an outside tip link on the
/// United States storefront (App Review Guidelines 3.1.1(a) / 3.1.3), so the Tip button uses this.
enum StorefrontChannel {
  static func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/storefront", binaryMessenger: messenger)
    channel.setMethodCallHandler { call, result in
      if call.method == "install" {
        result(install())
        return
      }
      guard call.method == "countryCode" else {
        result(FlutterMethodNotImplemented)
        return
      }
      Task {
        let code = await Storefront.current?.countryCode
        await MainActor.run { result(code) }
      }
    }
  }

  static let appId = "6845812958"

  static func install() -> [String: Any] {
    let info = Bundle.main.infoDictionary ?? [:]
    #if DEBUG
      let from = "xcode"
    #else
      // TestFlight copies carry a sandbox receipt; App Store copies a real one; a copy put on by Xcode has none
      let receipt = Bundle.main.appStoreReceiptURL
      // a copy put on from Xcode carries its provisioning profile (TestFlight/App Store copies don't), and its
      // receipt URL also reads "sandboxReceipt", so check the profile first
      let fromXcode = Bundle.main.path(forResource: "embedded", ofType: "mobileprovision") != nil
      let from =
        fromXcode ? "xcode"
        : receipt?.lastPathComponent == "sandboxReceipt" ? "testflight"
        : receipt.map { FileManager.default.fileExists(atPath: $0.path) } == true ? "appstore" : "xcode"
    #endif
    return [
      "from": from,
      "version": info["CFBundleShortVersionString"] as? String ?? "",
      "build": info["CFBundleVersion"] as? String ?? "",
      "appId": appId,
      "storeUrl": "itms-apps://apps.apple.com/app/id\(appId)",
      "testflightUrl": "itms-beta://beta.itunes.apple.com/v1/app/\(appId)",
    ]
  }
}

/// The direct screen stream (ScreenShare/Direct): the extension sends H.264 + AAC straight to SprigCast's engine,
/// with no WebRTC and no app in between. Channel "sprigcast/share":
///   setDirectLink {url, key, fingerprint, audio?} -> saves the leaf for the extension (call only after SprigCast's
///                 GET /phone/<code>/caps listed "mpegts-h264")
///   clearDirectLink -> back to the old way (frames handed to the app for WebRTC)
///   showPicker     -> opens iOS's Start Broadcast sheet with SprigCast picked
///   status         -> {sharing: Bool (iOS is capturing the screen now), state: "live"|"ended"|"", note: String,
///                      forget: Bool (SprigCast refused the link: 401, 404 or a new certificate; link again),
///                      cancelled: Bool (the Start Broadcast sheet was closed without starting; state "ended")}
///                     state/note come from the extension: why it ended, in words for the user
///   stop           -> asks the running broadcast to end (no-op if none)
///   and calls Dart's "event" {state: "level", note: "0.412"} about 10 times a second while a direct share sends
///   sound (the loudest sample of the last 0.1 s, for the meter)
///   pause {on}     -> Privacy Pause (direct share): SprigCast gets a dark "Screen paused" picture and silence
///   keyframe       -> SprigCast asked for a keyframe (phone.keyframe): passed to the extension
///   health {behindMs} -> SprigCast's lag (phone.health): passed to the extension, which steers its bitrate
enum ShareChannel {
  static let group = "group.com.slothbloom.sprigcastCompanion"
  static let key = "directScreenLink"  // must match DirectLink.defaultsKey in the extension
  private static var picker: RPSystemBroadcastPickerView?
  // iOS says nothing when the Start Broadcast sheet is closed without starting. While a share is being started,
  // each status check looks whether the sheet is still up; once it was seen and has been gone 3 s with no
  // broadcast (its countdown ends before it closes), the share counts as not started.
  private static var startingSince: Date?
  private static var sheetSeen = false
  private static var sheetGoneAt: Date?

  private static var levelChannel: FlutterMethodChannel?

  static func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/share", binaryMessenger: messenger)
    levelChannel = channel
    // the extension's sound level (about 10 a second while a direct share has sound) -> Dart "event" level
    CFNotificationCenterAddObserver(
      CFNotificationCenterGetDarwinNotifyCenter(), nil,
      { _, _, _, _, _ in
        let level = UserDefaults(suiteName: ShareChannel.group)?.float(forKey: "screenLevel") ?? 0
        DispatchQueue.main.async {
          ShareChannel.levelChannel?.invokeMethod(
            "event", arguments: ["state": "level", "note": String(format: "%.3f", level)])
        }
      }, "com.slothbloom.sprigcast.level" as CFString, nil, .deliverImmediately)
    channel.setMethodCallHandler { call, result in
      let defaults = UserDefaults(suiteName: group)
      switch call.method {
      case "setDirectLink":
        guard let args = call.arguments as? [String: Any], args["url"] is String, args["key"] is String,
          args["fingerprint"] is String
        else {
          result(FlutterError(code: "bad", message: "url, key and fingerprint are needed", details: nil))
          return
        }
        defaults?.set(args, forKey: key)
        // also as a file: the extension reads that first (defaults can reach it late)
        if let file = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)?
          .appendingPathComponent("direct-link.json"),
          let data = try? JSONSerialization.data(withJSONObject: args)
        {
          try? data.write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        }
        PhoneLog.write("direct screen stream on for \((args["url"] as? String).flatMap { URL(string: $0)?.host } ?? "?")")
        result(nil)
      case "clearDirectLink":
        defaults?.removeObject(forKey: key)
        if let file = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)?
          .appendingPathComponent("direct-link.json")
        {
          try? FileManager.default.removeItem(at: file)
        }
        result(nil)
      case "showPicker":
        // A finished share leaves {state: "ended"} behind; cleared here, or the app's first status check (before
        // Start Broadcast is tapped) reads it as this new share ending and stops watching.
        defaults?.removeObject(forKey: "screenShareState")
        defaults?.removeObject(forKey: "screenPaused")  // a new share starts unpaused
        startingSince = Date()
        sheetSeen = false
        sheetGoneAt = nil
        showPicker()
        result(nil)
      case "status":
        if UIScreen.main.isCaptured || defaults?.dictionary(forKey: "screenShareState") != nil {
          startingSince = nil
        } else if startingSince != nil, sheetClosedUnused() {
          startingSince = nil
          PhoneLog.write("the Start Broadcast sheet was closed without starting")
          defaults?.set(
            ["state": "ended", "note": "Screen sharing didn't start.", "cancelled": true,
             "at": Date().timeIntervalSince1970], forKey: "screenShareState")
        }
        let saved = defaults?.dictionary(forKey: "screenShareState") ?? [:]
        result([
          "sharing": UIScreen.main.isCaptured,
          "state": saved["state"] as? String ?? "",
          "note": saved["note"] as? String ?? "",
          // the share ended because SprigCast no longer knows the link (the extension already removed it)
          "forget": saved["forget"] as? Bool ?? false,
          // the Start Broadcast sheet was closed without starting: nothing to report as a failure
          "cancelled": saved["cancelled"] as? Bool ?? false,
        ])
      case "pause":
        // Privacy Pause for the direct screen share: the extension reads the flag on the notification
        defaults?.set(((call.arguments as? [String: Any])?["on"] as? Bool) ?? false, forKey: "screenPaused")
        CFNotificationCenterPostNotification(
          CFNotificationCenterGetDarwinNotifyCenter(),
          CFNotificationName("com.slothbloom.sprigcast.pause" as CFString), nil, nil, true)
        result(nil)
      case "keyframe":
        CFNotificationCenterPostNotification(
          CFNotificationCenterGetDarwinNotifyCenter(),
          CFNotificationName("com.slothbloom.sprigcast.keyframe" as CFString), nil, nil, true)
        result(nil)
      case "health":
        if let ms = (call.arguments as? [String: Any])?["behindMs"] as? Int {
          defaults?.set(ms, forKey: "directBehindMs")
          CFNotificationCenterPostNotification(
            CFNotificationCenterGetDarwinNotifyCenter(),
            CFNotificationName("com.slothbloom.sprigcast.health" as CFString), nil, nil, true)
        }
        result(nil)
      case "stop":
        CFNotificationCenterPostNotification(
          CFNotificationCenterGetDarwinNotifyCenter(),
          CFNotificationName("com.slothbloom.sprigcast.stopScreenShare" as CFString), nil, nil, true)
        result(nil)
      default:
        result(FlutterMethodNotImplemented)
      }
    }
  }

  /// True once the Start Broadcast sheet was seen up and has been gone for 3 s.
  private static func sheetClosedUnused() -> Bool {
    let window = UIApplication.shared.connectedScenes.compactMap({ ($0 as? UIWindowScene)?.keyWindow }).first
    if window?.rootViewController?.presentedViewController != nil {
      sheetSeen = true
      sheetGoneAt = nil
      return false
    }
    guard sheetSeen else { return false }  // not up yet (or never seen): don't guess
    let gone = sheetGoneAt ?? Date()
    sheetGoneAt = gone
    return Date().timeIntervalSince(gone) > 3
  }

  /// iOS has no call to start a broadcast; tapping the system picker's own button is the supported way.
  /// Go Live On Phone (PhoneLiveChannel): the same sheet, with the mic button so the streamer's voice can go along.
  static func openPicker(mic: Bool) { showPicker(mic: mic) }

  private static func showPicker(mic: Bool = false) {
    let view = picker ?? RPSystemBroadcastPickerView(frame: CGRect(x: 0, y: 0, width: 1, height: 1))
    view.preferredExtension = "com.slothbloom.sprigcastCompanion.ScreenShare"
    view.showsMicrophoneButton = mic
    view.alpha = 0.01
    if view.superview == nil,
      let window = UIApplication.shared.connectedScenes.compactMap({ ($0 as? UIWindowScene)?.keyWindow }).first
    {
      window.addSubview(view)
    }
    picker = view
    for case let button as UIButton in view.subviews {
      button.sendActions(for: .touchUpInside)
    }
  }
}

/// The iPhone's own log for screen sharing: the ScreenShare extension and the keep-awake below write
/// "screen-share.log" in the App Group folder (rolling, under 256 KB). Channel "sprigcast/logs":
///   read  -> the whole log as text ("" when there is none)
///   clear -> empties it
enum LogsChannel {
  private static var readBytes = 0

  private static func dropFront(_ count: Int, of url: URL) {
    let fd = open(url.path, O_RDWR)
    guard fd >= 0 else { return }
    defer { close(fd) }
    flock(fd, LOCK_EX)
    defer { flock(fd, LOCK_UN) }
    guard let data = try? Data(contentsOf: url) else { return }
    // If the extension trimmed the log since the read, the front no longer matches: keep everything (resending a
    // few lines beats losing them).
    guard count > 0, count <= data.count else { return }
    let rest = data.suffix(from: data.startIndex + count)
    ftruncate(fd, 0)
    lseek(fd, 0, SEEK_SET)
    _ = rest.withUnsafeBytes { Darwin.write(fd, $0.baseAddress, $0.count) }
  }

  static func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/logs", binaryMessenger: messenger)
    channel.setMethodCallHandler { call, result in
      guard let url = PhoneLog.url else {
        result("")
        return
      }
      switch call.method {
      case "read":
        let data = (try? Data(contentsOf: url)) ?? Data()
        readBytes = data.count
        result(String(decoding: data, as: UTF8.self))
      case "clear":
        // Drops only what the last "read" handed over. Lines the extension wrote after that read stay, so a send
        // (which reads, sends, then clears) never throws away a stream's newest lines.
        dropFront(readBytes, of: url)
        readBytes = 0
        result(nil)
      default:
        result(FlutterMethodNotImplemented)
      }
    }
  }
}

/// Adds the app's own lines to the shared screen-share log.
enum PhoneLog {
  static var url: URL? {
    FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: "group.com.slothbloom.sprigcastCompanion")?
      .appendingPathComponent("screen-share.log")
  }

  /// One for all lines: making a formatter costs far more than writing the line (it is safe from any thread).
  private static let stamp: DateFormatter = {
    let f = DateFormatter()
    f.locale = Locale(identifier: "en_US_POSIX")
    f.dateFormat = "yyyy-MM-dd HH:mm:ss.SSS"
    return f
  }()

  static func write(_ text: String) {
    guard let url else { return }
    let line = Data("\(stamp.string(from: Date())) app: \(text)\n".utf8)
    // Same rule as the extension's appendShared(): flock + O_APPEND, never replace the file.
    let fd = open(url.path, O_WRONLY | O_APPEND | O_CREAT, 0o644)
    guard fd >= 0 else { return }
    defer { close(fd) }
    flock(fd, LOCK_EX)
    _ = line.withUnsafeBytes { Darwin.write(fd, $0.baseAddress, $0.count) }
    flock(fd, LOCK_UN)
  }
}

