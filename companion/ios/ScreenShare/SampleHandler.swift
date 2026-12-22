// SprigCast Companion: Screen Share broadcast extension (iPhone only).
//
// iOS only lets a separate "broadcast upload extension" see the whole phone screen. When the user taps Start
// Broadcast, iOS runs this small process; it turns each screen frame into a JPEG and hands it to the companion
// app over a local Unix socket inside the shared App Group folder. The app (flutter_webrtc's broadcast capturer)
// listens on that socket and sends the picture on to SprigCast over Wi-Fi. Nothing here talks to the network.
//
// Kept light on purpose: extensions are killed above ~50 MB, so frames are scaled down (long side 1280 px),
// capped at 30 per second, and dropped while the previous one is still being written.
//
// Turning the phone: frames are held for half a second until iOS finishes its rotation animation.
//
// iOS only hands over a frame when the screen changes. A still screen would send nothing, and SprigCast would
// think the phone stopped and clear the picture, so the last frame is sent again twice a second while idle.
import CoreImage
import ReplayKit

private let appGroup = "group.com.slothbloom.sprigcastCompanion"
private let socketName = "rtc_SSFD" // must match flutter_webrtc's kRTCScreensharingSocketFD
private let longSide: CGFloat = 1280
private let minGap: TimeInterval = 1.0 / 30.0
private let idleGap: TimeInterval = 0.5 // resend the last frame this often while the screen stays still
private let turnSettle: TimeInterval = 0.5 // after the phone turns, wait this long for iOS's rotation to finish
private let directTurnSettle: TimeInterval = 0.3 // the same for the direct stream

/// A small rolling log in the App Group folder ("screen-share.log"), so the app can read it and send it to
/// SprigCast or a report (channel sprigcast/logs). Kept under 256 KB: the older half goes when it's full.
enum ShareLog {
  static let name = "screen-share.log"
  private static let limit = 256 * 1024
  private static let lock = NSLock()
  private static let stamp: DateFormatter = {
    let f = DateFormatter()
    f.locale = Locale(identifier: "en_US_POSIX")
    f.dateFormat = "yyyy-MM-dd HH:mm:ss.SSS"
    return f
  }()

  static func write(_ text: String) {
    guard let folder = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroup) else { return }
    let url = folder.appendingPathComponent(name)
    lock.lock()
    defer { lock.unlock() }
    let line = Data("\(stamp.string(from: Date())) screen share: \(text)\n".utf8)
    appendShared(line, to: url, limit: limit)
  }
}

/// Adds [line] to the end of a log the app and the extension both write. Both sides hold flock() on the
/// file while they write, and appends use O_APPEND, so neither side can replace the other's lines.
/// (Before, a failed FileHandle open fell back to an atomic write, which swapped the whole log for one
/// line: that's why only the last seconds of a stream were left.) Over [limit], the older half goes.
func appendShared(_ line: Data, to url: URL, limit: Int) {
  let fd = open(url.path, O_RDWR | O_APPEND | O_CREAT, 0o644)
  guard fd >= 0 else { return }
  defer { close(fd) }
  flock(fd, LOCK_EX)
  defer { flock(fd, LOCK_UN) }
  var info = stat()
  if fstat(fd, &info) == 0, Int(info.st_size) + line.count > limit {
    if var old = try? Data(contentsOf: url) {
      old = old.suffix(limit / 2)
      if let cut = old.firstIndex(of: 10) { old = old.suffix(from: old.index(after: cut)) }
      ftruncate(fd, 0)
      _ = old.withUnsafeBytes { Darwin.write(fd, $0.baseAddress, $0.count) }
    }
  }
  _ = line.withUnsafeBytes { Darwin.write(fd, $0.baseAddress, $0.count) }
}

