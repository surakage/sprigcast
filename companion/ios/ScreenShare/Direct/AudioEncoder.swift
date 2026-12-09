// SprigCast Companion: the phone's sound for the direct stream, as AAC-LC 48 kHz stereo.
//
// ReplayKit hands the broadcast the sound of the apps on screen (and the mic, if the user turned it on in the
// Start Broadcast sheet). Each kind comes in its own format, sometimes big-endian; AVAudioConverter turns it
// into 48 kHz float, and a second converter packs 1024-sample AAC frames. Only the apps' sound is sent for now.
import AVFoundation

final class AudioEncoder {
  /// One raw AAC frame and its time in seconds.
  var onFrame: ((Data, Double) -> Void)?
  static let sampleRate = 48_000
  static let channels = 2
  static let headroom: Float = 0.891  // -1 dB; the limiter below is only a safety net now

  private let pcm = AVAudioFormat(
    commonFormat: .pcmFormatFloat32, sampleRate: Double(sampleRate), channels: AVAudioChannelCount(channels),
    interleaved: false)!
  private var aacFormat: AVAudioFormat = {
    var d = AudioStreamBasicDescription(
      mSampleRate: Double(AudioEncoder.sampleRate), mFormatID: kAudioFormatMPEG4AAC,
      mFormatFlags: AudioFormatFlags(MPEG4ObjectID.AAC_LC.rawValue), mBytesPerPacket: 0, mFramesPerPacket: 1024,
      mBytesPerFrame: 0, mChannelsPerFrame: UInt32(AudioEncoder.channels), mBitsPerChannel: 0, mReserved: 0)
    return AVAudioFormat(streamDescription: &d)!
  }()
  private var resampler: AVAudioConverter?
  private var resamplerFrom: AVAudioFormat?
  private lazy var packer: AVAudioConverter? = {
    let c = AVAudioConverter(from: pcm, to: aacFormat)
    c?.bitRate = 128_000
    return c
  }()
  private var pending: AVAudioPCMBuffer?  // 48 kHz float waiting to fill whole AAC frames
  private var firstTime: Double?  // time of the first sample sent
  private var packed = 0  // AAC frames made so far (each 1024 samples)
  private var failed = false
  /// Loudest sample since the last read (0...1), for the log's level line.
  var peak: Float = 0
  /// Loudest sample as iOS handed it over, before the lift.
  var rawPeak: Float = 0

  func encode(_ sample: CMSampleBuffer) {
    guard !failed, let format = CMSampleBufferGetFormatDescription(sample),
      let asbd = CMAudioFormatDescriptionGetStreamBasicDescription(format)
    else { return }
    let frames = AVAudioFrameCount(CMSampleBufferGetNumSamples(sample))
    guard frames > 0 else { return }
    var desc = asbd.pointee
    guard let from = AVAudioFormat(streamDescription: &desc),
      let input = AVAudioPCMBuffer(pcmFormat: from, frameCapacity: frames)
    else { return fail("unreadable sound format") }
    input.frameLength = frames
    let copied = CMSampleBufferCopyPCMDataIntoAudioBufferList(
      sample, at: 0, frameCount: Int32(frames), into: input.mutableAudioBufferList)
    guard copied == noErr else { return }
    // iOS skips sound while nothing plays. Counting samples alone would then put every later frame behind real
    // time and SprigCast would drop or stretch it, so after a gap (or a jump) the clock restarts at the buffer's time.
    let at = CMSampleBufferGetPresentationTimeStamp(sample).seconds
    if let firstTime {
      let expected = firstTime + Double(packed * 1024 + Int(pending?.frameLength ?? 0)) / Double(Self.sampleRate)
      if abs(at - expected) > 0.1 {
        ShareLog.write(String(format: "sound: clock restarted (%.0f ms gap)", (at - expected) * 1000))
        self.firstTime = at
        packed = 0
        pending = nil
      }
    } else {
      firstTime = at
    }
    if resamplerFrom != from {
      resampler = AVAudioConverter(from: from, to: pcm)
      resamplerFrom = from
      ShareLog.write(
        "sound: \(Int(desc.mSampleRate)) Hz, \(desc.mChannelsPerFrame) ch, \(desc.mBitsPerChannel) bit, flags 0x"
          + String(desc.mFormatFlags, radix: 16) + " -> AAC 48 kHz stereo")
    }
    guard let resampler else { return fail("no converter for this sound") }
    let room = AVAudioFrameCount(Double(frames) * pcm.sampleRate / from.sampleRate) + 64
    guard let out = AVAudioPCMBuffer(pcmFormat: pcm, frameCapacity: room) else { return }
    var given = false
    var error: NSError?
    resampler.convert(to: out, error: &error) { _, status in
      if given {
        status.pointee = .noDataNow
        return nil
      }
      given = true
      status.pointee = .haveData
      return input
    }
    if error != nil || out.frameLength == 0 { return }
    // iOS lowers the apps' sound it hands a broadcast along with the phone's volume. Streamers keep the phone
    // quiet so their mic doesn't pick it up, so the sound is lifted back by what the volume took (up to
    // volumeRangeDB), then a limiter keeps every peak under -3 dBFS: a straight lift clipped and crackled.
    let lift = Self.headroom * volumeLift()
    let channels = Int(pcm.channelCount)
    for i in 0..<Int(out.frameLength) {
      var loudest: Float = 0
      for ch in 0..<channels { loudest = max(loudest, abs(out.floatChannelData![ch][i])) }
      rawPeak = max(rawPeak, loudest)
      var gain = lift * limit
      if loudest * gain > Self.ceiling {
        limit = Self.ceiling / (loudest * lift)  // instant attack: never over the ceiling
        gain = lift * limit
      } else if limit < 1 {
        limit = min(1, limit * Self.release)  // let go slowly (about 6 dB a second)
      }
      for ch in 0..<channels {
        let v = out.floatChannelData![ch][i] * gain
        out.floatChannelData![ch][i] = v
        peak = max(peak, abs(v))
      }
    }
    append(out)
    pack()
  }

