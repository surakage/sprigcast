// SprigCast Companion: the direct stream, screen (and its sound) straight from this extension to SprigCast.
//
// Used when the app saved a direct link (it does so only after SprigCast's /caps said "mpegts-h264"); otherwise
// the extension hands frames to the app as before (WebRTC). Here the app isn't in the path at all, so the
// share keeps going whatever the app does, and the phone's sound comes along.
import CoreMedia
import Foundation
import ImageIO
import Network

/// The leaf this phone shares to, saved by the app in the App Group (channel sprigcast/share).
struct DirectLink {
  static let defaultsKey = "directScreenLink"
  static let group = "group.com.slothbloom.sprigcastCompanion"
  let url: URL  // https://<PC>:<port>/phone/<code>
  let key: String
  let fingerprint: String  // sha256 of SprigCast's certificate, lowercase hex
  let audio: Bool
  let hevc: Bool  // the app saw "mpegts-hevc" in SprigCast's caps
  /// SprigCast reads the rotation track (Oak's "SPRG" PID): send pictures at the phone's own size with a
  /// rotation note instead of turning them here, so a turn never rebuilds the encoder.
  var rotation = false

  static let fileName = "direct-link.json"

  /// The app writes the link to a file in the App Group as well as to its defaults: the defaults reach another
  /// process late at times, and a share started right after linking used the old key (SprigCast reset it).
  static func load(group: String) -> DirectLink? {
    let file = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)?
      .appendingPathComponent(fileName)
    let fromFile = file.flatMap { try? Data(contentsOf: $0) }
      .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
    guard let saved = fromFile ?? UserDefaults(suiteName: group)?.dictionary(forKey: defaultsKey),
      let text = saved["url"] as? String, let url = URL(string: text), url.host != nil,
      let key = saved["key"] as? String, !key.isEmpty,
      let print = saved["fingerprint"] as? String, !print.isEmpty
    else { return nil }
    return DirectLink(url: url, key: key, fingerprint: print, audio: (saved["audio"] as? Bool) ?? true,
      hevc: (saved["video"] as? String) == "hevc", rotation: (saved["rotation"] as? Bool) ?? false)
  }

  /// SprigCast no longer knows this link (reset, phone forgotten, leaf deleted): remove both saved copies.
  static func forget(group: String) {
    if let file = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)?
      .appendingPathComponent(fileName)
    {
      try? FileManager.default.removeItem(at: file)
    }
    UserDefaults(suiteName: group)?.removeObject(forKey: defaultsKey)
  }
}

final class DirectStream {
  var onEnd: ((String, Bool) -> Void)?  // why, forget the link (see StreamUploader.onEnd)
  /// SprigCast isn't showing this leaf right now (true) / is again (false): see StreamUploader.onWaiting.
  var onWaiting: ((Bool) -> Void)?
  /// The connection dropped mid-share and is being tried again; [onWaiting] false follows when it's back.
  var onLost: (() -> Void)?
  static let lostNote = "Lost SprigCast. Trying again…"
  static let waitingNote = "SprigCast isn't showing this sprig right now. Waiting…"
  /// The sound's loudest sample (0...1) about 10 times a second, for the app's meter (0 while paused or silent).
  var onLevel: ((Float) -> Void)?
  private var meterTicks = 0

  private let video: VideoEncoder
  private let audio: AudioEncoder?
  private let upload: StreamUploader
  private let lock = NSLock()  // guards muxer + zero (video and sound call in from different threads)
  private var muxer: TSMuxer
  private var zero: Double?
  private var dropping = false
  private var lastVideo: Double = 0  // uptime of the last picture handed to the encoder
  private var lastTime: Double = 0  // its stream time
  private var idle: DispatchSourceTimer?
  private let work = DispatchQueue(label: "sprigcast.screenshare.direct", qos: .userInitiated)
  private var busyEncoding = false
  // counts for the log
  private var sentFrames = 0, skipped = 0, soundFrames = 0, bytes = 0
  private var summaryAt = ProcessInfo.processInfo.systemUptime
  // Step-down (on [work]): a hot phone or Low Power Mode sends 720p-ish, 30 fps, 40% less; past 35 MB the
  // extension sends 1280 long side for the rest of the share (iOS ends a broadcast past ~50 MB without a word).
  private let baseLongSide: CGFloat
  private let baseBitrate: Int
  private let memoryWatched: Bool
  private var steppedDown = false
  private var memoryShrunk = false
  private var checkedAt: Double = 0
  private var lastFrameTime: Double = 0
  // Privacy Pause (on [work]): SprigCast gets a dark picture with [pauseText] and silence; the share stays up
  private var paused = false
  private var muted = false  // (on [work]) the picture goes on, the sound goes as silence
  private let pauseText: String
  // rotation notes (link.rotation): each picture's quarter turns by its time, until packed (under [lock])
  private let rotates: Bool
  private var turns: [(time: Double, turns: UInt8)] = []  // in the order the pictures went to the encoder
  private var sentTurns: UInt8?
  private var turnSequence: UInt32 = 0
  // SprigCast's own word on how far behind it is (phone.health behindMs, via the app): bitrate scale 0.4...1
  private var healthScale = 1.0
  private var calmReports = 0
  // The phone left Wi-Fi (onto mobile data, or none) for 3 s: stop rather than send over mobile data or hang
  private let path = NWPathMonitor()
  private var offWifiSince: Double?

