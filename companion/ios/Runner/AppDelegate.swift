import Flutter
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