final class SampleHandler: RPBroadcastSampleHandler {
  private var socket: Int32 = -1
  private let queue = DispatchQueue(label: "sprigcast.screenshare.send", qos: .userInitiated)
  private let context = CIContext(options: [.cacheIntermediates: false])
  private let colorSpace = CGColorSpaceCreateDeviceRGB()
  private var busy = false
  private var last: TimeInterval = 0
  private var orientation: UInt32?
  private var turnedAt: TimeInterval = -1
  private var memoryWatch: DispatchSourceMemoryPressure?
  private var lastFrame: Data? // only touched on [queue]
  private var lastSent: TimeInterval = 0 // only touched on [queue]
  private var idle: DispatchSourceTimer?
  // counts for the log, summed every 10 s (sent/resent only on [queue]; seen/skipped on ReplayKit's thread)
  private var seen = 0, skipped = 0, sent = 0, resent = 0, size = ""
  private var summaryAt: TimeInterval = 0
  private var direct: DirectStream?  // straight to SprigCast's engine (Direct/), when the app saved a direct link
  private var live: PhoneLiveStream?  // Go Live On Phone (Direct/PhoneLiveStream.swift), when the app saved a plan

  /// The app's Stop button posts this Darwin notification; the extension then ends the broadcast.
  static let stopName = "com.slothbloom.sprigcast.stopScreenShare" as CFString

  /// What the app's Screen tab shows (channel sprigcast/share "status"): "live" or "ended", and why.
  /// forget = SprigCast no longer knows the saved link: the app drops it and asks to link again.
  private func report(_ state: String, _ note: String = "", forget: Bool = false) {
    UserDefaults(suiteName: appGroup)?.set(
      ["state": state, "note": note, "forget": forget, "at": Date().timeIntervalSince1970],
      forKey: "screenShareState")
  }

  override func broadcastStarted(withSetupInfo setupInfo: [String: NSObject]?) {
    if let plan = PhoneLivePlan.take(group: appGroup) {
      return startLive(plan)
    }
    ShareLog.write("started")
    report("live")
    let center = CFNotificationCenterGetDarwinNotifyCenter()
    CFNotificationCenterAddObserver(
      center, Unmanaged.passUnretained(self).toOpaque(),
      { _, observer, _, _, _ in
        guard let observer else { return }
        let me = Unmanaged<SampleHandler>.fromOpaque(observer).takeUnretainedValue()
        ShareLog.write("stopped from the app")
        me.direct?.stop()
        me.report("ended", "Stopped from the SprigCast app.")
        me.finish("Stopped from the SprigCast app.")
      }, Self.stopName, nil, .deliverImmediately)
    CFNotificationCenterAddObserver(
      center, Unmanaged.passUnretained(self).toOpaque(),
      { _, observer, _, _, _ in
        guard let observer else { return }
        Unmanaged<SampleHandler>.fromOpaque(observer).takeUnretainedValue().direct?.keyframeNow()
      }, "com.slothbloom.sprigcast.keyframe" as CFString, nil, .deliverImmediately)
    CFNotificationCenterAddObserver(
      center, Unmanaged.passUnretained(self).toOpaque(),
      { _, observer, _, _, _ in
        guard let observer else { return }
        let on = UserDefaults(suiteName: appGroup)?.bool(forKey: "screenPaused") ?? false
        Unmanaged<SampleHandler>.fromOpaque(observer).takeUnretainedValue().direct?.setPaused(on)
      }, "com.slothbloom.sprigcast.pause" as CFString, nil, .deliverImmediately)
    CFNotificationCenterAddObserver(
      center, Unmanaged.passUnretained(self).toOpaque(),
      { _, observer, _, _, _ in
        guard let observer else { return }
        let ms = UserDefaults(suiteName: appGroup)?.integer(forKey: "directBehindMs") ?? 0
        Unmanaged<SampleHandler>.fromOpaque(observer).takeUnretainedValue().direct?.health(behindMs: ms)
      }, "com.slothbloom.sprigcast.health" as CFString, nil, .deliverImmediately)
    // iOS ends a broadcast that grows past its memory limit without calling broadcastFinished: log the warnings
    let pressure = DispatchSource.makeMemoryPressureSource(eventMask: [.warning, .critical], queue: .main)
    pressure.setEventHandler { [weak pressure] in
      let level = pressure?.data.contains(.critical) == true ? "critical" : "warning"
      ShareLog.write(String(format: "memory %@: %.0f MB in use", level, DirectStream.footprintMB()))
    }
    pressure.resume()
    memoryWatch = pressure
    if let link = DirectLink.load(group: appGroup) {
      let stream = DirectStream(link: link)
      stream.onEnd = { [weak self] why, forget in self?.finish(why, forget: forget) }
      stream.onWaiting = { [weak self] on in
        on ? self?.report("waiting", DirectStream.waitingNote) : self?.report("live")
      }
      stream.onLost = { [weak self] in self?.report("waiting", DirectStream.lostNote) }
      // the phone's sound level for the app's meter: App Group value + a Darwin note (the app passes it to Dart)
      stream.onLevel = { level in
        UserDefaults(suiteName: appGroup)?.set(level, forKey: "screenLevel")
        CFNotificationCenterPostNotification(
          CFNotificationCenterGetDarwinNotifyCenter(), CFNotificationName("com.slothbloom.sprigcast.level" as CFString),
          nil, nil, true)
      }
      direct = stream
      stream.start()
      return
    }
    guard connect() else {
      ShareLog.write("couldn't reach the app's socket (Screen tab not sharing?)")
      finish("Open SprigCast's Screen tab and tap Share My Screen first.")
      return
    }
    let timer = DispatchSource.makeTimerSource(queue: queue)
    timer.schedule(deadline: .now() + idleGap, repeating: idleGap, leeway: .milliseconds(100))
    timer.setEventHandler { [weak self] in self?.resendIfIdle() }
    timer.resume()
    idle = timer
  }

