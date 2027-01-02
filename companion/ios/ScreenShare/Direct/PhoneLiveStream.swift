// SprigCast Companion: Go Live On Phone on iPhone. The phone streams by itself to up to 3 places (Twitch,
// YouTube, Kick or a custom server) with the streamer's own keys: no SprigCast PC, no relay server.
//
// One H.264 encode and one AAC encode, shared by every place (one RTMPPublisher each). The picture is always the
// size picked (e.g. 1280x720), whatever way the phone is held: it fills when the shapes match, else fits with
// dark bars, so a turn never changes the stream. Used by the app for Camera (PhoneLiveChannel.swift) and by the
// ScreenShare extension for Screen (SampleHandler.swift); iOS can't film the camera from the extension, so there
// is no Both on iPhone.
//
// Accurate words (project rule): "weak" and a lower quality only when a place really drops pictures; quality
// steps back up after 30 calm seconds. A hot phone steps down too, and says so.
import AVFoundation
import CoreImage
import CoreMedia
import Foundation
import Network
import UIKit

/// What Dart's "start" asked for. The Screen mode hands it to the extension through the App Group.
struct PhoneLivePlan {
  static let fileName = "phone-live.json"
  let width: Int
  let height: Int
  let fps: Int
  let kbps: Int
  let mic: Bool
  /// Long Stream (Briar PR 1883): step down earlier: at "warm" heat, and at 20% battery when not charging.
  let longStream: Bool
  let places: [(name: String, server: String, key: String)]
  let raw: [String: Any]

  init?(_ args: [String: Any]) {
    let list = (args["places"] as? [[String: Any]] ?? []).compactMap { p -> (String, String, String)? in
      guard let server = p["server"] as? String, let key = p["key"] as? String, !server.isEmpty, !key.isEmpty
      else { return nil }
      return ((p["name"] as? String) ?? "Place", server, key)
    }
    guard !list.isEmpty else { return nil }
    width = max(320, min(1920, (args["width"] as? Int) ?? 1280))
    height = max(320, min(1920, (args["height"] as? Int) ?? 720))
    fps = max(15, min(60, (args["fps"] as? Int) ?? 30))
    kbps = max(500, min(9000, (args["kbps"] as? Int) ?? 4500))
    mic = (args["mic"] as? Bool) ?? true
    longStream = (args["longStream"] as? Bool) ?? false
    places = Array(list.prefix(3))
    raw = args
  }

  static func file(group: String) -> URL? {
    FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)?.appendingPathComponent(fileName)
  }

  /// The app saves the plan for the extension (stream keys in it: only in the App Group, read once, then gone).
  func save(group: String) -> Bool {
    var out = raw
    out["at"] = Date().timeIntervalSince1970
    guard let url = Self.file(group: group), let data = try? JSONSerialization.data(withJSONObject: out) else {
      return false
    }
    return (try? data.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])) != nil
  }

  /// The extension takes the plan (and deletes the file). Older than 2 minutes = a leftover: ignored.
  static func take(group: String) -> PhoneLivePlan? {
    guard let url = file(group: group), let data = try? Data(contentsOf: url) else { return nil }
    try? FileManager.default.removeItem(at: url)
    guard let args = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
      let at = args["at"] as? Double, Date().timeIntervalSince1970 - at < 120
    else { return nil }
    return PhoneLivePlan(args)
  }

  static func clear(group: String) {
    if let url = file(group: group) { try? FileManager.default.removeItem(at: url) }
  }
}

final class PhoneLiveStream {
  /// Events for Dart: {type: "place"|"stats"|"stepdown"|"ended"|"level", ...} (shapes in companion/lib/golive/phone_live.dart).
  var onEvent: (([String: Any]) -> Void)?
  /// Screen: the mic level (0-1) about 10 times a second, for the live screen's meter.
  var onLevel: ((Float) -> Void)?

