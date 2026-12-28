"""(Fir, Dew build 7) a Twitch sign-in from before the moderation tools lacks their scopes: Twitch leaves held lines
and unban requests out without a word. Needs You asks once to connect again; Later hides it for this run."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _sync(job, done=None):
    result = job()
    if done is not None:
        done(result, None)


def test_an_old_twitch_sign_in_asks_to_connect_again(monkeypatch):
    from sprigcast.app import moderation_pages as mp
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(mp, "_reconnect", {"need": False, "later": False})
    monkeypatch.setattr(mp, "needs_store", lambda: None)
    monkeypatch.setattr(mp, "helpers", lambda: None)
    monkeypatch.setattr(twitch_auth, "connected_account", lambda: "slothbloom")
    have = set(twitch_auth.TWITCH_MOD_SCOPES)  # polls and blocked words missing: one reconnect covers both
    monkeypatch.setattr(twitch_auth, "has_scope", lambda s: s in have)
    told = []
    mp.check_reconnect(lambda: told.append(True), _sync)
    assert told and [r["kind"] for r in mp.needs_rows()] == ["reconnect"] and mp.needs_count() == 1
    assert mp.needs_rows()[0]["text"] == "Connect again to use the new moderation tools."
    mp.reconnect_answer(None, False, lambda: told.append("later"))
    assert mp.needs_rows() == [] and mp.needs_count() == 0

    mp._reconnect.update(later=False)
    have |= set(twitch_auth.CHAT_TOOL_SCOPES)  # all there: nothing asked
    mp.check_reconnect(None, _sync)
    assert mp.needs_rows() == []
    monkeypatch.setattr(twitch_auth, "connected_account", lambda: None)  # not signed in: not this row's job
    have.clear()
    mp.check_reconnect(None, _sync)
    assert mp.needs_rows() == []


def test_the_row_draws_on_home_and_in_the_shield(monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app import moderation_pages as mp

    monkeypatch.setattr(mp, "_reconnect", {"need": True, "later": False})
    monkeypatch.setattr(mp, "needs_store", lambda: None)
    monkeypatch.setattr(mp, "helpers", lambda: None)
    row = mp.reconnect_rows()[0]
    page = mp.HomePage(run=_sync)
    line = page._need_row(row, last=True)
    from PySide6.QtWidgets import QPushButton

    assert [b.text() for b in line.findChildren(QPushButton)] == ["Connect", "Later"]
