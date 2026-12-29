import AVFoundation
enum PhoneLog { static func write(_ s: String) { print("log:", s) } }
enum ShareLog { static func write(_ s: String) { print("log:", s) } }
let RATE = 48000.0
var bad = 0
func check(_ ok: Bool, _ s: String) { print(ok ? "  ok  " : "  BAD ", s); if !ok { bad += 1 } }
func tone(_ hz: Double, _ secs: Double, ch: Int, rate: Double, url: URL, settings: [String: Any]) {
  let f = AVAudioFormat(standardFormatWithSampleRate: rate, channels: AVAudioChannelCount(ch))!
  let n = Int(secs * rate); let b = AVAudioPCMBuffer(pcmFormat: f, frameCapacity: AVAudioFrameCount(n))!
  b.frameLength = AVAudioFrameCount(n)
  for c in 0..<ch { for i in 0..<n { b.floatChannelData![c][i] = 0.5 * sinf(Float(2 * Double.pi * hz * Double(i) / rate)) } }
  let file = try! AVAudioFile(forWriting: url, settings: settings); try! file.write(from: b)
}
func power(_ x: [Float], _ hz: Double) -> Double {  // the tone's size
  var a = 0.0, b = 0.0
  for (i, v) in x.enumerated() { let w = 2 * Double.pi * hz * Double(i) / RATE; a += Double(v) * cos(w); b += Double(v) * sin(w) }
  return 2 * (a * a + b * b).squareRoot() / Double(max(1, x.count))
}
let dir = FileManager.default.temporaryDirectory
let mono = dir.appendingPathComponent("mono.m4a"), wav = dir.appendingPathComponent("st.wav")
tone(1000, 1.0, ch: 1, rate: 44100, url: mono, settings: [AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: 44100.0, AVNumberOfChannelsKey: 1])
tone(2000, 0.5, ch: 2, rate: 48000, url: wav, settings: [AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: 48000.0, AVNumberOfChannelsKey: 2, AVLinearPCMBitDepthKey: 16])
var events: [String] = []
func open(_ id: String, _ u: URL, _ v: Float = 1) -> PhoneSounds.Playing? {
  let s = DispatchSemaphore(value: 0); var got: PhoneSounds.Playing?
  PhoneSounds.open(id: id, path: u.path, volume: v) { got = $0; s.signal() }; s.wait(); return got
}
func blank(_ n: Int) -> AVAudioPCMBuffer {
  let b = AVAudioPCMBuffer(pcmFormat: PhoneSounds.format, frameCapacity: AVAudioFrameCount(n))!
  b.frameLength = AVAudioFrameCount(n)
  for c in 0..<2 { b.floatChannelData![c].update(repeating: 0, count: n) }
  return b
}
let pads = PhoneSounds()
pads.onChange = { id, on, ms in events.append("\(id) \(on) \(ms)") }
func run(_ blocks: [Int], silent: Bool = false) -> ([Float], [Float]) {
  var l: [Float] = [], r: [Float] = []
  for n in blocks { let b = blank(n); pads.mix(into: b, silent: silent)
    l += UnsafeBufferPointer(start: b.floatChannelData![0], count: n); r += UnsafeBufferPointer(start: b.floatChannelData![1], count: n) }
  return (l, r)
}
print("Sounds")
pads.play(open("a", mono)!)
let sizes = Array(repeating: [1024, 960, 37, 2400, 1115], count: 10).flatMap { $0 }
let (l, r) = run(sizes)
let mid = Array(l[9600..<38400]), midR = Array(r[9600..<38400])
let want = 0.5 * 0.708
check(abs(power(mid, 1000) - want) < 0.03, "a mono 44.1 kHz m4a: left \(power(mid, 1000)), should be \(want)")
check(abs(power(midR, 1000) - want) < 0.03, "... right \(power(midR, 1000))")
check(events.first?.hasPrefix("a true 1") == true && events.count == 2 && events.last!.hasPrefix("a false"), "events \(events)")
check(l.suffix(3000).allSatisfy { $0 == 0 }, "silent after its end")
events = []
pads.play(open("b", wav)!); _ = run([4800]); pads.play(open("b", wav)!); _ = run([1024, 1024])
check(events == ["b true 500", "b true 500"], "tapped again: \(events)")
pads.stop(nil); let (s1, _) = run([1024]); let (s2, _) = run([1024])
check(events.last == "b false 500" && s2.allSatisfy { $0 == 0 } && abs(s1.last!) < 0.01, "stop all fades: \(events)")
events = []; pads.play(open("c", wav)!); _ = run([1024], silent: true)
check(events == ["c true 500", "c false 500"], "Stand By ends it: \(events)")
check(open("x", dir.appendingPathComponent("none.m4a")) == nil, "a missing file is refused")
for i in 0..<12 { pads.play(open("m\(i)", wav)!) }
let (loud, _) = run([1024, 1024, 1024])
check(loud.allSatisfy { abs($0) <= 1 && $0.isFinite }, "twelve at once stay under full scale (\(loud.map { abs($0) }.max()!))")
pads.stop(nil); _ = run([512])

