// SprigCast Companion: the iPhone camera (and mic) straight to SprigCast's engine, like the direct screen share.
//
// The app films with AVCaptureSession and hands each picture to the same pieces the ScreenShare extension uses
// (ScreenShare/Direct/: VideoToolbox H.264/HEVC, AAC, our MPEG-TS muxer, one pinned HTTPS POST with
// "X-Stream: camera"). On the PC that means no Chromium page per phone leaf just to decode WebRTC. The app keeps
// WebRTC for PCs whose /caps don't list "mpegts-h264" (Dart decides, camera_sender.dart).
//
// Channel "sprigcast/directCamera" (Dart side: Briar):
//   start {url, key, fingerprint, video?: "hevc", front?: Bool, audio?: Bool, muted?: Bool, maxLongSide?: Int, fps?: Int}
//         -> {textureId: Int} (the preview, a Flutter Texture)
//   flip  -> switches front/back camera while sending
//   stop  -> ends the stream
//   pause {on} -> Privacy Pause: SprigCast gets a dark "Camera paused" picture and silence, the stream stays up
//   mute {on} -> the mic goes as silence, the picture goes on
//   keyframe {} / health {behindMs} -> from SprigCast's Control API events phone.keyframe / phone.health
// and calls Dart's "event" {state: "live"|"waiting"|"paused"|"ended"|"size", note: String, forget: Bool}; "size" has the
// preview's "WxH" as its note, sent first and again whenever the phone turns; "level" has the mic's loudest
// sample of the last 0.1 s (0..1, e.g. "0.412") about 10 times a second, for the meter.
// forget = SprigCast no longer knows the link (401, 404, new certificate): link again.
//
// iOS stops the camera while the app is in the background; the stream stays open and the last picture is sent
// again each second (DirectStream), so SprigCast holds it until the user comes back.
import AVFoundation
import Flutter
import UIKit

/// The Direct/ files log through ShareLog; in the app their lines go to the shared phone log as "camera: ...".
enum ShareLog {
  static func write(_ text: String) { PhoneLog.write("camera: \(text)") }
}

