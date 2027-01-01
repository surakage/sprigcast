// SprigCast Companion: alerts from the PC while the app is closed (Apple's push service, through the away relay).
//
// Channel "sprigcast/alerts":
//   status -> {allowed: "yes"|"no"|"ask"}
//   register -> {allowed, token: hex or nil, sandbox: Bool}   asks the first time. The token goes to the room
//   keep {secret: base64url (32 bytes) or nil to keep the key, words: {name: [title, line]}} -> Bool   what the Alerts
//         extension needs to write an alert; only the "alert" key made from the secret is kept
//   forget -> nil     the key, the words, the token and the alerts on show go
//   settings -> nil   the phone's notification settings for SprigCast
//   ready -> nil      Dart listens now: a press that started the app is sent
// Dart gets "token" {token, sandbox} when Apple changes it, and "press" {kind, action: open|allow|skip, id}.
//
// Allow and Skip work only on an unlocked phone, and open the app: it answers the PC through the link and shows what
// came of it. (Answering in the background could fail with nobody told.)
import Flutter
import UIKit
import UserNotifications

final class AlertsChannel: NSObject, UNUserNotificationCenterDelegate {
  static let shared = AlertsChannel()
  private let center = UNUserNotificationCenter.current()
  private var channel: FlutterMethodChannel?
  private var token: String?
  private var asking: [(String?) -> Void] = []
  private var ready = false
  private var waiting: [String: String]?
  private var lastPress = ""

  /// Before the app has finished starting, or iOS doesn't hand over the press that started it.
  func start() { center.delegate = self }