  override func broadcastFinished() {
    if let live {
      ShareLog.write("go live: finished by the user")
      self.live = nil
      endLive(live, why: "Screen sharing stopped, so the stream ended.")
      return
    }
    ShareLog.write("finished by the user")
    report("ended", "Stopped.")
    CFNotificationCenterRemoveEveryObserver(
      CFNotificationCenterGetDarwinNotifyCenter(), Unmanaged.passUnretained(self).toOpaque())
    direct?.stop()
    direct = nil
    idle?.cancel()
    idle = nil
    queue.sync { closeSocket() }
  }

  /// On [queue]: the screen hasn't changed for a while, so send the last frame again to keep the picture up.
  private func resendIfIdle() {
    guard socket >= 0, let frame = lastFrame,
      ProcessInfo.processInfo.systemUptime - lastSent >= idleGap
    else { return }
    resent += 1
    deliver(frame)
    summarize()
  }

  /// On [queue]: one line every 10 s with what went out, so lag and freezes can be read from the log.
  private func summarize() {
    let now = ProcessInfo.processInfo.systemUptime
    if summaryAt == 0 { summaryAt = now }
    guard now - summaryAt >= 10 else { return }
    let span = now - summaryAt
    ShareLog.write(
      String(
        format: "%.1f fps sent (%d new, %d repeats of a still screen), %d of %d frames skipped (busy or turning), %@",
        Double(sent + resent) / span, sent, resent, skipped, seen, size))
    seen = 0; skipped = 0; sent = 0; resent = 0
    summaryAt = now
  }

  /// On [queue]: write one frame, or end the broadcast if the app stopped listening.
  private func deliver(_ frame: Data) {
    if send(frame) {
      lastSent = ProcessInfo.processInfo.systemUptime
    } else {
      ShareLog.write("the app stopped reading (errno \(errno)); ending the broadcast")
      idle?.cancel()
      closeSocket()
      lastFrame = nil
      finish("SprigCast stopped receiving your screen.")
    }
  }

