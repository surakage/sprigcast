// Opens alerts sealed by the PC's own seal_alert (src/sprigcast/control/anywhere.py; secret = bytes 0 to 31, at =
// 1798800000) with the iPhone's AlertNote.swift, and checks each one's title and line. run.sh runs it on a Mac.
import Foundation

let sealed: [(String, String, (String, String)?)] = [
  ("frames", "rYC30oiKVkDPh8saVgs33gxPPdJJOZgKidwtNKxQQxSzuFBfNTQLLKZ6bewGSwM76pJDFmyV28TT7r3XAmR2Ay2IJgDEHtfF5HgrAZBtbJI",
   ("Frames Dropping", "Viewers may see stutters.")),
  ("frames", "HS6xC2VlYVoGOcMPVdSPc8u8NwchWhR6Y8zeeR3T8AAXmjhjwqT1o37X4VzQSWo-vXtBiILzeAIcpj-wnAY-W4oTqVjeAYcXO3DfdK6ax4d4-e4",
   ("Frames Dropping", "Your recording is losing frames.")),
  ("platform", "gPXvilvxXaWipUXwCL0uPEj_-_FVpIH-b4xnavBefQdGEm6dwL9zMTUACplpvfg8mIjiGJASDCY8sLI7sljUacjNgDGPVXjGbqVhqcUA0Ub9WAg1NwkZPVWSugIWpnIC1yQ6pIVGCTUol3YYAqE",
   ("Twitch Disconnected", "Still live on YouTube and Kick.")),
  ("platform", "eVsJqt4Ls1tdmELnnUeumsTlqHjv9uz02sT0I41iT3qb64ye2XJwHo0tE9jfM4BuW5h8WVS3XvokBvKh7JQFLhBxBwffxMKLioXKQlmblzVrTo_9xP9-7nUSp21IjjKhxlYoLA",
   ("Twitch Disconnected", "Still live on Kick.")),
  ("platform", "ttfB3Vc4VTfmxPH-I-I7lN5LgmK20hGtnvIJrtfDGxcGp9xZ0-OoTnrOGXr-WW2oj6Ton3AgERUV334ti08xMOPnlJ_TTT6vYyRg8-wQngKYA4y9_6QpRmaHh0kHow",
   ("Twitch Disconnected", "")),
  ("platform", "t2cJ3Aq2U72_vbHt4LBadex6h7m0jwulLHbAZF0FX8B8yOdxwcJbShsTmt6jS186F-NCvFAKRqB4b1fjz0wriDu35hWexQX3BIJRIg",
   ("Platform Disconnected", "")),
  ("recording", "Fn1kL_Ncq0NQdeTokmlqZp2i30BDbKjUZHEIKUkgjQCCoxiB3KYshH5TCCMqpPh41hgwgaLN0TMaNtA4de6oGagVsPAGdVeBL0hTiTnVglc",
   ("Recording Stopped", "The drive is almost full.")),
  ("mic_away", "DDM45YsU8_lNNN0r2ej60ijJMw55JG18RYapzCyeDQtf8OxRm5AB2POVAYYQ1dBdxSDZJ8Xg_72RQG-UG-U3bPbLsIVXW0AvNPnQE6kRig",
   ("Your Mic Is On", "You're still Away.")),
  ("ends_soon", "OI4XVuqkZM0QEQzF1mi6p9tM5v0CsgnCFqt0KofeM3r161jpAgASaDObUb09g0ZhY6NYDfPwXfBK5ZDkpsjo0x_SLpQr4dPDQaUy9YjX8g",
   ("Stream Ends in 4 Minutes", "Break & End Guard is running.")),
  ("ends_soon", "COADbuuOtuTM8rq70bKnPBX7dlEWbemA8CjxlZ14FL_gmDleyBpk8JfYMxqS4TA0CS1O2p7TJWCAE6lbZgPzzglcXYrtgkzH77cEsTomMg",
   ("Stream Ends in 1 Minute", "Break & End Guard is running.")),
  ("needs", "BY0X8_vmVh-pd1h0bCTeheVGdG4E9AeQxGFuNnsQu2CCfHHhevlV6MrZiROU39JGpw6TBmJs6A3oF5lFMstXY-BdKGYogRAQ1nNJpEMhJu4OzmX5m4ozdat_JTnmHIIHMQxJ4LRFah6MOLbX8Pvpr8KtPeCZRA3etCzeCBh9KbDsmCxbhfGrqMdeVtS6fzcTzOvceQSepDNlVrnnLQ",
   ("Viewer Request", "MossyPaw: “tell the sloth he did great today é”")),
  ("newer", "rhrAqCMszk1r2021ECxLfQuf50JP70PU8Hp8Iwx7APEFp30CY4mC0eLPoeROkV4mkUFRE4TEuR19RTl94OypgA",
   nil),
]

var wrong = 0
func check(_ ok: Bool, _ what: String) {
  print(ok ? "ok    \(what)" : "WRONG \(what)")
  if !ok { wrong += 1 }
}

let key = AlertNote.key(from: Data(0..<32))
let now = Date(timeIntervalSince1970: 1_798_800_070)  // 70 s after they were sent
for (kind, note, want) in sealed {
  let got = AlertNote.open(note, key: key)
  let text = got?.text([:], now: now)
  check(got?.kind == kind && text?.title == want?.0 && text?.line == want?.1, "\(kind): \(String(describing: text))")
}
let first = sealed[0].1
check(AlertNote.open(first, key: AlertNote.key(from: Data(1..<33))) == nil, "another link's key opens nothing")
check(AlertNote.open((first.hasPrefix("A") ? "B" : "A") + first.dropFirst(), key: key) == nil, "a changed note opens nothing")
check(AlertNote.open("", key: key) == nil && AlertNote.open("%%%", key: key) == nil, "rubbish opens nothing")
check(AlertNote.bytes("-_8") == Data([0xfb, 0xff]), "the PC's base64url without padding is read")
check(AlertNote(kind: "pc_offline").text([:])?.title == "Your PC Went Offline", "the relay's own alert has its words")
let spanish = ["platform.named": ["{0} se desconectó", "Sigues en directo en {0}."], "and": [" y "]]
let platform = AlertNote.open(sealed[2].1, key: key)?.text(spanish)
check(platform?.line == "Sigues en directo en YouTube y Kick.", "the app's own words are used")
exit(wrong == 0 ? 0 : 1)