  let plan: PhoneLivePlan
  private let kind: String  // "camera" or "screen"
  private let video: VideoEncoder
  /// Camera: the picture as it goes out, for the phone's preview (see [VideoEncoder.onPreview]).
  var onPreview: ((CVPixelBuffer) -> Void)? {
    get { video.onPreview }
    set { video.onPreview = newValue }
  }
  private let audio = AudioEncoder()
  private var outs: [RTMPPublisher] = []
  private let net = DispatchQueue(label: "sprigcast.golive.net", qos: .userInitiated)
  private let work = DispatchQueue(label: "sprigcast.golive.work", qos: .userInitiated)
  private var timer: DispatchSourceTimer?
  private let lock = NSLock()  // zero, config, numbers read by stop()
  private var zero: Double?
  private var config: Data?
  private var muted = false
  private var userPaused = false  // the streamer's own pause (Stand By) or the leave-the-app pause
  /// Privacy Lock (Briar PR 1865): card or plain picture AND silence (mic and phone sound) until unlocked; only
  /// setLocked(false) ends it, a pause coming back never does. The stream stays connected.
  private var locked = false
  private var paused: Bool { userPaused || locked }
  /// Read off the work queue: a hint for when to load the lock card, not a gate.
  var isLocked: Bool { locked }
  private var ended = false
  // pictures (on [work] unless said)
  private var busyEncoding = false  // set on the caller's thread
  private var nextDue: Double = 0  // caller's thread: when the next picture is due (stream pace)
  private var lastVideo: Double = 0  // uptime of the last picture handed to the encoder
  private var lastTime: Double = 0  // its time
  // numbers (on [work]; summary under [lock])
  private let startedAt = Date()
  private var tick = 0
  private var kbps: Int
  private var lastSent = 0
  private var lastDropped = 0
  private var lastStep = ProcessInfo.processInfo.systemUptime
  private var calmSince = ProcessInfo.processInfo.systemUptime
  /// Calm seconds before a climb. A climb that fails inside a minute doubles it (30, 60, 120, 240); 5 steady minutes
  /// bring it back (Android S26 2026-12-13: climbs see-sawed 720p/360p every 15 s on mobile data).
  private var climbWait: Double = 30
  private var lastUp: Double = 0
  /// Last second the picture was paused (Stand By, away or Privacy Lock). A paused stream sends a still card at a few
  /// hundred kbps whatever the quality, so its calm proves nothing: climbs and the 5 steady minutes count live calm only
  /// (Briar's Android tester log 2026-12-21: the camera came back at a rung climbed while paused, into the same weak
  /// upload, and hit a dead zone).
  private var pausedAt: Double = 0
  private var hotStepped = false
  private var sumKbps = 0
  // what it all costs, for the 10 s log line (under [lock]): pictures in, and how many of them with a face filter
  private var came = 0
  private var withFace = 0
  private var cpuAt = ProcessInfo.processInfo.systemUptime  // on [work], with the processor time used by then
  private var cpuUsed = PhoneLiveStream.cpuSeconds()
  private var kbpsSamples = 0
  private var hottest = 0.0
  private var battery = -1  // read on main, used on [work]
  private var charging = false  // plugged in (charging or full), read with [battery]
  private var frames = 0
  /// Off: Twitch's player keeps the first size, so a mid-stream size change showed the wide picture squeezed into
  /// the tall box (user test 2026-12-10). The stream keeps the shape the phone had at the start; turns fit inside.
  static let followTurns = false
  private var metaShaped = true  // Screen used to take the phone's shape at the first picture; now a set shape
  /// The stream's shape (user 2026-12-11): always a wide box, for Camera and Screen. Whatever way the phone is held,
  /// the whole picture fits inside it (soft blurred sides around a tall one), never squeezed or cut. Told to the places before publishing, so every player sizes it right from the start.
  let size: CGSize

  init(plan: PhoneLivePlan, kind: String) {
    self.plan = plan
    self.kind = kind
    kbps = plan.kbps
    let long = max(plan.width, plan.height) & ~1, short = min(plan.width, plan.height) & ~1
    size = CGSize(width: long, height: short)  // always wide (user 2026-12-11 "yes do that too": Camera as well)
    video = VideoEncoder(
      longSide: CGFloat(long), bitrate: plan.kbps * 1000, hevc: false, fps: plan.fps, canvas: size)
    muted = !plan.mic
    audio.micOn = plan.mic
    video.neverCrop = true  // the whole picture always shows
    video.blurBars = true  // soft blurred sides around a tall picture, not black bars
    audio.gateOn = true
    audio.voiceFirst = kind == "screen"  // voice on top of the phone's own sound
    audio.cleanMic = kind == "screen"  // the extension's mic has no iOS voice clean-up
    // Camera: iOS voice processing already takes out the noise, so no gate on top (it ate soft words); +6 dB
    audio.gateMain = false
    audio.boostMain = kind == "camera"
  }

  /// Starts every place. False when none could be set up (bad server address).
  func start() -> Bool {
    for p in plan.places {
      guard let out = RTMPPublisher(name: p.name, server: p.server, key: p.key, bytesPerSecond: plan.kbps * 125, queue: net)
      else {
        ShareLog.write("go live: \(p.name)'s server address isn't rtmp:// or rtmps://")
        continue
      }
      out.setMeta(width: Int(size.width), height: Int(size.height), fps: plan.fps, kbps: plan.kbps, audio: true)
      out.onState = { [weak self, weak out] state, words in
        guard let self, let out else { return }
        self.onEvent?(["type": "place", "name": out.name, "state": state, "words": words,
                        "refused": state == "failed"])  // a place only fails here when it refuses the key
        if state == "live" { self.work.async { self.video.keyframeNext() } }  // the place starts at a keyframe
        if state == "failed" { self.checkAllFailed() }
      }
      outs.append(out)
    }
    guard !outs.isEmpty else { return false }
    ShareLog.write(
      "go live (\(kind)): \(Int(size.width))x\(Int(size.height)) \(plan.fps) fps, \(plan.kbps) kbps H.264 + AAC to "
        + outs.map(\.name).joined(separator: ", "))
    video.onSample = { [weak self] sample in self?.packVideo(sample) }
    audio.onFrame = { [weak self] data, time in self?.packAudio(data, time: time) }
    outs.forEach { $0.start() }
    watchNetwork()
    ShareLog.write("go live: heat \(Self.heatWord()), Low Power Mode \(ProcessInfo.processInfo.isLowPowerModeEnabled ? "on" : "off")")
    if plan.longStream { ShareLog.write("go live: Long Stream on (steps down when warm, or at 20% battery off the charger)") }
    readBattery()
    let t = DispatchSource.makeTimerSource(queue: work)
    t.schedule(deadline: .now() + 0.05, repeating: 0.05, leeway: .milliseconds(10))
    t.setEventHandler { [weak self] in self?.everyTick() }
    t.resume()
    timer = t
    return true
  }

