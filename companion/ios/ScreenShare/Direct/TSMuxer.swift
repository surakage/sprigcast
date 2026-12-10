// SprigCast Companion: a small MPEG-TS packer for the direct stream to SprigCast's engine.
//
// One program: H.264 or HEVC video (PID 0x100, carries the clock) and, when there is sound, AAC in ADTS (PID 0x101).
// PAT and PMT go before every keyframe and at least once a second, so SprigCast can join or rejoin quickly.
// Times are in 90 kHz ticks. Nothing here touches the network; it only turns frames into 188-byte packets.
import Foundation

struct TSMuxer {
  static let packetSize = 188
  private static let patPID: UInt16 = 0
  private static let pmtPID: UInt16 = 0x1000
  static let videoPID: UInt16 = 0x100
  static let audioPID: UInt16 = 0x101
  /// SprigCast's own picture-rotation track (Oak's spec): private PES, stream type 0x06, registration "SPRG".
  static let rotationPID: UInt16 = 0x102

  /// Whether the PMT lists a sound track. Set before the first frame; changing it later bumps the PMT version.
  var hasAudio: Bool {
    didSet { if hasAudio != oldValue { pmtVersion = (pmtVersion + 1) & 0x1F } }
  }
  /// HEVC (stream type 0x24) instead of H.264 (0x1B). Changing it bumps the PMT version like hasAudio.
  var hevc = false {
    didSet { if hevc != oldValue { pmtVersion = (pmtVersion + 1) & 0x1F } }
  }
  /// Lists the rotation track in the PMT. Changing it bumps the PMT version like hasAudio.
  var rotationTrack = false {
    didSet { if rotationTrack != oldValue { pmtVersion = (pmtVersion + 1) & 0x1F } }
  }
  private var counters: [UInt16: UInt8] = [:]
  private var tablesAt: UInt64?  // pts of the last PAT/PMT
  private var pmtVersion: UInt8 = 0

  init(hasAudio: Bool) { self.hasAudio = hasAudio }

  /// One video access unit (Annex B, already starting with an access unit delimiter and, on keyframes, SPS/PPS).
  /// [rotation]: the rotation note to send with this picture (after the tables, before the picture), if any.
  mutating func video(
    _ annexB: Data, pts: UInt64, keyframe: Bool, rotation: (quarterTurns: UInt8, sequence: UInt32)? = nil
  ) -> Data {
    var out = Data()
    // PAT/PMT before every keyframe and at least once a second (90 000 ticks), so a reader that lost its
    // place (SprigCast's relay after a gap) finds the tables again soon
    if keyframe || tablesAt.map({ pts < $0 || pts - $0 >= 90_000 }) ?? true {
      tablesAt = pts
      out.append(table(pid: Self.patPID, section: patSection()))
      out.append(table(pid: Self.pmtPID, section: pmtSection()))
    }
    if let rotation {
      out.append(self.rotation(quarterTurns: rotation.quarterTurns, mirrored: false, sequence: rotation.sequence, pts: pts))
    }
    let pes = Self.pes(streamID: 0xE0, payload: annexB, pts: pts, bounded: false)
    // the clock runs a little behind the pictures so the decoder always has them in time
    let pcr = pts >= 9000 ? pts - 9000 : 0
    out.append(packetize(pid: Self.videoPID, pes: pes, pcr: pcr, randomAccess: keyframe))
    return out
  }

  /// The rotation note for the picture at [pts]: quarter turns clockwise that make it upright (0-3), mirrored,
  /// and a counter. 8 bytes: version 1, rotation, mirrored, reserved, sequence (u32 big-endian).
  mutating func rotation(quarterTurns: UInt8, mirrored: Bool, sequence: UInt32, pts: UInt64) -> Data {
    let payload = Data([
      1, quarterTurns & 3, mirrored ? 1 : 0, 0,
      UInt8(sequence >> 24), UInt8((sequence >> 16) & 0xFF), UInt8((sequence >> 8) & 0xFF), UInt8(sequence & 0xFF),
    ])
    let pes = Self.pes(streamID: 0xBD, payload: payload, pts: pts, bounded: true)  // private_stream_1
    return packetize(pid: Self.rotationPID, pes: pes, pcr: nil, randomAccess: false)
  }