  /// kind "screen" (the broadcast extension, link re-read from the App Group before a retry) or "camera" (the
  /// app's own camera, DirectCamera.swift: [reload] is the app's to give, or none).
  init(link: DirectLink, kind: String = "screen", longSide: CGFloat = 1920, bitrate: Int = 6_000_000) {
    baseLongSide = longSide
    baseBitrate = bitrate
    memoryWatched = kind == "screen"
    rotates = link.rotation
    pauseText = kind == "camera" ? "Camera paused" : "Screen paused"
    video = VideoEncoder(longSide: longSide, bitrate: bitrate, hevc: link.hevc)
    upload = StreamUploader(link: link, kind: kind)
    audio = link.audio ? AudioEncoder() : nil
    var muxer = TSMuxer(hasAudio: link.audio)
    muxer.rotationTrack = link.rotation
    self.muxer = muxer
    video.onFrame = { [weak self] data, time, key in self?.packVideo(data, time: time, keyframe: key) }
    audio?.onFrame = { [weak self] data, time in self?.packAudio(data, time: time) }
    upload.onEnd = { [weak self] why, forget in self?.finish(why, forget: forget) }
    upload.onReconnect = { [weak self] in self?.video.keyframeNext() }
    upload.onWaiting = { [weak self] on in self?.onWaiting?(on) }
    upload.onLost = { [weak self] in self?.onLost?() }
    if kind == "screen" { upload.reload = { DirectLink.load(group: DirectLink.group) } }
  }

  func start() {
    ShareLog.write("direct stream: starting (H.264 + \(audio == nil ? "no sound" : "AAC sound") in MPEG-TS)")
    upload.start()
    path.pathUpdateHandler = { [weak self] p in
      guard let self else { return }
      let local = p.status == .satisfied && (p.usesInterfaceType(.wifi) || p.usesInterfaceType(.wiredEthernet))
      self.work.async {
        if local {
          if self.offWifiSince != nil { ShareLog.write("back on Wi-Fi") }
          self.offWifiSince = nil
        } else if self.offWifiSince == nil {
          ShareLog.write("the phone left Wi-Fi")
          self.offWifiSince = ProcessInfo.processInfo.systemUptime
        }
      }
    }
    path.start(queue: work)
    let timer = DispatchSource.makeTimerSource(queue: work)
    // every 50 ms: silence while iOS sends no sound; every 1 s of a still screen: the picture again
    timer.schedule(deadline: .now() + 0.05, repeating: 0.05, leeway: .milliseconds(10))
    timer.setEventHandler { [weak self] in
      guard let self else { return }
      self.audio?.keepGoing(
        now: CMClockGetTime(CMClockGetHostTimeClock()).seconds, begin: self.muted && self.lastVideo > 0)
      self.resendIfStill()
      self.checkLoad()
      self.reportLevel()
    }
    timer.resume()
    idle = timer
  }

  func stop() {
    idle?.cancel()
    idle = nil
    path.cancel()
    upload.stop()
    work.sync { video.close() }
  }

  /// A screen frame from ReplayKit (already rate-capped and turn-settled by the caller).
  /// Privacy Pause on or off. On: a dark "paused" picture at once (and every second after) plus silence; off:
  /// the last real picture again at once, then the live ones.
  func setPaused(_ on: Bool) {
    work.async { [weak self] in
      guard let self, self.paused != on else { return }
      self.paused = on
      self.video.hideReal = on
      ShareLog.write(on ? "privacy pause on" : "privacy pause off")
      self.video.keyframeNext()
      // on the pictures' own clock, as the still-screen resend does
      let uptime = ProcessInfo.processInfo.systemUptime
      let time = self.lastVideo > 0 ? self.lastTime + max(0.001, uptime - self.lastVideo) : self.lastTime
      if on {
        _ = self.video.cover(text: self.pauseText, turns: self.sentTurns ?? 0, time: time)
      } else {
        _ = self.video.repeatLast(time: time)
      }
      if self.lastVideo > 0 {
        self.lastVideo = uptime
        self.lastTime = time
      }
    }
  }

