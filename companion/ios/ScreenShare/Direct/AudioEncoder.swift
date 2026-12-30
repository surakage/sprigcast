// SprigCast Companion: the phone's sound for the direct stream, as AAC-LC 48 kHz stereo.
//
// ReplayKit hands the broadcast the sound of the apps on screen (and the mic, if the user turned it on in the
// Start Broadcast sheet). Each kind comes in its own format, sometimes big-endian; AVAudioConverter turns it
// into 48 kHz float, and a second converter packs 1024-sample AAC frames. Only the apps' sound is sent for now.
import Accelerate
import AVFoundation

final class AudioEncoder {
  /// One raw AAC frame and its time in seconds.
  var onFrame: ((Data, Double) -> Void)?
  static let sampleRate = 48_000
  static let channels = 2
  static let headroom: Float = 0.708  // -3 dB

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
  /// Go Live On Phone: a mic noise gate (room hum, fans, keys stay out; the voice opens it). For [encode] when the
  /// main sound IS the mic (Camera), and always for [mixIn] (Screen's mic).
  var gateMain = false
  /// Go Live On Phone, Camera: the mic is the main sound; lift it +6 dB (iOS voice processing leaves it quiet).
  var boostMain = false
  var gateOn = false  // Go Live On Phone turns it on; SprigCast on the PC has its own filters
  private var mainGate = MicGate()
  private lazy var micGate = MicGate(strict: cleanMic)
  /// Go Live On Phone, Screen: ReplayKit's mic gets none of iOS's voice clean-up (Camera does), so it hears the
  /// whole room. [NoiseCut] takes the steady noise out before the gate (user 2026-12-11).
  var cleanMic = false
  private lazy var noiseCut = NoiseCut()
  /// Loudest sample since the last read (0...1), for the log's level line.
  var peak: Float = 0
  /// Loudest sample since the meter last read it (0...1), for the app's sound meter (about 10 a second).
  var meter: Float = 0
  /// The same for the mic mixed in (Screen's mic), so the live screen's mic meter shows the voice, not the game.
  var micMeter: Float = 0