  /// Ends the stream. Returns the summary for Dart's end card.
  @discardableResult
  func stop() -> [String: Any] {
    lock.lock()
    ended = true
    lock.unlock()
    timer?.cancel()
    timer = nil
    outs.forEach { $0.stop() }
    work.async { self.video.close() }
    path?.cancel()
    path = nil
    ShareLog.write("go live: stopped")
    return summary()
  }

  func summary() -> [String: Any] {
    let places = net.sync { outs.map { ["name": $0.name, "state": $0.state, "dropped": $0.dropped] as [String: Any] } }
    lock.lock()
    defer { lock.unlock() }
    return [
      "seconds": Int(Date().timeIntervalSince(startedAt)),
      "dropped": places.reduce(0) { $0 + (($1["dropped"] as? Int) ?? 0) },
      "averageKbps": kbpsSamples > 0 ? sumKbps / kbpsSamples : 0,
      "hottest": hottest,
      "places": places,
    ]
  }

  // MARK: In

  /// A picture (camera upright already, or a screen frame with ReplayKit's orientation tag). `face`: a face filter is on.
  func picture(
    _ pixels: CVPixelBuffer, orientation: CGImagePropertyOrientation, time: Double, face: Bool = false
  ) {
    lock.lock()
    came += 1
    if face { withFace += 1 }
    lock.unlock()
    // Paced on a clock, not "time since the last kept frame" (Briar PR 2020, 2026-12-17): with a 30 fps camera and
    // a 24 fps aim that rule kept only every other frame (15 fps). A frame is kept once it is within a quarter gap
    // of when the next one is due; the due time then moves on by one gap (or restarts if it fell a gap behind).
    let gap = 1.0 / Double(plan.fps)
    if busyEncoding || time < nextDue - gap / 4 { return }
    busyEncoding = true
    nextDue = time - nextDue > gap ? time + gap : nextDue + gap
    work.async { [weak self] in
      guard let self else { return }
      defer { self.busyEncoding = false }
      // the encoder's times only go up: a face look going on (its pictures are a moment older) as a still picture ends
      if time <= self.lastTime { return }
      if self.paused, let card = self.card {
        // Stand By: the card at the camera's own pace (players stay smooth), the phone's preview keeps the camera
        self.lastVideo = ProcessInfo.processInfo.systemUptime
        self.lastTime = time
        self.video.previewOnly(pixels, orientation: orientation)
        _ = self.video.encodeCard(card, time: time)
        return
      }
      if self.paused {
        // the plain picture goes out from everyTick (it only runs when no real picture came for 0.5 s, so
        // lastVideo must not move here: it did, and the stream got one plain frame then nothing, which froze and
        // stuttered players, user 2026-12-11). The phone's own preview keeps the camera.
        self.video.previewOnly(pixels, orientation: orientation)
        return
      }
      // Screen: the first second is iOS's Start Broadcast sheet closing; viewers don't need to see it
      if self.kind == "screen", Date().timeIntervalSince(self.startedAt) < 1.0 { return }
      self.lastVideo = ProcessInfo.processInfo.systemUptime
      self.lastTime = time
      if self.kind == "screen", !self.metaShaped {
        self.video.shapeCanvas(pixels, orientation: orientation)
        if let shape = self.video.canvas {
          // the places were told the asked size; players size the picture by it, so the phone's shape looked squeezed
          self.metaShaped = true
          for out in self.outs {
            out.setMeta(width: Int(shape.width), height: Int(shape.height), fps: self.plan.fps, kbps: self.plan.kbps, audio: true)
          }
          ShareLog.write("go live: screen stream is \(Int(shape.width))x\(Int(shape.height))")
        }
      } else if self.kind == "screen", Self.followTurns, self.video.followTurn(pixels, orientation: orientation),
        let shape = self.video.canvas
      {
        // turned: the stream turns too (a sideways game fills the stream, not a small box in a tall one)
        for out in self.outs {
          out.setMeta(width: Int(shape.width), height: Int(shape.height), fps: self.plan.fps, kbps: self.plan.kbps, audio: true)
        }
        ShareLog.write("go live: turned, screen stream is now \(Int(shape.width))x\(Int(shape.height))")
      }
      _ = self.video.encode(pixels, orientation: orientation, time: time)
      self.frames += 1
    }
  }