  /// The streamer's mic button: silence goes out until it's on again, the picture isn't touched.
  func setMuted(_ on: Bool) {
    work.async { [weak self] in
      guard let self, self.muted != on else { return }
      self.muted = on
      ShareLog.write(on ? "mic muted" : "mic on")
    }
  }

  func screen(_ pixels: CVPixelBuffer, orientation: CGImagePropertyOrientation, time: Double) {
    if paused { return }  // the cover is sent instead (setPaused, resendIfStill)
    // stepped down: 30 frames a second at most (the screen is capped there already; the camera may run 60)
    if steppedDown, time - lastFrameTime < 1.0 / 30 - 0.002 {
      skipped += 1
      return
    }
    if busyEncoding || upload.busy {
      skipped += 1
      if upload.busy { dropping = true }
      return
    }
    busyEncoding = true
    lastFrameTime = time
    work.async { [weak self] in
      guard let self else { return }
      defer { self.busyEncoding = false }
      if self.dropping {
        // frames were skipped: start again from a keyframe so SprigCast never shows a broken picture
        self.video.keyframeNext()
        self.dropping = false
      }
      if self.rotates {
        // the picture goes as the phone made it; the note says how to turn it upright
        self.lock.lock()
        self.turns.append((time, Self.quarterTurns(orientation)))
        if self.turns.count > 30 { self.turns.removeFirst(self.turns.count - 30) }  // frames the encoder dropped
        self.lock.unlock()
        _ = self.video.encode(pixels, orientation: .up, time: time)
      } else {
        _ = self.video.encode(pixels, orientation: orientation, time: time)
      }
      self.lastVideo = ProcessInfo.processInfo.systemUptime
      self.lastTime = time
    }
  }

  func sound(_ sample: CMSampleBuffer) {
    // paused or muted: nothing goes in, so the filler sends silence on the stream's clock
    work.async { [weak self] in
      guard let self, !self.paused, !self.muted else { return }
      self.audio?.encode(sample)
    }
  }

  private static let stillGap: TimeInterval = 1.0

  /// ReplayKit's tag (which way the phone is turned) as quarter turns clockwise that make the picture upright:
  /// .left needs one (see VideoEncoder.upright).
  static func quarterTurns(_ tag: CGImagePropertyOrientation) -> UInt8 {
    switch tag {
    case .left, .leftMirrored: return 1
    case .down, .downMirrored: return 2
    case .right, .rightMirrored: return 3
    default: return 0
    }
  }

  /// On [work], every other 50 ms tick: the meter's level since the last report.
  private func reportLevel() {
    guard let onLevel, let audio else { return }
    meterTicks += 1
    guard meterTicks % 2 == 0 else { return }
    let level = paused || muted ? 0 : audio.meter
    audio.meter = 0
    onLevel(level)
  }

  /// SprigCast asked for a keyframe (phone.keyframe: its player lost the picture or just opened).
  func keyframeNow() {
    work.async { [weak self] in
      self?.video.keyframeNext()
      ShareLog.write("keyframe asked for by SprigCast")
    }
  }

  /// SprigCast's reading of how far behind it is. Over 500 ms: 25% less bitrate (down to 40%); under 100 ms
  /// three times in a row: 10% back up.
  func health(behindMs: Int) {
    work.async { [weak self] in
      guard let self else { return }
      let before = self.healthScale
      if behindMs > 500 {
        self.calmReports = 0
        self.healthScale = max(0.4, self.healthScale * 0.75)
      } else if behindMs < 100 {
        self.calmReports += 1
        if self.calmReports >= 3 {
          self.calmReports = 0
          self.healthScale = min(1, self.healthScale + 0.1)
        }
      } else {
        self.calmReports = 0
      }
      guard self.healthScale != before else { return }
      ShareLog.write(String(format: "SprigCast %d ms behind: bitrate at %.0f%%", behindMs, self.healthScale * 100))
      self.checkedAt = 0  // apply now
      self.checkLoad()
    }
  }