  /// Go Live, Camera: the voice changer, on the mic only (48 kHz stereo, in place). Nil in the extension.
  var changeVoice: ((AVAudioPCMBuffer) -> Void)?
  /// Go Live, Camera: the sound board, added to everything that goes out, the filler's silence too (so sounds play
  /// while the mic is muted).
  var addSounds: ((AVAudioPCMBuffer) -> Void)?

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
    let at = CMSampleBufferGetPresentationTimeStamp(sample).seconds
    let uptime = ProcessInfo.processInfo.systemUptime
    let sincePrevious = uptime - lastArrival
    let wasQuiet = lastArrival > 0 && sincePrevious > Self.quietFor
    lastArrival = uptime
    // When music stops, iOS holds back its last ~0.5 s and then hands it all over within a few ms, after the
    // filler has already covered that time. Playing any of it put stray scraps of music after the stop. So once
    // the filler is on, a burst that starts behind the stream is dropped whole, up to its last buffer; sound only
    // comes back with a buffer that arrives at the normal pace (or on time after a real pause).
    if silent, firstTime != nil {
      if swallowing, sincePrevious < Self.burstGap { return }
      if at < sentUpTo - Self.burstBehind {
        if !swallowing { ShareLog.write(String(format: "sound: dropped iOS's late burst (%.0f ms behind)", (sentUpTo - at) * 1000)) }
        swallowing = true
        burstAt = uptime
        return
      }
      // a stray buffer or two still trickles in just after the burst (the app's own fade): part of the stop too
      if uptime - burstAt < Self.afterBurst {
        ShareLog.write(String(format: "sound: dropped a stray buffer %.0f ms after the burst", (uptime - burstAt) * 1000))
        return
      }
    }
    swallowing = false
    // how far iOS's sound times run behind the host clock when they reach us; filler follows the same times
    lag = CMClockGetTime(CMClockGetHostTimeClock()).seconds - at
    if firstTime == nil {
      firstTime = at
    } else if at - sentUpTo > Self.gapLimit {
      // a long pause (or a jump): start the clock again at this buffer rather than send seconds of silence
      ShareLog.write(String(format: "sound: clock restarted after %.1f s without sound", at - sentUpTo))
      if pending != nil { padSilence(frames: 1024) }
      firstTime = at
      packed = 0
      pending = nil
    } else if at - sentUpTo > Self.gapFill {
      // iOS sent nothing for a moment (or its times jumped ahead): silence up to this buffer keeps the times true
      offClock(at - sentUpTo, wasQuiet: wasQuiet)
      padSilence(frames: Int((at - sentUpTo) * Double(Self.sampleRate)))
    } else if sentUpTo - at > Self.gapFill {
      offClock(at - sentUpTo, wasQuiet: wasQuiet)
    }
    let resuming = silent
    // the stream is already past part of this buffer (filler covered it, or iOS sent it twice): skip that part.
    // Sound is always sent at iOS's own times, so nothing piles up ahead of or behind SprigCast's clock.
    let overlap = Int((sentUpTo - at) * Double(Self.sampleRate))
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
    if voiceFirst {
      // the 10 s log: how loud the game reaches us, before any of our own changes (iPad test 2026-12-16: the game
      // fell from -10 to -28 dBFS after the streamer talked while our duck was already back up)
      for ch in 0..<Int(pcm.channelCount) {
        let p = out.floatChannelData![ch]
        for i in 0..<Int(out.frameLength) { gameRawPeak = max(gameRawPeak, abs(p[i])) }
      }
    }
    if gateMain, gateOn { mainGate.run(out) }
    if boostMain {
      // the camera mic after iOS voice processing comes in quiet: +6 dB, softly limited
      for ch in 0..<Int(pcm.channelCount) {
        let p = out.floatChannelData![ch]
        for i in 0..<Int(out.frameLength) { p[i] = Self.softLimit(p[i] * 2) }
      }
    }
    changeVoice?(out)
    // 3 dB under full: a loud phone at full volume clipped SprigCast's meter (+1 dB)
    var loudest: Float = 0
    for ch in 0..<Int(pcm.channelCount) {
      let p = out.floatChannelData![ch]
      for i in 0..<Int(out.frameLength) {
        p[i] = max(-1, min(1, p[i] * Self.headroom))
        loudest = max(loudest, abs(p[i]))
      }
    }
    peak = max(peak, loudest)
    meter = max(meter, loudest)
    if overlap > 0 {
      guard overlap < Int(out.frameLength) else { return }  // all of it already covered: still silent
      let left = Int(out.frameLength) - overlap
      for ch in 0..<Int(pcm.channelCount) {
        let p = out.floatChannelData![ch]
        p.update(from: p + overlap, count: left)
      }
      out.frameLength = AVAudioFrameCount(left)
    }
    silent = false
    if resuming { fade(out, from: 0, count: Int(out.frameLength), rising: true) }
    append(out)
    pack()
  }

  // iOS stops handing over sound while nothing plays, mid-wave. Ending the stream there clicked on the Mac, and
  // the last part-frame sat unsent until sound came back. So while video goes on, silence keeps the sound going.
  static let gapFill = 0.03  // fill a gap longer than this with silence
  // iOS counts as quiet once no sound has come for this long (it hands over a buffer every ~23 ms while playing).
  // Short, because the AAC encoder still holds the last ~40 ms of music: the filler is what pushes it out, and
  // the later it does, the later those last bits reach SprigCast (they played as a scrap after a gap at 0.12 s).
  static let quietFor = 0.05
  private var lastArrival: TimeInterval = 0
  private var swallowing = false  // dropping a late burst after the filler started
  private var burstAt: TimeInterval = -10
  /// How far behind a burst must start to be iOS's held-back tail of a stopped sound. Smaller lateness (44-84 ms
  /// in a 2026-12-11 game stream) is just a sound starting again after a quiet spell: it plays (the part the
  /// stream is already past is skipped), so game sound and the voice aren't cut for half a second.
  static let burstBehind = 0.25
  static let afterBurst = 0.5  // buffers this soon after a dropped burst are dropped as well
  static let burstGap = 0.008  // buffers this close together are one burst (the normal pace is ~23 ms)
  private var offClockLogged = 0

  /// Log (first 20 per share) a real buffer whose time isn't where the stream is, to see how iOS behaves.
  private func offClock(_ by: Double, wasQuiet: Bool) {
    guard offClockLogged < 20 else { return }
    offClockLogged += 1
    ShareLog.write(String(format: "sound: a buffer came %+.0f ms off the stream's clock (%@)", by * 1000,
      wasQuiet ? "after a quiet spell" : "mid-sound"))
  }
  private var lag: Double = 0  // host time minus the sound time of the last buffer, as it arrived
  static let gapLimit = 2.0  // after a longer gap the clock starts again instead
  static let fadeFrames = 240  // 5 ms fades where real sound stops or starts
  private var silent = false  // the last samples sent were filler

  /// Stream time up to which sound has been handed to the packer.
  private var sentUpTo: Double {
    guard let firstTime else { return 0 }
    return firstTime + Double(packed * 1024 + Int(pending?.frameLength ?? 0)) / Double(Self.sampleRate)
  }

  /// Called from the stream's timer with the current host time: pads silence when iOS has gone quiet.
  /// [begin]: no sound has come at all (a mic muted from the start), so silence starts the sound clock.
  func keepGoing(now: Double, begin: Bool = false) {
    if firstTime == nil, begin, !failed {
      firstTime = now - Self.quietFor
      silent = true
      return
    }
    guard !failed, firstTime != nil, ProcessInfo.processInfo.systemUptime - lastArrival > Self.quietFor else { return }
    // pad only up to where iOS's own sound clock is now, or filler runs ahead of the next real sound
    let behind = now - lag - Self.quietFor - sentUpTo
    if behind >= Self.gapLimit {
      // the phone was held up for seconds: start the clock again here, or no silence (and no mic over a quiet
      // game) would go out until the next sound from iOS
      ShareLog.write(String(format: "sound: clock restarted after %.1f s held up", behind))
      firstTime = now - lag - Self.quietFor
      packed = 0
      pending = nil
      silent = true
      return
    }
    guard behind > Self.gapFill else { return }
    padSilence(frames: Int(behind * Double(Self.sampleRate)))
  }

  private func padSilence(frames: Int) {
    guard frames > 0, let quiet = AVAudioPCMBuffer(pcmFormat: pcm, frameCapacity: AVAudioFrameCount(frames)) else {
      return
    }
    if !silent, let pending {
      // real sound stopped: bring its tail down to zero instead of cutting it
      let n = min(Self.fadeFrames, Int(pending.frameLength))
      fade(pending, from: Int(pending.frameLength) - n, count: n, rising: false)
    }
    for ch in 0..<Int(pcm.channelCount) { quiet.floatChannelData![ch].update(repeating: 0, count: frames) }
    quiet.frameLength = AVAudioFrameCount(frames)
    silent = true
    append(quiet)
    pack()
  }

  private func fade(_ buffer: AVAudioPCMBuffer, from start: Int, count: Int, rising: Bool) {
    let n = min(count, Self.fadeFrames)
    guard n > 0 else { return }
    for ch in 0..<Int(pcm.channelCount) {
      let p = buffer.floatChannelData![ch] + start
      for i in 0..<n {
        let g = Float(i + 1) / Float(n)
        p[rising ? i : n - 1 - i] *= g
      }
    }
  }

  // MARK: Go Live On Phone, screen: the mic (ReplayKit's .audioMic) mixed into the phone's sound

  /// The mic is mixed in while on (Dart's mute turns it off; the phone's sound goes on).
  var micOn = true
  private let micFormat = AVAudioFormat(
    commonFormat: .pcmFormatFloat32, sampleRate: Double(sampleRate), channels: 1, interleaved: false)!
  private var micConverter: AVAudioConverter?
  private var micFrom: AVAudioFormat?
  private var micWaiting: [Float] = []  // 48 kHz mono, mixed into the next sound that goes out
  private var micHeard: [Float] = []  // the same samples before the gate (for [bleed]), kept in step with it
  private var micRawPeak: Float = 0, gameRawPeak: Float = 0  // loudest raw mic / game since the log last asked
  private var gateFrames = 0, gateOpenFrames = 0
  private var duckSum: Double = 0, duckCount = 0  // own count: [takeMixStats] clears mixedFrames first
  static let micMost = 14_400  // 0.3 s: older mic sound is dropped (the two clocks drift apart slowly)

  func mixIn(_ sample: CMSampleBuffer) {
    guard !failed, let format = CMSampleBufferGetFormatDescription(sample),
      let asbd = CMAudioFormatDescriptionGetStreamBasicDescription(format)
    else { return }
    let frames = AVAudioFrameCount(CMSampleBufferGetNumSamples(sample))
    guard frames > 0 else { return }
    var desc = asbd.pointee
    guard let from = AVAudioFormat(streamDescription: &desc),
      let input = AVAudioPCMBuffer(pcmFormat: from, frameCapacity: frames)
    else { return }
    input.frameLength = frames
    guard CMSampleBufferCopyPCMDataIntoAudioBufferList(
      sample, at: 0, frameCount: Int32(frames), into: input.mutableAudioBufferList) == noErr
    else { return }
    let at = CMSampleBufferGetPresentationTimeStamp(sample).seconds
    if firstTime == nil {
      // no phone sound yet: the mic starts the stream's sound clock (the filler then carries it)
      firstTime = at
      lag = CMClockGetTime(CMClockGetHostTimeClock()).seconds - at
      ShareLog.write("sound: the mic started the sound clock")
    }
    guard micOn else {
      micHeard.removeAll()
      return micWaiting.removeAll()
    }
    if micFrom != from {
      micConverter = AVAudioConverter(from: from, to: micFormat)
      micFrom = from
      ShareLog.write("mic: \(Int(desc.mSampleRate)) Hz, \(desc.mChannelsPerFrame) ch -> mixed into the stream's sound")
    }
    guard let micConverter,
      let out = AVAudioPCMBuffer(
        pcmFormat: micFormat, frameCapacity: AVAudioFrameCount(Double(frames) * micFormat.sampleRate / from.sampleRate) + 64)
    else { return }
    var given = false
    var error: NSError?
    micConverter.convert(to: out, error: &error) { _, status in
      if given {
        status.pointee = .noDataNow
        return nil
      }
      given = true
      status.pointee = .haveData
      return input
    }
    guard error == nil, out.frameLength > 0, let p = out.floatChannelData?[0] else { return }
    let count = Int(out.frameLength)
    for i in 0..<count { micRawPeak = max(micRawPeak, abs(p[i])) }
    if cleanMic {
      // a voice holding the gate open is not finger rubbing (iPad test 2026-12-16: 46 rubs cut in 220 s, many of
      // them words, which made the voice choppy and thin)
      noiseCut.voiceOpen = gateOn && micGate.isOpen
      noiseCut.run(p, count: count)
    }
    // what the mic hears before the gate: [bleed] learns from this, or a shut gate taught it near silence and the
    // speaker-bleed guard switched itself off (mic hears the game at -50..-71 dB in the 2026-12-16 log)
    micHeard.append(contentsOf: UnsafeBufferPointer(start: p, count: count))
    if gateOn {
      micGate.run(out)
      gateFrames += count
      if micGate.isOpen { gateOpenFrames += count }
    }
    micWaiting.append(contentsOf: UnsafeBufferPointer(start: p, count: count))
    if micWaiting.count > Self.micMost { micWaiting.removeFirst(micWaiting.count - Self.micMost) }
    if micHeard.count > Self.micMost { micHeard.removeFirst(micHeard.count - Self.micMost) }
  }

  /// Go Live On Phone, Screen: the voice always on top (user 2026-12-10, same as Android PR 1706): mic +6 dB with a
  /// soft limit, the phone's own sound at -6 dB, ducking to about -24 dB while the streamer talks (down in 5 ms,
  /// held 0.6 s after the last word, back up over about 250 ms).
  var voiceFirst = false
  private var talkLevel: Float = 0
  private var heardLevel: Float = 0  // [talkLevel] before the gate
  private var talkHold = 0
  private var duck: Float = 0.5
  /// Game sound the mic hears from the phone's own speaker (iPad test 2026-12-15: no headphones, the game ducked
  /// itself 95% of the time). [gameLevel] follows the game like [talkLevel] follows the mic; [bleed] is the lowest
  /// mic/game ratio seen lately (drops at once, climbs over ~6 s), so only a voice well above the bleed counts as talking.
  private var gameLevel: Float = 0
  private var bleed: Float = 0.3
  /// For the 10 s log: how loud the speaker's game is in the mic, in dB under the game itself.
  var bleedDb: Int { Int((20 * log10(max(bleed, 0.0001))).rounded()) }
  /// For the 10 s log: where Screen's mic gate opens right now (follows the streamer's voice).
  var micOpenDb: Int { micGate.openDb }
  /// Samples spent ducked / mixed since the log last asked (for the 10 s line).
  private var duckedFrames = 0, mixedFrames = 0

  /// For the 10 s log: share of the time the game was ducked under the voice, and taps and rubs the mic filter ducked.
  func takeMixStats() -> (duckedPct: Int, taps: Int, rubs: Int) {
    defer { duckedFrames = 0; mixedFrames = 0 }
    let pct = mixedFrames > 0 ? duckedFrames * 100 / mixedFrames : 0
    return (pct, cleanMic ? noiseCut.takeTaps() : 0, cleanMic ? noiseCut.takeRubs() : 0)
  }

  /// For the 10 s log, Screen: the game and the mic as they reach us, how much of the time the mic gate was open,
  /// and the game's average level in our mix (0 dB = untouched), so a quieter game shows where it came from.
  func takeRawLine() -> String {
    func db(_ x: Float) -> String { x > 0.0001 ? String(format: "%.0f dBFS", 20 * log10(Double(x))) : "silent" }
    let gate = gateFrames > 0 ? "\(gateOpenFrames * 100 / gateFrames)%" : "?"
    let mix = duckCount > 0 ? String(format: "%.0f dB", 20 * log10(max(duckSum / Double(duckCount), 0.0001))) : "?"
    defer { micRawPeak = 0; gameRawPeak = 0; gateFrames = 0; gateOpenFrames = 0; duckSum = 0; duckCount = 0 }
    return "game comes in at \(db(gameRawPeak)), mic comes in at \(db(micRawPeak)), gate open \(gate), game in the mix \(mix)"
  }

  /// Adds waiting mic sound into [buffer] (both channels).
  private func mixMic(into buffer: AVAudioPCMBuffer) {
    if voiceFirst { return mixVoiceFirst(into: buffer) }
    let n = min(Int(buffer.frameLength), micWaiting.count)
    guard n > 0 else { return }
    var loudest: Float = 0, voicePeak: Float = 0
    for i in 0..<n { voicePeak = max(voicePeak, abs(micWaiting[i])) }
    for ch in 0..<Int(pcm.channelCount) {
      let p = buffer.floatChannelData![ch]
      for i in 0..<n {
        p[i] = max(-1, min(1, p[i] + micWaiting[i]))
        loudest = max(loudest, abs(p[i]))
      }
    }
    micWaiting.removeFirst(n)
    peak = max(peak, loudest)
    meter = max(meter, loudest)
    micMeter = max(micMeter, voicePeak)
  }

  private func mixVoiceFirst(into buffer: AVAudioPCMBuffer) {
    let frames = Int(buffer.frameLength)
    let n = min(frames, micWaiting.count)
    let rate = Float(Self.sampleRate)
    let follow = 1 - exp(-1 / (0.005 * rate)), fall = 1 - exp(-1 / (0.08 * rate))
    let down = 1 - exp(-1 / (0.005 * rate)), up = 1 - exp(-1 / (0.25 * rate))
    let hold = Int(0.6 * rate)
    let bleedUp = 1 - exp(-1 / (6 * rate))
    let gameFall = 1 - exp(-1 / (0.3 * rate))  // slower than the mic: covers the speaker-to-mic delay
    let game0 = buffer.floatChannelData![0]
    // Screen: only sound loud enough to open the mic gate (lifted like the voice) counts as talking, so what the
    // shut gate lets through (far voices, the room) can't duck the game
    // Screen's raw mic needs less lift than the camera's (iPad 2026-12-16: +6 dB also doubled the room noise)
    let lift: Float = cleanMic ? 1.6 : 2  // +4 dB / +6 dB
    let talkAt: Float = gateOn && cleanMic ? max(0.012, micGate.openNow * lift * 0.7) : 0.012
    let heard = min(n, micHeard.count)
    var loudest: Float = 0, voicePeak: Float = 0
    for i in 0..<frames {
      let voice = i < n ? micWaiting[i] * lift : 0
      let a = abs(voice)
      talkLevel += (a - talkLevel) * (a > talkLevel ? follow : fall)
      let h = i < heard ? abs(micHeard[i]) * lift : a
      heardLevel += (h - heardLevel) * (h > heardLevel ? follow : fall)
      let g = abs(game0[i])
      gameLevel += (g - gameLevel) * (g > gameLevel ? follow : gameFall)
      if gameLevel > 0.01 {  // game audible: learn how much of it the mic picks up (before the gate)
        let ratio = min(heardLevel / gameLevel, 4)
        bleed += (ratio - bleed) * (ratio < bleed ? follow : bleedUp)
      }
      // loud enough to open the gate, and at least ~8 dB over the game the mic hears from the speaker
      let talking = talkLevel > talkAt && heardLevel > gameLevel * bleed * 2.5
      if talking { talkHold = hold } else if talkHold > 0 { talkHold -= 1 }
      // -24 dB while talking, else -6 dB (user 2026-12-11: -16 dB wasn't heard as ducking under a loud game)
      let target: Float = talkHold > 0 ? 0.063 : 0.5
      duck += (target - duck) * (target < duck ? down : up)
      mixedFrames += 1
      duckSum += Double(duck / 0.5)  // 1 = the game's normal place in the mix
      duckCount += 1
      if talkHold > 0 { duckedFrames += 1 }
      let v = Self.softLimit(voice)
      voicePeak = max(voicePeak, abs(v))
      for ch in 0..<Int(pcm.channelCount) {
        let p = buffer.floatChannelData![ch]
        p[i] = Self.softLimit(p[i] * duck + v)
        loudest = max(loudest, abs(p[i]))
      }
    }
    if n > 0 { micWaiting.removeFirst(n) }
    if heard > 0 { micHeard.removeFirst(heard) }
    peak = max(peak, loudest)
    meter = max(meter, loudest)
    micMeter = max(micMeter, voicePeak)
  }

  /// Straight up to 0.7, then bends smoothly toward 1 (no hard clipping).
  static func softLimit(_ x: Float) -> Float {
    let a = abs(x)
    guard a > 0.7 else { return x }
    return (x < 0 ? -1 : 1) * (0.7 + 0.3 * tanh((a - 0.7) / 0.3))
  }

  private func append(_ buffer: AVAudioPCMBuffer) {
    mixMic(into: buffer)
    addSounds?(buffer)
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


/// Mic clean-up for Go Live On Phone: first a low cut (below about 100 Hz: the thumps and rubbing of a phone held in
/// the hand, desk knocks, hum; a voice keeps its body), then a noise gate that opens when the sound stays past about
/// -38 dBFS for a moment (a key click is too short), holds 0.45 s after it falls, then closes over 0.25 s down to
/// -26 dB. Screen's mic goes through [NoiseCut] first, so the room is already quiet when the gate hears it. It follows the
/// loudest channel and changes every channel the same. A few multiplies per sample.
struct MicGate {
  private static let open: Float = 0.012  // about -38 dBFS (a soft voice still opens it; room hum stays under)
  private static let close: Float = 0.006  // about -44 dBFS
  private static let floor: Float = 0.05  // -26 dB when shut (the starts and ends of words still come through)
  /// Screen's mic (bottom mic, no iOS voice processing): only a voice close to the phone opens it, and it shuts
  /// much deeper (user 2026-12-11: voices and noise far away came through). Camera keeps the softer settings.
  private let openAt: Float, closeAt: Float, shutTo: Float, lowHz: Float
  private let strict: Bool
  /// Screen: how loud the streamer's own voice has been lately (rises at once while the gate is open, falls over
  /// ~20 s). The gate only opens for sound within ~14 dB of it, so voices and noises far from the phone stay out
  /// (iPad test 2026-12-15: "the mic picked up every sound that is far away"; the iPad's mics hear the whole room).
  private var voice: Float = 0
  /// For the 10 s log: the open point right now, in dBFS.
  var openDb: Int { Int((20 * log10(max(openNow, 0.0001))).rounded()) }
  private(set) var openNow: Float = 0.025
  init(strict: Bool = false) {
    self.strict = strict
    // Screen: 90 Hz since 2026-12-16 (iPad: 150 Hz took the body out of the voice; NoiseCut and the tap/rub checks deal
    // with handling noise now)
    lowHz = strict ? 90 : 100
    openAt = strict ? 0.025 : Self.open  // about -32 dBFS
    closeAt = strict ? 0.0126 : Self.close  // about -38 dBFS
    shutTo = strict ? 0.016 : Self.floor  // -36 dB when shut
  }
  private var level: Float = 0  // follows the sound: quick up, slow down
  private var gain: Float = 1
  private var holdLeft = 0
  private var shut = false
  /// The voice holds the gate open right now.
  var isOpen: Bool { !shut }

  // low cut: 2nd-order Butterworth high-pass, state per channel (at most 2)
  private var lowRate: Float = 0
  private var b0: Float = 1, b1: Float = 0, b2: Float = 0, a1: Float = 0, a2: Float = 0
  private var x1: [Float] = [0, 0], x2: [Float] = [0, 0], y1: [Float] = [0, 0], y2: [Float] = [0, 0]

  private mutating func lowCut(_ data: UnsafePointer<UnsafeMutablePointer<Float>>, channels: Int, frames: Int, rate: Float) {
    if rate != lowRate {
      lowRate = rate
      let w = 2 * Float.pi * lowHz / rate
      let q: Float = 0.7071
      let alpha = sin(w) / (2 * q)
      let a0 = 1 + alpha
      b0 = (1 + cos(w)) / 2 / a0
      b1 = -(1 + cos(w)) / a0
      b2 = b0
      a1 = -2 * cos(w) / a0
      a2 = (1 - alpha) / a0
    }
    for ch in 0..<min(channels, 2) {
      let p = data[ch]
      var px1 = x1[ch], px2 = x2[ch], py1 = y1[ch], py2 = y2[ch]
      for i in 0..<frames {
        let x = p[i]
        let y = b0 * x + b1 * px1 + b2 * px2 - a1 * py1 - a2 * py2
        px2 = px1
        px1 = x
        py2 = py1
        py1 = y
        p[i] = y
      }
      x1[ch] = px1
      x2[ch] = px2
      y1[ch] = py1
      y2[ch] = py2
    }
  }

  mutating func run(_ buffer: AVAudioPCMBuffer) {
    guard let data = buffer.floatChannelData else { return }
    let rate = Float(buffer.format.sampleRate)
    let channels = Int(buffer.format.channelCount)
    lowCut(data, channels: channels, frames: Int(buffer.frameLength), rate: rate)
    let up = 1 - exp(-1 / (0.012 * rate))  // level rises in ~12 ms: a key click (a few ms) can't open it, a word can
    let down = 1 - exp(-1 / (0.06 * rate))  // and falls in ~60 ms
    let opening = 1 - exp(-1 / (0.004 * rate))  // gain opens in ~4 ms
    // held 0.45 s after the voice drops and closing over ~250 ms, so the gaps between words and soft word endings
    // aren't cut (user 2026-12-11: speech felt cut at 0.25 s / 150 ms)
    let closing = 1 - exp(-1 / (0.25 * rate))
    let hold = Int(0.45 * rate)
    let voiceFall = 1 - exp(-1 / (20 * rate))
    for i in 0..<Int(buffer.frameLength) {
      var loud: Float = 0
      for ch in 0..<channels { loud = max(loud, abs(data[ch][i])) }
      level += (loud - level) * (loud > level ? up : down)
      var openPoint = openAt, closePoint = closeAt
      if strict {
        if !shut, level > voice { voice = level } else { voice -= voice * voiceFall }
        openPoint = max(openAt, voice * 0.2)  // within ~14 dB of the streamer's own voice
        closePoint = max(closeAt, openPoint * 0.5)
        openNow = openPoint
      }
      if level > openPoint {
        shut = false
        holdLeft = hold
      } else if level < closePoint {
        if holdLeft > 0 { holdLeft -= 1 } else { shut = true }
      }
      let target: Float = shut ? shutTo : 1
      gain += (target - gain) * (target > gain ? opening : closing)
      for ch in 0..<channels { data[ch][i] *= gain }
    }
  }
}


/// Steady-noise remover for a 48 kHz mono mic (Go Live On Phone, Screen). Spectral subtraction: 512-sample frames
/// with half overlap (about 11 ms late in all), each bin's noise level follows the quietest the bin has been (it
/// drops at once, creeps up about 2 dB a second, so a long talk doesn't teach it the voice), and each bin is turned
/// down by how much of it is noise, never below -20 dB (fans, hum, room hiss, traffic go; the voice stays). Gains
/// are smoothed over time so what's left doesn't warble. Above 9 kHz everything is turned down a further 8 dB (key
/// clicks and rubbing live up there; a voice barely does). Two FFTs per 256 samples: well under 1% of a core.
final class NoiseCut {
  private static let size = 512
  private static let hop = 256
  private static let log2n = vDSP_Length(9)
  // Gentler since 2026-12-16 (iPad, built-in mic: the voice came out thin and the left-over noise warbled): -12 dB
  // at most and less over-subtraction, so the voice keeps its body and what's left of the room is a steady hush.
  private static let floor: Float = 0.25  // -12 dB at most
  private static let over: Float = 1.8  // take out a bit more than the noise guess (it reads low on purpose)
  private static let topCut: Float = 0.7  // above 9 kHz: -3 dB (was -8 dB, which dulled the voice)
  private let setup = vDSP_create_fftsetup(NoiseCut.log2n, FFTRadix(kFFTRadix2))
  private let window: [Float] = (0..<NoiseCut.size).map {
    sqrt(0.5 - 0.5 * cos(2 * Float.pi * Float($0) / Float(NoiseCut.size)))  // root Hann both ways = Hann, sums to 1
  }
  private let real = UnsafeMutablePointer<Float>.allocate(capacity: NoiseCut.size / 2)
  private let imag = UnsafeMutablePointer<Float>.allocate(capacity: NoiseCut.size / 2)
  private var frame = [Float](repeating: 0, count: NoiseCut.size)
  private var work = [Float](repeating: 0, count: NoiseCut.size)
  private var overlap = [Float](repeating: 0, count: NoiseCut.size)
  private var noise = [Float](repeating: 0, count: NoiseCut.size / 2 + 1)
  private var smooth = [Float](repeating: 0, count: NoiseCut.size / 2 + 1)
  private var gain = [Float](repeating: 1, count: NoiseCut.size / 2 + 1)
  private var waitingIn: [Float] = []
  private var waitingOut = [Float](repeating: 0, count: NoiseCut.hop)  // one hop of silence first: always enough out
  private var frames = 0
  /// Taps on the screen and fingers moving on the phone (user 2026-12-11: the Screen mic sits under the fingers):
  /// a click is a sudden, short, flat (noise-like) burst in the low-mid range, where a voice is harmonic (peaky).
  /// [bodyLevel] follows the 150 Hz-4 kHz power slowly; a frame far above it that is also flat is ducked for a few
  /// hops (about 20 ms), even while talking.
  private var bodyLevel: Float = 0
  private var lastSum: Float = 0
  private var tapLeft = 0
  private var tapMaybe: Float = 0  // loudest hop of what looked like a tap, waiting for a fall to confirm it
  private var tapWait = 0  // hops left to see that fall
  private var taps = 0  // ducked taps since the log last read them
  private var rubRun = 0  // hops in a row that sounded like rubbing
  private var rubLeft = 0  // hops the rub duck still holds
  private var rubGain: Float = 1
  private var rubs = 0  // rubs ducked since the log last read them
  /// Set before each [run]: the voice holds the mic gate open, so loud flat sound now is the voice, not rubbing.
  var voiceOpen = false
  private static let rubFlat: Float = 0.35  // 150 Hz-3 kHz flatness: rubbing is noise-like there, a voiced word is
  // peaky, and an "s" or "f" has little down there
  private static let rubJump: Float = 3  // about 5 dB above the recent level
  private static let rubAfter = 3  // ~15 ms of it first, so a "p" or "t" burst passes
  private static let rubDuck: Float = 0.15  // -16 dB
  private static let rubHold = 6  // ~30 ms after it stops
  private static let tapJump: Float = 6  // about 8 dB above the recent level
  private static let tapFlat: Float = 0.3  // spectral flatness above this = noise-like (voice is usually under 0.15)
  private static let tapDuck: Float = 0.03  // -30 dB
  private static let tapHops = 11  // about 60 ms: a tap on glass right by the mic rings for several hops
  private static let tapSnap: Float = 4  // 6 dB up within one hop (5 ms): a snap, where a voice swells over 20-50 ms
  private static let tapFall: Float = 0.25  // a click falls 6 dB from its peak within ~10 ms; the start of a word doesn't
  private static let tapFirst: Float = 0.3  // about -10 dB on the hops that are still being checked

  /// Taps ducked since last asked (for the 10 s log line).
  func takeTaps() -> Int {
    defer { taps = 0 }
    return taps
  }

  /// Finger rubs and phone handling ducked since last asked (for the 10 s log line).
  func takeRubs() -> Int {
    defer { rubs = 0 }
    return rubs
  }

  deinit {
    if let setup { vDSP_destroy_fftsetup(setup) }
    real.deallocate()
    imag.deallocate()
  }

  /// Cleans [count] samples in place (they come out about 11 ms later than they went in).
  func run(_ samples: UnsafeMutablePointer<Float>, count: Int) {
    guard setup != nil, count > 0 else { return }
    waitingIn.append(contentsOf: UnsafeBufferPointer(start: samples, count: count))
    var used = 0
    while waitingIn.count - used >= Self.hop {
      step(Array(waitingIn[used..<(used + Self.hop)]))
      used += Self.hop
    }
    waitingIn.removeFirst(used)
    let n = min(count, waitingOut.count)
    for i in 0..<n { samples[i] = waitingOut[i] }
    for i in n..<count { samples[i] = 0 }
    waitingOut.removeFirst(n)
  }

  private func step(_ hop: [Float]) {
    let size = Self.size, half = size / 2, h = Self.hop
    frame.removeFirst(h)
    frame.append(contentsOf: hop)
    for i in 0..<size { work[i] = frame[i] * window[i] }
    var split = DSPSplitComplex(realp: real, imagp: imag)
    work.withUnsafeBufferPointer { w in
      w.baseAddress!.withMemoryRebound(to: DSPComplex.self, capacity: half) {
        vDSP_ctoz($0, 2, &split, 1, vDSP_Length(half))
      }
    }
    vDSP_fft_zrip(setup!, &split, 1, Self.log2n, FFTDirection(FFT_FORWARD))
    frames += 1
    let learning = frames <= 20  // the first ~0.1 s: take the room as it is
    let rise: Float = 1.003  // about 2.4 dB a second
    let hz = Float(AudioEncoder.sampleRate) / Float(size)
    // tap check on the 150 Hz-8 kHz bins: total power and flatness (geometric / arithmetic mean)
    let lo = max(1, Int(150 / hz)), hi = min(half - 1, Int(8_000 / hz))
    var sum: Float = 0, logSum: Float = 0
    for k in lo...hi {
      let p = real[k] * real[k] + imag[k] * imag[k] + 1e-12
      sum += p
      logSum += log(p)
    }
    let count = Float(hi - lo + 1)
    let flatness = exp(logSum / count) / (sum / count)
    // rub check on 150 Hz-3 kHz: fingers moving on the phone and the phone shifting in the hand are noise-like and
    // last (not a tap); voiced speech is harmonic there (user 2026-12-11: "still hear when my fingers move around")
    let top3k = min(hi, Int(3_000 / hz))
    var lowSum: Float = 0, lowLog: Float = 0
    for k in lo...top3k {
      let p = real[k] * real[k] + imag[k] * imag[k] + 1e-12
      lowSum += p
      lowLog += log(p)
    }
    let lowCount = Float(top3k - lo + 1)
    let lowFlat = exp(lowLog / lowCount) / (lowSum / lowCount)
    let rubbing = !learning && !voiceOpen && bodyLevel > 0 && sum > bodyLevel * Self.rubJump && lowFlat > Self.rubFlat
    rubRun = rubbing ? rubRun + 1 : 0
    if rubRun >= Self.rubAfter {
      if rubLeft == 0 { rubs += 1 }
      rubLeft = Self.rubHold
    }
    // raw power of the newest hop alone (the FFT frame overlaps two hops, so it can't see a fall that quick)
    var hopPower: Float = 0
    for x in hop { hopPower += x * x }
    hopPower /= Float(h)
    // a tap: far above the recent level AND either noise-like or a sudden snap (user 2026-12-11: taps on glass
    // still came through; they ring, so flatness alone missed them). Then it has to fall 6 dB within two hops
    // (S25 log 2026-12-11: jumps alone also fired on word starts and cut the voice; Briar's Android PR 1771).
    var checking = false
    if tapWait > 0 {
      tapWait -= 1
      if hopPower < tapMaybe * Self.tapFall {
        if tapLeft == 0 { taps += 1 }
        tapLeft = Self.tapHops
        tapWait = 0
      } else {
        tapMaybe = max(tapMaybe, hopPower)  // a tap can start late in a hop, so its peak may be the next one
        checking = tapWait > 0
      }
    } else if tapLeft == 0, !learning, bodyLevel > 0, sum > bodyLevel * Self.tapJump,
      flatness > Self.tapFlat || sum > lastSum * Self.tapSnap
    {
      tapMaybe = max(hopPower, 1e-12)
      tapWait = 2
      checking = true
    }
    lastSum = sum
    // the level follows slowly, and not through a tap (so a run of taps doesn't lift it)
    if tapLeft == 0, !checking, rubRun == 0, rubLeft == 0 {
      bodyLevel = bodyLevel == 0 ? sum : bodyLevel * 0.95 + sum * 0.05
    }
    // rub duck eases in over ~2 hops and out over ~4, so it doesn't click
    let rubTarget: Float = rubLeft > 0 ? Self.rubDuck : 1
    rubGain += (rubTarget - rubGain) * (rubTarget < rubGain ? 0.5 : 0.25)
    if rubLeft > 0 { rubLeft -= 1 }
    let duck: Float = (tapLeft > 0 ? Self.tapDuck : checking ? Self.tapFirst : 1) * rubGain
    if tapLeft > 0 { tapLeft -= 1 }
    for k in 0...half {
      let re = k == 0 ? real[0] : (k == half ? imag[0] : real[k])
      let im = k == 0 || k == half ? 0 : imag[k]
      let power = re * re + im * im
      smooth[k] = learning && frames == 1 ? power : smooth[k] * 0.7 + power * 0.3
      if learning {
        noise[k] = frames == 1 ? smooth[k] : max(noise[k], smooth[k])
      } else if smooth[k] < noise[k] {
        noise[k] = smooth[k]
      } else {
        noise[k] = noise[k] * rise + 1e-12
      }
      var g = 1 - Self.over * noise[k] / max(power, 1e-12)
      g = max(Self.floor, min(1, g))
      g = g > gain[k] ? gain[k] * 0.4 + g * 0.6 : gain[k] * 0.6 + g * 0.4  // opens a little quicker than it shuts
      gain[k] = g
      let top: Float = (Float(k) * hz > 9_000 ? Self.topCut : 1) * duck
      if k == 0 { real[0] *= g * top } else if k == half { imag[0] *= g * top } else {
        real[k] *= g * top
        imag[k] *= g * top
      }
    }
    vDSP_fft_zrip(setup!, &split, 1, Self.log2n, FFTDirection(FFT_INVERSE))
    work.withUnsafeMutableBufferPointer { w in
      w.baseAddress!.withMemoryRebound(to: DSPComplex.self, capacity: half) {
        vDSP_ztoc(&split, 1, $0, 2, vDSP_Length(half))
      }
    }
    let scale = 1 / Float(2 * size)
    for i in 0..<size { overlap[i] += work[i] * scale * window[i] }
    waitingOut.append(contentsOf: overlap[0..<h])
    overlap.removeFirst(h)
    overlap.append(contentsOf: [Float](repeating: 0, count: h))
  }
}