  /// The main sound: the phone's own (screen) or the mic (camera).
  func sound(_ sample: CMSampleBuffer) {
    work.async { [weak self] in
      guard let self else { return }
      if self.locked || (self.kind == "camera" && self.muted) { return }  // nothing goes in: the filler sends silence
      self.audio.encode(sample)
    }
  }

  /// Screen only: the mic (ReplayKit's .audioMic, when the streamer turned it on in the Start Broadcast sheet).
  func mic(_ sample: CMSampleBuffer) {
    work.async { [weak self] in
      guard let self, !self.locked else { return }
      self.audio.mixIn(sample)
    }
  }

  /// Camera: the voice changer ([change] on the mic, [forget] when the mic goes silent) and the sound board ([sounds]
  /// adds to what goes out; true: Stand By or Privacy Lock, so they must end). Before [start]; all run on [work].
  func setFx(
    change: @escaping (AVAudioPCMBuffer) -> Void, forget: @escaping () -> Void,
    sounds: @escaping (AVAudioPCMBuffer, Bool) -> Void
  ) {
    audio.changeVoice = change
    forgetVoice = forget
    audio.addSounds = { [weak self] buffer in sounds(buffer, self?.paused ?? true) }
  }
  private var forgetVoice: (() -> Void)?

  /// Runs [job] between two pieces of sound (the voice and the sounds are only touched there).
  func onWork(_ job: @escaping () -> Void) { work.async(execute: job) }

  func setMuted(_ on: Bool) {
    work.async { [weak self] in
      guard let self else { return }
      self.muted = on
      self.audio.micOn = !on && !self.locked
      if on { self.forgetVoice?() }
      ShareLog.write(on ? "go live: mic muted" : "go live: mic on")
    }
  }

  /// Pause: viewers see a dark picture, the sound keeps going.
  /// Stand By card (camera pause): goes out in place of the camera at the normal frame rate, fitted into the stream
  /// with #0A0E0C around it. Nil: the plain picture, 2 a second.
  private var pauseCard: CIImage?
  /// Privacy Lock card (Dart "lockCard"): shown while locked; a Stand By or away card never replaces it.
  private var lockCard: CIImage?
  /// The card that goes out while paused: the lock card while locked, else the Stand By / away card.
  private var card: CIImage? { locked ? (lockCard ?? pauseCard) : pauseCard }

  func setCard(_ image: CIImage?) {
    work.async { [weak self] in
      guard let self, self.pauseCard !== image else { return }
      self.pauseCard = image
      if let image {
        ShareLog.write("go live: stand by card ready (\(Int(image.extent.width))x\(Int(image.extent.height)))")
      }
      // already paused (and not locked): the new card goes out now
      if self.paused, !self.locked, let image { _ = self.video.encodeCard(image, time: self.nextStillTime()) }
    }
  }

  func setLockCard(_ image: CIImage?) {
    work.async { [weak self] in
      guard let self, self.lockCard !== image else { return }
      self.lockCard = image
      if let image {
        ShareLog.write("go live: privacy lock card ready (\(Int(image.extent.width))x\(Int(image.extent.height)))")
      }
      if self.locked, let card = self.card { _ = self.video.encodeCard(card, time: self.nextStillTime()) }
    }
  }

