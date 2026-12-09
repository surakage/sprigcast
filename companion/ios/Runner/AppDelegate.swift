import AVFoundation
import Flutter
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

/// Keeps the app running in the background while the phone's screen is being broadcast.
///
/// The ScreenShare extension only hands frames to this app; the app is what sends them on to SprigCast. iOS
/// suspends an app a few seconds after the user leaves it, which froze the shared screen and dropped the link
/// until the user came back. While the screen is captured and the app is in the background, a silent, muted
/// sound loop (audio background mode, mixed with other apps' sound) keeps it awake. It stops the moment the
/// app comes back or the broadcast ends, so it costs nothing the rest of the time.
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
    if background && UIScreen.main.isCaptured { start() } else { stop() }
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
    } catch {
      player = nil
    }
  }

  private func stop() {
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
