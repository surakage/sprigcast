// SprigCast Companion: the lock screen card while live (a Live Activity, drawn by the LiveCard extension).
//
// Channel "sprigcast/liveCard":
//   supported -> {card: Bool, buttons: Bool}   card: iOS 16.2+ and not turned off in Settings; buttons: iOS 17+
//   show {title, line, staleLine, startedAt (ms since 1970), muted, standBy, muteWord, clipWord, standByWord,
//         staleAfter? (seconds, default 90)} -> Bool   starts the card, or changes the one that's up. The first
//         one must come while the app is on screen (iOS). Send it again on each change and at least once every
//         [staleAfter]: an older card says only [staleLine] (no timer, [title] or [line]). A button with no
//         word is left out.
//   end -> nil
// Dart gets "press" {name: mute|clip|standBy}: do it, then send "show" with the new state.
//
// The app can't tell the card anything while iOS has it asleep (a Screen stream runs in the extension), hence the
// stale words. A press wakes the app.
import ActivityKit
import Flutter
import UIKit

enum LiveCardChannel {
  static func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/liveCard", binaryMessenger: messenger)
    channel.setMethodCallHandler { call, result in
      let args = call.arguments as? [String: Any] ?? [:]
      guard #available(iOS 16.2, *) else {
        switch call.method {
        case "supported": return result(["card": false, "buttons": false])
        case "show": return result(false)
        case "end": return result(nil)
        default: return result(FlutterMethodNotImplemented)
        }
      }
      switch call.method {
      case "supported":
        var buttons = false
        if #available(iOS 17.0, *) { buttons = true }
        result(["card": ActivityAuthorizationInfo().areActivitiesEnabled, "buttons": buttons])
      case "show":
        LiveCard.show(args, result)
        // Dart is up and listening once it has shown a card: presses that started the app go to it now
        LiveCardPress.handler = { name in channel.invokeMethod("press", arguments: ["name": name]) }
      case "end":
        LiveCardPress.handler = nil
        LiveCard.end()
        result(nil)
      default:
        result(FlutterMethodNotImplemented)
      }
    }
    guard #available(iOS 16.2, *) else { return }
    // a card left by an app that iOS or the user closed while live: only a Screen stream lives on without the app
    if PhoneLiveBridge.liveScreen() == nil { LiveCard.end() }
    NotificationCenter.default.addObserver(
      forName: UIApplication.willTerminateNotification, object: nil, queue: .main
    ) { _ in
      guard PhoneLiveBridge.liveScreen() == nil else { return }
      let done = DispatchSemaphore(value: 0)
      Task.detached {
        for card in Activity<LiveCardAttributes>.activities { await card.end(nil, dismissalPolicy: .immediate) }
        done.signal()
      }
      _ = done.wait(timeout: .now() + 1)
    }
  }
}

@available(iOS 16.2, *)
private enum LiveCard {
  private static var last: Task<Void, Never>?  // one after another, or an older state could land last
  private static var going: Set<String> = []  // cards being taken down: they still read as active for a moment

  static func show(_ args: [String: Any], _ result: FlutterResult) {
    func word(_ key: String) -> String { args[key] as? String ?? "" }
    let state = LiveCardAttributes.ContentState(
      title: word("title"), line: word("line"), staleLine: word("staleLine"), muted: args["muted"] as? Bool ?? false,
      standBy: args["standBy"] as? Bool ?? false, muteWord: word("muteWord"), clipWord: word("clipWord"),
      standByWord: word("standByWord"))
    let staleAfter = (args["staleAfter"] as? NSNumber)?.doubleValue ?? 90
    let content = ActivityContent(state: state, staleDate: Date().addingTimeInterval(max(15, staleAfter)))
    let started = (args["startedAt"] as? NSNumber).map { Date(timeIntervalSince1970: $0.doubleValue / 1000) }
    let up = Activity<LiveCardAttributes>.activities.first {
      ($0.activityState == .active || $0.activityState == .stale) && !going.contains($0.id)
    }
    // a card can't change its start time: one from an earlier stream (the app was closed meanwhile) is replaced
    if let up, abs(up.attributes.startedAt.timeIntervalSince(started ?? up.attributes.startedAt)) < 60 {
      then { await up.update(content) }
      return result(true)
    }
    end()
    do {
      _ = try Activity.request(attributes: LiveCardAttributes(startedAt: started ?? Date()), content: content, pushType: nil)
      PhoneLog.write("live card on the lock screen")
      result(true)
    } catch {
      PhoneLog.write("no live card: \(error.localizedDescription)")
      result(false)
    }
  }

  static func end() {
    let cards = Activity<LiveCardAttributes>.activities
    going.formUnion(cards.map(\.id))
    then { for card in cards { await card.end(nil, dismissalPolicy: .immediate) } }
  }

  private static func then(_ work: @escaping () async -> Void) {
    let before = last
    last = Task {
      await before?.value
      await work()
    }
  }
}