  func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/alerts", binaryMessenger: messenger)
    self.channel = channel
    ready = false
    channel.setMethodCallHandler { [weak self] call, result in
      guard let self else { return result(nil) }
      let args = call.arguments as? [String: Any] ?? [:]
      switch call.method {
      case "status":
        self.allowed { result(["allowed": $0]) }
      case "register":
        self.ask(result)
      case "keep":
        result(self.keep(args))
      case "forget":
        let status = AlertKeep.forget()
        self.token = nil
        UIApplication.shared.unregisterForRemoteNotifications()
        self.center.removeAllDeliveredNotifications()
        if status == errSecSuccess { PhoneLog.write("alerts: this phone's key and address are gone") }
        if status != errSecSuccess && status != errSecItemNotFound {
          PhoneLog.write("alerts: the key didn't go (\(status))")
        }
        result(nil)
      case "settings":
        var page = UIApplication.openSettingsURLString
        if #available(iOS 16.0, *) { page = UIApplication.openNotificationSettingsURLString }
        if let url = URL(string: page) { UIApplication.shared.open(url) }
        result(nil)
      case "demo":
        let c = UNMutableNotificationContent(); c.title = "SprigCast alert"; c.userInfo = args["info"] as? [String: Any] ?? [:]
        let svc = NotificationService()
        svc.didReceive(UNNotificationRequest(identifier: "x", content: c, trigger: nil)) { out in
          self.center.add(UNNotificationRequest(identifier: UUID().uuidString, content: out,
            trigger: UNTimeIntervalNotificationTrigger(timeInterval: args["after"] as! Double, repeats: false)))
        }
        result(nil)
      case "ready":
        self.ready = true
        result(nil)
        if let press = self.waiting { self.send(press) }
      default:
        result(FlutterMethodNotImplemented)
      }
    }
  }

  // The address -------------------------------------------------------------------------------------------------

  private func allowed(_ then: @escaping (String) -> Void) {
    center.getNotificationSettings { now in
      let word: String
      switch now.authorizationStatus {
      case .notDetermined: word = "ask"
      case .denied: word = "no"
      default: word = "yes"
      }
      DispatchQueue.main.async { then(word) }
    }
  }

  private func ask(_ result: @escaping FlutterResult) {
    center.requestAuthorization(options: [.alert, .sound]) { on, error in
      DispatchQueue.main.async {
        guard on else {
          PhoneLog.write("alerts: notifications are off for SprigCast\(error.map { " (\(Self.code($0)))" } ?? "")")
          return result(["allowed": "no", "token": nil, "sandbox": Self.sandbox])
        }
        self.asking.append { result(["allowed": "yes", "token": $0, "sandbox": Self.sandbox]) }
        guard self.asking.count == 1 else { return }
        UIApplication.shared.registerForRemoteNotifications()
        // with no internet iOS answers neither way: don't keep the page waiting (the token is sent when it comes)
        DispatchQueue.main.asyncAfter(deadline: .now() + 15) { self.answer(self.token) }
      }
    }
  }

  private func answer(_ token: String?) {
    let all = asking
    asking = []
    all.forEach { $0(token) }
  }

  func came(_ data: Data) {
    let fresh = data.map { String(format: "%02x", $0) }.joined()
    let changed = fresh != token
    token = fresh
    if changed { PhoneLog.write("alerts: Apple gave this phone an address (\(Self.sandbox ? "sandbox" : "production"))") }
    if asking.isEmpty {
      if changed { channel?.invokeMethod("token", arguments: ["token": fresh, "sandbox": Self.sandbox]) }
    } else {
      answer(fresh)
    }
  }

  func failed(_ error: Error) {
    PhoneLog.write("alerts: Apple gave no address (\(Self.code(error)))")
    answer(nil)
  }

  private static func code(_ error: Error) -> String { "\((error as NSError).domain) \((error as NSError).code)" }

  /// Which of Apple's two push services knows this phone: an install from Xcode carries a profile that says
  /// "development"; TestFlight's says "production", and the App Store's app has no profile.
  static let sandbox: Bool = {
    #if targetEnvironment(simulator)
      return true
    #else
      guard let path = Bundle.main.path(forResource: "embedded", ofType: "mobileprovision"),
        let data = FileManager.default.contents(atPath: path),
        let from = data.range(of: Data("<?xml".utf8)), let to = data.range(of: Data("</plist>".utf8)),
        from.lowerBound < to.upperBound,
        let profile = try? PropertyListSerialization.propertyList(
          from: data.subdata(in: from.lowerBound..<to.upperBound), options: [], format: nil) as? [String: Any],
        let rights = profile["Entitlements"] as? [String: Any]
      else { return false }
      return rights["aps-environment"] as? String == "development"
    #endif
  }()

  // What the extension needs ------------------------------------------------------------------------------------

  private func keep(_ args: [String: Any]) -> Bool {
    let words = args["words"] as? [String: [String]] ?? [:]
    let secret = (args["secret"] as? String).flatMap { AlertNote.bytes($0) }
    let now = AlertKeep.read()
    guard let key = secret.flatMap({ $0.count == 32 ? AlertNote.key(from: $0) : nil }) ?? now.keep?.key else {
      PhoneLog.write("alerts: no key to keep (\(now.status))")
      return false
    }
    buttons(words)
    if let old = now.keep, old.key == key, old.words == words { return true }
    let status = AlertKeep(key: key, words: words).write()
    PhoneLog.write(status == errSecSuccess ? "alerts: key and words kept" : "alerts: key not kept (\(status))")
    return status == errSecSuccess
  }

  private func buttons(_ words: [String: [String]]) {
    func button(_ name: String) -> UNNotificationAction {
      UNNotificationAction(
        identifier: name, title: words[name]?.first ?? AlertNote.english[name]?.first ?? name,
        options: [.authenticationRequired, .foreground])
    }
    center.setNotificationCategories([
      UNNotificationCategory(
        identifier: "needs", actions: [button("allow"), button("skip")], intentIdentifiers: [], options: [])
    ])
  }

  // Presses -----------------------------------------------------------------------------------------------------

  func userNotificationCenter(
    _ center: UNUserNotificationCenter, willPresent notification: UNNotification,
    withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void
  ) {
    completionHandler([.banner, .list, .sound])
  }

  func userNotificationCenter(
    _ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
    withCompletionHandler completionHandler: @escaping () -> Void
  ) {
    pressed(response)
    completionHandler()
  }

  /// iOS can hand over the press that started the app twice (here and with the scene): it counts once.
  func pressed(_ response: UNNotificationResponse) {
    let action: String
    switch response.actionIdentifier {
    case "allow", "skip": action = response.actionIdentifier
    case UNNotificationDefaultActionIdentifier: action = "open"
    default: return
    }
    let once = "\(response.notification.request.identifier) \(response.notification.date) \(action)"
    guard once != lastPress else { return }
    lastPress = once
    let info = response.notification.request.content.userInfo
    let press = ["kind": info["k"] as? String ?? "", "action": action, "id": info["id"] as? String ?? ""]
    PhoneLog.write("alert: \(press["kind"] ?? "") pressed (\(action))")
    if ready { send(press) } else { waiting = press }
  }

  private func send(_ press: [String: String]) {
    waiting = nil
    channel?.invokeMethod("press", arguments: press)
  }
}