  /// On [work], every 5 s: step down while the phone is hot or in Low Power Mode, back up when it's fine again.
  private func checkLoad() {
    let now = ProcessInfo.processInfo.systemUptime
    if let since = offWifiSince, now - since >= 3 {
      offWifiSince = nil
      upload.stop()
      // not on [work]: the caller's stop() waits on [work]
      DispatchQueue.main.async {
        self.finish(
          "Your phone left Wi-Fi, so sharing stopped. Join the same Wi-Fi as SprigCast and start again.",
          forget: false)
      }
      return
    }
    guard now - checkedAt >= 5 else { return }
    checkedAt = now
    let info = ProcessInfo.processInfo
    let hot = info.thermalState == .serious || info.thermalState == .critical
    let low = info.isLowPowerModeEnabled
    if memoryWatched, !memoryShrunk, Self.footprintMB() > 35 {
      memoryShrunk = true
      ShareLog.write(String(format: "memory at %.0f MB: sending 1280 long side from now on", Self.footprintMB()))
    }
    let step = hot || low
    if step != steppedDown {
      steppedDown = step
      ShareLog.write(
        step
          ? "stepping down (\(hot ? "phone hot" : "Low Power Mode")): 1280 long side, 30 fps, 40% less bitrate"
          : "phone fine again: back to full quality")
    }
    var side = baseLongSide
    var rate = baseBitrate
    if steppedDown {
      side = min(side, 1280)
      rate = rate * 6 / 10
    }
    if memoryShrunk { side = min(side, 1280) }
    rate = Int(Double(rate) * healthScale)
    video.setLimits(longSide: side, bitrate: rate)
  }

  private func resendIfStill() {
    let now = ProcessInfo.processInfo.systemUptime
    guard lastVideo > 0, now - lastVideo >= Self.stillGap, !upload.busy else { return }
    // a still screen: the same picture again keeps SprigCast's clock moving. 1 s is enough here: SprigCast's
    // engine holds the last picture and counts the phone as live for 5 s after any piece (and the sound filler
    // sends every 50 ms); the 0.5 s of the WebRTC path was for the leaf page, which cleared after 2 s.
    lastTime += now - lastVideo
    lastVideo = now
    if paused {
      _ = video.cover(text: pauseText, turns: sentTurns ?? 0, time: lastTime)
    } else {
      _ = video.repeatLast(time: lastTime)
    }
  }

  private func ticks(_ time: Double) -> UInt64? {
    if zero == nil { zero = time - 1 }  // start at 1 s so the clock (100 ms behind) never goes below 0
    guard let zero, time >= zero else { return nil }
    return UInt64((time - zero) * 90_000)
  }

  private func packVideo(_ data: Data, time: Double, keyframe: Bool) {
    lock.lock()
    guard let pts = ticks(time) else { return lock.unlock() }
    muxer.hevc = video.hevc
    var note: (quarterTurns: UInt8, sequence: UInt32)?
    if rotates {
      // the encoder hands the time back rounded to 90 kHz, so match by order: the newest entry at or before it
      var q = sentTurns ?? 0
      while let first = turns.first, first.time <= time + 0.001 {
        q = first.turns
        turns.removeFirst()
      }
      if keyframe || q != sentTurns {
        if q != sentTurns {
          turnSequence &+= 1
          ShareLog.write("rotation note: \(q) quarter turn(s) (sequence \(turnSequence))")
        }
        sentTurns = q
        note = (q, turnSequence)
      }
    }
    let packets = muxer.video(data, pts: pts, keyframe: keyframe, rotation: note)
    lock.unlock()
    upload.send(packets)
    sentFrames += 1
    bytes += packets.count
    summarize()
  }

  private func packAudio(_ data: Data, time: Double) {
    lock.lock()
    guard let pts = ticks(time) else { return lock.unlock() }
    let packets = muxer.audio(data, pts: pts, sampleRate: AudioEncoder.sampleRate, channels: AudioEncoder.channels)
    lock.unlock()
    upload.send(packets)
    soundFrames += 1
    bytes += packets.count
  }

  private func summarize() {
    let now = ProcessInfo.processInfo.systemUptime
    guard now - summaryAt >= 10 else { return }
    let span = now - summaryAt
    let peak = audio?.peak ?? 0
    audio?.peak = 0
    let level = peak > 0 ? String(format: "%.0f dBFS", 20 * log10(Double(peak))) : "silent"
    ShareLog.write(
      String(
        format: "direct stream: %.1f fps, %d frames skipped (Wi-Fi or encoder behind), %.0f kbps, %d sound frames, sound peak %@, memory %.0f MB",
        Double(sentFrames) / span, skipped, Double(bytes * 8) / span / 1000, soundFrames, level, Self.footprintMB()))
    sentFrames = 0; skipped = 0; soundFrames = 0; bytes = 0
    summaryAt = now
  }

  /// This extension's memory as iOS counts it against the broadcast limit (about 50 MB; past it iOS ends the
  /// share without a word).
  static func footprintMB() -> Double {
    var info = task_vm_info_data_t()
    var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
    let result = withUnsafeMutablePointer(to: &info) {
      $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
        task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count)
      }
    }
    return result == KERN_SUCCESS ? Double(info.phys_footprint) / 1_048_576 : -1
  }

  private func finish(_ why: String, forget: Bool) {
    idle?.cancel()
    idle = nil
    path.cancel()
    onEnd?(why, forget)
  }
}
