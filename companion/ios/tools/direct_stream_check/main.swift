// Mac-only check of the iPhone direct stream pieces (TSMuxer, VideoEncoder, AudioEncoder) without a phone:
// encodes 4 s of moving test pictures (portrait, then turned to landscape at 2 s) plus a 44.1 kHz int16 tone,
// writes out.ts, and check.py decodes it with PyAV. Run: ./run.sh (needs Xcode command line tools).
import AVFoundation
import CoreImage
import Foundation

enum ShareLog { static func write(_ text: String) { print("log:", text) } }

var muxer = TSMuxer(hasAudio: true)
// ROTATION=1 ./run.sh adds the "SPRG" rotation track (a note on every keyframe) to check players skip it
let useRotation = ProcessInfo.processInfo.environment["ROTATION"] == "1"
muxer.rotationTrack = useRotation
var noteSequence: UInt32 = 0
var out = Data()
let lock = NSLock()
var zero: Double? = nil
func ticks(_ t: Double) -> UInt64 {
  if zero == nil { zero = t - 1 }
  return UInt64((t - zero!) * 90_000)
}

// HEVC=1 ./run.sh checks the HEVC path (stream type 0x24) instead of H.264
let useHEVC = ProcessInfo.processInfo.environment["HEVC"] == "1"
let video = VideoEncoder(longSide: 1280, bitrate: 3_000_000, hevc: useHEVC)
video.onFrame = { data, time, key in
  lock.lock(); muxer.hevc = video.hevc
  let note: (quarterTurns: UInt8, sequence: UInt32)? = useRotation && key ? (1, { noteSequence += 1; return noteSequence }()) : nil
  out.append(muxer.video(data, pts: ticks(time), keyframe: key, rotation: note)); lock.unlock()
}
let audio = AudioEncoder()
audio.onFrame = { data, time in
  lock.lock()
  out.append(muxer.audio(data, pts: ticks(time), sampleRate: AudioEncoder.sampleRate, channels: AudioEncoder.channels))
  lock.unlock()
}

func picture(_ i: Int) -> CVPixelBuffer {
  var pb: CVPixelBuffer?
  CVPixelBufferCreate(nil, 1170, 2532, kCVPixelFormatType_32BGRA,
    [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary, &pb)
  let ctx = CIContext()
  let colour = CIImage(color: CIColor(red: CGFloat(i % 30) / 30, green: 0.5, blue: 0.3))
    .cropped(to: CGRect(x: 0, y: 0, width: 1170, height: 2532))
  let bar = CIImage(color: .white).cropped(to: CGRect(x: 0, y: (i * 40) % 2400, width: 1170, height: 120))
  ctx.render(bar.composited(over: colour), to: pb!)
  return pb!
}

func tone(start: Int, frames: Int) -> CMSampleBuffer {
  var asbd = AudioStreamBasicDescription(
    mSampleRate: 44100, mFormatID: kAudioFormatLinearPCM,
    // big-endian, the way ReplayKit hands over the apps' sound (flags 0xe)
    mFormatFlags: kAudioFormatFlagIsSignedInteger | kAudioFormatFlagIsPacked | kAudioFormatFlagIsBigEndian,
    mBytesPerPacket: 4,
    mFramesPerPacket: 1, mBytesPerFrame: 4, mChannelsPerFrame: 2, mBitsPerChannel: 16, mReserved: 0)
  var format: CMAudioFormatDescription?
  CMAudioFormatDescriptionCreate(allocator: nil, asbd: &asbd, layoutSize: 0, layout: nil, magicCookieSize: 0,
    magicCookie: nil, extensions: nil, formatDescriptionOut: &format)
  var samples = [Int16](repeating: 0, count: frames * 2)
  for f in 0..<frames {
    let v = Int16(8000 * sin(2 * Double.pi * 440 * Double(start + f) / 44100)).bigEndian
    samples[2 * f] = v; samples[2 * f + 1] = v
  }
  var block: CMBlockBuffer?
  let bytes = samples.count * 2
  CMBlockBufferCreateWithMemoryBlock(allocator: nil, memoryBlock: nil, blockLength: bytes, blockAllocator: nil,
    customBlockSource: nil, offsetToData: 0, dataLength: bytes, flags: 0, blockBufferOut: &block)
  _ = samples.withUnsafeBytes { CMBlockBufferReplaceDataBytes(with: $0.baseAddress!, blockBuffer: block!, offsetIntoDestination: 0, dataLength: bytes) }
  var sample: CMSampleBuffer?
  CMAudioSampleBufferCreateReadyWithPacketDescriptions(allocator: nil, dataBuffer: block!, formatDescription: format!,
    sampleCount: frames, presentationTimeStamp: CMTime(value: CMTimeValue(start), timescale: 44100),
    packetDescriptions: nil, sampleBufferOut: &sample)
  return sample!
}

// PAUSE=1 ./run.sh: frames 30-44 (1.0-1.5 s) are the Privacy Pause cover, then pictures again
let usePause = ProcessInfo.processInfo.environment["PAUSE"] == "1"
let base = 1000.0
for i in 0..<120 {  // 4 s at 30 fps
  let t = base + Double(i) / 30
  let turned: CGImagePropertyOrientation = i < 60 ? .up : .left
  if usePause && (30..<45).contains(i) {
    if i == 30 { video.keyframeNext() }
    _ = video.cover(text: "Screen paused", turns: 0, time: t)
  } else {
    if usePause && i == 45 { video.keyframeNext() }
    _ = video.encode(picture(i), orientation: turned, time: t)
  }
  if i % 2 == 0 { audio.encode(tone(start: Int((t - base) * 44100) + Int(base * 44100), frames: 2940)) }
  usleep(10_000)
}
video.close()
Thread.sleep(forTimeInterval: 0.5)
try! out.write(to: URL(fileURLWithPath: "out.ts"))
print("wrote out.ts", out.count, "bytes,", out.count % 188 == 0 ? "whole packets" : "BROKEN PACKETS")
