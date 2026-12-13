import AVFoundation
import Flutter
import ReplayKit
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
    if let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "SprigCastLogs") {
      LogsChannel.register(messenger: registrar.messenger())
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
        self.prepareSession()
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
        self.synth.speak(line)
      case "stop":
        self.synth.stopSpeaking(at: .immediate)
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

  @objc private func routeChanged() {
    let on = Self.headphones()
    if !on { synth.stopSpeaking(at: .immediate) }
    guard on != lastOn else { return }
    lastOn = on
    DispatchQueue.main.async { self.channel?.invokeMethod("headphones", arguments: ["on": on]) }
  }

  /// The app's default sound session is "solo ambient", which the silent switch mutes (user 2026-12-12: "I did
  /// not hear any message read"). Reading uses "playback" (spoken audio, other sound ducked) unless Go Live's
  /// record session is up, which already plays to headphones. Also what lets a line finish with the app away.
  private func prepareSession() {
    let session = AVAudioSession.sharedInstance()
    if session.category == .playAndRecord { return }  // Go Live owns it
    do {
      if session.category != .playback || session.mode != .spokenAudio {
        try session.setCategory(.playback, mode: .spokenAudio, options: [.duckOthers, .interruptSpokenAudioAndMixWithOthers])
      }
      try session.setActive(true)
      ownSession = true
    } catch {
      PhoneLog.write("read aloud: sound session refused (\((error as NSError).code))")
    }
  }

  private func done() {
    // nothing left to read: give other apps their full sound back
    if ownSession, !synth.isSpeaking, AVAudioSession.sharedInstance().category != .playAndRecord {
      ownSession = false
      DispatchQueue.global(qos: .utility).async {
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
      }
    }
    DispatchQueue.main.async { self.channel?.invokeMethod("done", arguments: nil) }
  }

  func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didStart utterance: AVSpeechUtterance) {
    if utterance === logged {
      started = true
      PhoneLog.write("read aloud: the voice started")
    }
  }
  func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
    if utterance === logged {
      PhoneLog.write(started ? "read aloud: the voice finished" : "read aloud: the line ended without ever playing")
      logged = nil
    }
    done()
  }
  func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
    if utterance === logged {
      PhoneLog.write("read aloud: the voice stopped")
      logged = nil
    }
    done()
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

  static func write(_ text: String) {
    guard let url else { return }
    let stamp = DateFormatter()
    stamp.locale = Locale(identifier: "en_US_POSIX")
    stamp.dateFormat = "yyyy-MM-dd HH:mm:ss.SSS"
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

