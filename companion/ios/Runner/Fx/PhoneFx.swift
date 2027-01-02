// Go Live, Camera: the voice changer, the sound board and the Face tab (channel "sprigcast/phoneLive": effects, fx, soundPlay,
// soundStop; Dart: companion/lib/golive). Only the app has these: the ScreenShare extension doesn't build this file.
// Everything here but [PhoneSounds.open] runs on the stream's own work queue (PhoneLiveStream.onWork).
import AVFoundation
import Flutter
import UIKit

/// The mic through a voice recipe, the PC's own: {pitch, formant, mix, level, blocks: [{block, ...}]} (voices.py).
final class PhoneVoice {
  private let voice = sc_voice_new()
  private var on = false

  /// The PC's effect blocks (voices.py). A block here is one the phone runs too.
  static let blocks: [String] = ([
    "low_cut", "high_cut", "band", "tone", "echo", "chorus", "flanger", "phaser", "vibrato", "tremolo", "drive",
    "crunch", "buzz", "shift", "compress", "limit", "level",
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

/// The Face tab: beauty and face paint on the camera's picture (PhoneFaces.h). Dart sends asset names; the pictures are
/// read here, off the main thread.
final class PhoneFace {
  private let faces: OpaquePointer = {
    sc_faces_log_to { words in if let words { PhoneLog.write("go live: " + String(cString: words)) } }
    return sc_faces_new()
  }()
  private let reading = DispatchQueue(label: "sprigcast.golive.face", qos: .userInitiated)
  private var shown: [String] = ["", "", "", ""]  // on [reading]: makeup, its deep copy, paint, its deep copy
  private var fruitShown = "", critterShown = ""  // on [reading]

  /// A face was found, or has been lost for a moment. Called on the camera's queue.
  var onSeen: ((Bool) -> Void)?

  init() {
    sc_faces_on_seen(
      faces,
      { with, found in
        guard let with else { return }
        Unmanaged<PhoneFace>.fromOpaque(with).takeUnretainedValue().onSeen?(found == 1)
      }, Unmanaged.passUnretained(self).toOpaque())
  }

  static let can = sc_faces_can() == 1

  deinit { sc_faces_free(faces) }

  /// `beauty` {smooth, eyes, under, glow, makeup?, makeupDeep?, makeupOpacity}, `face` {paint, deep?, opacity, light,
  /// critter?: {id, ears: [{file, w, h, pivot, boxH, side, size, spread, lift}], bounce, flick, mane?: {file, w, h,
  /// eyes, gap, snug}}}
  /// or {fruit: {id, box, fit, tall, face, body, skin "#rrggbb", turnMost, pictures: [{file, yaw, nod, row?}]}}; nil: off.
  func set(beauty: [String: Any]?, face: [String: Any]?) {
    func number(_ of: [String: Any]?, _ key: String, _ usual: Double, most: Double = 1) -> Float {
      Float(max(0, min(most, (of?[key] as? NSNumber)?.doubleValue ?? usual)))
    }
    sc_faces_touch(
      faces, number(beauty, "smooth", 0), number(beauty, "eyes", 0), number(beauty, "under", 0),
      number(beauty, "glow", 0))
    sc_faces_strength(
      faces, number(beauty, "makeupOpacity", 1), number(face, "opacity", 1), number(face, "light", 0.4, most: 2))
    let names = [beauty?["makeup"], beauty?["makeupDeep"], face?["paint"], face?["deep"]].map { $0 as? String ?? "" }
    reading.async { [self] in
      for (i, name) in names.enumerated() where name != shown[i] {
        shown[i] = name
        put(name, slot: Int32(i / 2), deep: Int32(i % 2))
      }
      let fruit = face?["fruit"] as? [String: Any], id = fruit?["id"] as? String ?? ""
      if id != fruitShown {
        fruitShown = id
        put(fruit: fruit, id: id)
      }
      let critter = face?["critter"] as? [String: Any], animal = critter?["id"] as? String ?? ""
      if animal != critterShown {
        critterShown = animal
        put(critter: critter, id: animal)
      }
    }
  }

  private func put(_ asset: String, slot: Int32, deep: Int32) {
    guard !asset.isEmpty, let into = Self.read(asset) else { return sc_faces_picture(faces, slot, deep, nil, 0, 0) }
    sc_faces_picture(
      faces, slot, deep, into.data?.assumingMemoryBound(to: UInt8.self), Int32(into.width), Int32(into.height))
  }

  private func number(_ v: Any?, _ usual: Float = 0) -> Float { (v as? NSNumber)?.floatValue ?? usual }

  private func pair(_ of: [String: Any], _ key: String) -> [Float] {
    let list = (of[key] as? [Any] ?? []).map { number($0) }
    return list.count == 2 ? list : [0, 0]
  }

  private func put(critter: [String: Any]?, id: String) {
    guard let critter else { return sc_faces_critter_use(faces, 0) }
    sc_faces_critter(faces, number(critter["bounce"], 3), critter["flick"] as? Bool == true ? 1 : 0)
    var ears = 0
    for ear in critter["ears"] as? [[String: Any]] ?? [] {
      guard let file = ear["file"] as? String, let into = Self.read(file) else { continue }
      var about: [Float] = [number(ear["w"]), number(ear["h"])]
      about += pair(ear, "pivot")
      for key in ["boxH", "side", "size", "spread", "lift"] { about.append(number(ear[key])) }
      sc_faces_critter_ear(
        faces, into.data?.assumingMemoryBound(to: UInt8.self), Int32(into.width), Int32(into.height), about)
      ears += 1
    }
    var mane = false
    if let worn = critter["mane"] as? [String: Any], let file = worn["file"] as? String, let into = Self.read(file) {
      var about: [Float] = [number(worn["w"]), number(worn["h"])]
      about += pair(worn, "eyes")
      about += [number(worn["gap"]), number(worn["snug"], 1)]
      sc_faces_critter_mane(
        faces, into.data?.assumingMemoryBound(to: UInt8.self), Int32(into.width), Int32(into.height), about)
      mane = true
    }
    sc_faces_critter_use(faces, 1)
    PhoneLog.write("go live: face: critter \(id) (\(ears) ears\(mane ? ", a mane" : ""))")
  }

  private func put(fruit: [String: Any]?, id: String) {
    guard let fruit else { return sc_faces_fruit_use(faces, 0) }
    let skin = UInt32((fruit["skin"] as? String ?? "").replacingOccurrences(of: "#", with: ""), radix: 16) ?? 0xFFFFFF
    var about: [Float] = pair(fruit, "box")
    about += [number(fruit["fit"]), number(fruit["tall"])]
    about += pair(fruit, "face")
    about.append(number(fruit["body"]))
    for shift: UInt32 in [16, 8, 0] { about.append(Float((skin >> shift) & 255) / 255) }
    about.append(number(fruit["turnMost"], 90))
    sc_faces_fruit(faces, about)
    var count = 0
    for picture in fruit["pictures"] as? [[String: Any]] ?? [] {
      guard let file = picture["file"] as? String, let into = Self.read(file) else { continue }
      let row = (picture["row"] as? [Any])?.map { number($0) } ?? []
      sc_faces_fruit_picture(
        faces, into.data?.assumingMemoryBound(to: UInt8.self), Int32(into.width), Int32(into.height),
        Int32(number(picture["yaw"])), Int32(number(picture["nod"])), row.count == 2 ? row[0] : -1,
        row.count == 2 ? row[1] : -1)
      count += 1
    }
    sc_faces_fruit_use(faces, 1)
    PhoneLog.write(
      count > 0
        ? "go live: face: fruit \(id) (\(count) pictures)"
        : "go live: face: fruit \(id) has none of its pictures in the app, so it isn't drawn")
  }

  /// A picture's pixels: premultiplied RGBA, the top row first, no gaps between rows.
  private static func read(_ asset: String) -> CGContext? {
    let path = Bundle.main.path(forResource: FlutterDartProject.lookupKey(forAsset: asset), ofType: nil)
    guard let picture = path.flatMap(UIImage.init(contentsOfFile:))?.cgImage,
      let space = CGColorSpace(name: CGColorSpace.sRGB),
      let into = CGContext(
        data: nil, width: picture.width, height: picture.height, bitsPerComponent: 8, bytesPerRow: picture.width * 4,
        space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
    else {
      PhoneLog.write("go live: face picture not read (\(asset))")
      return nil
    }
    into.draw(picture, in: CGRect(x: 0, y: 0, width: picture.width, height: picture.height))
    return into
  }

  /// The app is about to leave the screen, or the stream ended: nothing may be drawn after this returns.
  func rest(_ on: Bool) { sc_faces_rest(faces, on ? 1 : 0) }

  /// Another camera, or the phone turned: what was kept from before isn't shown.
  func fresh() { sc_faces_fresh(faces) }

  /// Nothing taken before now is shown (the stream gets the camera again after Stand By or a Privacy Lock).
  func forget() { sc_faces_forget(faces) }

  /// The picture to show now and when the camera took it: the one from a moment before with the look on it, or this one
  /// as it came. nil: show nothing new (the first few pictures after a look goes on are still being kept).
  func run(_ picture: CVPixelBuffer, time: Double) -> (picture: CVPixelBuffer, time: Double, face: Bool)? {
    var made: CVPixelBuffer?
    var at = time
    let did = sc_faces_frame(faces, picture, time, &made, &at)
    if did == Int32(SC_FACES_WAIT) { return nil }
    if let made { return (made, at, true) }
    return (picture, time, false)
  }
}