final class DirectCamera: NSObject, FlutterTexture, AVCaptureVideoDataOutputSampleBufferDelegate,
  AVCaptureAudioDataOutputSampleBufferDelegate
{
  private static var current: DirectCamera?
  private static var channel: FlutterMethodChannel?
  private static var textures: FlutterTextureRegistry?

  static func register(messenger: FlutterBinaryMessenger, textures: FlutterTextureRegistry) {
    let channel = FlutterMethodChannel(name: "sprigcast/directCamera", binaryMessenger: messenger)
    Self.channel = channel
    Self.textures = textures
    channel.setMethodCallHandler { call, result in
      switch call.method {
      case "start":
        guard let args = call.arguments as? [String: Any], let text = args["url"] as? String,
          let url = URL(string: text), url.host != nil, let key = args["key"] as? String, !key.isEmpty,
          let print = args["fingerprint"] as? String, !print.isEmpty
        else {
          result(FlutterError(code: "bad", message: "url, key and fingerprint are needed", details: nil))
          return
        }
        current?.stop(quiet: true)
        let link = DirectLink(
          url: url, key: key, fingerprint: print, audio: (args["audio"] as? Bool) ?? true,
          hevc: (args["video"] as? String) == "hevc")
        let camera = DirectCamera(
          link: link, front: (args["front"] as? Bool) ?? false,
          longSide: CGFloat((args["maxLongSide"] as? Int) ?? 1920), fps: (args["fps"] as? Int) ?? 30,
          muted: (args["muted"] as? Bool) ?? false)
        current = camera
        camera.begin { id, error in
          if let error {
            if current === camera { current = nil }
            result(FlutterError(code: "camera", message: error, details: nil))
          } else {
            result(["textureId": id])
          }
        }
      case "pause":
        guard let stream = current?.stream else {
          return result(FlutterError(code: "idle", message: "the camera isn't sending", details: nil))
        }
        stream.setPaused(((call.arguments as? [String: Any])?["on"] as? Bool) ?? false)
        result(nil)
      case "mute":
        guard let stream = current?.stream else {
          return result(FlutterError(code: "idle", message: "the camera isn't sending", details: nil))
        }
        stream.setMuted(((call.arguments as? [String: Any])?["on"] as? Bool) ?? false)
        result(nil)
      case "keyframe":
        current?.stream?.keyframeNow()
        result(nil)
      case "health":
        if let ms = (call.arguments as? [String: Any])?["behindMs"] as? Int { current?.stream?.health(behindMs: ms) }
        result(nil)
      case "flip":
        current?.flip()
        result(nil)
      case "stop":
        current?.stop(quiet: true)
        current = nil
        result(nil)
      default:
        result(FlutterMethodNotImplemented)
      }
    }
  }

  private static func event(_ state: String, _ note: String = "", forget: Bool = false) {
    DispatchQueue.main.async {
      channel?.invokeMethod("event", arguments: ["state": state, "note": note, "forget": forget])
    }
  }

  private let link: DirectLink
  private var front: Bool
  private let longSide: CGFloat
  private let fps: Int
  private let startMuted: Bool
  private let session = AVCaptureSession()
  private let queue = DispatchQueue(label: "sprigcast.camera.capture", qos: .userInitiated)
  private let audioQueue = DispatchQueue(label: "sprigcast.camera.mic", qos: .userInitiated)
  private var stream: DirectStream?
  private var videoInput: AVCaptureDeviceInput?
  private var videoConnection: AVCaptureConnection?
  private var textureId: Int64 = -1  // -1 = none; Flutter can hand out 0 as a real id
  private let previewLock = NSLock()
  private var preview: CVPixelBuffer?
  private var observers: [NSObjectProtocol] = []
  private var live = false
  private var shape = ""  // "WxH" last told to Dart
  private var ended = false

  private init(link: DirectLink, front: Bool, longSide: CGFloat, fps: Int, muted: Bool) {
    self.link = link
    self.front = front
    self.longSide = longSide
    self.fps = max(15, min(60, fps))
    startMuted = muted
  }

  // MARK: Start and stop

  private func begin(_ done: @escaping (Int64, String?) -> Void) {
    AVCaptureDevice.requestAccess(for: .video) { video in
      guard video else {
        return DispatchQueue.main.async { done(0, "SprigCast needs the camera. Allow it in Settings.") }
      }
      let start = {
        DispatchQueue.main.async {
          UIDevice.current.beginGeneratingDeviceOrientationNotifications()
          let now = UIDevice.current.orientation
          self.queue.async {
            if now.isPortrait || now.isLandscape { self.held = now }
          }
        }
        self.queue.async {
          if let problem = self.setUp() {
            return DispatchQueue.main.async { done(0, problem) }
          }
          DispatchQueue.main.async {
            guard !self.ended else {
              // stopped while the camera was still opening: nothing may go out
              self.stream?.stop()
              self.stream = nil
              return done(0, "Stopped.")
            }
            self.textureId = Self.textures?.register(self) ?? -1
            self.watch()
            self.queue.async { self.session.startRunning() }
            done(self.textureId, nil)
          }
        }
      }
      if self.link.audio {
        AVCaptureDevice.requestAccess(for: .audio) { _ in start() }  // no mic: picture only
      } else {
        start()
      }
    }
  }

  /// On [queue]. Nil when ready, else words for the user.
  private func setUp() -> String? {
    session.beginConfiguration()
    defer { session.commitConfiguration() }
    session.sessionPreset = longSide > 1280 ? .hd1920x1080 : .hd1280x720
    CameraMultitask.allow(session)
    guard let input = cameraInput(front: front), session.canAddInput(input) else {
      return "This \(CameraMultitask.deviceName)'s camera couldn't open."
    }
    session.addInput(input)
    videoInput = input
    let video = AVCaptureVideoDataOutput()
    video.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
    video.alwaysDiscardsLateVideoFrames = true
    video.setSampleBufferDelegate(self, queue: queue)
    guard session.canAddOutput(video) else { return "This \(CameraMultitask.deviceName)'s camera couldn't open." }
    session.addOutput(video)
    videoConnection = video.connection(with: .video)
    if videoConnection?.isVideoOrientationSupported == true { videoConnection?.videoOrientation = .portrait }
    turn()
    if link.audio, AVCaptureDevice.authorizationStatus(for: .audio) == .authorized,
      let mic = AVCaptureDevice.default(for: .audio), let micInput = try? AVCaptureDeviceInput(device: mic),
      session.canAddInput(micInput)
    {
      session.addInput(micInput)
      let sound = AVCaptureAudioDataOutput()
      sound.setSampleBufferDelegate(self, queue: audioQueue)
      if session.canAddOutput(sound) { session.addOutput(sound) }
    }
    let stream = DirectStream(
      link: link, kind: "camera", longSide: longSide, bitrate: longSide > 1280 ? 6_000_000 : 3_500_000)
    stream.onEnd = { [weak self] why, forget in self?.endedBySprigCast(why, forget: forget) }
    stream.onLevel = { level in Self.event("level", String(format: "%.3f", level)) }  // the mic meter
    stream.onWaiting = { on in
      on ? Self.event("waiting", DirectStream.waitingNote) : Self.event("live", "Live in SprigCast")
    }
    self.stream = stream
    if startMuted { stream.setMuted(true) }
    stream.start()
    ShareLog.write(
      "sending the \(front ? "front" : "back") camera straight to SprigCast (\(link.hevc ? "HEVC" : "H.264"), "
        + "long side \(Int(longSide)), \(fps) fps, \(link.audio ? "mic" : "no sound"))")
    return nil
  }

  private func cameraInput(front: Bool) -> AVCaptureDeviceInput? {
    guard
      let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: front ? .front : .back),
      let input = try? AVCaptureDeviceInput(device: device)
    else { return nil }
    // the frame rate asked for, where this camera's format allows it
    if (try? device.lockForConfiguration()) != nil {
      let ranges = device.activeFormat.videoSupportedFrameRateRanges
      if ranges.contains(where: { $0.maxFrameRate >= Double(fps) && $0.minFrameRate <= Double(fps) }) {
        let gap = CMTime(value: 1, timescale: CMTimeScale(fps))
        device.activeVideoMinFrameDuration = gap
        device.activeVideoMaxFrameDuration = gap
      }
      device.unlockForConfiguration()
    }
    return input
  }

  func flip() {
    queue.async {
      guard let old = self.videoInput, let new = self.cameraInput(front: !self.front) else { return }
      self.session.beginConfiguration()
      self.session.removeInput(old)
      if self.session.canAddInput(new) {
        self.session.addInput(new)
        self.videoInput = new
        self.front.toggle()
      } else {
        self.session.addInput(old)
      }
      self.videoConnection = self.session.outputs.compactMap({ $0.connection(with: .video) }).first
      self.turn()
      self.session.commitConfiguration()
      ShareLog.write("switched to the \(self.front ? "front" : "back") camera")
    }
  }

  func stop(quiet: Bool) {
    guard !ended else { return }
    ended = true
    observers.forEach(NotificationCenter.default.removeObserver)
    observers = []
    stream?.stop()
    stream = nil
    queue.async { self.session.stopRunning() }
    let id = textureId
    DispatchQueue.main.async { if id >= 0 { Self.textures?.unregisterTexture(id) } }
    ShareLog.write("camera stream stopped")
    if !quiet { Self.event("ended", "Stopped.") }
  }

  private func endedBySprigCast(_ why: String, forget: Bool) {
    DispatchQueue.main.async {
      guard !self.ended else { return }
      self.stop(quiet: true)
      if Self.current === self { Self.current = nil }
      Self.event("ended", why, forget: forget)
    }
  }

  // MARK: Turns, background

  private func watch() {
    let center = NotificationCenter.default
    UIDevice.current.beginGeneratingDeviceOrientationNotifications()
    observers.append(
      center.addObserver(forName: UIDevice.orientationDidChangeNotification, object: nil, queue: .main) {
        [weak self] _ in
        // UIDevice is read on the main thread (off it, it kept saying portrait: the camera never turned)
        let held = UIDevice.current.orientation
        self?.queue.async { self?.turn(held) }
      })
    observers.append(
      center.addObserver(forName: AVCaptureSession.wasInterruptedNotification, object: session, queue: .main) { _ in
        ShareLog.write("camera paused by iOS (app in the background or another app took the camera)")
        Self.event("paused", "Camera paused. Come back to SprigCast to keep sending.")
      })
    observers.append(
      center.addObserver(forName: AVCaptureSession.interruptionEndedNotification, object: session, queue: .main) { _ in
        ShareLog.write("camera back")
        Self.event("live", "Live in SprigCast")
      })
  }

  /// On [queue]: pictures come upright for the way the phone is held (flat or face-down keeps the last way).
  private var held: UIDeviceOrientation = .portrait  // the last way the phone was held (read on main)

  private func turn(_ now: UIDeviceOrientation? = nil) {
    if let now { held = now }
    guard let connection = videoConnection, connection.isVideoOrientationSupported else { return }
    let way: AVCaptureVideoOrientation
    switch held {
    case .portrait: way = .portrait
    case .portraitUpsideDown: way = .portraitUpsideDown
    case .landscapeLeft: way = .landscapeRight  // the device's left is the camera's right
    case .landscapeRight: way = .landscapeLeft
    default: return
    }
    if connection.videoOrientation != way {
      connection.videoOrientation = way
      ShareLog.write("the phone turned: camera pictures now \(way == .portrait || way == .portraitUpsideDown ? "portrait" : "landscape")")
    }
    if connection.isVideoMirroringSupported {
      connection.automaticallyAdjustsVideoMirroring = false  // setting it by hand needs this off
      connection.isVideoMirrored = false
    }  // viewers see the real way
  }

  // MARK: Pictures and sound

  func captureOutput(_ output: AVCaptureOutput, didOutput sample: CMSampleBuffer, from connection: AVCaptureConnection) {
    if output is AVCaptureAudioDataOutput {
      stream?.sound(sample)
      return
    }
    guard let pixels = CMSampleBufferGetImageBuffer(sample) else { return }
    let now = "\(CVPixelBufferGetWidth(pixels))x\(CVPixelBufferGetHeight(pixels))"
    if now != shape {
      shape = now
      Self.event("size", now)  // the preview's shape (it changes when the phone turns)
    }
    previewLock.lock()
    preview = pixels
    previewLock.unlock()
    if textureId >= 0 { Self.textures?.textureFrameAvailable(textureId) }
    stream?.screen(pixels, orientation: .up, time: CMSampleBufferGetPresentationTimeStamp(sample).seconds)
    if !live {
      live = true
      Self.event("live", "Live in SprigCast")
    }
  }

  func copyPixelBuffer() -> Unmanaged<CVPixelBuffer>? {
    previewLock.lock()
    defer { previewLock.unlock() }
    return preview.map { Unmanaged.passRetained($0) }
  }
}


/// iPad: keep the camera running in Split View, Slide Over and Stage Manager
/// where the iPad allows it. Where it doesn't, iOS interrupts the session and
/// the usual paused path (Stand By card) takes over.
enum CameraMultitask {
  static var deviceName: String {
    UIDevice.current.userInterfaceIdiom == .pad ? "iPad" : "iPhone"
  }

  /// Call between beginConfiguration and commitConfiguration.
  static func allow(_ session: AVCaptureSession) {
    guard UIDevice.current.userInterfaceIdiom == .pad else { return }
    guard #available(iOS 16.0, *) else { return }  // iPadOS 15: iOS pauses the camera beside other apps
    if session.isMultitaskingCameraAccessSupported {
      session.isMultitaskingCameraAccessEnabled = true
      PhoneLog.write("camera: iPad multitasking camera on (keeps running beside other apps)")
    } else {
      PhoneLog.write("camera: this iPad pauses the camera beside other apps")
    }
  }
}
