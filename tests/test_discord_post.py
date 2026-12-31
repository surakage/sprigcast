"""packaging/discord_post.py: the Discord card for a release and for a tester build."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("discord_post", ROOT / "packaging" / "discord_post.py")
discord_post = importlib.util.module_from_spec(spec)
spec.loader.exec_module(discord_post)

NOTES = """Opening words about this beta.

### Added

- First new thing. More words that stay out of the card.
- Second new thing, which goes
  over two lines.
### Fixed

""" + "\n".join(f"- Fix {n}." for n in range(8))


def test_summary_keeps_first_sentences_and_counts_the_rest():
    text = discord_post.changelog_summary(NOTES, "v0.4.0")
    assert text.startswith("Opening words about this beta.")
    assert "• First new thing." in text and "More words" not in text
    assert "• Second new thing, which goes over two lines." in text
    assert "• Fix 4." in text and "• Fix 5." not in text and "…and 3 more" in text


def test_a_long_summary_stops_at_discords_limit():
    notes = "### Added\n\n" + "\n".join(f"- {'word ' * 60}{n}." for n in range(5)) * 8
    discord_post.PER_HEADING = 100
    try:
        text = discord_post.changelog_summary(notes, "v0.4.0")
    finally:
        discord_post.PER_HEADING = 5
    assert len(text) <= 4096 and text.endswith("(https://sprigcast.slothbloom.com/changelog).")


def test_release_and_test_cards(tmp_path, monkeypatch):
    setup = tmp_path / "SprigCast-Setup-0.4.0.exe"
    setup.write_bytes(b"x" * 2_000_000)
    release = discord_post.message("release", "v0.4.0", setup, None)["embeds"][0]
    assert release["title"] == "SprigCast Beta 0.4 is out"
    fields = {f["name"]: f["value"] for f in release["fields"]}
    assert fields["Size"] == "2 MB"
    assert fields["Download"] == "[SprigCast-Setup-0.4.0.exe](https://sprigcast.slothbloom.com)"
    assert "github.com" not in str(release)  # a public card only ever points at the website
    monkeypatch.setattr(discord_post, "merged_since_last_test", lambda tag: "• Something (#1)")
    test = discord_post.message("test", "test-2026-11-22", setup, "Beta 0.3 test build 1 (abc1234)")["embeds"][0]
    assert test["title"] == "New tester build: Beta 0.3 test build 1 (abc1234)" and "image" not in test
    assert "github.com" not in str(test)  # a tester card points at the website's test page too
    fields = {f["name"]: f["value"] for f in test["fields"]}
    assert fields["Download"] == "[SprigCast-Setup-0.4.0.exe](https://sprigcast.slothbloom.com/test)"


def test_tester_list_names_pull_requests_without_links(monkeypatch):
    log = {("tag", "--list", "test-*", "--sort=-creatordate"): "test-2026-11-26l\ntest-2026-11-26k\n",
           ("log", "--first-parent", "--format=%H%x09%s", "test-2026-11-26l..HEAD"): "abc\tPhone Camera pairing (#958)\n"}
    monkeypatch.setattr(discord_post.subprocess, "run",
                        lambda args, **kw: type("R", (), {"stdout": log.get(tuple(args[1:]), "")})())
    text = discord_post.merged_since_last_test("test-2026-11-26m")
    assert text == "Since test-2026-11-26l:\n• Phone Camera pairing (#958)" and "github" not in text


def test_no_webhook_posts_nothing(tmp_path, monkeypatch, capsys):
    setup = tmp_path / "SprigCast-Setup-0.4.0.exe"
    setup.write_bytes(b"x")
    monkeypatch.delenv("DISCORD_RELEASES_WEBHOOK", raising=False)
    monkeypatch.setattr(discord_post, "send", lambda *a: (_ for _ in ()).throw(AssertionError("sent")))
    assert discord_post.main(["release", "v0.4.0", str(setup)]) == 0
    assert "nothing was posted" in capsys.readouterr().out
    assert json.dumps(discord_post.message("release", "v0.4.0", setup, None))  # serializable


def test_merged_since_last_test_reads_titles_as_utf8(monkeypatch):
    """Windows reads a program's output as cp1252 unless told otherwise, and a curly quote in a commit title then
    broke the Tester Garden post (0.6 test build 7). git's output is always read as UTF-8, and a failed read is ''."""
    import subprocess
    from types import SimpleNamespace

    seen = []

    def run(cmd, **kw):
        seen.append(kw)
        if cmd[1] == "tag":
            return SimpleNamespace(stdout="test-0.6-6\n")
        if cmd[1] == "log" and "--first-parent" in cmd:
            return SimpleNamespace(stdout="abc\tPhone \u201cScreen\u201d \u2014 fix (#1586)\n")
        return SimpleNamespace(stdout=None)

    monkeypatch.setattr(subprocess, "run", run)
    text = discord_post.merged_since_last_test("test-0.6-7")
    assert "\u201cScreen\u201d" in text and "(#1586)" in text
    assert seen and all(kw.get("encoding") == "utf-8" for kw in seen)


def test_a_test_builds_release_text_starts_with_its_changes(monkeypatch, tmp_path):
    """packaging/tester_notes.py: the update pop-up shows this part (user 2026-12-28)."""
    from sprigcast import update

    spec = importlib.util.spec_from_file_location("tester_notes", ROOT / "packaging" / "tester_notes.py")
    tester_notes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tester_notes)
    changes = [("Twitch sign-in fits again", "2878"), ("Changelog: 0.7 test build 8", "2874"),
               ("es/fr: Remove From pop-up", "2873"), ("test_folder_foot follows the list", "2834")]
    monkeypatch.setattr(tester_notes, "changes_since_last_test", lambda tag: ("test-0.7-8", changes))
    out = tmp_path / "notes.md"
    assert tester_notes.main(["tester_notes.py", "test-0.7-9", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("## What's new\n\n- Twitch sign-in fits again\n\n# SprigCast tester guide")
    assert update.changes_only(text) == "- Twitch sign-in fits again"
    monkeypatch.setattr(tester_notes, "changes_since_last_test", lambda tag: ("", []))
    assert tester_notes.whats_new("test-0.7-9") == tester_notes.NOTHING
    workflow = (ROOT / ".github" / "workflows" / "windows-installer.yml").read_text(encoding="utf-8")
    assert "packaging\\tester_notes.py $tag notes.md" in workflow


def test_a_hand_written_list_wins_over_the_titles(monkeypatch, tmp_path):
    """docs/whats-new/<tag>.md: plain words for testers instead of pull request titles (Lichen 2026-12-31)."""
    spec = importlib.util.spec_from_file_location("tester_notes", ROOT / "packaging" / "tester_notes.py")
    tester_notes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tester_notes)
    changes = [("Guard: no module sets a name twice", "3012"), ("Tests: filters on Sapwood", "3003"),
               ("Picture Peek no longer holds the window", "3049")]
    monkeypatch.setattr(tester_notes, "changes_since_last_test", lambda tag: ("test-0.7-13", changes))
    monkeypatch.setattr(tester_notes, "WRITTEN", tmp_path)
    assert tester_notes.whats_new("test-0.7-14") == "- Picture Peek no longer holds the window"
    (tmp_path / "test-0.7-14.md").write_text("- Going live no longer pauses the window\n", encoding="utf-8")
    assert tester_notes.whats_new("test-0.7-14") == "- Going live no longer pauses the window"
    (tmp_path / "test-0.7-14.md").write_text("  \n", encoding="utf-8")
    assert tester_notes.whats_new("test-0.7-14") == "- Picture Peek no longer holds the window"
