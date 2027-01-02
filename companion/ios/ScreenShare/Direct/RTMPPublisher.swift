// SprigCast Companion: Go Live On Phone's sender to one place (Twitch, YouTube, Kick) over RTMP or RTMPS.
//
// Plain RTMP the way streaming apps speak it: the simple handshake, then connect / releaseStream / FCPublish /
// createStream / publish with the streamer's own key, then FLV-style tags: H.264 (AVC) pictures and AAC sound.
// No PC and no relay; each place gets its own connection. If the network can't keep up, pictures are dropped
// until the next keyframe (never half a picture), and the owner hears how far behind each place is.
// If the connection drops, it tries again after 2, 4, 8 ... up to 30 s, and starts again at a keyframe.
import Foundation
import Network

final class RTMPPublisher {
  /// "connecting" | "live" | "retrying" | "failed" | "stopped", with words for the streamer.
  var onState: ((String, String) -> Void)?
  let name: String
  /// The last state told (read on [queue]).
  private(set) var state = "connecting"
  /// Bytes handed to the network and not yet taken by it (read on [queue]).
  var waiting: Int { inFlight }
  private(set) var dropped = 0
  private(set) var sentBytes = 0

  private let url: URL
  private let key: String
  private let app: String
  private let tcUrl: String
  private let queue: DispatchQueue
  private var connection: NWConnection?
  private var stopped = false
  private var publishing = false
  private var retries = 0
  private var everLive = false
  private var step = "connecting"  // the last RTMP step sent, for the log when the place hangs up
  private var publishCloses = 0  // times in a row the place turned the key away or hung up on it (wrong, reset or busy)
  // what the stream starts with after each (re)connect
  private var videoHeader: Data?
  private let audioHeader: Data? = Data([0xAF, 0x00, 0x11, 0x90])  // AAC-LC 48 kHz stereo AudioSpecificConfig
  private var meta: Data?
  private var needKeyframe = true
  // sending
  private var inFlight = 0
  private let limit: Int
  private var outChunkSize = 128
  private var streamID: UInt32 = 1
  // reading the server's messages
  private var inbox = Data()
  private var handshakeDone = false
  private var inChunkSize = 128
  private var partial: [UInt32: (header: (length: Int, type: UInt8, stream: UInt32, time: UInt32), body: Data)] = [:]
  private var lastHeader: [UInt32: (length: Int, type: UInt8, stream: UInt32, time: UInt32)] = [:]
  private var received = 0
  private var ackWindow = 2_500_000
  private var ackedAt = 0

  /// [server] e.g. rtmps://a.rtmps.youtube.com:443/live2, [key] the stream key. [bytesPerSecond] sets how much
  /// may wait in the network before pictures are dropped (about 2 s of the stream).
  init?(name: String, server: String, key: String, bytesPerSecond: Int, queue: DispatchQueue) {
    var text = server.trimmingCharacters(in: .whitespacesAndNewlines)
    while text.hasSuffix("/") { text.removeLast() }
    guard let url = URL(string: text), let scheme = url.scheme?.lowercased(), scheme == "rtmp" || scheme == "rtmps",
      url.host != nil, (1...65_535).contains(url.port ?? 1935), !key.isEmpty
    else { return nil }
    self.name = name
    self.url = url
    self.key = key
    self.queue = queue
    self.limit = max(400_000, bytesPerSecond * 2)
    // a streamer's own server may carry its sign-in in the link (rtmp://host/app?token=...): it's part of the app
    app = String(url.path.drop(while: { $0 == "/" })) + (url.query.map { "?\($0)" } ?? "")
    tcUrl = text
  }

  // MARK: Connection

  func start() { queue.async { self.open() } }

