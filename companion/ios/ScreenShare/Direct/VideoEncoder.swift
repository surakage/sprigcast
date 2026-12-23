// SprigCast Companion: the phone's hardware H.264 or HEVC encoder for the direct stream.
// HEVC (when SprigCast's caps offer "mpegts-hevc") looks the same at about 60% of the bitrate.
//
// Each screen frame is turned upright and scaled (long side up to 1920) on the graphics chip, then encoded by
// VideoToolbox: Main/High profile with no frame reordering (no B-frames), real time, a keyframe every 2 s.
// When the picture changes shape (the phone turned) the encoder is rebuilt; its first frame is a keyframe
// carrying the new SPS/PPS, which SprigCast's engine refits to.
import CoreImage
import VideoToolbox

final class VideoEncoder {
  /// Annex B access unit (AUD first, SPS/PPS before keyframes) with its time in seconds.
  var onFrame: ((Data, Double, Bool) -> Void)?
  /// Go Live On Phone: the encoder's own sample (AVCC pictures, avcC record in its format) instead of Annex B.
  var onSample: ((CMSampleBuffer) -> Void)?

  private var longSide: CGFloat
  private var bitrate: Int
  private let context = CIContext(options: [.cacheIntermediates: false])
  private var session: VTCompressionSession?
  private var size: CGSize = .zero
  private var forceKey = false
  private(set) var last: CVPixelBuffer?  // the newest upright picture, re-sent while the screen is still
  /// The newest encoded keyframe. While the encoder can't run (iOS stops the hardware encoder when the app leaves
  /// the screen) it goes out again with new times, so the places keep getting pictures and don't drop the stream.
  private var lastKey: CMSampleBuffer?
  private var lastKeyCovers = false  // [lastKey] is a cover or a card, not the real picture
  /// Privacy Pause or Privacy Lock is on: only a cover or a card may go out again as [lastKey]. The keyframe from
  /// just before it would show what the streamer hid.
  var hideReal: Bool {
    get { keyLock.withLock { hidden } }
    set { keyLock.withLock { hidden = newValue } }
  }
  private var hidden = false
  private let keyLock = NSLock()  // [lastKey] is set on the encoder's own thread, [hideReal] on the stream's
  private var failing = false
  /// Set by the encoder's callback when a picture came back with an error (iOS can shut the session down so that
  /// encoding still "starts" fine but every picture fails, build 13 log 2026-12-11: 0 kbps at 60 fps).
  private var callbackFailed: OSStatus = noErr
  private var lastReopen: TimeInterval = 0

  /// HEVC in use. Starts as asked; drops to H.264 for good if this phone's HEVC encoder won't open.
  private(set) var hevc: Bool
  private let fps: Int
  /// Go Live On Phone: every picture is this size whatever way the phone is held; the picture fills it when the
  /// shapes nearly match, else fits inside with dark bars (a turn never changes the stream's size).
  /// Screen sets it from its first picture (see [shapeCanvas]) so the stream has the phone's own shape.
  private(set) var canvas: CGSize?
  /// Screen: never fill (that would cut off the top and bottom of the phone's screen), always fit.
  var neverCrop = false
  /// Go Live On Phone, Camera: a small BGRA copy of each picture exactly as it goes out (blurred sides and all), for
  /// the phone's own preview, so the phone shows what viewers see. Called on the encoder's queue.
  var onPreview: ((CVPixelBuffer) -> Void)?
  private var previewPool: CVPixelBufferPool?
  private var previewPoolSize: CGSize = .zero