  /// A Stand By card from Dart's raw RGBA (premultiplied, top row first).
  static func card(rgba: Data, width: Int, height: Int) -> CIImage? {
    guard width > 0, height > 0, rgba.count >= width * height * 4,
      let provider = CGDataProvider(data: rgba as CFData),
      let image = CGImage(
        width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: width * 4,
        space: CGColorSpaceCreateDeviceRGB(),
        bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue), provider: provider,
        decode: nil, shouldInterpolate: true, intent: .defaultIntent)
    else { return nil }
    return CIImage(cgImage: image)
  }

  func setPaused(_ on: Bool) {
    work.async { [weak self] in
      guard let self, self.userPaused != on else { return }
      self.userPaused = on
      if self.locked { return }  // the lock holds the picture whatever the pause says
      ShareLog.write(
        on ? (self.card != nil ? "go live: picture paused, stand by card on" : "go live: picture paused (plain picture)")
          : "go live: picture back")
      self.video.keyframeNext()
      let time = self.nextStillTime()
      if on, let card = self.card {
        _ = self.video.encodeCard(card, time: time)
      } else {
        _ = on ? self.video.cover(text: " ", turns: 0, time: time) : self.video.repeatLast(time: time)
      }
    }
  }

  func setLocked(_ on: Bool) {
    work.async { [weak self] in
      guard let self, self.locked != on else { return }
      self.locked = on
      self.video.hideReal = on
      self.audio.micOn = !on && !self.muted
      if on { self.forgetVoice?() }
      ShareLog.write(on ? "go live: privacy lock on (picture held, sound silent)" : "go live: privacy lock off")
      self.video.keyframeNext()
      let time = self.nextStillTime()
      if self.paused, let card = self.card {
        _ = self.video.encodeCard(card, time: time)
      } else {
        _ = self.paused ? self.video.cover(text: " ", turns: 0, time: time) : self.video.repeatLast(time: time)
      }
      self.onEvent?(["type": "locked", "on": on, "from": "app"])
    }
  }

  // MARK: Out

  private func ms(_ time: Double, video: Bool) -> UInt32? {
    lock.lock()
    defer { lock.unlock() }
    if zero == nil {
      guard video else { return nil }  // sound before the first picture waits out
      zero = time
    }
    guard let zero, time >= zero else { return nil }
    return UInt32(min(Double(UInt32.max), (time - zero) * 1000))
  }

  private func packVideo(_ sample: CMSampleBuffer) {
    guard let block = CMSampleBufferGetDataBuffer(sample), let format = CMSampleBufferGetFormatDescription(sample)
    else { return }
    let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false) as? [[CFString: Any]]
    let keyframe = !((attachments?.first?[kCMSampleAttachmentKey_NotSync] as? Bool) ?? false)
    var newConfig: Data?
    if keyframe,
      let atoms = CMFormatDescriptionGetExtension(
        format, extensionKey: kCMFormatDescriptionExtension_SampleDescriptionExtensionAtoms) as? [String: Any],
      let avcC = atoms["avcC"] as? Data
    {
      lock.lock()
      if avcC != config {
        config = avcC
        newConfig = avcC
      }
      lock.unlock()
    }
    let total = CMBlockBufferGetDataLength(block)
    var data = Data(count: total)
    let copied = data.withUnsafeMutableBytes { raw in
      CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: total, destination: raw.baseAddress!)
    }
    guard copied == kCMBlockBufferNoErr,
      let at = ms(CMSampleBufferGetPresentationTimeStamp(sample).seconds, video: true)
    else { return }
    for o in outs { o.video(avcc: data, config: newConfig, keyframe: keyframe, ms: at) }
  }

  private func packAudio(_ data: Data, time: Double) {
    guard let at = ms(time, video: false) else { return }
    for o in outs { o.audio(aac: data, ms: at) }
  }

  // MARK: Every 50 ms (on [work])

  private func nextStillTime() -> Double {
    let uptime = ProcessInfo.processInfo.systemUptime
    let time = lastVideo > 0 ? lastTime + max(0.001, uptime - lastVideo) : lastTime
    if lastVideo > 0 {
      lastVideo = uptime
      lastTime = time
    }
    return time
  }

  private func everyTick() {
    // no sound at all 2 s in (the mic muted from the start, a quiet phone): silence, so places still get a sound track
    audio.keepGoing(
      now: CMClockGetTime(CMClockGetHostTimeClock()).seconds,
      begin: lastVideo > 0 && Date().timeIntervalSince(startedAt) > 2)
    // a still screen (or the app in the background): the same picture again keeps the places' clocks moving
    let now = ProcessInfo.processInfo.systemUptime
    if lastVideo > 0, now - lastVideo >= 0.5 {
      let time = nextStillTime()
      if paused, let card {
        // no camera frames (app in the background): the Stand By card keeps going, not a dark picture
        _ = video.encodeCard(card, time: time)
      } else {
        _ = paused ? video.cover(text: " ", turns: 0, time: time) : video.repeatLast(time: time)
      }
    }
    tick += 1
    if tick % 20 == 0 { stats() }
    // The mic meter, 10 times a second (loudest sample since the last report, 0-1; 0 while muted).
    // Screen: the mic mixed in only, through [onLevel] (an App Group value + a Darwin note: the event files are too
    // slow and busy for a meter).
    if tick % 2 == 0 {
      if kind == "camera" {
        let level = muted || locked ? 0 : audio.meter
        audio.meter = 0
        onEvent?(["type": "level", "level": Double(level)])
      } else {
        let level = muted || locked ? 0 : audio.micMeter
        audio.micMeter = 0
        onLevel?(level)
      }
    }
  }

  private func checkAllFailed() {
    net.async {
      guard !self.outs.isEmpty, self.outs.allSatisfy({ $0.state == "failed" }) else { return }
      self.lock.lock()
      let already = self.ended
      self.ended = true
      self.lock.unlock()
      guard !already else { return }
      DispatchQueue.main.async {
        var s = self.stop()
        s["type"] = "ended"
        s["why"] = self.outs.count == 1
          ? "\(self.outs[0].name) turned the stream away. Check the stream key."
          : "No place took the stream. Check the stream keys."
        self.onEvent?(s)
      }
    }
  }

  /// Once a second: numbers for the live screen; quality down only when a place really drops pictures.
  private func stats() {
    let (sent, dropped, waiting, places) = net.sync {
      (
        outs.reduce(0) { $0 + $1.sentBytes }, outs.reduce(0) { $0 + $1.dropped }, outs.map(\.waiting).max() ?? 0,
        outs.map { ["name": $0.name, "state": $0.state, "dropped": $0.dropped] as [String: Any] }
      )
    }
    let now = ProcessInfo.processInfo.systemUptime
    if paused { pausedAt = now }
    let placeKbps = outs.isEmpty ? 0 : (sent - lastSent) * 8 / 1000 / outs.count
    lastSent = sent
    let behindMs = kbps > 0 ? waiting * 8 / kbps : 0
    let heat = Self.heatC()
    let hot = plan.longStream ? ProcessInfo.processInfo.thermalState.rawValue >= ProcessInfo.ThermalState.fair.rawValue : heat >= 41
    let lowBattery = plan.longStream && battery >= 0 && battery <= 20 && !charging
    let lighterWhy = hot ? "hot" : ProcessInfo.processInfo.isLowPowerModeEnabled ? "saver" : lowBattery ? "battery" : ""
    if lighterWhy != lastLighter {
      lastLighter = lighterWhy
      onEvent?(["type": "lighter", "on": lighterWhy != "", "why": lighterWhy])
    }
    if dropped > lastDropped {
      calmSince = now
      if lastUp > 0, now - lastUp < 60, climbWait < 240 {
        climbWait *= 2
        ShareLog.write("go live: the last climb didn't hold; next climb waits \(Int(climbWait)) s of calm")
      }
      lastUp = 0
      if now - lastStep > 4, kbps > floorKbps {
        setKbps(max(kbps * 3 / 4, floorKbps), now: now, words: "Upload is slow")
      }
    } else if lighterWhy != "", !hotStepped {
      // hot or Low Power Mode: one step to 60%, told as "lighter" (the live screen's chip), not as a slow network
      hotStepped = true
      if kbps > plan.kbps * 6 / 10 {
        kbps = plan.kbps * 6 / 10
        lastStep = now
        video.setLimits(longSide: CGFloat(max(plan.width, plan.height)), bitrate: kbps * 1000)
        let why =
          lighterWhy == "hot"
          ? "phone is \(plan.longStream ? "warm (Long Stream)" : "hot")"
          : lighterWhy == "battery" ? "battery at \(battery)% (Long Stream)" : "Low Power Mode"
        ShareLog.write("go live: \(why): quality lowered to \(kbps) kbps")
      }
    } else if lighterWhy == "", kbps < plan.kbps, now - calmSince > climbWait, now - lastStep > climbWait,
      now - pausedAt > climbWait
    {
      hotStepped = false
      let up = min(plan.kbps, kbps * 11 / 10)
      kbps = up
      lastStep = now
      lastUp = now
      video.setLimits(longSide: CGFloat(max(plan.width, plan.height)), bitrate: up * 1000)
      ShareLog.write("go live: calm \(Int(climbWait)) s, quality back up to \(up) kbps")
      onEvent?(["type": "stepdown", "kbps": up, "up": true, "label": Self.label(up), "why": "calm"])
    }
    if climbWait > 30, now - calmSince > 300, now - pausedAt > 300 {
      climbWait = 30
      ShareLog.write("go live: 5 steady minutes; climbs wait 30 s again")
    }
    let weak = now - calmSince < 10 || behindMs > 1000
    lastDropped = dropped
    readBattery()
    lock.lock()
    if placeKbps > 0 {
      sumKbps += placeKbps
      kbpsSamples += 1
    }
    hottest = max(hottest, heat)
    lock.unlock()
    let shown = frames
    frames = 0
    onEvent?([
      "type": "stats", "seconds": Int(Date().timeIntervalSince(startedAt)), "fps": shown, "kbps": placeKbps,
      "targetKbps": kbps, "dropped": dropped, "behindMs": behindMs, "health": weak ? "weak" : "good",
      "heat": heat, "battery": battery, "places": places,
    ])
    if tick % 200 == 0 {
      // mic: loudest sample in these 10 s (dBFS; "muted" / "no sound" so a silent stream shows up in the log)
      let peak = audio.peak
      audio.peak = 0
      let mic = muted ? "muted" : peak > 0.0001 ? String(format: "%.0f dBFS", 20 * log10(Double(peak))) : "no sound"
      ShareLog.write(
        "go live: \(placeKbps) kbps each (aim \(kbps)), \(shown) fps, \(dropped) dropped, \(behindMs) ms waiting, "
          + String(format: "memory %.0f MB", DirectStream.footprintMB())
          + ", sound peak \(mic), heat \(Self.heatWord()), battery \(battery < 0 ? "?" : "\(battery)%")"
          + (paused ? ", paused" : "") + ", \(takeUse())"
          + (kind == "screen" ? { let m = audio.takeMixStats(); return ", game ducked \(m.duckedPct)% of the time (mic hears the game at \(audio.bleedDb) dB, mic opens at \(audio.micOpenDb) dBFS), \(m.taps) taps cut, \(m.rubs) rubs cut, \(audio.takeRawLine())" }() : ""))
    }
  }

  /// What the last 10 s cost (the graphics chip isn't in it): a face filter on and off can be compared in one stream.
  private func takeUse() -> String {
    let now = ProcessInfo.processInfo.systemUptime, used = Self.cpuSeconds()
    let share = now > cpuAt ? (used - cpuUsed) / (now - cpuAt) * 100 : 0
    cpuAt = now
    cpuUsed = used
    lock.lock()
    let words = kind == "camera" ? ", face filter on \(withFace) of \(came) pictures" : ""
    came = 0
    withFace = 0
    lock.unlock()
    return "app used \(Int(share.rounded()))% of one core\(words)"
  }

  /// Processor time this app has used since it opened.
  private static func cpuSeconds() -> Double {
    var use = rusage()
    guard getrusage(RUSAGE_SELF, &use) == 0 else { return 0 }
    return Double(use.ru_utime.tv_sec + use.ru_stime.tv_sec)
      + Double(use.ru_utime.tv_usec + use.ru_stime.tv_usec) / 1_000_000
  }

  /// How low "Upload is slow" may go: 40% of the plan, and on mobile data down to 1.5 Mbps (user 2026-12-11: a weak
  /// mobile network should step down toward 480p-like quality, never stop). The picture keeps its size (players
  /// don't follow a mid-stream size change), so only the bitrate drops.
  private var floorKbps: Int {
    lastNet.hasPrefix("mobile") ? min(plan.kbps * 4 / 10, 1500) : plan.kbps * 4 / 10
  }

  /// Ask for a keyframe on the next picture (the camera came back).
  func keyframeNext() {
    work.async { [weak self] in self?.video.keyframeNext() }
  }

  private func setKbps(_ next: Int, now: TimeInterval, words: String) {
    kbps = next
    lastStep = now
    video.setLimits(longSide: CGFloat(max(plan.width, plan.height)), bitrate: next * 1000)
    let text = "\(words): quality lowered to \(String(format: "%.1f", Double(next) / 1000)) Mbps."
    ShareLog.write("go live: \(text)")
    onEvent?(["type": "stepdown", "kbps": next, "up": false, "label": Self.label(next), "why": words, "words": text])
  }

  /// "1.5 Mbps" for the live screen's Network Slow / Network Better line (the picture size never changes on iPhone).
  static func label(_ kbps: Int) -> String { String(format: "%.1f Mbps", Double(kbps) / 1000) }

  private func readBattery() {
    DispatchQueue.main.async {
      UIDevice.current.isBatteryMonitoringEnabled = true
      let level = UIDevice.current.batteryLevel
      let pct = level < 0 ? -1 : Int((level * 100).rounded())
      let plugged = UIDevice.current.batteryState == .charging || UIDevice.current.batteryState == .full
      self.work.async {
        self.battery = pct
        self.charging = plugged
      }
    }
  }

  /// iOS doesn't tell apps the phone's temperature, only how hot it is in four steps: these are rough degrees
  /// for the live screen's heat line (41 and up = iOS says "serious": time to step down).
  static func heatWord() -> String {
    switch ProcessInfo.processInfo.thermalState {
    case .nominal: return "normal"
    case .fair: return "warm"
    case .serious: return "hot"
    case .critical: return "very hot"
    @unknown default: return "?"
    }
  }

  // The network under the stream: a switch (Wi-Fi <-> mobile, or lost) is logged as it happens.
  private var path: NWPathMonitor?
  private var lastNet = ""
  private var lastLighter = ""  // "hot", "saver" or "" as last told to the app ("lighter" event, Briar PR 1779)

  private func watchNetwork() {
    let monitor = NWPathMonitor()
    monitor.pathUpdateHandler = { [weak self] p in
      let kind =
        p.status != .satisfied ? "none"
        : p.usesInterfaceType(.wifi) ? "Wi-Fi"
        : p.usesInterfaceType(.cellular) ? "mobile data"
        : p.usesInterfaceType(.wiredEthernet) ? "cable" : "other"
      let words = kind + (p.isConstrained ? " (Low Data Mode)" : "") + (p.isExpensive && kind != "mobile data" ? " (hotspot)" : "")
      guard let self, words != self.lastNet else { return }
      ShareLog.write(self.lastNet.isEmpty ? "go live: network \(words)" : "go live: network changed to \(words)")
      self.lastNet = words
    }
    monitor.start(queue: net)
    path = monitor
  }

  static func heatC() -> Double {
    switch ProcessInfo.processInfo.thermalState {
    case .nominal: return 30
    case .fair: return 37
    case .serious: return 41
    case .critical: return 44
    @unknown default: return 30
    }
  }
}

