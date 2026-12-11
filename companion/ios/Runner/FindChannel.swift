// SprigCast Companion: finds SprigCast PCs on the home Wi-Fi (Bonjour _sprigcast._tcp, Root PR 1601), so the
// app can re-find a paired PC after its address changed (Dart matches the TXT id/fp to the paired PC).
//
// Channel "sprigcast/find":
//   browse {timeoutMs?: Int (default 3000)} -> [{name, host, port, txt: {String: String}}]
// Each service found is resolved to an address by opening (and at once closing) a TCP connection to it.
// iOS asks the user for Local Network access the first time (NSLocalNetworkUsageDescription).
import Flutter
import Foundation
import Network

enum FindChannel {
  static func register(messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "sprigcast/find", binaryMessenger: messenger)
    channel.setMethodCallHandler { call, result in
      guard call.method == "browse" else { return result(FlutterMethodNotImplemented) }
      let ms = ((call.arguments as? [String: Any])?["timeoutMs"] as? Int) ?? 3000
      Finder().browse(seconds: Double(max(500, min(15_000, ms))) / 1000) { found in
        DispatchQueue.main.async { result(found) }
      }
    }
  }
}

private final class Finder {
  private let queue = DispatchQueue(label: "sprigcast.find")
  private var browser: NWBrowser?
  private var found: [String: [String: Any]] = [:]  // by service name
  private var resolving: [NWConnection] = []
  private var done = false

  func browse(seconds: Double, _ finish: @escaping ([[String: Any]]) -> Void) {
    let browser = NWBrowser(
      for: .bonjourWithTXTRecord(type: "_sprigcast._tcp", domain: nil), using: .tcp)
    self.browser = browser
    browser.browseResultsChangedHandler = { [self] results, _ in
      for result in results { resolve(result) }
    }
    browser.stateUpdateHandler = { state in
      if case .failed(let error) = state { PhoneLog.write("finding SprigCast failed: \(error)") }
    }
    browser.start(queue: queue)
    queue.asyncAfter(deadline: .now() + seconds) { [self] in
      done = true
      browser.cancel()
      resolving.forEach { $0.cancel() }
      resolving = []
      let list = found.values.filter { $0["host"] != nil }
      PhoneLog.write("found \(list.count) SprigCast PC(s) on the Wi-Fi")
      finish(Array(list))
      self.browser = nil  // keeps self alive until here
    }
  }

  /// On [queue].
  private func resolve(_ result: NWBrowser.Result) {
    guard case .service(let name, _, _, _) = result.endpoint, found[name] == nil, !done else { return }
    var txt: [String: String] = [:]
    if case .bonjour(let record) = result.metadata {
      for (key, entry) in record.dictionary { txt[key] = entry }
    }
    found[name] = ["name": name, "txt": txt]
    let c = NWConnection(to: result.endpoint, using: .tcp)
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
      case .failed, .waiting:
        c.cancel()
      default:
        break
      }
    }
    c.start(queue: queue)
  }
}