  override func processSampleBuffer(_ sampleBuffer: CMSampleBuffer, with sampleBufferType: RPSampleBufferType) {
    if let live {
      switch sampleBufferType {
      case .audioApp: live.sound(sampleBuffer)
      case .audioMic: live.mic(sampleBuffer)
      case .video:
        guard let pixels = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
        let now = ProcessInfo.processInfo.systemUptime
        let orientation = Self.orientation(of: sampleBuffer)
        if let before = self.orientation, before != orientation {
          turnedAt = now
          ShareLog.write("go live: the phone turned (orientation \(before) -> \(orientation))")
        }
        self.orientation = orientation
        if now - turnedAt < directTurnSettle { return }  // half-turned frames: the last picture is held
        live.picture(
          pixels, orientation: CGImagePropertyOrientation(rawValue: orientation) ?? .up,
          time: CMSampleBufferGetPresentationTimeStamp(sampleBuffer).seconds)
      @unknown default: break
      }
      return
    }
    if let direct, sampleBufferType == .audioApp {
      direct.sound(sampleBuffer)
      return
    }
    guard sampleBufferType == .video, socket >= 0 || direct != nil else { return }
    let now = ProcessInfo.processInfo.systemUptime
    seen += 1
    guard now - last >= minGap, !busy, let pixels = CMSampleBufferGetImageBuffer(sampleBuffer) else {
      skipped += 1
      return
    }
    // While iOS animates a turn, its frames are half-turned and the side they're on flips mid-way. Keep showing
    // the last upright picture (the idle resend) until the turn has settled, then send the new way up.
    let orientation = Self.orientation(of: sampleBuffer)
    if let before = self.orientation, before != orientation {
      turnedAt = now
      ShareLog.write("the phone turned (orientation \(before) -> \(orientation))")
    }
    self.orientation = orientation
    // the direct stream turns each frame upright itself and SprigCast refits on the first new-size frame, so a
    // shorter hold is enough there (iOS's rotation animation is about 0.3 s)
    if now - turnedAt < (direct != nil ? directTurnSettle : turnSettle) {
      skipped += 1
      return
    }
    last = now
    if let direct {
      let time = CMSampleBufferGetPresentationTimeStamp(sampleBuffer).seconds
      direct.screen(pixels, orientation: CGImagePropertyOrientation(rawValue: orientation) ?? .up, time: time)
      return
    }
    busy = true
    queue.async { [weak self] in
      guard let self else { return }
      defer { self.busy = false }
      guard self.socket >= 0, let frame = self.frame(from: pixels, orientation: orientation) else { return }
      self.lastFrame = frame
      self.sent += 1
      self.deliver(frame)
      self.summarize()
    }
  }

  // MARK: Go Live On Phone