  /// One AAC frame (raw, without ADTS); the ADTS header is added here.
  mutating func audio(_ aac: Data, pts: UInt64, sampleRate: Int, channels: Int) -> Data {
    var frame = Self.adts(length: aac.count, sampleRate: sampleRate, channels: channels)
    frame.append(aac)
    let pes = Self.pes(streamID: 0xC0, payload: frame, pts: pts, bounded: true)
    return packetize(pid: Self.audioPID, pes: pes, pcr: nil, randomAccess: false)
  }

  // MARK: Tables

  private func patSection() -> Data {
    var body = Data()
    body.append(contentsOf: [0x00, 0x01])  // transport_stream_id 1
    body.append(0xC1)  // version 0, current
    body.append(contentsOf: [0x00, 0x00])  // section 0 of 0
    body.append(contentsOf: [0x00, 0x01])  // program 1
    body.append(contentsOf: [0xE0 | UInt8(Self.pmtPID >> 8), UInt8(Self.pmtPID & 0xFF)])
    return Self.section(tableID: 0x00, body: body)
  }

  private func pmtSection() -> Data {
    var body = Data()
    body.append(contentsOf: [0x00, 0x01])  // program 1
    body.append(0xC1 | (pmtVersion << 1))
    body.append(contentsOf: [0x00, 0x00])
    body.append(contentsOf: [0xE0 | UInt8(Self.videoPID >> 8), UInt8(Self.videoPID & 0xFF)])  // PCR PID
    body.append(contentsOf: [0xF0, 0x00])  // no program descriptors
    body.append(contentsOf: [hevc ? 0x24 : 0x1B, 0xE0 | UInt8(Self.videoPID >> 8), UInt8(Self.videoPID & 0xFF), 0xF0, 0x00])
    if hasAudio {
      body.append(contentsOf: [0x0F, 0xE0 | UInt8(Self.audioPID >> 8), UInt8(Self.audioPID & 0xFF), 0xF0, 0x00])
    }
    if rotationTrack {
      // stream type 0x06 (private PES) with a registration descriptor: tag 0x05, length 4, "SPRG"
      body.append(contentsOf: [0x06, 0xE0 | UInt8(Self.rotationPID >> 8), UInt8(Self.rotationPID & 0xFF), 0xF0, 0x06])
      body.append(contentsOf: [0x05, 0x04, 0x53, 0x50, 0x52, 0x47])
    }
    return Self.section(tableID: 0x02, body: body)
  }

  /// table_id, section_length, body, CRC-32
  private static func section(tableID: UInt8, body: Data) -> Data {
    let length = body.count + 4
    var s = Data([tableID, 0xB0 | UInt8((length >> 8) & 0x0F), UInt8(length & 0xFF)])
    s.append(body)
    let crc = crc32(s)
    s.append(contentsOf: [UInt8(crc >> 24), UInt8((crc >> 16) & 0xFF), UInt8((crc >> 8) & 0xFF), UInt8(crc & 0xFF)])
    return s
  }

  private mutating func table(pid: UInt16, section: Data) -> Data {
    var payload = Data([0x00])  // pointer_field
    payload.append(section)
    var packet = header(pid: pid, start: true, adaptation: false, payload: true)
    packet.append(payload)
    packet.append(Data(repeating: 0xFF, count: Self.packetSize - packet.count))
    return packet
  }

  // MARK: PES + packets

  private static func pes(streamID: UInt8, payload: Data, pts: UInt64, bounded: Bool) -> Data {
    var p = Data([0x00, 0x00, 0x01, streamID])
    let rest = 3 + 5 + payload.count
    if bounded && rest <= 0xFFFF {
      p.append(contentsOf: [UInt8(rest >> 8), UInt8(rest & 0xFF)])
    } else {
      p.append(contentsOf: [0x00, 0x00])  // unbounded (video)
    }
    p.append(contentsOf: [0x80, 0x80, 0x05])  // PTS only
    p.append(contentsOf: timestamp(pts, prefix: 0x2))
    p.append(payload)
    return p
  }

