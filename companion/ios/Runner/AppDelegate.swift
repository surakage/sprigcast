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
    ScreenShareKeeper.shared.watch()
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
  }
}

/// Tells the Dart side which App Store country the phone uses ("USA", "GBR", ...), or nil when
/// unknown (simulator, no App Store account). Apple only allows an outside tip link on the
/// United States storefront (App Review Guidelines 3.1.1(a) / 3.1.3), so the Tip button uses this.
enum StorefrontChannel {
  static func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/storefront", binaryMessenger: messenger)
    channel.setMethodCallHandler { call, result in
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
  static func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/logs", binaryMessenger: messenger)
    channel.setMethodCallHandler { call, result in
      guard let url = PhoneLog.url else {
        result("")
        return
      }
      switch call.method {
      case "read":
        result((try? String(contentsOf: url, encoding: .utf8)) ?? "")
      case "clear":
        try? FileManager.default.removeItem(at: url)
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
    if let handle = try? FileHandle(forWritingTo: url) {
      handle.seekToEndOfFile()
      handle.write(line)
      try? handle.close()
    } else {
      try? line.write(to: url, options: .atomic)
    }
  }
}

/// Keeps the app running in the background while the phone's screen is being broadcast.
///
/// The ScreenShare extension only hands frames to this app; the app is what sends them on to SprigCast. iOS
/// suspends an app a few seconds after the user leaves it, which froze the shared screen and dropped the link
/// until the user came back. While the screen is captured and the app is in the background, a silent, muted
/// sound loop (audio background mode, mixed with other apps' sound) keeps it awake. It stops the moment the
/// app comes back or the broadcast ends, so it costs nothing the rest of the time.
///
/// Not for the direct share: there the extension sends straight to SprigCast and the app isn't in the path, so
/// iOS may suspend the app as usual (saves battery, and no background audio to explain to App Review).
final class ScreenShareKeeper {
  static let shared = ScreenShareKeeper()
  private var player: AVAudioPlayer?

  func watch() {
    let center = NotificationCenter.default
    center.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main) { _ in
      self.update(background: true)
    }
    center.addObserver(forName: UIApplication.willEnterForegroundNotification, object: nil, queue: .main) { _ in
      self.update(background: false)
    }
    center.addObserver(forName: UIScreen.capturedDidChangeNotification, object: nil, queue: .main) { _ in
      self.update(background: UIApplication.shared.applicationState == .background)
    }
  }

  private func update(background: Bool) {
    // a direct share or Go Live On Phone streams from the extension itself: the app needn't stay awake
    if background && UIScreen.main.isCaptured && !Self.directShare && !PhoneLiveBridge.running { start() } else { stop() }
  }

  /// The app saved a direct link (setDirectLink) for this share: the extension does the sending itself.
  private static var directShare: Bool {
    guard
      let file = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: ShareChannel.group)?
        .appendingPathComponent("direct-link.json")
    else { return false }
    return FileManager.default.fileExists(atPath: file.path)
  }

  private func start() {
    guard player == nil else { return }
    let session = AVAudioSession.sharedInstance()
    do {
      // flutter_webrtc may already hold the session for a call; only set it up when it is free
      if session.category != .playAndRecord {
        try session.setCategory(.playback, options: [.mixWithOthers])
      }
      try session.setActive(true)
      let silent = try AVAudioPlayer(data: Self.silence())
      silent.numberOfLoops = -1
      silent.volume = 0
      silent.play()
      player = silent
      PhoneLog.write("in the background while the screen is shared: staying awake")
    } catch {
      player = nil
      PhoneLog.write("couldn't stay awake in the background: \(error.localizedDescription)")
    }
  }

  private func stop() {
    if player != nil { PhoneLog.write("back in front or the share ended: no longer keeping awake") }
    player?.stop()
    player = nil
  }

  /// One second of 8 kHz mono 16-bit silence as a WAV file.
  private static func silence() -> Data {
    let rate: UInt32 = 8000
    let samples = Data(count: Int(rate) * 2)
    var wav = Data()
    func add<T>(_ value: T) { withUnsafeBytes(of: value) { wav.append(contentsOf: $0) } }
    wav.append(contentsOf: Array("RIFF".utf8)); add(UInt32(36 + samples.count).littleEndian)
    wav.append(contentsOf: Array("WAVEfmt ".utf8)); add(UInt32(16).littleEndian)
    add(UInt16(1).littleEndian); add(UInt16(1).littleEndian)
    add(rate.littleEndian); add((rate * 2).littleEndian)
    add(UInt16(2).littleEndian); add(UInt16(16).littleEndian)
    wav.append(contentsOf: Array("data".utf8)); add(UInt32(samples.count).littleEndian)
    wav.append(samples)
    return wav
  }
}