  private func startLive(_ plan: PhoneLivePlan) {
    ShareLog.write("go live: started (screen)")
    PhoneLiveBridge.running = true
    let stream = PhoneLiveStream(plan: plan, kind: "screen")
    stream.onEvent = { [weak self] event in
      PhoneLiveBridge.post(event)
      if event["type"] as? String == "ended" {
        // every place turned the stream away: end the broadcast too
        DispatchQueue.main.async {
          guard let self, self.live === stream else { return }
          self.live = nil
          PhoneLiveBridge.running = false
          self.stopObserving()
          self.finishBroadcastWithError(
            NSError(domain: "SprigCast", code: 2, userInfo: [NSLocalizedFailureReasonErrorKey: event["why"] as? String ?? "Stopped."]))
        }
      }
    }
    // the mic meter on the app's live screen: App Group value + Darwin note (PhoneLiveChannel passes it to Dart)
    stream.onLevel = { level in
      UserDefaults(suiteName: PhoneLiveBridge.group)?.set(level, forKey: "goLiveMicLevel")
      CFNotificationCenterPostNotification(
        CFNotificationCenterGetDarwinNotifyCenter(), CFNotificationName("com.slothbloom.sprigcast.golive.level" as CFString),
        nil, nil, true)
    }
    live = stream
    let control = PhoneLiveBridge.control()
    if control["mute"] as? Bool == true { stream.setMuted(true) }
    if control["pause"] as? Bool == true { stream.setPaused(true) }
    if control["lock"] as? Bool == true {
      if let card = PhoneLiveBridge.lockCard() { stream.setLockCard(card) }
      stream.setLocked(true)
    }
    let center = CFNotificationCenterGetDarwinNotifyCenter()
    let me = Unmanaged.passUnretained(self).toOpaque()
    CFNotificationCenterAddObserver(
      center, me,
      { _, observer, _, _, _ in
        guard let observer else { return }
        let handler = Unmanaged<SampleHandler>.fromOpaque(observer).takeUnretainedValue()
        DispatchQueue.main.async {
          guard let live = handler.live else { return }
          ShareLog.write("go live: stopped from the app")
          handler.live = nil
          handler.endLive(live, why: "Stopped.")
          handler.finishBroadcastWithError(
            NSError(domain: "SprigCast", code: 1, userInfo: [NSLocalizedFailureReasonErrorKey: "Your stream ended."]))
        }
      }, PhoneLiveBridge.stopNote as CFString, nil, .deliverImmediately)
    CFNotificationCenterAddObserver(
      center, me,
      { _, observer, _, _, _ in
        guard let observer else { return }
        let handler = Unmanaged<SampleHandler>.fromOpaque(observer).takeUnretainedValue()
        let control = PhoneLiveBridge.control()
        handler.live?.setMuted(control["mute"] as? Bool ?? false)
        handler.live?.setPaused(control["pause"] as? Bool ?? false)
        let lock = control["lock"] as? Bool ?? false
        // the lock card is read only when a lock starts (Dart redraws it after each unlock)
        if lock, handler.live?.isLocked == false, let card = PhoneLiveBridge.lockCard() { handler.live?.setLockCard(card) }
        handler.live?.setLocked(lock)
      }, PhoneLiveBridge.controlNote as CFString, nil, .deliverImmediately)
    guard stream.start() else {
      live = nil
      PhoneLiveBridge.running = false
      PhoneLiveBridge.post(["type": "ended", "why": "None of the places has a usable server address."])
      stopObserving()
      finishBroadcastWithError(
        NSError(domain: "SprigCast", code: 2, userInfo: [NSLocalizedFailureReasonErrorKey: "No place to stream to."]))
      return
    }
  }

  /// The stream ends (user stopped the broadcast, or the app's Stop): Dart gets "ended" with the summary.
  private func endLive(_ stream: PhoneLiveStream, why: String) {
    var summary = stream.stop()
    summary["type"] = "ended"
    summary["why"] = why
    PhoneLiveBridge.post(summary)
    PhoneLiveBridge.running = false
    PhoneLiveBridge.clearControl()
    stopObserving()
  }

  private func stopObserving() {
    CFNotificationCenterRemoveEveryObserver(
      CFNotificationCenterGetDarwinNotifyCenter(), Unmanaged.passUnretained(self).toOpaque())
  }

  // MARK: Frames