  private static func timestamp(_ t: UInt64, prefix: UInt8) -> [UInt8] {
    let v = t & 0x1_FFFF_FFFF
    return [
      (prefix << 4) | UInt8((v >> 29) & 0x0E) | 1,
      UInt8((v >> 22) & 0xFF),
      UInt8((v >> 14) & 0xFE) | 1,
      UInt8((v >> 7) & 0xFF),
      UInt8((v << 1) & 0xFE) | 1,
    ]
  }

  private mutating func packetize(pid: UInt16, pes: Data, pcr: UInt64?, randomAccess: Bool) -> Data {
    var out = Data(capacity: (pes.count / 184 + 2) * Self.packetSize)
    var at = pes.startIndex
    var first = true
    while at < pes.endIndex {
      // adaptation field contents (after its length byte), or nil for none
      var field: Data? = nil
      if first && (pcr != nil || randomAccess) {
        var flags: UInt8 = 0
        if randomAccess { flags |= 0x40 }
        if pcr != nil { flags |= 0x10 }
        var f = Data([flags])
        if let pcr {
          let base = pcr & 0x1_FFFF_FFFF
          f.append(contentsOf: [
            UInt8((base >> 25) & 0xFF), UInt8((base >> 17) & 0xFF), UInt8((base >> 9) & 0xFF),
            UInt8((base >> 1) & 0xFF), UInt8((base & 1) << 7) | 0x7E, 0x00,
          ])
        }
        field = f
      }
      let left = pes.endIndex - at
      var room = 184 - (field.map { 1 + $0.count } ?? 0)
      if left < room {
        // the last piece: stuff the adaptation field so the payload ends the packet exactly
        let stuffing = room - left
        if var f = field {
          f.append(Data(repeating: 0xFF, count: stuffing))
          field = f
        } else if stuffing == 1 {
          field = Data()  // just the length byte (0)
        } else {
          field = Data([0x00]) + Data(repeating: 0xFF, count: stuffing - 2)
        }
        room = left
      }
      var packet = header(pid: pid, start: first, adaptation: field != nil, payload: true)
      if let f = field {
        packet.append(UInt8(f.count))
        packet.append(f)
      }
      packet.append(pes[at..<(at + room)])
      at += room
      first = false
      out.append(packet)
    }
    return out
  }

  private mutating func header(pid: UInt16, start: Bool, adaptation: Bool, payload: Bool) -> Data {
    let cc = counters[pid, default: 0]
    counters[pid] = (cc + 1) & 0x0F
    var control: UInt8 = 0
    if adaptation { control |= 0x20 }
    if payload { control |= 0x10 }
    return Data([
      0x47, (start ? 0x40 : 0x00) | UInt8((pid >> 8) & 0x1F), UInt8(pid & 0xFF), control | cc,
    ])
  }

  // MARK: ADTS + CRC

  private static let rates = [96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000]

  static func adts(length: Int, sampleRate: Int, channels: Int) -> Data {
    let full = length + 7
    let rate = UInt8(rates.firstIndex(of: sampleRate) ?? 3)
    let ch = UInt8(channels)
    return Data([
      0xFF, 0xF1,  // MPEG-4, no CRC
      (1 << 6) | (rate << 2) | (ch >> 2),  // AAC LC
      ((ch & 3) << 6) | UInt8((full >> 11) & 0x03),
      UInt8((full >> 3) & 0xFF),
      UInt8((full & 7) << 5) | 0x1F,
      0xFC,
    ])
  }

  private static let crcTable: [UInt32] = (0..<256).map { i -> UInt32 in
    var c = UInt32(i) << 24
    for _ in 0..<8 { c = (c & 0x8000_0000) != 0 ? (c << 1) ^ 0x04C1_1DB7 : c << 1 }
    return c
  }

  static func crc32(_ data: Data) -> UInt32 {
    var crc: UInt32 = 0xFFFF_FFFF
    for b in data { crc = (crc << 8) ^ crcTable[Int(((crc >> 24) ^ UInt32(b)) & 0xFF)] }
    return crc
  }
}
