// SprigCast Companion: sends the direct stream to the paired SprigCast as one long HTTPS POST.
//
// POST /phone/<code>/stream with the phone's key, body chunked and never ending while live. TLS trusts only the
// certificate the app pinned when it paired (same rule as the app: home network only). If Wi-Fi can't keep
// up, [busy] turns true and the caller skips frames instead of piling them up here: the newest picture wins.
import CryptoKit
import Foundation
import Network

final class StreamUploader {
  /// Called once when the stream ends by itself, with words for the user. forget = SprigCast no longer knows this
  /// link (forgotten phone, gone leaf, or a new certificate after a reset): the app must drop it and link again.
  var onEnd: ((String, Bool) -> Void)?
  /// A new connection replaced a failed one: the next frame must be a keyframe (with PAT/PMT).
  var onReconnect: (() -> Void)?
  /// SprigCast isn't showing this leaf (503 + Retry-After, Root PR 1793): true while we wait, false once it takes
  /// the stream again. Not a loss: no retry counted, nothing sent meanwhile.
  var onWaiting: ((Bool) -> Void)?
  /// The connection dropped mid-share (SprigCast restarted, a Wi-Fi hiccup): trying again. [onWaiting] false follows
  /// once SprigCast has it back.
  var onLost: (() -> Void)?
  private var waiting = false
  private var headSent = false  // nothing may go before the request's own head
  private var wasLive = false  // SprigCast had this share for 5 s or more: worth holding on to
  private var lostTries = 0
  private static let lostMost = 10  // every 3 s
  private var startedAt: TimeInterval = 0
  private var retries = 0
  private var pinFailed = false  // SprigCast showed a different certificate than the one pinned at pairing

  private var link: DirectLink
  /// Reads the leaf link again (the app may have just rewritten it) before a retry.
  var reload: (() -> DirectLink?)?
  private let queue = DispatchQueue(label: "sprigcast.screenshare.upload")
  private var connection: NWConnection?
  private var inFlight = 0  // bytes handed to the network not yet sent
  private var ended = false
  private let limit = 750_000  // about 1 s of video at 6 Mbps

  /// "screen" or "camera": told to SprigCast in X-Stream.
  private let kind: String

  init(link: DirectLink, kind: String = "screen") {
    self.link = link
    self.kind = kind
  }

  /// True while the network is behind: skip frames.
  var busy: Bool { queue.sync { inFlight > limit } }

  func start() {
    startedAt = ProcessInfo.processInfo.systemUptime
    headSent = false
    guard let host = link.url.host, let port = link.url.port.flatMap({ NWEndpoint.Port(rawValue: UInt16($0)) })
    else { return end("The link to SprigCast is broken. Link this phone again.", retry: false, forget: true) }
    let tls = NWProtocolTLS.Options()
    let pinned = link.fingerprint.lowercased()
    sec_protocol_options_set_verify_block(
      tls.securityProtocolOptions,
      { _, trust, complete in
        let chain = sec_trust_copy_ref(trust).takeRetainedValue()
        var match = false
        if let leaf = (SecTrustCopyCertificateChain(chain) as? [SecCertificate])?.first {
          let der = SecCertificateCopyData(leaf) as Data
          match = SHA256.hash(data: der).map { String(format: "%02x", $0) }.joined() == pinned
        }
        if !match { self.pinFailed = true }
        complete(match)
      }, queue)
    let tcp = NWProtocolTCP.Options()
    tcp.noDelay = true
    let parameters = NWParameters(tls: tls, tcp: tcp)
    parameters.serviceClass = .interactiveVideo
    let c = NWConnection(host: NWEndpoint.Host(host), port: port, using: parameters)
    connection = c
    c.stateUpdateHandler = { [weak self] state in
      guard let self, c === self.connection else { return }  // a replaced connection's news doesn't count
      switch state {
      case .ready:
        ShareLog.write("direct stream: connected to \(host):\(port)")
        self.sendHead()
        self.headSent = true
        self.onReconnect?()  // pictures made while connecting were dropped: begin with a keyframe
        self.listen()
        self.queue.asyncAfter(deadline: .now() + 5) { [weak self] in
          guard let self, c === self.connection else { return }
          self.wasLive = true
          self.lostTries = 0
        }
        // no 503 within 2 s of connecting: SprigCast is taking it again
        if self.waiting {
          self.queue.asyncAfter(deadline: .now() + 2) { [weak self] in
            guard let self, c === self.connection, self.waiting else { return }
            self.waiting = false
            ShareLog.write("direct stream: SprigCast is showing this leaf again")
            self.onWaiting?(false)
          }
        }
      case .failed(let error):
        ShareLog.write("direct stream: connection failed: \(error)")
        if self.pinFailed { return self.endChangedCertificate() }
        self.end(Self.noAnswer, lost: true)
      case .waiting(let error):
        ShareLog.write("direct stream: waiting: \(error)")
        if self.pinFailed { return self.endChangedCertificate() }
      default:
        break
      }
    }
    c.start(queue: queue)
    // a PC that's off or moved leaves the connection waiting for good, with the share looking live
    queue.asyncAfter(deadline: .now() + 8) { [weak self] in
      guard let self, c === self.connection, !self.headSent else { return }
      let denied = c.currentPath?.unsatisfiedReason == .localNetworkDenied
      ShareLog.write("direct stream: no answer in 8 s\(denied ? " (Local Network is off for this app)" : "")")
      if denied {
        return self.end(
          "Local Network is off. Turn it on for SprigCast Companion in your iPhone or iPad's Settings.", retry: false)
      }
      self.end(Self.noAnswer, lost: true)
    }
  }

  private static let noAnswer = "SprigCast didn't answer. Is it open, on the same Wi-Fi?"

