// Go Live, Camera: the voice changer and the sound board (channel "sprigcast/phoneLive": effects, fx, soundPlay,
// soundStop; Dart: companion/lib/golive). Only the app has these: the ScreenShare extension doesn't build this file.
// Everything here but [PhoneSounds.open] runs on the stream's own work queue (PhoneLiveStream.onWork).
import AVFoundation

/// The mic through a voice recipe, the PC's own: {pitch, formant, mix, level, blocks: [{block, ...}]} (voices.py).
final class PhoneVoice {
  private let voice = sc_voice_new()
  private var on = false

  /// The PC's effect blocks (voices.py). Dart shows only voices whose blocks are all in [blocks].
  static let blocks: [String] = ([
    "low_cut", "high_cut", "band", "tone", "echo", "chorus", "flanger", "phaser", "vibrato", "tremolo", "drive",
    "crunch", "buzz", "compress", "limit", "level",
  ] as [String]).filter { sc_voice_knows($0) == 1 }

  deinit { sc_voice_free(voice) }

  /// Nil: the plain voice. A block this phone can't run is left out, never the whole voice: the streamer asked not to
  /// be heard as themselves.
  func set(_ recipe: [String: Any]?) {
    guard let recipe else {
      sc_voice_off(voice)
      if on { PhoneLog.write("go live: voice changer off") }
      on = false
      return
    }
    func number(_ key: String, _ usual: Double) -> Float { Float((recipe[key] as? NSNumber)?.doubleValue ?? usual) }
    sc_voice_begin(voice, number("pitch", 0), number("formant", 0), number("mix", 0), number("level", 1))
    var missing: [String] = []
    for block in recipe["blocks"] as? [[String: Any]] ?? [] {
      let name = block["block"] as? String ?? "?"
      guard sc_voice_block(voice, name) == 1 else {
        missing.append(name)
        continue
      }
      for (key, value) in block where key != "block" {
        if let word = value as? String {
          sc_voice_word(voice, key, word)
        } else if let list = value as? [NSNumber] {
          for (i, n) in list.enumerated() { sc_voice_number(voice, key, Int32(i), n.doubleValue) }
        } else if let n = value as? NSNumber {
          sc_voice_number(voice, key, 0, n.doubleValue)
        }
      }
    }
    sc_voice_use(voice)
    on = true
    PhoneLog.write(
      "go live: voice changer on" + (missing.isEmpty ? "" : " (left out: \(missing.joined(separator: ", ")))"))
  }

  /// The mic went silent (mute, Privacy Lock): an echo of what was said before never comes out later.
  func forget() { sc_voice_forget(voice) }

  func run(_ buffer: AVAudioPCMBuffer) {
    guard let data = buffer.floatChannelData, buffer.format.channelCount == 2 else { return }
    sc_voice_run(voice, data[0], data[1], Int32(buffer.frameLength))
  }
}

/// The sound board: sounds from files on the phone, over the mic, into the stream only (never the phone's speaker,
/// so the mic can't pick them up).
final class PhoneSounds {
  /// One pad's sound, read from its file as it plays.
  final class Playing {
    let id: String
    let volume: Float
    let ms: Int  // how long it is
    private let file: AVAudioFile
    private let converter: AVAudioConverter
    private let chunk: AVAudioPCMBuffer
    fileprivate var stopping = false

    init?(id: String, path: String, volume: Float, to format: AVAudioFormat) {
      guard let file = try? AVAudioFile(forReading: URL(fileURLWithPath: path)), file.length > 0,
        let converter = AVAudioConverter(from: file.processingFormat, to: format),
        let chunk = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: 4096)
      else { return nil }
      if file.processingFormat.channelCount == 1 { converter.channelMap = [0, 0] }  // both sides
      self.id = id
      self.volume = max(0, min(1, volume))
      ms = Int((Double(file.length) / file.processingFormat.sampleRate * 1000).rounded())
      self.file = file
      self.converter = converter
      self.chunk = chunk
    }

    /// Fills [out] from the file. False once the sound is over ([out] may hold its last part).
    fileprivate func read(_ out: AVAudioPCMBuffer) -> Bool {
      var error: NSError?
      let status = converter.convert(to: out, error: &error) { [file, chunk] _, status in
        chunk.frameLength = 0
        if file.framePosition < file.length { try? file.read(into: chunk) }
        status.pointee = chunk.frameLength > 0 ? .haveData : .endOfStream
        return chunk.frameLength > 0 ? chunk : nil
      }
      return status == .haveData && out.frameLength == out.frameCapacity
    }
  }

  static let most = 8  // at once; one more ends the oldest
  static let format = AVAudioFormat(
    commonFormat: .pcmFormatFloat32, sampleRate: Double(AudioEncoder.sampleRate),
    channels: AVAudioChannelCount(AudioEncoder.channels), interleaved: false)!
  private static let opening = DispatchQueue(label: "sprigcast.golive.sounds", qos: .userInitiated)

  /// A sound started or ended; [ms]: how long it is.
  var onChange: ((_ id: String, _ playing: Bool, _ ms: Int) -> Void)?
  private var playing: [Playing] = []

  /// Opens the file away from the stream's queue. Nil: not a sound iOS can play (it can't play .ogg).
  static func open(id: String, path: String, volume: Float, _ done: @escaping (Playing?) -> Void) {
    opening.async {
      let sound = Playing(id: id, path: path, volume: volume, to: format)
      if sound == nil { PhoneLog.write("go live: a sound couldn't be opened (\((path as NSString).pathExtension))") }
      done(sound)
    }
  }

  /// Tapping a pad again starts its sound over.
  func play(_ sound: Playing) {
    for p in playing where p.id == sound.id { p.stopping = true }
    let going = playing.filter { !$0.stopping }
    if going.count >= Self.most { going[0].stopping = true }
    playing.append(sound)
    onChange?(sound.id, true, sound.ms)
  }

  /// Nil: all of them. They fade out over the next piece of sound (about 20 ms).
  func stop(_ id: String?) {
    for p in playing where id == nil || p.id == id { p.stopping = true }
  }

  /// Adds the sounds to what goes out. [silent] (Stand By, Privacy Lock): they end at once.
  func mix(into buffer: AVAudioPCMBuffer, silent: Bool) {
    guard !playing.isEmpty, buffer.frameLength > 0, let to = buffer.floatChannelData else { return }
    let count = Int(buffer.frameLength)
    var over: [Playing] = []
    if silent {
      over = playing
    } else {
      for p in playing {
        guard let piece = AVAudioPCMBuffer(pcmFormat: Self.format, frameCapacity: buffer.frameLength) else { continue }
        let more = p.read(piece)
        if let from = piece.floatChannelData {
          for ch in 0..<Int(Self.format.channelCount) {
            for i in 0..<Int(piece.frameLength) {
              let fade = p.stopping ? 1 - Float(i + 1) / Float(count) : 1
              to[ch][i] += from[ch][i] * p.volume * AudioEncoder.headroom * fade
            }
          }
        }
        if p.stopping || !more { over.append(p) }
      }
      for ch in 0..<Int(Self.format.channelCount) {
        for i in 0..<count { to[ch][i] = AudioEncoder.softLimit(to[ch][i]) }
      }
    }
    guard !over.isEmpty else { return }
    playing.removeAll { p in over.contains { $0 === p } }
    for p in over where !playing.contains(where: { $0.id == p.id }) { onChange?(p.id, false, p.ms) }
  }
}
