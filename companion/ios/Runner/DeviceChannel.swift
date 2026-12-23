// SprigCast Companion: what this device is, and where an iPhone Duo folds.
//
// Channel "sprigcast/device":
//   isPad -> Bool   for the words ("This iPad"): an open iPhone Duo is as wide as a small iPad, so size can't tell
//   fold  -> {x, y, width, height, active: Bool} in points, or nil when this window has no fold in it. active: the
//            phone is partly closed, so nothing to tap or read belongs inside the frame. Not active: it lies flat.
//   battery {on: Bool} -> nil. While on, Dart gets "battery" {pct, charging} now and at each change (the PC shows it).
// Dart gets "fold" with the same value whenever it changes, once it has asked for it.
//
// The fold needs iOS 27.1 and a build made with Xcode 27.1 or newer; an older Xcode builds this file without it.
import Flutter
import UIKit

enum DeviceChannel {
  private static var watcher: FoldWatcher?
  private static var battery: [NSObjectProtocol] = []

  static func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/device", binaryMessenger: messenger)
    channel.setMethodCallHandler { call, result in
      switch call.method {
      case "isPad":
        result(UIDevice.current.userInterfaceIdiom == .pad)
      case "fold":
        result(watch { channel.invokeMethod("fold", arguments: $0) })
      case "battery":
        let on = (call.arguments as? [String: Any])?["on"] as? Bool == true
        watchBattery(on) { channel.invokeMethod("battery", arguments: $0) }
        result(nil)
      default:
        result(FlutterMethodNotImplemented)
      }
    }
  }

  /// iOS tells of each change itself, so nothing is asked on a timer.
  private static func watchBattery(_ on: Bool, _ changed: @escaping ([String: Any]) -> Void) {
    let center = NotificationCenter.default
    battery.forEach(center.removeObserver)
    battery = []
    let device = UIDevice.current
    guard on else { return }
    device.isBatteryMonitoringEnabled = true  // left on after: Go Live's own stats read the level too
    let tell = {
      guard device.batteryLevel >= 0 else { return }  // unknown (a simulator)
      let charging = device.batteryState == .charging || device.batteryState == .full
      changed(["pct": Int((device.batteryLevel * 100).rounded()), "charging": charging])
    }
    battery = [UIDevice.batteryLevelDidChangeNotification, UIDevice.batteryStateDidChangeNotification].map {
      center.addObserver(forName: $0, object: device, queue: .main) { _ in tell() }
    }
    tell()
  }

  /// Starts watching (once there is a window) and returns the fold as it is now.
  private static func watch(_ changed: @escaping ([String: Any]?) -> Void) -> [String: Any]? {
    if let watcher, watcher.window != nil { return watcher.now }
    let windows = UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.windows }.joined()
    guard let page = windows.compactMap({ $0.rootViewController as? FlutterViewController }).first?.view else {
      return nil
    }
    let view = FoldWatcher(frame: page.bounds)
    view.changed = changed
    view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
    page.insertSubview(view, at: 0)
    view.look()
    watcher = view
    return view.now
  }
}

/// An empty view as big as the app: UIKit lays it out again whenever the fold it read has changed.
private final class FoldWatcher: UIView {
  var changed: (([String: Any]?) -> Void)?
  private(set) var now: [String: Any]?

  override init(frame: CGRect) {
    super.init(frame: frame)
    isUserInteractionEnabled = false
    isAccessibilityElement = false
    backgroundColor = .clear
  }

  required init?(coder: NSCoder) { nil }

  override func layoutSubviews() {
    super.layoutSubviews()
    let before = now
    look()
    if !NSDictionary(dictionary: before ?? [:]).isEqual(to: now ?? [:]) { changed?(now) }
  }

  func look() {
    #if compiler(>=6.4)
      if #available(iOS 27.1, *) {
        now = reservedRegions(kind: .division, options: .includeInactive).first.map {
          [
            "x": Double($0.frame.minX), "y": Double($0.frame.minY), "width": Double($0.frame.width),
            "height": Double($0.frame.height), "active": $0.isActive,
          ]
        }
      }
    #endif
  }
}
