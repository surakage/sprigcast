// Opens alerts sealed by the PC's own seal_alert (src/sprigcast/control/anywhere.py; secret = bytes 0 to 31, at =
// 1798800000) with the iPhone's AlertNote.swift, and checks each one's title and line. run.sh runs it on a Mac.
import Foundation

let sealed: [(String, String, (String, String)?)] = [
  ("frames", "vZyr81sR5ZZZC3nR5OuYYsSSz4zfM84fL_Yo2rICYCUXIC7ZStDIbex9ilTi1kl1SqbIP2RKN0GyOX9ATpWUtwWcMq8XvBYtcZnwqpZm-xg",
   ("Frames Dropping", "Viewers may see stutters.")),
  ("frames", "PzcO4ufP9r76RVZkJf2nKQzQ9tqsqEunz3Rjexpsfj2dlhhu9mMiMrv-px67F6Rd33Sx5LMxaZKw4HL2uQIsAF-qLkgqjEGbTBHwsmVsGTD8q9Y",
   ("Frames Dropping", "Your recording is losing frames.")),
  ("platform", "N2nCuw3Fl0lKPe1Qvn_hlypaYI0jPxRaZd8Xo-4IhJOMZfo_LUfzv3STlMjbmKZwBKo8UfMqN72hHd4gRKI5OoNmRKq8y8AmAV6iqmM2gPXdtMfPuQPv4zwpYy5Hu-wnJJOgvjpHgBX3L1l5k58",
   ("Twitch Disconnected", "Still live on YouTube and Kick.")),
  ("platform", "xUu40qT_UpE0Mr5VMT-MPhz9SXc39A4ILt_lAcwVdt_Wkq_tjKamMZ4Zhvw2EfPUnOFs9ZyiBfoCCL0-9Hq3lrUv0YG4g_h4oITakNfwbdw1QGeL74MVf8srpYNjN1XTLVPTfA",
   ("Twitch Disconnected", "Still live on Kick.")),
  ("platform", "7__MCEC3f4FIExytd7R0HaQJJQj04FpDepadlTLyRYLcJF_jVOyieYj_nyJO4Cva1Bx8WUJHyxmN5f-NKShxDpZoBDRKiSTBDnYDLoHm3i4N9IJck6PbH8L36Q62lg",
   ("Twitch Disconnected", "")),
  ("platform", "irtNKPUwgg3EpQyflhyUe5Zyh8Eq58NH9RoFjeGVIa2-9CRIH0ylQMdzwNsKa1vEhUIj2fjQTCD26ev1iTw9zHQ39qabQiXaFvoObQ",
   ("Platform Disconnected", "")),
  ("recording", "y3tSRtfMk7mNXA19IUjZIiwnG0ysc9yHiRhoE5Mg6dJWGmUbid3l4t95ikNNht1SSqPcoSMaArvUjueJj9kMY3RQZnxF-olaGpcQ6L4aQDI",
   ("Recording Stopped", "The drive is almost full.")),
  ("mic_away", "rOLuVR0mR3bC8q8qbMOU583TwDo_-qg9nPmpr3vuF3LASzW-oYnpXv0pN3OAXl4Hk7QM0CpYt8X1Odtm8RCpwt3VYsCmhva83CSFCrth5Q",
   ("Your Mic Is On", "You're still Away.")),
  ("ends_soon", "FmjQ3gzuoS57pILM7pRHneJ9BSoUBdE23Hs1WVRmb_WNFhS_PIkzQAuhF_t2wuw5GMBr9JVrCitBfbN4GhX3eDieBjTEbNNXmAsIo1uEIg",
   ("Stream Ends in 4 Minutes", "Break & End Guard is running.")),
  ("ends_soon", "rjm2GNFtaRjn1eazhac2UIi3taInKokMCEr4O4t3pWIaZegTeiIg41bihndolZgwmS-FMUPMqW0Hqun2SAn-tFzWgS4boqnkNupErs5VRQ",
   ("Stream Ends in 1 Minute", "Break & End Guard is running.")),
  ("needs", "Gf7bSnyU8saoVvuRe020A5B4OBKnavDRHS3D1Fm8cnWXLPUmInrBRFHde8KVl5m4HNo1lqyxy-p2rBUUNRoy4xc95YK9Zuj68Be7CnoROQNkkBFaClshW4OKewbdzXbeJoOD4PmkoVdKLM9KmpvxBZcpx-YD-Iz6xNTSmr2Lh4H3qVUasjVZoWwd2yLNZGig9y9rNOH9mcsfhBUi2Q",
   ("Text to Speech", "MossyPaw: “tell the sloth he did great today é”")),
  ("newer", "VqOD9zliFZWeEsMObJEm-1SJMDNCJsZwBuhpZiHIWEmQoPRVjivYl-PDLz6rMMhtTydZ1TXIibiQiLsKqMOG0g",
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
