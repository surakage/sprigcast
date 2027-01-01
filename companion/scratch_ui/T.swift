import XCTest
final class T: XCTestCase {
  let app = XCUIApplication(bundleIdentifier: "com.slothbloom.sprigcastCompanion")
  let board = XCUIApplication(bundleIdentifier: "com.apple.springboard")
  func shot(_ n: String) { try? XCUIScreen.main.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: "/tmp/pics/\(n).png")) }
  func testAlerts() throws {
    app.launch()
    let yes = board.alerts.buttons.element(boundBy: 1)
    if yes.waitForExistence(timeout: 20) { shot("0-ask"); yes.tap() }
    sleep(8); shot("1-app")
    XCUIDevice.shared.press(.home); sleep(2)
    for k in ["platform", "needs", "wrongkey", "pc_offline"] {
      try? "x".write(toFile: "/tmp/push-\(k)", atomically: true, encoding: .utf8)
      sleep(4); shot("2-\(k)"); sleep(6)
    }
    try? "x".write(toFile: "/tmp/push-needs", atomically: true, encoding: .utf8)
    let note = board.otherElements["NotificationShortLookView"].firstMatch
    if note.waitForExistence(timeout: 10) { note.press(forDuration: 1.5) }
    sleep(2); shot("3-long"); print(board.debugDescription.prefix(6000))
    let allow = board.buttons["Permitir"].firstMatch
    if allow.waitForExistence(timeout: 5) { allow.tap() }
    sleep(5); shot("4-allowed")
    app.terminate(); sleep(1)
    try? "x".write(toFile: "/tmp/push-platform", atomically: true, encoding: .utf8)
    if note.waitForExistence(timeout: 10) { note.tap() }
    sleep(10); shot("5-cold-open")
  }
}
