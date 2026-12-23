// Scratch: drags the mouse from x1 y1 to x2 y2 (screen points), slowly.
import CoreGraphics
import Foundation
let a = CommandLine.arguments.dropFirst().compactMap(Double.init)
func send(_ t: CGEventType, _ x: Double, _ y: Double) {
  CGEvent(mouseEventSource: nil, mouseType: t, mouseCursorPosition: CGPoint(x: x, y: y), mouseButton: .left)?.post(tap: .cghidEventTap)
}
send(.mouseMoved, a[0], a[1]); usleep(300_000); send(.leftMouseDown, a[0], a[1]); usleep(80_000)
for i in 1...40 {
  let k = Double(i) / 40
  send(.leftMouseDragged, a[0] + (a[2] - a[0]) * k, a[1] + (a[3] - a[1]) * k); usleep(12_000)
}
send(.leftMouseUp, a[2], a[3])
