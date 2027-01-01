import XCTest
final class T: XCTestCase {
  let app = XCUIApplication(bundleIdentifier: "com.slothbloom.sprigcastCompanion")
  let board = XCUIApplication(bundleIdentifier: "com.apple.springboard")
  func shot(_ n: String) { try? XCUIScreen.main.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: "/tmp/pics/\(n).png")) }
  func any(_ text: String) -> XCUIElement { board.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", text)).firstMatch }
  func testAlerts() throws {
    app.launch()
    let yes = board.alerts.buttons.element(boundBy: 1)
    if yes.waitForExistence(timeout: 20) { shot("0-ask"); yes.tap() }
    sleep(17); shot("1-app")
    XCUIDevice.shared.press(.home)
    for (n, w) in [("platform", "Twitch"), ("wrongkey", "detuvo"), ("pc_offline", "PC se")] {
      print("SEEN", n, any(w).waitForExistence(timeout: 15)); shot("2-\(n)")
    }
    let note = any("MossyPaw")
    print("SEEN needs", note.waitForExistence(timeout: 20)); shot("2-needs")
    if note.exists { note.press(forDuration: 1.5) }
    sleep(2); shot("3-long")
    let allow = board.buttons["Permitir"].firstMatch
    print("ALLOW", allow.waitForExistence(timeout: 5)); if allow.exists { allow.tap() }
    sleep(4); shot("4-allowed")
    app.terminate()
    let cold = any("Twitch")
    print("SEEN cold", cold.waitForExistence(timeout: 45)); shot("5-cold-note"); if cold.exists { cold.tap() }
    sleep(10); shot("6-cold-open")
  }
}
