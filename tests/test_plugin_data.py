"""A plugin's data (user 2026-12-27): "all data should have a backup or clear option". community.back_up, restore
and clear work on any plugin board (community.board), for the Twitch account signed in now."""

import json

from sprigcast import community


class Box:
    def __init__(self, path=None):
        self.path = path
        self.data = community.load_json(path)


def test_back_up_restore_and_clear_any_board(tmp_path, monkeypatch):
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / "plugins-data" / name)
    monkeypatch.setattr(community, "_account", lambda: "streamer")
    name = "test_board.json"
    box = community.board(name, Box(community.account_file(name)), Box.__init__)
    try:
        assert community.back_up(name) is None  # nothing saved yet: nothing to copy
        community.save_json(community.account_file(name), {"rows": {"1": 3}})
        first = community.back_up(name, now=1_800_000_000)
        assert first is not None and first.parent.parent.name == "twitch-streamer" and first.parent.name == "test_board"
        assert community.clear(name)
        assert box.data == {} and not community.account_file(name).exists()
        assert len(community.backups(name)) == 2  # Clear backs up first, so it can be undone
        assert community.restore(name, first)
        assert box.data == {"rows": {"1": 3}}  # the board itself is loaded again
        bad = tmp_path / "bad.json"
        bad.write_text("[1, 2]")
        assert not community.restore(name, bad) and box.data == {"rows": {"1": 3}}
        for n in range(15):
            community.back_up(name, now=1_800_000_100 + n)
        assert len(community.backups(name)) == community.BACKUPS_KEPT
        assert json.loads(community.backups(name)[0].read_text()) == {"rows": {"1": 3}}
    finally:
        community._BOARDS[:] = [b for b in community._BOARDS if b[0] != name]


def test_every_leaderboard_names_its_files_and_step():
    """Each plugin's leaderboard heads one of its own steps, and Reset Each Month is in that step."""
    import importlib

    for module in ("fan_crown", "roll_call", "first_five", "punishments"):
        mod = importlib.import_module(f"sprigcast.store.{module}")
        cls = next(c for c in vars(mod).values() if isinstance(c, type) and getattr(c, "leaderboard", None))
        board = cls.leaderboard
        assert board.files and all(f.endswith(".json") for f in board.files)
        assert any(t == board.step and "monthly_reset" in keys for t, keys in cls.steps), module


def test_clear_data_uses_the_plugins_own_clear_when_given(tmp_path, monkeypatch):
    """(Violet) a file that holds more than the board (Critter Catch's journals): Clear Data backs it up, then calls the
    plugin's own clear(), and the file stays."""
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / "plugins-data" / name)
    monkeypatch.setattr(community, "_account", lambda: "streamer")
    name = "shared_board.json"
    community.save_json(community.account_file(name), {"journals": {"1": ["owl"]}, "month": {"1": 4}})
    cleared = []
    board = community.Leaderboard("Leaderboard", ("Caught",), lambda: [], files=(name,),
                                  clear=lambda: cleared.append(True))
    assert community.clear_data(board) and cleared == [True]
    assert community.account_file(name).exists() and len(community.backups(name)) == 1