  func stop() {
    queue.async {
      guard !self.stopped else { return }
      self.stopped = true
      if self.publishing {
        self.sendCommand(["FCUnpublish", 6.0, AMF.null, self.key], stream: 0)
        self.sendCommand(["deleteStream", 7.0, AMF.null, Double(self.streamID)], stream: 0)
      }
      self.connection?.cancel()
      self.connection = nil
      self.say("stopped", "Stopped")
    }
  }

  private func open() {
    guard !stopped, let host = url.host else { return }
    let secure = url.scheme?.lowercased() == "rtmps"
    let port = url.port ?? (secure ? 443 : 1935)
    let tcp = NWProtocolTCP.Options()
    tcp.noDelay = true
    let parameters = secure ? NWParameters(tls: NWProtocolTLS.Options(), tcp: tcp) : NWParameters(tls: nil, tcp: tcp)
    parameters.serviceClass = .interactiveVideo
    let c = NWConnection(host: NWEndpoint.Host(host), port: NWEndpoint.Port(rawValue: UInt16(port))!, using: parameters)
    connection = c
    publishing = false
    handshakeDone = false
    inbox = Data()
    partial = [:]
    lastHeader = [:]
    inChunkSize = 128
    outChunkSize = 128
    received = 0
    ackedAt = 0
    inFlight = 0
    needKeyframe = true
    say(retries == 0 ? "connecting" : "retrying", retries == 0 ? "Connecting" : "Reconnecting")
    c.stateUpdateHandler = { [weak self] state in
      guard let self, c === self.connection else { return }
      switch state {
      case .ready:
        ShareLog.write("\(self.name): connected, starting RTMP")
        self.handshake()
        self.read()
      case .failed(let error):
        self.lost("couldn't reach \(self.name) (\(error))")
      case .waiting(let error):
        self.lost("waiting for the network (\(error))")
      default:
        break
      }
    }
    c.start(queue: queue)
    // a server that takes the connection and then says nothing (not a streaming server, or a stuck one) would leave
    // the place at "Connecting" for good
    queue.asyncAfter(deadline: .now() + 20) { [weak self] in
      guard let self, c === self.connection, !self.publishing else { return }
      self.lost("no answer in 20 s (after \(self.step))")
    }
  }

  /// The connection broke or the place turned us away: try again later (or give up on a refused key). A place that
  /// already took this key isn't refusing it: after a short drop a server can answer "already publishing" (BadName)
  /// until it lets go of the old connection, so that is tried again.
  private func lost(_ why: String, refused: Bool = false) {
    guard !stopped else { return }
    ShareLog.write("\(name): \(why)")
    connection?.cancel()
    connection = nil
    publishing = false
    if refused, !everLive {
      stopped = true
      say("failed", "\(name) turned the stream away. Check the stream key.")
      return
    }
    if refused { publishCloses += 1 }  // a key reset mid-stream: the words below say so
    retries += 1
    let wait = min(30, 1 << min(retries, 5))
    say("retrying", publishCloses >= 3
      ? "\(name) won't take the key yet (still live elsewhere, or a new key?). Trying again in \(wait) s"
      : "Reconnecting in \(wait) s")
    queue.asyncAfter(deadline: .now() + .seconds(wait)) { [weak self] in self?.open() }
  }

  private func say(_ now: String, _ words: String) {
    state = now
    onState?(now, words)
  }

  // MARK: Handshake

  private func handshake() {
    step = "handshake"
    var c0c1 = Data([0x03])
    c0c1.append(contentsOf: [0, 0, 0, 0, 0, 0, 0, 0])  // time, zero
    c0c1.append(Data((0..<1528).map { _ in UInt8.random(in: 0...255) }))
    write(c0c1)
  }