  /// The phone's volume (0...1) as last read, for the log.
  private(set) var volume: Float = 1
  private var volumeReadAt: TimeInterval = 0

  /// Gain that undoes the phone volume's cut: linear in dB, 0 dB at full, +33 dB at volume 0.
  private func volumeLift() -> Float {
    let now = ProcessInfo.processInfo.systemUptime
    if now - volumeReadAt > 0.5 {
      volume = AVAudioSession.sharedInstance().outputVolume
      volumeReadAt = now
    }
    return powf(10, Self.volumeRangeDB * (1 - volume) / 20)
  }

  // No lift: measured on the phone, iOS hands over the apps' sound at -10..-14 dBFS even at volume 0, so a lift
  // only drove the limiter into constant, crackly gain riding. Kept as a knob (0 = off).
  static let volumeRangeDB: Float = 0
  static let ceiling: Float = 0.708  // -3 dBFS
  static let release: Float = powf(10, 6 / 20 / Float(sampleRate))
  private var limit: Float = 1  // the limiter's own cut (1 = none)

  private func append(_ buffer: AVAudioPCMBuffer) {
    let have = pending?.frameLength ?? 0
    guard let joined = AVAudioPCMBuffer(pcmFormat: pcm, frameCapacity: have + buffer.frameLength) else { return }
    for ch in 0..<Int(pcm.channelCount) {
      let to = joined.floatChannelData![ch]
      if let pending { to.update(from: pending.floatChannelData![ch], count: Int(have)) }
      (to + Int(have)).update(from: buffer.floatChannelData![ch], count: Int(buffer.frameLength))
    }
    joined.frameLength = have + buffer.frameLength
    pending = joined
  }

  /// Pack every whole 1024-sample frame waiting.
  private func pack() {
    guard let packer, let firstTime else { return }
    while let pending, pending.frameLength >= 1024 {
      guard let chunk = AVAudioPCMBuffer(pcmFormat: pcm, frameCapacity: 1024),
        let rest = AVAudioPCMBuffer(pcmFormat: pcm, frameCapacity: max(1, pending.frameLength - 1024))
      else { return }
      let left = Int(pending.frameLength) - 1024
      for ch in 0..<Int(pcm.channelCount) {
        chunk.floatChannelData![ch].update(from: pending.floatChannelData![ch], count: 1024)
        rest.floatChannelData![ch].update(from: pending.floatChannelData![ch] + 1024, count: left)
      }
      chunk.frameLength = 1024
      rest.frameLength = AVAudioFrameCount(left)
      self.pending = left > 0 ? rest : nil
      let out = AVAudioCompressedBuffer(format: aacFormat, packetCapacity: 4, maximumPacketSize: packer.maximumOutputPacketSize)
      var given = false
      var error: NSError?
      packer.convert(to: out, error: &error) { _, status in
        if given {
          status.pointee = .noDataNow
          return nil
        }
        given = true
        status.pointee = .haveData
        return chunk
      }
      if error != nil { return fail("AAC packing failed") }
      guard let descriptions = out.packetDescriptions else { continue }
      for i in 0..<Int(out.packetCount) {
        let d = descriptions[i]
        let bytes = Data(bytes: out.data + Int(d.mStartOffset), count: Int(d.mDataByteSize))
        let time = firstTime + Double(packed * 1024) / Double(Self.sampleRate)
        packed += 1
        onFrame?(bytes, time)
      }
    }
  }

  private func fail(_ why: String) {
    failed = true
    ShareLog.write("sound off: \(why)")
  }
}