  private func previewBuffer(_ want: CGSize) -> CVPixelBuffer? {
    if previewPool == nil || previewPoolSize != want {
      previewPool = nil
      let attrs: [String: Any] = [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
        kCVPixelBufferWidthKey as String: Int(want.width), kCVPixelBufferHeightKey as String: Int(want.height),
        kCVPixelBufferIOSurfacePropertiesKey as String: [String: Any](),
        kCVPixelBufferMetalCompatibilityKey as String: true,
      ]
      CVPixelBufferPoolCreate(nil, nil, attrs as CFDictionary, &previewPool)
      previewPoolSize = want
    }
    guard let previewPool else { return nil }
    var out: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, previewPool, &out)
    return out
  }

  /// Go Live On Phone, Screen: the empty sides around a fitted picture show a soft, dimmed, blurred copy of it
  /// instead of black bars (user 2026-12-11, same as Android).
  var blurBars = false

  /// The picture stretched to fill [box], blurred and a little darker. Light: it is shrunk to 1/16 first, blurred
  /// there (a few thousand pixels), and scaled back up, which also softens it further.
  private static func blurredBack(_ image: CIImage, full: CGSize, box: CGRect) -> CIImage {
    let small: CGFloat = 16
    let cover = max(box.width / full.width, box.height / full.height) / small
    var b = image.transformed(by: CGAffineTransform(scaleX: cover, y: cover))
    b = b.clampedToExtent()
      .applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: 3])
      .applyingFilter("CIColorControls", parameters: [kCIInputBrightnessKey: -0.12, kCIInputSaturationKey: 0.9])
      .cropped(to: CGRect(x: 0, y: 0, width: full.width * cover, height: full.height * cover))
    b = b.transformed(by: CGAffineTransform(scaleX: small, y: small))
    b = b.transformed(
      by: CGAffineTransform(translationX: (box.width - b.extent.width) / 2, y: (box.height - b.extent.height) / 2))
    return b.clampedToExtent().cropped(to: box)
  }

  init(longSide: CGFloat = 1920, bitrate: Int = 6_000_000, hevc: Bool = false, fps: Int = 30, canvas: CGSize? = nil) {
    self.longSide = longSide
    self.hevc = hevc
    self.fps = max(15, min(60, fps))
    self.canvas = canvas.map { CGSize(width: CGFloat(Int($0.width) & ~1), height: CGFloat(Int($0.height) & ~1)) }
    self.bitrate = hevc ? bitrate * 6 / 10 : bitrate
  }

  /// Screen, before the first picture: the canvas takes the shape of the screen as it is held (same long side as
  /// asked), so the whole screen shows with no bars. Later turns fit inside it.
  func shapeCanvas(_ pixels: CVPixelBuffer, orientation: CGImagePropertyOrientation) {
    guard let asked = canvas, size == .zero else { return }
    var w = CGFloat(CVPixelBufferGetWidth(pixels)), h = CGFloat(CVPixelBufferGetHeight(pixels))
    if Self.upright(orientation).rawValue >= 5 { swap(&w, &h) }  // .left/.right kinds: the picture turns a quarter
    guard w > 0, h > 0 else { return }
    let long = max(asked.width, asked.height)
    let shaped = w >= h ? CGSize(width: long, height: long * h / w) : CGSize(width: long * w / h, height: long)
    canvas = CGSize(width: CGFloat(Int(shaped.width) & ~1), height: CGFloat(Int(shaped.height) & ~1))
  }

  /// Screen, after the first picture: the phone turned (tall <-> wide), so the stream turns with it: the canvas
  /// swaps its sides and the next picture opens a new encoder at that size (new SPS/PPS keyframe). True when it did.
  func followTurn(_ pixels: CVPixelBuffer, orientation: CGImagePropertyOrientation) -> Bool {
    guard let now = canvas else { return false }
    var w = CVPixelBufferGetWidth(pixels), h = CVPixelBufferGetHeight(pixels)
    if Self.upright(orientation).rawValue >= 5 { swap(&w, &h) }
    guard w != h, (w > h) != (now.width > now.height) else { return false }
    canvas = CGSize(width: now.height, height: now.width)
    return true
  }

  deinit { close() }

  func close() {
    if let session {
      VTCompressionSessionCompleteFrames(session, untilPresentationTimeStamp: .invalid)
      VTCompressionSessionInvalidate(session)
    }
    session = nil
    last = nil
  }

  /// New size cap and bitrate (thermal, Low Power or memory step-down). The bitrate applies at once; a new
  /// long side on the next frame (the encoder is rebuilt at the new size, which SprigCast refits to).
  func setLimits(longSide: CGFloat, bitrate wanted: Int) {
    self.longSide = longSide
    let rate = hevc ? wanted * 6 / 10 : wanted
    guard rate != bitrate else { return }
    bitrate = rate
    if let session {
      VTSessionSetProperty(session, key: kVTCompressionPropertyKey_AverageBitRate, value: rate as CFNumber)
      VTSessionSetProperty(
        session, key: kVTCompressionPropertyKey_DataRateLimits, value: [rate * 3 / 2 / 8, 1] as CFArray)
    }
  }

  /// Ask for a keyframe on the next frame (after frames were dropped, so SprigCast can pick up cleanly).
  func keyframeNext() { forceKey = true }

  /// The picture upright and at the size it goes out (fitted into the canvas when there is one).
  private func compose(_ pixels: CVPixelBuffer, orientation: CGImagePropertyOrientation) -> (CIImage, CGSize) {
    var image = CIImage(cvPixelBuffer: pixels).oriented(Self.upright(orientation))
    let full = image.extent.size
    image = image.transformed(by: CGAffineTransform(translationX: -image.extent.minX, y: -image.extent.minY))
    let want: CGSize
    if let canvas {
      want = canvas
      let fill = abs(full.width / full.height - canvas.width / canvas.height) < (neverCrop ? 0.01 : 0.1)
      let box = CGRect(origin: .zero, size: canvas)
      let back = !fill && blurBars ? Self.blurredBack(image, full: full, box: box) : nil
      let fit = fill
        ? max(canvas.width / full.width, canvas.height / full.height)
        : min(canvas.width / full.width, canvas.height / full.height)
      image = image.transformed(by: CGAffineTransform(scaleX: fit, y: fit))
      image = image.transformed(
        by: CGAffineTransform(
          translationX: (canvas.width - image.extent.width) / 2, y: (canvas.height - image.extent.height) / 2))
      image = image.cropped(to: box).composited(
        over: back ?? CIImage(color: CIColor(red: 0, green: 0, blue: 0)).cropped(to: box))
    } else {
      let scale = min(1, longSide / max(full.width, full.height))
      // even sizes for the encoder
      want = CGSize(width: CGFloat(Int(full.width * scale) & ~1), height: CGFloat(Int(full.height * scale) & ~1))
      image = image.transformed(
        by: CGAffineTransform(scaleX: want.width / full.width, y: want.height / full.height))
    }
    return (image, want)
  }

  /// Go Live paused: the phone's own preview keeps showing the camera (as it would go out) while the stream gets
  /// the plain picture.
  func previewOnly(_ pixels: CVPixelBuffer, orientation: CGImagePropertyOrientation) {
    guard onPreview != nil, canvas != nil else { return }
    let (image, want) = compose(pixels, orientation: orientation)
    preview(image, want)
  }

  private func preview(_ image: CIImage, _ want: CGSize) {
    guard let onPreview, canvas != nil else { return }
    // at most 960 wide (the phone shows it small), same picture as the stream
    let scale = min(1, 960 / want.width)
    let small = CGSize(width: CGFloat(Int(want.width * scale) & ~1), height: CGFloat(Int(want.height * scale) & ~1))
    guard let p = previewBuffer(small) else { return }
    context.render(image.transformed(by: CGAffineTransform(scaleX: scale, y: scale)), to: p)
    onPreview(p)
  }

  /// A new screen frame: turn it upright, scale it, encode it.
  func encode(_ pixels: CVPixelBuffer, orientation: CGImagePropertyOrientation, time: Double) -> Bool {
    let (image, want) = compose(pixels, orientation: orientation)
    if want != size || session == nil {
      guard open(want) else { return false }
    }
    guard let session, let pool = VTCompressionSessionGetPixelBufferPool(session) else { return false }
    var out: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, pool, &out)
    guard let out else { return false }
    Self.tag709(out)  // before rendering: CoreImage converts to YCbCr with the buffer's own matrix
    context.render(image, to: out)
    last = out
    preview(image, want)
    return submit(out, time: time)
  }

  /// Stand By card: [card] fitted whole into the picture being sent now, #0A0E0C around it. [last] is left alone.
  func encodeCard(_ card: CIImage, time: Double) -> Bool {
    guard session != nil, size != .zero, let pool = session.flatMap(VTCompressionSessionGetPixelBufferPool) else {
      return false
    }
    var out: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, pool, &out)
    guard let out else { return false }
    Self.tag709(out)
    let box = CGRect(origin: .zero, size: size)
    let c = card.extent
    guard c.width > 0, c.height > 0 else { return false }
    let fit = min(size.width / c.width, size.height / c.height)
    var image = card.transformed(by: CGAffineTransform(translationX: -c.minX, y: -c.minY))
    image = image.transformed(by: CGAffineTransform(scaleX: fit, y: fit))
    image = image.transformed(
      by: CGAffineTransform(translationX: (size.width - image.extent.width) / 2, y: (size.height - image.extent.height) / 2))
    image = image.composited(over: CIImage(color: CIColor(red: 10 / 255, green: 14 / 255, blue: 12 / 255)).cropped(to: box))
    context.render(image.cropped(to: box), to: out)
    return submit(out, time: time, covers: true)
  }

  /// Privacy Pause: a plain dark picture (#0A0E0C) with [text] in the middle, at the size being sent now, in
  /// place of the real one ([last] keeps the real picture for when the pause ends). [turns]: the rotation note's
  /// quarter turns clockwise that SprigCast will apply (0 when the pictures are turned here), so the words are
  /// drawn turned the other way and come out upright.
  func cover(text: String, turns: UInt8, time: Double) -> Bool {
    guard session != nil, size != .zero, let pool = session.flatMap(VTCompressionSessionGetPixelBufferPool) else {
      return false
    }
    var out: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, pool, &out)
    guard let out else { return false }
    Self.tag709(out)
    let box = CGRect(origin: .zero, size: size)
    var image = CIImage(color: CIColor(red: 10 / 255, green: 14 / 255, blue: 12 / 255)).cropped(to: box)
    let words = CIFilter(name: "CITextImageGenerator", parameters: [
      "inputText": text, "inputFontName": "HelveticaNeue-Medium",
      "inputFontSize": max(18, min(size.width, size.height) / 16), "inputScaleFactor": 1,
    ])?.outputImage
    if var words {
      // white words, turned against SprigCast's turn (CoreImage angles go anticlockwise)
      words = words.applyingFilter("CIColorMatrix", parameters: ["inputBiasVector": CIVector(x: 0.9, y: 0.92, z: 0.9, w: 0)])
      words = words.transformed(by: CGAffineTransform(rotationAngle: CGFloat(turns & 3) * .pi / 2))
      words = words.transformed(
        by: CGAffineTransform(translationX: box.midX - words.extent.midX, y: box.midY - words.extent.midY))
      image = words.composited(over: image)
    }
    context.render(image, to: out)
    return submit(out, time: time, covers: true)
  }

  /// Send the last picture again (still screen), with a new time.
  func repeatLast(time: Double) -> Bool {
    guard let last else { return false }
    return submit(last, time: time)
  }

  private func submit(_ buffer: CVPixelBuffer, time: Double, covers: Bool = false) -> Bool {
    if callbackFailed != noErr, size != .zero {
      let now = ProcessInfo.processInfo.systemUptime
      guard now - lastReopen >= 2 else {
        resendKey(time: time)
        return false
      }
      if !failing { ShareLog.write("video encoder: pictures failed (\(callbackFailed)); opening it again") }
      callbackFailed = noErr
      lastReopen = now
      if !open(size) {
        failing = true
        resendKey(time: time)
        return false
      }
    }
    guard let session else { return false }
    var props: CFDictionary? = nil
    if forceKey {
      props = [kVTEncodeFrameOptionKey_ForceKeyFrame: kCFBooleanTrue] as CFDictionary
      forceKey = false
    }
    let pts = CMTime(seconds: time, preferredTimescale: 90_000)
    let status = VTCompressionSessionEncodeFrame(
      session, imageBuffer: buffer, presentationTimeStamp: pts, duration: .invalid,
      frameProperties: props, infoFlagsOut: nil
    ) { [weak self] status, _, sample in
      guard let self else { return }
      guard status == noErr, let sample else {
        if status != noErr { self.callbackFailed = status }
        return
      }
      if Self.isKey(sample) { self.keep(sample, covers: covers) }
      self.deliver(sample)
    }
    if status == noErr {
      if failing {
        failing = false
        ShareLog.write("video encoder: working again")
      }
      return true
    }
    if !failing {
      failing = true
      ShareLog.write("video encoder: can't encode (\(status)); sending the last keyframe again until it can")
    }
    // the session iOS shut down (kVTInvalidSessionErr -12903, or any other failure): open a new one now and then;
    // in the background that fails too, back on screen it works and the next picture goes out
    let now = ProcessInfo.processInfo.systemUptime
    if now - lastReopen >= 2, size != .zero {
      lastReopen = now
      if open(size) {
        let again = VTCompressionSessionEncodeFrame(
          self.session!, imageBuffer: buffer, presentationTimeStamp: pts, duration: .invalid,
          frameProperties: nil, infoFlagsOut: nil
        ) { [weak self] status, _, sample in
          guard status == noErr, let sample, let self else { return }
          if Self.isKey(sample) { self.keep(sample, covers: covers) }
          self.deliver(sample)
        }
        if again == noErr {
          failing = false
          ShareLog.write("video encoder: started again")
          return true
        }
      }
    }
    resendKey(time: time)
    return false
  }

  private static func isKey(_ sample: CMSampleBuffer) -> Bool {
    let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false) as? [[CFString: Any]]
    return !((attachments?.first?[kCMSampleAttachmentKey_NotSync] as? Bool) ?? false)
  }

  private func keep(_ key: CMSampleBuffer, covers: Bool) {
    keyLock.lock()
    lastKey = key
    lastKeyCovers = covers
    keyLock.unlock()
  }

  /// The last keyframe again at [time] (keyframes stand alone, so a player shows it as a still picture).
  private func resendKey(time: Double) {
    keyLock.lock()
    let key = !hidden || lastKeyCovers ? lastKey : nil
    keyLock.unlock()
    guard let key else { return }
    var timing = CMSampleTimingInfo(
      duration: .invalid, presentationTimeStamp: CMTime(seconds: time, preferredTimescale: 90_000),
      decodeTimeStamp: .invalid)
    var copy: CMSampleBuffer?
    guard CMSampleBufferCreateCopyWithNewTiming(
      allocator: nil, sampleBuffer: key, sampleTimingEntryCount: 1, sampleTimingArray: &timing,
      sampleBufferOut: &copy) == noErr, let copy
    else { return }
    deliver(copy)
  }

  private func open(_ want: CGSize) -> Bool {
    if let session {
      VTCompressionSessionCompleteFrames(session, untilPresentationTimeStamp: .invalid)
      VTCompressionSessionInvalidate(session)
    }
    session = nil
    var made: VTCompressionSession?
    let attributes: [CFString: Any] = [
      kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_420YpCbCr8BiPlanarFullRange,
      kCVPixelBufferWidthKey: Int(want.width),
      kCVPixelBufferHeightKey: Int(want.height),
      kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary,
    ]
    var status = VTCompressionSessionCreate(
      allocator: nil, width: Int32(want.width), height: Int32(want.height),
      codecType: hevc ? kCMVideoCodecType_HEVC : kCMVideoCodecType_H264,
      encoderSpecification: nil, imageBufferAttributes: attributes as CFDictionary, compressedDataAllocator: nil,
      outputCallback: nil, refcon: nil, compressionSessionOut: &made)
    if status != noErr && hevc {
      ShareLog.write("HEVC encoder didn't start (\(status)); using H.264")
      hevc = false
      bitrate = bitrate * 10 / 6
      status = VTCompressionSessionCreate(
        allocator: nil, width: Int32(want.width), height: Int32(want.height), codecType: kCMVideoCodecType_H264,
        encoderSpecification: nil, imageBufferAttributes: attributes as CFDictionary, compressedDataAllocator: nil,
        outputCallback: nil, refcon: nil, compressionSessionOut: &made)
    }
    guard status == noErr, let made else {
      ShareLog.write("the video encoder didn't start (\(status)) at \(Int(want.width))x\(Int(want.height))")
      return false
    }
    func set(_ key: CFString, _ value: CFTypeRef) { VTSessionSetProperty(made, key: key, value: value) }
    set(kVTCompressionPropertyKey_RealTime, kCFBooleanTrue)
    // say BT.709 in the stream (VUI) so SprigCast reads the colours right; the range flag follows the buffers,
    // which are full range (420f, see attributes above)
    set(kVTCompressionPropertyKey_ColorPrimaries, kCVImageBufferColorPrimaries_ITU_R_709_2)
    set(kVTCompressionPropertyKey_TransferFunction, kCVImageBufferTransferFunction_ITU_R_709_2)
    set(kVTCompressionPropertyKey_YCbCrMatrix, kCVImageBufferYCbCrMatrix_ITU_R_709_2)
    set(kVTCompressionPropertyKey_ProfileLevel, hevc ? kVTProfileLevel_HEVC_Main_AutoLevel : kVTProfileLevel_H264_High_AutoLevel)
    set(kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse)
    set(kVTCompressionPropertyKey_MaxKeyFrameIntervalDuration, 2 as CFNumber)
    set(kVTCompressionPropertyKey_MaxKeyFrameInterval, (fps * 2) as CFNumber)
    set(kVTCompressionPropertyKey_ExpectedFrameRate, fps as CFNumber)
    set(kVTCompressionPropertyKey_AverageBitRate, bitrate as CFNumber)
    // never more than 1.5x the average in any second, so a busy screen can't flood the Wi-Fi
    set(kVTCompressionPropertyKey_DataRateLimits, [bitrate * 3 / 2 / 8, 1] as CFArray)
    VTCompressionSessionPrepareToEncodeFrames(made)
    session = made
    size = want
    forceKey = true
    ShareLog.write("video encoder: \(hevc ? "HEVC" : "H.264") \(Int(want.width))x\(Int(want.height)), \(bitrate / 1000) kbps")
    return true
  }

  /// Marks a picture as BT.709 (primaries, transfer, matrix); the encoder carries these into the stream.
  static func tag709(_ buffer: CVPixelBuffer) {
    CVBufferSetAttachment(buffer, kCVImageBufferColorPrimariesKey, kCVImageBufferColorPrimaries_ITU_R_709_2, .shouldPropagate)
    CVBufferSetAttachment(
      buffer, kCVImageBufferTransferFunctionKey, kCVImageBufferTransferFunction_ITU_R_709_2, .shouldPropagate)
    CVBufferSetAttachment(buffer, kCVImageBufferYCbCrMatrixKey, kCVImageBufferYCbCrMatrix_ITU_R_709_2, .shouldPropagate)
  }

  /// ReplayKit's orientation tag says which way the phone is turned, not the EXIF way to fix the picture: its
  /// .left needs a quarter turn clockwise (what WebRTC does with it), which CIImage calls .right, and the
  /// other way round. Without the swap, a landscape screen came out upside down.
  static func upright(_ tag: CGImagePropertyOrientation) -> CGImagePropertyOrientation {
    switch tag {
    case .left: return .right
    case .right: return .left
    case .leftMirrored: return .rightMirrored
    case .rightMirrored: return .leftMirrored
    default: return tag
    }
  }

  // MARK: AVCC -> Annex B

  private static let startCode: [UInt8] = [0, 0, 0, 1]

  private func deliver(_ sample: CMSampleBuffer) {
    if let onSample { return onSample(sample) }
    guard let block = CMSampleBufferGetDataBuffer(sample) else { return }
    let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false) as? [[CFString: Any]]
    let keyframe = !((attachments?.first?[kCMSampleAttachmentKey_NotSync] as? Bool) ?? false)
    // access unit delimiter: H.264 type 9; HEVC type 35 (header 0x46 0x01, any picture type)
    let hevc = CMSampleBufferGetFormatDescription(sample).map {
      CMFormatDescriptionGetMediaSubType($0) == kCMVideoCodecType_HEVC
    } ?? false
    var out = Data(Self.startCode + (hevc ? [0x46, 0x01, 0x50] : [0x09, 0xF0]))
    if keyframe, let format = CMSampleBufferGetFormatDescription(sample) {
      // H.264: SPS, PPS. HEVC: VPS, SPS, PPS (and any SEI the encoder keeps there)
      func parameterSet(_ i: Int, _ pointer: UnsafeMutablePointer<UnsafePointer<UInt8>?>?,
                        _ length: UnsafeMutablePointer<Int>?, _ count: UnsafeMutablePointer<Int>?) -> OSStatus {
        hevc
          ? CMVideoFormatDescriptionGetHEVCParameterSetAtIndex(
            format, parameterSetIndex: i, parameterSetPointerOut: pointer, parameterSetSizeOut: length,
            parameterSetCountOut: count, nalUnitHeaderLengthOut: nil)
          : CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
            format, parameterSetIndex: i, parameterSetPointerOut: pointer, parameterSetSizeOut: length,
            parameterSetCountOut: count, nalUnitHeaderLengthOut: nil)
      }
      var count = 0
      _ = parameterSet(0, nil, nil, &count)
      for i in 0..<count {
        var pointer: UnsafePointer<UInt8>?
        var length = 0
        if parameterSet(i, &pointer, &length, nil) == noErr, let pointer
        {
          out.append(contentsOf: Self.startCode)
          out.append(pointer, count: length)
        }
      }
    }
    let total = CMBlockBufferGetDataLength(block)
    var avcc = Data(count: total)
    let copied = avcc.withUnsafeMutableBytes { raw in
      CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: total, destination: raw.baseAddress!)
    }
    guard copied == kCMBlockBufferNoErr else { return }
    var at = 0
    while at + 4 <= total {
      let n = Int(avcc[at]) << 24 | Int(avcc[at + 1]) << 16 | Int(avcc[at + 2]) << 8 | Int(avcc[at + 3])
      at += 4
      guard n > 0, at + n <= total else { break }
      out.append(contentsOf: Self.startCode)
      out.append(avcc[at..<(at + n)])
      at += n
    }
    onFrame?(out, CMSampleBufferGetPresentationTimeStamp(sample).seconds, keyframe)
  }
}
