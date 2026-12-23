// Scratch: silence with no sound from the start, and after a hold-up of seconds.
import Foundation
enum ShareLog { static func write(_ text: String) { print("log:", text) } }
let audio = AudioEncoder()
var times: [Double] = []
audio.onFrame = { _, t in times.append(t) }
func run(_ a: Double, _ b: Double, begin: Bool) { var t = a; while t < b { audio.keepGoing(now: t, begin: begin); t += 0.05 } }
run(1000, 1002, begin: false)
precondition(times.isEmpty, "started too soon")
run(1002, 1005, begin: true)
let first = times.count
print("silent start:", first, "frames in 3 s")
precondition(first > 120, "no silence from a muted start")
run(1010, 1013, begin: true)  // held up for 5 s
print("after a hold-up:", times.count - first, "frames in 3 s")
precondition(times.count - first > 120, "silence never came back")
precondition(zip(times, times.dropFirst()).allSatisfy { $0 < $1 }, "times went backwards")
print("PASS")
