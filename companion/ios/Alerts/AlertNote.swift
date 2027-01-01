// What an alert needs to be read on the phone, in the app and in the Alerts extension alike: the key and the words the
// app keeps in the Keychain, and opening the PC's sealed note (src/sprigcast/control/anywhere.py seal_alert).
//
// The note is base64url(12-byte nonce | ChaCha20-Poly1305 sealed {"k": kind, "d": details, "at": seconds}), with the key
// HKDF-SHA256(the link's secret, salt "sprigcast-away-v1", info "alert") and "SCA2alert" bound to it. Apple and the
// relay carry only the locked note. Just that one key is kept here, never the link's secret itself.
import CryptoKit
import Foundation

/// The key and the words, one Keychain item in the app group (so the extension reads it too). Readable once the phone
/// has been unlocked since it started, and never copied to another phone.
struct AlertKeep: Codable {
  var key: Data
  /// "frames" -> [title, line], written by the app in its own language. {0} takes the detail.
  var words: [String: [String]]

  private static let query: [String: Any] = [
    kSecClass as String: kSecClassGenericPassword,
    kSecAttrService as String: "sprigcast.alerts",
    kSecAttrAccount as String: "phone",
    kSecAttrAccessGroup as String: "group.com.slothbloom.sprigcastCompanion",
  ]

  static func read() -> (keep: AlertKeep?, status: OSStatus) {
    var found: CFTypeRef?
    let status = SecItemCopyMatching(
      query.merging([kSecReturnData as String: true]) { $1 } as CFDictionary, &found)
    return ((found as? Data).flatMap { try? JSONDecoder().decode(AlertKeep.self, from: $0) }, status)
  }

  func write() -> OSStatus {
    guard let data = try? JSONEncoder().encode(self) else { return errSecParam }
    let fresh: [String: Any] = [
      kSecValueData as String: data,
      kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
    ]
    let changed = SecItemUpdate(Self.query as CFDictionary, fresh as CFDictionary)
    guard changed == errSecItemNotFound else { return changed }
    return SecItemAdd(Self.query.merging(fresh) { $1 } as CFDictionary, nil)
  }

  static func forget() -> OSStatus { SecItemDelete(query as CFDictionary) }
}

struct AlertNote {
  var kind: String
  var details: [String: Any] = [:]
  var at: Double?

  static func key(from secret: Data) -> Data {
    HKDF<SHA256>.deriveKey(
      inputKeyMaterial: SymmetricKey(data: secret), salt: Data("sprigcast-away-v1".utf8), info: Data("alert".utf8),
      outputByteCount: 32
    ).withUnsafeBytes { Data($0) }
  }

  /// base64, either alphabet, with or without its padding.
  static func bytes(_ text: String) -> Data? {
    let plain = text.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
      .replacingOccurrences(of: "=", with: "")
    return Data(base64Encoded: plain + String(repeating: "=", count: (4 - plain.count % 4) % 4))
  }

  /// The PC's note, or nil when the key isn't this link's or a byte was changed.
  static func open(_ note: String, key: Data) -> AlertNote? {
    guard key.count == 32, let raw = bytes(note), raw.count > 28,
      let box = try? ChaChaPoly.SealedBox(combined: raw),
      let plain = try? ChaChaPoly.open(box, using: SymmetricKey(data: key), authenticating: Data("SCA2alert".utf8)),
      let body = try? JSONSerialization.jsonObject(with: plain) as? [String: Any], let kind = body["k"] as? String
    else { return nil }
    return AlertNote(
      kind: kind, details: body["d"] as? [String: Any] ?? [:], at: (body["at"] as? NSNumber)?.doubleValue)
  }

  /// Title and line. [words] are the app's; a kind it hasn't written yet falls back to English.
  func text(_ words: [String: [String]], now: Date = Date()) -> (title: String, line: String)? {
    func say(_ name: String) -> (title: String, line: String)? {
      guard let pair = words[name] ?? Self.english[name], let title = pair.first else { return nil }
      return (title, pair.count > 1 ? pair[1] : "")
    }
    func detail(_ name: String) -> String { details[name] as? String ?? "" }
    switch kind {
    case "frames": return say(detail("what") == "recording" ? "frames.recording" : "frames")
    case "recording":
      let why = detail("why")
      return say(why == "disk" || why == "error" ? "recording.\(why)" : "recording")
    case "platform":
      guard !detail("name").isEmpty, var out = say("platform.named") else { return say("platform") }
      out.title = out.title.replacingOccurrences(of: "{0}", with: detail("name"))
      let places = details["places"] as? [String] ?? []
      guard let last = places.last else { return (out.title, "") }
      let and = say("and")?.title ?? " and "
      let list = places.count == 1 ? last : places.dropLast().joined(separator: ", ") + and + last
      return (out.title, out.line.replacingOccurrences(of: "{0}", with: list))
    case "ends_soon":
      guard let sent = (details["minutes"] as? NSNumber)?.intValue else { return say("ends_soon") }
      // a late alert says the time left now, not when it was sent
      let late = at.map { max(0, Int((now.timeIntervalSince1970 - $0) / 60)) } ?? 0
      let left = max(1, sent - late)
      guard let out = say(left == 1 ? "ends_soon.one" : "ends_soon.many") else { return nil }
      return (out.title.replacingOccurrences(of: "{0}", with: "\(left)"), out.line)
    case "needs":
      guard let out = say("needs.\(detail("what"))") ?? say("needs") else { return nil }
      let (name, text) = (detail("name"), detail("text"))
      if text.isEmpty { return (out.title, name) }
      return (out.title, name.isEmpty ? "“\(text)”" : "\(name): “\(text)”")
    default: return say(kind)
    }
  }

  /// Only until the app has saved its own words once.
  static let english: [String: [String]] = [
    "pc_offline": ["Your PC Went Offline", "You were live."],
    "frames": ["Frames Dropping", "Viewers may see stutters."],
    "frames.recording": ["Frames Dropping", "Your recording is losing frames."],
    "platform": ["Platform Disconnected"],
    "platform.named": ["{0} Disconnected", "Still live on {0}."],
    "recording": ["Recording Stopped", "You didn't stop it."],
    "recording.disk": ["Recording Stopped", "The drive is almost full."],
    "recording.error": ["Recording Stopped", "Something went wrong."],
    "mic_away": ["Your Mic Is On", "You're still Away."],
    "ends_soon": ["Stream Ends Soon", "Break & End Guard is running."],
    "ends_soon.one": ["Stream Ends in 1 Minute", "Break & End Guard is running."],
    "ends_soon.many": ["Stream Ends in {0} Minutes", "Break & End Guard is running."],
    "needs": ["Needs You"],
    "needs.request": ["Viewer Request"],
    "needs.meme": ["Meme"],
    "needs.snap": ["Meme"],
    "needs.drawing": ["Drawing"],
    "needs.bingo": ["Critter Bingo"],
    "allow": ["Allow"],
    "skip": ["Skip"],
    "and": [" and "],
  ]
}