/// Go Live On Phone, Screen: how the app and the ScreenShare extension talk. Files in the App Group (they reach
/// the other process at once, where shared defaults came late at times) plus Darwin notes to say "look now".
enum PhoneLiveBridge {
  static let group = "group.com.slothbloom.sprigcastCompanion"
  static let eventNote = "com.slothbloom.sprigcast.golive.event"  // extension -> app: new events
  static let controlNote = "com.slothbloom.sprigcast.golive.control"  // app -> extension: mute/pause changed
  static let stopNote = "com.slothbloom.sprigcast.golive.stop"  // app -> extension: end the stream
  private static let lock = NSLock()

  private static func url(_ name: String) -> URL? {
    FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)?.appendingPathComponent(name)
  }

  static func notify(_ name: String) {
    CFNotificationCenterPostNotification(
      CFNotificationCenterGetDarwinNotifyCenter(), CFNotificationName(name as CFString), nil, nil, true)
  }

  // MARK: Events (extension writes, app reads): the newest 30, each with a growing "seq"

  static func post(_ event: [String: Any]) {
    lock.lock()
    var list = events()
    var e = event
    e["seq"] = ((list.last?["seq"] as? Int) ?? 0) + 1
    list.append(e)
    if list.count > 30 { list.removeFirst(list.count - 30) }
    if let file = url("phone-live-events.json"), let data = try? JSONSerialization.data(withJSONObject: list) {
      try? data.write(to: file, options: .atomic)
    }
    lock.unlock()
    // the latest stats also go in the running file: a fresh app (iOS closed it in the background) finds the live
    // Screen stream there and goes back to its live page (iPad test 2026-12-15)
    if event["type"] as? String == "stats", running, let file = url("phone-live-running"),
      let data = try? JSONSerialization.data(withJSONObject: event)
    {
      try? data.write(to: file, options: .atomic)
    }
    notify(eventNote)
  }

  /// A Screen stream the extension is sending right now (stats within the last 15 s), else nil.
  static func liveScreen() -> [String: Any]? {
    guard running, let file = url("phone-live-running"),
      let when = (try? FileManager.default.attributesOfItem(atPath: file.path))?[.modificationDate] as? Date,
      Date().timeIntervalSince(when) < 15
    else { return nil }
    let stats = (try? Data(contentsOf: file)).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
    return stats ?? [:]
  }

  static func events() -> [[String: Any]] {
    guard let file = url("phone-live-events.json"), let data = try? Data(contentsOf: file) else { return [] }
    return ((try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]]) ?? []
  }

  static func clearEvents() {
    if let file = url("phone-live-events.json") { try? FileManager.default.removeItem(at: file) }
  }

  // MARK: Control (app writes, extension reads)

  static func setControl(mute: Bool? = nil, pause: Bool? = nil, lock: Bool? = nil) {
    var now = control()
    if let mute { now["mute"] = mute }
    if let pause { now["pause"] = pause }
    if let lock { now["lock"] = lock }
    if let file = url("phone-live-control.json"), let data = try? JSONSerialization.data(withJSONObject: now) {
      try? data.write(to: file, options: .atomic)
    }
    notify(controlNote)
  }

  static func control() -> [String: Any] {
    guard let file = url("phone-live-control.json"), let data = try? Data(contentsOf: file) else { return [:] }
    return ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any]) ?? [:]
  }

  static func clearControl() {
    if let file = url("phone-live-control.json") { try? FileManager.default.removeItem(at: file) }
  }

  // MARK: Privacy Lock card (app writes, extension reads; raw RGBA after an 8-byte width/height header)

  static func saveLockCard(rgba: Data, width: Int, height: Int) {
    guard let file = url("phone-live-lock.rgba"), width > 0, height > 0 else { return }
    var head = Data()
    withUnsafeBytes(of: UInt32(width).littleEndian) { head.append(contentsOf: $0) }
    withUnsafeBytes(of: UInt32(height).littleEndian) { head.append(contentsOf: $0) }
    try? (head + rgba).write(to: file, options: .atomic)
  }

  static func lockCard() -> CIImage? {
    guard let file = url("phone-live-lock.rgba"), let data = try? Data(contentsOf: file), data.count > 8 else { return nil }
    let w = data.prefix(4).enumerated().reduce(0) { $0 | Int($1.element) << (8 * $1.offset) }
    let h = data.dropFirst(4).prefix(4).enumerated().reduce(0) { $0 | Int($1.element) << (8 * $1.offset) }
    return PhoneLiveStream.card(rgba: Data(data.dropFirst(8)), width: w, height: h)
  }

  // MARK: Running (the extension is streaming: the app needn't keep itself awake)

  static var running: Bool {
    get { url("phone-live-running").map { FileManager.default.fileExists(atPath: $0.path) } ?? false }
    set {
      guard let file = url("phone-live-running") else { return }
      if newValue { try? Data().write(to: file) } else { try? FileManager.default.removeItem(at: file) }
    }
  }
}