  func stop() {
    queue.async {
      self.ended = true
      // the last chunk ends the body cleanly
      self.connection?.send(content: Data("0\r\n\r\n".utf8), completion: .contentProcessed { _ in })
      self.connection?.cancel()
      self.connection = nil
    }
  }

  /// One piece of the stream (whole TS packets).
  func send(_ data: Data) {
    guard !data.isEmpty else { return }
    queue.async {
      guard let c = self.connection, self.headSent, !self.ended else { return }
      var chunk = Data(String(data.count, radix: 16).utf8)
      chunk.append(contentsOf: [13, 10])
      chunk.append(data)
      chunk.append(contentsOf: [13, 10])
      self.inFlight += chunk.count
      c.send(content: chunk, completion: .contentProcessed { [weak self] error in
        guard let self, c === self.connection else { return }
        self.inFlight -= chunk.count
        if let error {
          ShareLog.write("direct stream: send failed: \(error)")
          self.end("SprigCast stopped receiving your screen.", lost: true)
        }
      })
    }
  }

  private func sendHead() {
    let path = link.url.path.hasSuffix("/") ? "\(link.url.path)stream" : "\(link.url.path)/stream"
    let head =
      "POST \(path) HTTP/1.1\r\nHost: \(link.url.host ?? ""):\(link.url.port ?? 0)\r\nX-Key: \(link.key)\r\n"
      + "X-Stream: \(kind)\r\nContent-Type: video/mp2t\r\nTransfer-Encoding: chunked\r\n\r\n"
    connection?.send(content: Data(head.utf8), completion: .contentProcessed { _ in })
  }

  /// SprigCast only answers when it turns the stream away (or at the end): read why.
  private func listen() {
    let c = connection
    c?.receive(minimumIncompleteLength: 1, maximumLength: 4096) { [weak self] data, _, done, error in
      guard let self, c === self.connection else { return }
      if let data, let text = String(data: data, encoding: .utf8), text.hasPrefix("HTTP/") {
        let code = text.split(separator: " ").dropFirst().first.map(String.init) ?? "?"
        ShareLog.write("direct stream: SprigCast answered \(code)")
        switch code {
        case "503": return self.waitForLeaf(text)
        case "401": return self.end("SprigCast forgot this phone. Link it again.", retry: false, forget: true)
        case "404": return self.end("This sprig isn't in SprigCast anymore. Link it again.", retry: false, forget: true)
        default: return self.end("SprigCast stopped receiving your screen (\(code)).")
        }
      }
      if done || error != nil {
        return self.end("SprigCast stopped receiving your screen.", lost: true)
      }
      self.listen()
    }
  }

  /// SprigCast sometimes turns a stream away the moment it starts (its leaf still waking up). A connection that
  /// fails within its first 5 s is tried again, up to 3 times 1 s apart, before the share gives up. Not for a
  /// forgotten phone (401) or a gone leaf (404). A screen share that was live and [lost] its connection is tried for
  /// about 30 s: only the user can start a new broadcast. Runs on [queue].
  private func end(_ why: String, retry: Bool = true, forget: Bool = false, lost: Bool = false) {
    guard !ended else { return }
    connection?.cancel()
    connection = nil
    if retry, retries < 3, ProcessInfo.processInfo.systemUptime - startedAt < 5 {
      retries += 1
      inFlight = 0
      ShareLog.write("direct stream: trying again (\(retries) of 3)")
      queue.asyncAfter(deadline: .now() + 1) { [weak self] in
        guard let self, !self.ended else { return }
        if let fresh = self.reload?() { self.link = fresh }
        self.onReconnect?()
        self.start()
      }
      return
    }
    if lost, kind == "screen", wasLive, lostTries < Self.lostMost {
      lostTries += 1
      inFlight = 0
      retries = 0
      ShareLog.write("direct stream: lost SprigCast, trying again (\(lostTries) of \(Self.lostMost))")
      if !waiting {
        waiting = true
        onLost?()
      }
      queue.asyncAfter(deadline: .now() + 3) { [weak self] in
        guard let self, !self.ended else { return }
        if let fresh = self.reload?() { self.link = fresh }
        self.start()
      }
      return
    }
    ended = true
    onEnd?(why, forget)
  }

  /// 503: nothing in SprigCast has shown this leaf for a while. Wait Retry-After (5-120 s, 15 if missing), then
  /// connect again. Runs on [queue].
  private func waitForLeaf(_ answer: String) {
    guard !ended else { return }
    connection?.cancel()
    connection = nil
    inFlight = 0
    var wait = 15.0
    for line in answer.components(separatedBy: "\r\n") where line.lowercased().hasPrefix("retry-after:") {
      if let n = Double(line.dropFirst("retry-after:".count).trimmingCharacters(in: .whitespaces)) { wait = n }
    }
    wait = min(120, max(5, wait))
    ShareLog.write("direct stream: SprigCast isn't showing this leaf, waiting \(Int(wait)) s")
    if !waiting {
      waiting = true
      onWaiting?(true)
    }
    queue.asyncAfter(deadline: .now() + wait) { [weak self] in
      guard let self, !self.ended else { return }
      if let fresh = self.reload?() { self.link = fresh }
      self.retries = 0  // waiting isn't a failure: a fresh 3 quick tries after it
      self.onReconnect?()
      self.start()
    }
  }

  /// The PC answered with a certificate other than the pinned one: SprigCast was reset or reinstalled (or it's
  /// another machine at that address). Never retried.
  private func endChangedCertificate() {
    ShareLog.write("direct stream: SprigCast's certificate changed since pairing")
    end("SprigCast was reset, so this phone needs linking again.", retry: false, forget: true)
  }
}
