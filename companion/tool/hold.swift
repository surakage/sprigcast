// Scratch: presses and holds the Dynamic Island in the Simulator's window. Args: x y seconds (screen points).
import CoreGraphics
import Foundation
let a = CommandLine.arguments.dropFirst().compactMap(Double.init)
let p = CGPoint(x: a[0], y: a[1])
func send(_ t: CGEventType) {
  CGEvent(mouseEventSource: nil, mouseType: t, mouseCursorPosition: p, mouseButton: .left)?.post(tap: .cghidEventTap)
}
send(.mouseMoved); usleep(300_000); send(.leftMouseDown); usleep(UInt32(a[2] * 1_000_000)); send(.leftMouseUp)