  private func read() {
    let c = connection
    c?.receive(minimumIncompleteLength: 1, maximumLength: 65_536) { [weak self] data, _, done, error in
      guard let self, c === self.connection else { return }
      if let data, !data.isEmpty {
        self.inbox.append(data)
        self.received += data.count
        self.take()
      }
      if done || error != nil {
        let why = error.map { "connection closed (\($0))" } ?? "\(self.name) closed the connection"
        // Twitch hangs up without a word on a key it won't take: wrong or reset, or still held by a stream that
        // hasn't let go (build 19 2026-12-11: 4 minutes of hang-ups that then cleared by themselves). Keep trying,
        // but after three say what's going on instead of a bare "Reconnecting".
        if self.step == "publish", !self.publishing { self.publishCloses += 1 }
        return self.lost("\(why) (after \(self.step))")
      }
      self.read()
    }
  }

  private func take() {
    if !handshakeDone {
      guard inbox.count >= 1 + 1536 * 2 else { return }
      let s1 = inbox.subdata(in: (inbox.startIndex + 1)..<(inbox.startIndex + 1537))
      inbox.removeFirst(1 + 1536 * 2)
      write(s1)  // C2 = S1
      handshakeDone = true
      step = "connect"
      setChunkSize(4096)
      sendCommand(
        [
          "connect", 1.0,
          AMF.object([
            ("app", app), ("type", "nonprivate"), ("flashVer", "FMLE/3.0 (compatible; SprigCast)"), ("tcUrl", tcUrl),
          ]),
        ], stream: 0)
    }
    while let message = nextMessage() { handle(message) }
    if received - ackedAt >= ackWindow / 2 {
      ackedAt = received
      sendControl(type: 3, body: Self.be32(UInt32(truncatingIfNeeded: received)))
    }
  }

  // MARK: Reading chunks

  private func nextMessage() -> (type: UInt8, stream: UInt32, body: Data)? {
    while true {
      var at = inbox.startIndex
      guard at < inbox.endIndex else { return nil }
      let first = inbox[at]
      at += 1
      let fmt = first >> 6
      var csid = UInt32(first & 0x3F)
      if csid == 0 {
        guard at < inbox.endIndex else { return nil }
        csid = 64 + UInt32(inbox[at])
        at += 1
      } else if csid == 1 {
        guard at + 1 < inbox.endIndex else { return nil }
        csid = 64 + UInt32(inbox[at]) + UInt32(inbox[at + 1]) * 256
        at += 2
      }
      let sizes = [11, 7, 3, 0]
      guard inbox.endIndex - at >= sizes[Int(fmt)] else { return nil }
      var header = lastHeader[csid] ?? (0, 0, 0, 0)
      var time: UInt32 = 0
      if fmt <= 2 { time = Self.u24(inbox, at) }
      if fmt <= 1 {
        header.length = Int(Self.u24(inbox, at + 3))
        header.type = inbox[at + 6]
      }
      if fmt == 0 { header.stream = UInt32(inbox[at + 7]) | UInt32(inbox[at + 8]) << 8 | UInt32(inbox[at + 9]) << 16 | UInt32(inbox[at + 10]) << 24 }
      at += sizes[Int(fmt)]
      if time == 0xFFFFFF {
        guard inbox.endIndex - at >= 4 else { return nil }
        time = Self.u32(inbox, at)
        at += 4
      }
      if fmt == 0 { header.time = time } else if fmt <= 2 { header.time &+= time }
      var piece = partial[csid] ?? (header, Data())
      if fmt <= 1 || partial[csid] == nil { piece.header = header }
      let want = min(inChunkSize, piece.header.length - piece.body.count)
      guard inbox.endIndex - at >= want else { return nil }
      piece.body.append(inbox.subdata(in: at..<(at + want)))
      inbox.removeSubrange(inbox.startIndex..<(at + want))
      lastHeader[csid] = header
      if piece.body.count >= piece.header.length {
        partial[csid] = nil
        return (piece.header.type, piece.header.stream, piece.body)
      }
      partial[csid] = piece
    }
  }

