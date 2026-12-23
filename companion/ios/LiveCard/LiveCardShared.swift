// SprigCast Companion: the lock screen card while live (phone app v2, "lock-v3"), shared by the app and the LiveCard
// widget extension. Dart sends every word on it, so it speaks the app's language.
import ActivityKit
import AppIntents
import Foundation

@available(iOS 16.2, *)
struct LiveCardAttributes: ActivityAttributes {
  struct ContentState: Codable, Hashable {
    /// "Live On 3 · Gaming"
    var title: String
    /// "142 watching · Signal good". Real readings only: hidden once they are old (the card's stale date).
    var line: String
    /// Shown instead of the timer, [title] and [line] once the card is old: iOS lets a sleeping app update nothing.
    var staleLine: String
    var muted: Bool
    var standBy: Bool
    var muteWord: String
    /// Empty: no Clip button (nothing here can make a clip).
    var clipWord: String
    var standByWord: String
  }
  var startedAt: Date
}

/// A press on the card. iOS runs it inside the app (LiveActivityIntent), waking or starting it in the background.
enum LiveCardPress {
  static var handler: ((String) -> Void)? {
    didSet {
      guard let handler else { return }
      // a Mute from minutes ago must not land when the app is opened much later; 20 s covers a slow start
      for press in waiting where Date().timeIntervalSince(press.at) < 20 { handler(press.name) }
      waiting = []
    }
  }
  private static var waiting: [(name: String, at: Date)] = []  // pressed before the app's Dart side was up

  @MainActor static func send(_ name: String) {
    if let handler { handler(name) } else { waiting.append((name, Date())) }
  }
}

@available(iOS 17.0, *)
struct LiveCardMuteIntent: LiveActivityIntent {
  static var title: LocalizedStringResource = "Mute"
  static var isDiscoverable = false
  func perform() async throws -> some IntentResult {
    await LiveCardPress.send("mute")
    return .result()
  }
}

@available(iOS 17.0, *)
struct LiveCardClipIntent: LiveActivityIntent {
  static var title: LocalizedStringResource = "Clip"
  static var isDiscoverable = false
  func perform() async throws -> some IntentResult {
    await LiveCardPress.send("clip")
    return .result()
  }
}

@available(iOS 17.0, *)
struct LiveCardStandByIntent: LiveActivityIntent {
  static var title: LocalizedStringResource = "Stand By"
  static var isDiscoverable = false
  func perform() async throws -> some IntentResult {
    await LiveCardPress.send("standBy")
    return .result()
  }
}
