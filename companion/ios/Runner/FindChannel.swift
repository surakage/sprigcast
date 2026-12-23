// SprigCast Companion: finds SprigCast PCs on the home Wi-Fi (Bonjour _sprigcast._tcp, Root PR 1601), so the
// app can re-find a paired PC after its address changed (Dart matches the TXT id/fp to the paired PC).
//
// Channel "sprigcast/find":
//   browse {timeoutMs?: Int (default 3000), id?: String} -> [{name, host, port, txt: {String: String}}]
//     With an id (the paired PC's, from its TXT) it answers as soon as that PC is found, not after the whole time.
//     Fails with "denied" when iOS keeps this app off the local network (the user said Don't Allow).
//   check {host, port, timeoutMs?: Int (default 3000)} -> "ok" (the PC answers) | "denied" (as above) | "none"
//   watch {on: Bool} -> nil. While on, Dart gets "network" {online: Bool} each time the phone joins, leaves or
//     switches networks, so a lost link tries again at once and not at the end of its wait.
//   openSettings -> this app's page in the Settings app, where Local Network can be turned back on
// Each service found is resolved to an address by opening (and at once closing) a TCP connection to it.
// iOS asks the user for Local Network access the first time (NSLocalNetworkUsageDescription).
import Flutter
import Foundation
import Network
import UIKit
import dnssd

enum FindChannel {
  private static var watch: NetworkWatch?

  static func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/find", binaryMessenger: messenger)
    channel.setMethodCallHandler { call, result in
      let args = call.arguments as? [String: Any] ?? [:]
      let ms = (args["timeoutMs"] as? Int) ?? 3000
      let seconds = Double(max(500, min(15_000, ms))) / 1000
      switch call.method {
      case "browse":
        Finder(wanted: args["id"] as? String ?? "").browse(seconds: seconds) { found in
          DispatchQueue.main.async {
            if let found { return result(found) }
            result(FlutterError(code: "denied", message: "Local Network is off for this app.", details: nil))
          }
        }
      case "check":
        guard let host = args["host"] as? String, let port = args["port"] as? Int,
          let to = UInt16(exactly: port).flatMap({ NWEndpoint.Port(rawValue: $0) })
        else { return result(FlutterError(code: "bad", message: "host and port are needed", details: nil)) }
        check(host: host, port: to, seconds: seconds) { said in DispatchQueue.main.async { result(said) } }
      case "watch":
        watch?.stop()
        watch = args["on"] as? Bool == true
          ? NetworkWatch { online in channel.invokeMethod("network", arguments: ["online": online]) } : nil
        result(nil)
      case "openSettings":
        if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
        result(nil)
      default:
        result(FlutterMethodNotImplemented)
      }
    }
  }

  /// One TCP connection to the PC, closed at once. A refused Local Network permission looks like any dead address to
  /// Dart's own sockets ("no route to host"); only the Network framework says why.
  private static func check(
    host: String, port: NWEndpoint.Port, seconds: Double, _ finish: @escaping (String) -> Void
  ) {
    let queue = DispatchQueue(label: "sprigcast.find.check")
    let c = NWConnection(host: NWEndpoint.Host(host), port: port, using: .tcp)
    var answered = false
    let say: (String) -> Void = { said in
      guard !answered else { return }
      answered = true
      c.stateUpdateHandler = nil
      c.cancel()
      if said != "ok" { PhoneLog.write("SprigCast's address checked: \(said)") }
      finish(said)
    }
    c.stateUpdateHandler = { state in
      switch state {
      case .ready: say("ok")
      case .failed: say("none")
      default: break  // .waiting: the permission question may still be on screen, so judge at the end
      }
    }
    queue.asyncAfter(deadline: .now() + seconds) {
      say(c.currentPath?.unsatisfiedReason == .localNetworkDenied ? "denied" : "none")
    }
    c.start(queue: queue)
  }
}

/// Says when the phone's network really changed. iOS reports a path several times while it settles, so a change
/// counts only once it has stayed the same for half a second.
private final class NetworkWatch {
  private let monitor = NWPathMonitor()
  private let queue = DispatchQueue(label: "sprigcast.find.network")
  private var last: String?
  private var settle: DispatchWorkItem?