  private func handle(_ m: (type: UInt8, stream: UInt32, body: Data)) {
    switch m.type {
    case 1:  // set chunk size
      if m.body.count >= 4 { inChunkSize = Int(Self.u32(m.body, m.body.startIndex) & 0x7FFF_FFFF) }
    case 4:  // user control: answer a ping (event 6) with a pong (event 7), or some servers hang up
      if m.body.count >= 6, m.body[m.body.startIndex] == 0, m.body[m.body.startIndex + 1] == 6 {
        var pong = Data([0, 7])
        pong.append(m.body.subdata(in: (m.body.startIndex + 2)..<(m.body.startIndex + 6)))
        sendControl(type: 4, body: pong)
      }
    case 5:  // window acknowledgement size
      if m.body.count >= 4 { ackWindow = Int(Self.u32(m.body, m.body.startIndex)) }
    case 6:  // set peer bandwidth: say our window back, as other encoders do
      if m.body.count >= 4 { sendControl(type: 5, body: Self.be32(Self.u32(m.body, m.body.startIndex))) }
    case 20:  // AMF0 command
      let values = AMF.decode(m.body)
      guard let command = values.first as? String else { return }
      let transaction = values.count > 1 ? values[1] as? Double : nil
      let info = values.count > 3 ? values[3] as? [String: Any] : nil
      switch command {
      case "_result" where transaction == 1:
        step = "createStream"
        sendCommand(["releaseStream", 2.0, AMF.null, key], stream: 0)
        sendCommand(["FCPublish", 3.0, AMF.null, key], stream: 0)
        sendCommand(["createStream", 4.0, AMF.null], stream: 0)
      case "_result" where transaction == 4:
        if values.count > 3, let id = values[3] as? Double, let id = UInt32(exactly: id) { streamID = id }
        step = "publish"
        sendCommand(["publish", 5.0, AMF.null, key, "live"], stream: streamID)
      case "_error" where transaction == 1:
        lost("\(name) refused the connection: \(info?["description"] ?? "")", refused: true)
      case "onStatus":
        let code = info?["code"] as? String ?? ""
        if code == "NetStream.Publish.Start" {
          started()
        } else if code.hasPrefix("NetStream.Publish.") || code.hasPrefix("NetConnection.Connect.Rejected") {
          lost("\(name) said \(code)", refused: code.contains("BadName") || code.contains("Rejected")
              || code.contains("Denied"))
        }
      default:
        break
      }
    default:
      break
    }
  }

  private func started() {
    publishing = true
    retries = 0
    publishCloses = 0
    ShareLog.write("\(name): live")
    if !everLive { everLive = true }
    say("live", "Live")
    if let meta { sendMessage(type: 18, csid: 5, stream: streamID, time: 0, body: meta) }
    needKeyframe = true
  }

  // MARK: Media

  /// The stream's description (@setDataFrame onMetaData), sent after each publish (and at once if already live).
  func setMeta(width: Int, height: Int, fps: Int, kbps: Int, audio: Bool) {
    var items: [(String, Any)] = [
      ("width", Double(width)), ("height", Double(height)), ("framerate", Double(fps)),
      ("videocodecid", 7.0), ("videodatarate", Double(kbps)), ("encoder", "SprigCast Companion"),
    ]
    if audio { items += [("audiocodecid", 10.0), ("audiosamplerate", 48000.0), ("audiochannels", 2.0), ("stereo", true)] }
    let body = AMF.encode(["@setDataFrame", "onMetaData", AMF.object(items)])
    queue.async {
      self.meta = body
      // already live: say the new size at once (Screen learns its shape from the first picture)
      if self.publishing { self.sendMessage(type: 18, csid: 5, stream: self.streamID, time: 0, body: body) }
    }
  }