print("The whole way: a mic at 44.1 kHz mono into AAC")
func mic(_ hz: Double, from: Int, count: Int) -> CMSampleBuffer {
  var d = AudioStreamBasicDescription(mSampleRate: 44100, mFormatID: kAudioFormatLinearPCM, mFormatFlags: kAudioFormatFlagIsSignedInteger | kAudioFormatFlagIsPacked,
    mBytesPerPacket: 2, mFramesPerPacket: 1, mBytesPerFrame: 2, mChannelsPerFrame: 1, mBitsPerChannel: 16, mReserved: 0)
  var f: CMAudioFormatDescription?; CMAudioFormatDescriptionCreate(allocator: nil, asbd: &d, layoutSize: 0, layout: nil, magicCookieSize: 0, magicCookie: nil, extensions: nil, formatDescriptionOut: &f)
  var pcm = (0..<count).map { i -> Int16 in var v = 0.0; for n in 1...8 { v += sin(2 * Double.pi * hz * Double(n) * Double(from + i) / 44100 + Double(n * n)) }; return Int16(v * 1200) }
  var block: CMBlockBuffer?
  CMBlockBufferCreateWithMemoryBlock(allocator: nil, memoryBlock: nil, blockLength: count * 2, blockAllocator: nil, customBlockSource: nil, offsetToData: 0, dataLength: count * 2, flags: kCMBlockBufferAssureMemoryNowFlag, blockBufferOut: &block)
  CMBlockBufferReplaceDataBytes(with: &pcm, blockBuffer: block!, offsetIntoDestination: 0, dataLength: count * 2)
  var s: CMSampleBuffer?
  CMAudioSampleBufferCreateReadyWithPacketDescriptions(allocator: nil, dataBuffer: block!, formatDescription: f!, sampleCount: count, presentationTimeStamp: CMTime(value: CMTimeValue(from), timescale: 44100), packetDescriptions: nil, sampleBufferOut: &s)
  return s!
}
func pitch(_ x: [Float]) -> Double {
  var best = 0, top = -Float.infinity; let n = 8192
  var all: [Float] = []
  for lag in 90..<700 { var s: Float = 0; for i in 0..<n { s += x[i] * x[i + lag] }; all.append(s); top = max(top, s) }
  for (i, v) in all.enumerated() where i > 0 && i < all.count - 1 && v > top * 0.9 && v >= all[i - 1] && v >= all[i + 1] { best = i + 90; break }
  return RATE / Double(max(1, best))
}
func session(_ recipe: [String: Any]?, sound: Bool) -> [Float] {
  let enc = AudioEncoder(); enc.gateOn = true; enc.boostMain = true
  let v = PhoneVoice(), p = PhoneSounds(); v.set(recipe)
  var out: [Float] = []; var frames = 0; var last = -1.0; var steady = true
  enc.changeVoice = { v.run($0) }
  enc.addSounds = { p.mix(into: $0, silent: false); out += UnsafeBufferPointer(start: $0.floatChannelData![0], count: Int($0.frameLength)) }
  enc.onFrame = { _, t in frames += 1; if last >= 0, abs(t - last - 1024 / 48000) > 0.001 { steady = false }; last = t }
  if sound { p.play(open("s", mono)!) }
  var at = 0
  while at < 88200 { enc.encode(mic(150, from: at, count: 1024)); at += 1024 }
  check(frames > 85 && steady, "\(frames) AAC frames at even times")
  return out
}
let plain = session(nil, sound: false)
check(abs(pitch(Array(plain[24000...])) - 150) < 3, "plain voice \(pitch(Array(plain[24000...]))) Hz")
let deep = session(["pitch": -8.0, "formant": -1.5, "level": 1.07, "blocks": [["block": "tone", "hz": 110, "q": 1, "db": 4]]], sound: false)
check(abs(pitch(Array(deep[24000...])) - 94.5) < 3, "Deep Voice \(pitch(Array(deep[24000...]))) Hz, should be 94.5")
let odd = session(["pitch": NSNull(), "blocks": [["block": "robot"], ["block": "echo", "delays": [90, 170], "decays": [0.35, 0.2]], ["block": "drive", "kind": "atan"]]], sound: true)
check(power(Array(odd[9600..<38400]), 1000) > 0.25, "a sound over the voice (\(power(Array(odd[9600..<38400]), 1000)))")
check(PhoneVoice.blocks.count == 16, "\(PhoneVoice.blocks.count) blocks")
print(bad == 0 ? "ALL GOOD" : "FAILED \(bad)")
exit(bad == 0 ? 0 : 1)
