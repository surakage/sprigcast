// Writes each alert's title and line before iOS shows it, with the app closed: opens the PC's locked note with the key
// the app keeps in the Keychain, in the language the app speaks. An alert it can't open still says its kind (the relay
// sends that beside the note), so a wrong or missing key never costs the alert itself.
import UserNotifications

final class NotificationService: UNNotificationServiceExtension {
  private var done: ((UNNotificationContent) -> Void)?
  private var draft: UNMutableNotificationContent?

  override func didReceive(
    _ request: UNNotificationRequest, withContentHandler contentHandler: @escaping (UNNotificationContent) -> Void
  ) {
    done = contentHandler
    guard let content = request.content.mutableCopy() as? UNMutableNotificationContent else {
      return contentHandler(request.content)
    }
    draft = content
    let info = request.content.userInfo
    let (keep, status) = AlertKeep.read()
    let sent = info["k"] as? String ?? ""
    let sealed = info["n"] as? String
    let opened = sealed.flatMap { note in keep.flatMap { AlertNote.open(note, key: $0.key) } }
    let alert = opened ?? AlertNote(kind: sent)
    if let text = alert.text(keep?.words ?? [:]) {
      content.title = text.title
      content.body = text.line
    }
    content.sound = .default
    content.threadIdentifier = alert.kind
    var mine: [String: Any] = ["k": alert.kind]
    if opened != nil, alert.kind == "needs", let id = alert.details["id"] {
      mine["id"] = "\(id)"
      content.categoryIdentifier = "needs"
    }
    content.userInfo = mine
    let how =
      opened != nil || sealed == nil
      ? "opened" : keep == nil ? "kind only: no key on this phone (\(status))" : "kind only: the note didn't open"
    PhoneLog.write("alert: \(alert.kind.isEmpty ? "no kind" : alert.kind) came (\(how))")
    finish()
  }

  override func serviceExtensionTimeWillExpire() { finish() }

  private func finish() {
    if let draft { done?(draft) }
    done = nil
  }
}