  init(_ changed: @escaping (Bool) -> Void) {
    monitor.pathUpdateHandler = { [weak self] path in
      guard let self else { return }
      let online = path.status == .satisfied
      // the router tells two Wi-Fi networks apart: both are "en0"
      let now = online
        ? (path.availableInterfaces.first?.name ?? "") + path.gateways.map { "\($0)" }.sorted().joined(separator: ",")
        : "none"
      self.settle?.cancel()
      guard let last = self.last else { return self.last = now }  // how it is at the start, not a change
      guard now != last else { return }
      let work = DispatchWorkItem { [weak self] in
        self?.last = now
        DispatchQueue.main.async { changed(online) }
      }
      self.settle = work
      self.queue.asyncAfter(deadline: .now() + 0.5, execute: work)
    }
    monitor.start(queue: queue)
  }

  func stop() {
    monitor.cancel()
    queue.async { self.settle?.cancel() }
  }
}

private final class Finder {
  private let wanted: String  // this PC's id ends the search early; "" = look the whole time
  private var end: (() -> Void)?
  private let queue = DispatchQueue(label: "sprigcast.find")
  private var browser: NWBrowser?
  private var found: [String: [String: Any]] = [:]  // by service name
  private var resolving: [NWConnection] = []
  private var done = false
  private var denied = false

  init(wanted: String) { self.wanted = wanted }

  /// Answers nil when iOS keeps the app off the local network.
  func browse(seconds: Double, _ finish: @escaping ([[String: Any]]?) -> Void) {
    let browser = NWBrowser(
      for: .bonjourWithTXTRecord(type: "_sprigcast._tcp", domain: nil), using: .tcp)
    self.browser = browser
    browser.browseResultsChangedHandler = { [self] results, _ in
      for result in results { resolve(result) }
    }
    browser.stateUpdateHandler = { [self] state in
      switch state {
      case .failed(let error):
        PhoneLog.write("finding SprigCast failed: \(error)")
      case .waiting(let error):
        // a refused Local Network permission never fails, it waits; .ready follows if the user allows it meanwhile
        if case .dns(let code) = error, code == DNSServiceErrorType(kDNSServiceErr_PolicyDenied) { denied = true }
      case .ready:
        denied = false
      default:
        break
      }
    }
    end = { [self] in
      guard !done else { return }
      done = true
      end = nil
      browser.cancel()
      for c in resolving {
        c.stateUpdateHandler = nil
        c.cancel()
      }
      resolving = []
      browser.browseResultsChangedHandler = nil
      browser.stateUpdateHandler = nil
      if denied {
        PhoneLog.write("finding SprigCast: Local Network is off for this app in Settings")
        self.browser = nil
        return finish(nil)
      }
      let list = found.values.filter { $0["host"] != nil }
      PhoneLog.write("found \(list.count) SprigCast PC(s) on the Wi-Fi")
      finish(Array(list))
      self.browser = nil  // keeps self alive until here
    }
    browser.start(queue: queue)
    queue.asyncAfter(deadline: .now() + seconds) { [self] in end?() }
  }

  /// On [queue]: the PC looked for has both its id and its address, so there is nothing left to wait for.
  private func endIfFound(_ name: String) {
    guard !wanted.isEmpty, let pc = found[name], pc["host"] != nil,
      (pc["txt"] as? [String: String])?["id"] == wanted
    else { return }
    end?()
  }

  /// On [queue].
  private func resolve(_ result: NWBrowser.Result) {
    guard case .service(let name, _, _, _) = result.endpoint, !done else { return }
    var txt: [String: String] = [:]
    if case .bonjour(let record) = result.metadata {
      for (key, entry) in record.dictionary { txt[key] = entry }
    }
    if found[name] != nil {
      // the same PC again: its TXT (the id Dart matches) can come after the name does
      if !txt.isEmpty { found[name]?["txt"] = txt }
      endIfFound(name)
      return
    }
    found[name] = ["name": name, "txt": txt]
    // SprigCast listens on IPv4 only, and an IPv6 link-local address is no use without its zone
    let parameters = NWParameters.tcp
    (parameters.defaultProtocolStack.internetProtocol as? NWProtocolIP.Options)?.version = .v4
    let c = NWConnection(to: result.endpoint, using: parameters)
    resolving.append(c)
    c.stateUpdateHandler = { [self] state in
      switch state {
      case .ready:
        if case .hostPort(let host, let port) = c.currentPath?.remoteEndpoint {
          var text = "\(host)"
          if let cut = text.firstIndex(of: "%") { text = String(text[..<cut]) }  // drop an IPv6 zone
          found[name]?["host"] = text
          found[name]?["port"] = Int(port.rawValue)
        }
        c.cancel()
        endIfFound(name)
      case .failed:
        c.cancel()
      default:  // .waiting: a phone just back on Wi-Fi can still get through before the time is up
        break
      }
    }
    c.start(queue: queue)
  }
}