  /// One H.264 picture: [avcc] length-prefixed NAL units; [config] the AVCDecoderConfigurationRecord when it
  /// changes (sent before the next keyframe and after every reconnect).
  func video(avcc: Data, config: Data?, keyframe: Bool, ms: UInt32) {
    queue.async {
      if let config {
        var tag = Data([0x17, 0x00, 0, 0, 0])
        tag.append(config)
        let changed = self.videoHeader != nil && self.videoHeader != tag
        self.videoHeader = tag
        // a new size mid-stream (the phone turned): the new header goes right before this keyframe
        if changed, self.publishing, !self.needKeyframe {
          self.sendMessage(type: 9, csid: 6, stream: self.streamID, time: ms, body: tag)
        }
      }
      guard self.publishing, let header = self.videoHeader else { return }
      if self.needKeyframe {
        guard keyframe else { return }
        self.sendMessage(type: 9, csid: 6, stream: self.streamID, time: ms, body: header)
        if let a = self.audioHeader { self.sendMessage(type: 8, csid: 4, stream: self.streamID, time: ms, body: a) }
        self.needKeyframe = false
      } else if config != nil {
        self.sendMessage(type: 9, csid: 6, stream: self.streamID, time: ms, body: header)
      }
      if self.inFlight > self.limit {
        // behind: drop pictures up to the next keyframe so the place never shows a broken one
        self.dropped += 1
        self.needKeyframe = true
        return
      }
      var tag = Data([keyframe ? 0x17 : 0x27, 0x01, 0, 0, 0])
      tag.append(avcc)
      self.sendMessage(type: 9, csid: 6, stream: self.streamID, time: ms, body: tag)
    }
  }

  /// One raw AAC frame (48 kHz stereo, LC).
  func audio(aac: Data, ms: UInt32) {
    queue.async {
      guard self.publishing, !self.needKeyframe, self.inFlight <= self.limit * 2 else { return }
      var tag = Data([0xAF, 0x01])
      tag.append(aac)
      self.sendMessage(type: 8, csid: 4, stream: self.streamID, time: ms, body: tag)
    }
  }

  // MARK: Writing chunks

  private func setChunkSize(_ size: Int) {
    sendControl(type: 1, body: Self.be32(UInt32(size)))
    outChunkSize = size
  }

  private func sendControl(type: UInt8, body: Data) { sendMessage(type: type, csid: 2, stream: 0, time: 0, body: body) }

  private func sendCommand(_ values: [Any], stream: UInt32) {
    sendMessage(type: 20, csid: 3, stream: stream, time: 0, body: AMF.encode(values))
  }

  private func sendMessage(type: UInt8, csid: UInt8, stream: UInt32, time: UInt32, body: Data) {
    var out = Data(capacity: body.count + 16 + body.count / outChunkSize)
    let extended = time >= 0xFFFFFF
    out.append(csid & 0x3F)  // fmt 0
    out.append(contentsOf: Self.be24(extended ? 0xFFFFFF : time))
    out.append(contentsOf: Self.be24(UInt32(body.count)))
    out.append(type)
    out.append(contentsOf: [UInt8(stream & 0xFF), UInt8((stream >> 8) & 0xFF), UInt8((stream >> 16) & 0xFF), UInt8(stream >> 24)])
    if extended { out.append(Self.be32(time)) }
    var at = body.startIndex
    var first = true
    while at < body.endIndex {
      if !first {
        out.append(0xC0 | (csid & 0x3F))  // fmt 3
        if extended { out.append(Self.be32(time)) }
      }
      let end = min(body.endIndex, at + outChunkSize)
      out.append(body[at..<end])
      at = end
      first = false
    }
    write(out)
  }

  private func write(_ data: Data) {
    guard let c = connection else { return }
    inFlight += data.count
    sentBytes += data.count
    c.send(content: data, completion: .contentProcessed { [weak self] error in
      guard let self, c === self.connection else { return }  // an old connection's count was reset already
      self.inFlight -= data.count
      if let error { self.lost("send failed (\(error))") }
    })
  }

  // MARK: Bytes

