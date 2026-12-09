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

final class SampleHandler: RPBroadcastSampleHandler {
  private var socket: Int32 = -1
  private let queue = DispatchQueue(label: "sprigcast.screenshare.send", qos: .userInitiated)
  private let context = CIContext(options: [.cacheIntermediates: false])
  private let colorSpace = CGColorSpaceCreateDeviceRGB()
  private var busy = false
  private var last: TimeInterval = 0
  private var orientation: UInt32?
  private var turnedAt: TimeInterval = -1
  private var lastFrame: Data? // only touched on [queue]
  private var lastSent: TimeInterval = 0 // only touched on [queue]
  private var idle: DispatchSourceTimer?

  override func broadcastStarted(withSetupInfo setupInfo: [String: NSObject]?) {
    guard connect() else {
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
    idle?.cancel()
    idle = nil
    queue.sync { closeSocket() }
  }

  /// On [queue]: the screen hasn't changed for a while, so send the last frame again to keep the picture up.
  private func resendIfIdle() {
    guard socket >= 0, let frame = lastFrame,
      ProcessInfo.processInfo.systemUptime - lastSent >= idleGap
    else { return }
    deliver(frame)
  }

  /// On [queue]: write one frame, or end the broadcast if the app stopped listening.
  private func deliver(_ frame: Data) {
    if send(frame) {
      lastSent = ProcessInfo.processInfo.systemUptime
    } else {
      idle?.cancel()
      closeSocket()
      lastFrame = nil
      finish("SprigCast stopped receiving your screen.")
    }
  }

  override func processSampleBuffer(_ sampleBuffer: CMSampleBuffer, with sampleBufferType: RPSampleBufferType) {
    guard sampleBufferType == .video, socket >= 0 else { return }
    let now = ProcessInfo.processInfo.systemUptime
    guard now - last >= minGap, !busy, let pixels = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
    // While iOS animates a turn, its frames are half-turned and the side they're on flips mid-way. Keep showing
    // the last upright picture (the idle resend) until the turn has settled, then send the new way up.
    let orientation = Self.orientation(of: sampleBuffer)
    if let before = self.orientation, before != orientation { turnedAt = now }
    self.orientation = orientation
    if now - turnedAt < turnSettle { return }
    last = now
    busy = true
    queue.async { [weak self] in
      guard let self else { return }
      defer { self.busy = false }
      guard self.socket >= 0, let frame = self.frame(from: pixels, orientation: orientation) else { return }
      self.lastFrame = frame
      self.deliver(frame)
    }
  }

  // MARK: Frames

  /// One message in the format flutter_webrtc's FlutterSocketConnectionFrameReader reads: HTTP-style headers
  /// (Content-Length, Buffer-Width, Buffer-Height, Buffer-Orientation) followed by the JPEG bytes.
  private func frame(from pixels: CVPixelBuffer, orientation: UInt32) -> Data? {
    var image = CIImage(cvPixelBuffer: pixels)
    let size = image.extent.size
    let scale = min(1, longSide / max(size.width, size.height))
    if scale < 1 { image = image.transformed(by: CGAffineTransform(scaleX: scale, y: scale)) }
    let width = Int(image.extent.width.rounded())
    let height = Int(image.extent.height.rounded())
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

  private func finish(_ why: String) {
    finishBroadcastWithError(
      NSError(domain: "SprigCast", code: 1, userInfo: [NSLocalizedFailureReasonErrorKey: why]))
  }
}
