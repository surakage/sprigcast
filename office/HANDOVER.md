# Briar handover (2026-12-12 03:3xZ)

Briar = Android build + all shared Dart in `companion/` of surakage/sprigcast. Hawthorn (iOS) edits only ios/; shared Dart goes through Briar. Full history: project memory `briar-companion-office.md`.

## Rules
- Merge only on the user's own "merge" + green CI "check" job (the ios job isn't waited on).
- "build" = phone build only: dispatch .github/workflows/companion.yml on main. versionCode = 2000 + run_number (arm64), Play aab 10000 + run.
- Install only on the user's typed "install" (S25 by default; S26 only on "install on s26"). Installs go through the PC Remote Control session: start_remote_control with instructions plus a ~10 min blob link (GH_DEBUG=api gh api .../artifacts/ID/zip | grep productionresults). send_message to RC is refused.
- Save .apk/.aab to both Desktop and Downloads (Downloads gets cleaned).
- No message text, names or keys in logs. Brand: one colour per job (theme.dart Canopy jobs); pink only for On Air; Dark/Light only.

## State
- main 08e9903e: Read Chat Aloud (1782) + Two Cams (1784) merged. Build 310 installed on the S25. Play release 6 draft still = 304 (user uploads aab; ask before switching to 310).
- Hawthorn asked for an iPhone TestFlight build of 08e9903e (internal + external) and to merge iOS readAloud 1783.
- PR 1785 (claude/two-cams-log): log lines for both cameras opening + first picture, battery each minute, clearer read-aloud lines. Needs "merge".
- 310 log: Two Cams 13 min clean (0 dropped, 3.9 Mbps, 37.1 C). User: don't chase Read Chat Aloud testing.

## Open: UI overhaul (user 2026-12-12 03:05Z)
"overhaul of the UI, and placements of everything so its easier to find features, light weight, ease of use, simple to understand and branded... icons instead of text button style follow sprigcast color code"
- Mockups: /mnt/project-files/briar/mockups/ui-overhaul/ (dark/light 1-home, 2-share, 3-menu, 4-golive-setup, 5-on-air). Drawn by companion/test/mockups/ui2_mock_test.dart (SHOTS=dir) on branch claude/phone-ui-overhaul (4c35442c), with the new widgets in lib/ui/action_disc.dart (ActionDisc, ActionDisc.pearl, IconPick, DiscRow).
- Plan: tabs Home/Chat/Deck/Share (Camera+Screen merged into Share with an IconPick), Home top IconPick My PC / This Phone, action discs Live/Record (pearl), Clip magenta, Mark pearl, Details blue; one-line health; Blooms icon pick; Go Live setup on one page (Show discs teal, place logo tiles, quality line + Edit/Quality tiles, pink Go Live pill); on-air bar Mic/Flip/Stand By(amber)/Chat(lime)/More(violet) + red Hold To End; Menu sheet = Dark Mode CanopyToggle + discs Guest/Send Logs(indigo)/What's New/Tip/Help + Forget PC red; heart moves into the menu.
- Waiting for the user's "build it" or changes. Then build it for real on that branch, and post side-by-side pictures (mockup vs built) at the same scale for every phone size (test/fit_test.dart SHOTS).
