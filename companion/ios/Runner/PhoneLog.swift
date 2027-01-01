import Foundation

/// Adds the app's own lines (and the Alerts extension's) to the shared screen-share log.
enum PhoneLog {
  static var url: URL? {
    FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: "group.com.slothbloom.sprigcastCompanion")?
      .appendingPathComponent("screen-share.log")
  }

  /// One for all lines: making a formatter costs far more than writing the line (it is safe from any thread).
  private static let stamp: DateFormatter = {
    let f = DateFormatter()
    f.locale = Locale(identifier: "en_US_POSIX")
    f.dateFormat = "yyyy-MM-dd HH:mm:ss.SSS"
    return f
  }()

  static func write(_ text: String) {
    guard let url else { return }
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