  static func be24(_ v: UInt32) -> [UInt8] { [UInt8((v >> 16) & 0xFF), UInt8((v >> 8) & 0xFF), UInt8(v & 0xFF)] }
  static func be32(_ v: UInt32) -> Data { Data([UInt8(v >> 24), UInt8((v >> 16) & 0xFF), UInt8((v >> 8) & 0xFF), UInt8(v & 0xFF)]) }
  static func u24(_ d: Data, _ i: Int) -> UInt32 { UInt32(d[i]) << 16 | UInt32(d[i + 1]) << 8 | UInt32(d[i + 2]) }
  static func u32(_ d: Data, _ i: Int) -> UInt32 {
    UInt32(d[i]) << 24 | UInt32(d[i + 1]) << 16 | UInt32(d[i + 2]) << 8 | UInt32(d[i + 3])
  }
}

/// Just enough AMF0 for RTMP commands: numbers, booleans, strings, null, objects (ordered on the way out).
enum AMF {
  struct Null {}
  static let null = Null()
  struct Object { let items: [(String, Any)] }
  static func object(_ items: [(String, Any)]) -> Object { Object(items: items) }

  static func encode(_ values: [Any]) -> Data {
    var d = Data()
    for v in values { put(v, into: &d) }
    return d
  }

  private static func put(_ v: Any, into d: inout Data) {
    switch v {
    case let n as Double:
      d.append(0x00)
      var bits = n.bitPattern.bigEndian
      withUnsafeBytes(of: &bits) { d.append(contentsOf: $0) }
    case let b as Bool:
      d.append(contentsOf: [0x01, b ? 1 : 0])
    case let s as String:
      d.append(0x02)
      putName(s, into: &d)
    case let o as Object:
      d.append(0x03)
      for (k, value) in o.items {
        putName(k, into: &d)
        put(value, into: &d)
      }
      d.append(contentsOf: [0, 0, 0x09])
    default:
      d.append(0x05)  // null
    }
  }

  private static func putName(_ s: String, into d: inout Data) {
    let bytes = Array(s.utf8)
    d.append(contentsOf: [UInt8((bytes.count >> 8) & 0xFF), UInt8(bytes.count & 0xFF)])
    d.append(contentsOf: bytes)
  }

  static func decode(_ data: Data) -> [Any] {
    var at = data.startIndex
    var out: [Any] = []
    while at < data.endIndex, let v = value(data, &at) { out.append(v) }
    return out
  }

  private static func value(_ d: Data, _ at: inout Int) -> Any? {
    guard at < d.endIndex else { return nil }
    let type = d[at]
    at += 1
    switch type {
    case 0x00:
      guard d.endIndex - at >= 8 else { return nil }
      var bits: UInt64 = 0
      for i in 0..<8 { bits = bits << 8 | UInt64(d[at + i]) }
      at += 8
      return Double(bitPattern: bits)
    case 0x01:
      guard at < d.endIndex else { return nil }
      defer { at += 1 }
      return d[at] != 0
    case 0x02:
      return name(d, &at)
    case 0x03, 0x08:
      if type == 0x08 { at += 4 }  // ECMA array count
      var o: [String: Any] = [:]
      while at + 2 < d.endIndex {
        if d[at] == 0, d[at + 1] == 0, d[at + 2] == 0x09 {
          at += 3
          break
        }
        guard let k = name(d, &at), let v = value(d, &at) else { return o }
        o[k] = v
      }
      return o
    case 0x05, 0x06:
      return Null()
    default:
      at = d.endIndex  // something we don't read: stop here
      return nil
    }
  }

  private static func name(_ d: Data, _ at: inout Int) -> String? {
    guard d.endIndex - at >= 2 else { return nil }
    let n = Int(d[at]) << 8 | Int(d[at + 1])
    at += 2
    guard d.endIndex - at >= n else { return nil }
    defer { at += n }
    return String(data: d.subdata(in: at..<(at + n)), encoding: .utf8)
  }
}