  /// One message in the format flutter_webrtc's FlutterSocketConnectionFrameReader reads: HTTP-style headers
  /// (Content-Length, Buffer-Width, Buffer-Height, Buffer-Orientation) followed by the JPEG bytes.
  private func frame(from pixels: CVPixelBuffer, orientation: UInt32) -> Data? {
    var image = CIImage(cvPixelBuffer: pixels)
    let full = image.extent.size
    let scale = min(1, longSide / max(full.width, full.height))
    if scale < 1 { image = image.transformed(by: CGAffineTransform(scaleX: scale, y: scale)) }
    let width = Int(image.extent.width.rounded())
    let height = Int(image.extent.height.rounded())
    if size != "\(width)x\(height)" {
      size = "\(width)x\(height)"
      ShareLog.write("frames are \(size) (screen \(Int(full.width))x\(Int(full.height)))")
    }
    guard
      let jpeg = context.jpegRepresentation(
        of: image, colorSpace: colorSpace,
        options: [kCGImageDestinationLossyCompressionQuality as CIImageRepresentationOption: 0.7])
    else { return nil }
    let message = CFHTTPMessageCreateResponse(nil, 200, nil, kCFHTTPVersion1_1).takeRetainedValue()
    CFHTTPMessageSetHeaderFieldValue(message, "Content-Length" as CFString, "\(jpeg.count)" as CFString)
    CFHTTPMessageSetHeaderFieldValue(message, "Buffer-Width" as CFString, "\(width)" as CFString)
    CFHTTPMessageSetHeaderFieldValue(message, "Buffer-Height" as CFString, "\(height)" as CFString)
    CFHTTPMessageSetHeaderFieldValue(message, "Buffer-Orientation" as CFString, "\(orientation)" as CFString)
    CFHTTPMessageSetBody(message, jpeg as CFData)
    return CFHTTPMessageCopySerializedMessage(message)?.takeRetainedValue() as Data?
  }

  private static func orientation(of buffer: CMSampleBuffer) -> UInt32 {
    let value = CMGetAttachment(buffer, key: RPVideoSampleOrientationKey as CFString, attachmentModeOut: nil)
    return (value as? NSNumber)?.uint32Value ?? CGImagePropertyOrientation.up.rawValue
  }

  // MARK: Socket

  private func connect() -> Bool {
    guard
      let folder = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroup)
    else { return false }
    let path = folder.appendingPathComponent(socketName).path
    let fd = Darwin.socket(AF_UNIX, SOCK_STREAM, 0)
    guard fd >= 0 else { return false }
    var on: Int32 = 1
    setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &on, socklen_t(MemoryLayout<Int32>.size))
    var address = sockaddr_un()
    address.sun_family = sa_family_t(AF_UNIX)
    let bytes = Array(path.utf8)
    guard bytes.count < MemoryLayout.size(ofValue: address.sun_path) else {
      close(fd)
      return false
    }
    withUnsafeMutableBytes(of: &address.sun_path) { raw in
      raw.copyBytes(from: bytes)
      raw[bytes.count] = 0
    }
    let ok = withUnsafePointer(to: &address) {
      $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
        Darwin.connect(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size))
      }
    }
    guard ok == 0 else {
      close(fd)
      return false
    }
    socket = fd
    return true
  }

  private func send(_ data: Data) -> Bool {
    data.withUnsafeBytes { raw -> Bool in
      guard var at = raw.baseAddress else { return false }
      var left = raw.count
      while left > 0 {
        let wrote = write(socket, at, left)
        if wrote < 0 {
          if errno == EINTR { continue }
          return false
        }
        at += wrote
        left -= wrote
      }
      return true
    }
  }

  private func closeSocket() {
    if socket >= 0 { close(socket) }
    socket = -1
  }

  private func finish(_ why: String, forget: Bool = false) {
    if forget {
      // the next Start must not try the dead link again: the app links afresh (or falls back to WebRTC)
      ShareLog.write("SprigCast doesn't know this link any more; forgetting it")
      DirectLink.forget(group: appGroup)
    }
    report("ended", why, forget: forget)
    CFNotificationCenterRemoveEveryObserver(
      CFNotificationCenterGetDarwinNotifyCenter(), Unmanaged.passUnretained(self).toOpaque())
    finishBroadcastWithError(
      NSError(domain: "SprigCast", code: 1, userInfo: [NSLocalizedFailureReasonErrorKey: why]))
  }
}
