import gzip
import json

import pytest

from sprigcast import account


class Keys:
    def __init__(self):
        self.kept = {}

    def get_key(self, ref):
        return self.kept.get(ref)

    def set_key(self, ref, value):
        self.kept[ref] = value


class Settings:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def allKeys(self):  # noqa: N802 (QSettings)
        return list(self.values)

    def value(self, key, default=None):
        return self.values.get(key, default)

    def setValue(self, key, value):  # noqa: N802
        self.values[key] = value


class Service:
    """The account service, as far as these tests need it."""

    def __init__(self):
        self.asked = []
        self.answers = {}

    def __call__(self, method, path, body=None, session="", raw=None, headers=None, want_bytes=False):
        self.asked.append((method, path, body, session, headers))
        answer = self.answers.get((method, path))
        if callable(answer):
            return answer(body, raw, headers)
        return answer or (404, {"error": "not_found"})


ME = {"id": "acc1", "name": "Sloth", "links": [{"id": "l1", "place": "twitch"}], "backups": []}


@pytest.fixture
def made(tmp_path, monkeypatch):
    monkeypatch.setattr(account, "identity_for", lambda service: {"identity": f"note-{service}", "place": service})
    service, keys = Service(), Keys()
    now = [1000.0]
    acc = account.Account(config=tmp_path, call=service, keys=keys, settings=Settings(), clock=lambda: now[0])
    return acc, service, keys, now, tmp_path


def test_signing_in_makes_an_account_only_when_asked_and_keeps_the_session_in_the_password_store(made):
    acc, service, keys, now, _ = made

    def session(body, raw, headers):
        if not body.get("create"):
            return 404, {"error": "no_account"}
        return 201, {"session": "s3cret", "session_expires_in": 3600, "account": ME, "created": True}

    service.answers[("POST", "/v1/session")] = session
    with pytest.raises(account.NoAccount):
        acc.sign_in("twitch")
    assert not acc.signed_in()
    acc.sign_in("twitch", create=True)
    assert acc.signed_in() and acc.state()["account"]["name"] == "Sloth"
    assert "s3cret" in keys.kept[account.SESSION_REF]
    now[0] += 3600
    assert not acc.signed_in()  # ran out


def test_two_step_asks_for_the_code_then_signs_in(made):
    acc, service, _, _, _ = made
    service.answers[("POST", "/v1/session")] = lambda body, raw, headers: (
        (200, {"session": "s", "session_expires_in": 9999, "account": ME}) if body.get("code") == "123456"
        else (401, {"error": "code_needed"}))
    with pytest.raises(account.CodeNeeded):
        acc.sign_in("kick")
    acc.sign_in("kick", code="123 456")
    assert acc.signed_in()


def test_a_session_the_service_turned_down_signs_out_here(made):
    acc, service, keys, _, _ = made
    keys.set_key(account.SESSION_REF, json.dumps({"session": "old", "expires_at": 1e12}))
    service.answers[("GET", "/v1/me")] = (401, {"error": "unauthorized"})
    with pytest.raises(account.SignedOut):
        acc.refresh()
    assert not acc.signed_in()


def test_a_backup_holds_gardens_and_plugin_settings_but_no_secrets_or_viewer_data(tmp_path):
    (tmp_path / "gardens").mkdir()
    (tmp_path / "plugins-data").mkdir()
    (tmp_path / "gardens" / "Main.json").write_text(json.dumps(
        {"scenes": [{"name": "Live"}, {"name": "BRB"}], "stream_key": "live_123", "sources": [{"api_key": "x"}]}))
    (tmp_path / "plugins-data" / "auto-mod.json").write_text(json.dumps({"on": True, "webhook": "https://x"}))
    (tmp_path / "plugins-data" / "bot-defense.json").write_text(json.dumps({"offline_lock": True,
                                                                           "offline_locked": True}))
    (tmp_path / "plugins-data" / "critter-catch.json").write_text(json.dumps({"viewers": ["someone"]}))
    settings = Settings({"look/holiday_effects_on": True, "general/theme": "dark", "control/password": "pw",
                         "twitch/oauth": "t"})
    data, counts = account.make_backup(tmp_path, settings)
    body = json.loads(gzip.decompress(data))
    text = json.dumps(body)
    assert counts == {"blooms": 2, "plugins": 2}
    for secret in ("live_123", "api_key", "webhook", "pw", "offline_locked", "someone", "twitch/oauth"):
        assert secret not in text
    assert body["options"] == {"look/holiday_effects_on": True, "general/theme": "dark"}


def test_restoring_keeps_a_copy_first_and_keeps_this_computers_secrets(tmp_path):
    (tmp_path / "gardens").mkdir()
    (tmp_path / "plugins-data").mkdir()
    (tmp_path / "gardens" / "Main.json").write_text(json.dumps({"scenes": [{"name": "Mine"}]}))
    (tmp_path / "plugins-data" / "auto-mod.json").write_text(json.dumps({"on": False, "webhook": "mine"}))
    backup = gzip.compress(json.dumps({"format": account.FORMAT, "version": 1,
                                       "gardens": {"Main.json": {"scenes": [{"name": "Saved"}]},
                                                   "../evil.json": {}},
                                       "plugins": {"auto-mod.json": {"on": True}, "critter-catch.json": {}},
                                       "options": {"look/birthday": "05-01", "control/password": "x"}}).encode())
    settings = Settings({"look/birthday": "01-01"})
    kept = account.put_backup(backup, tmp_path, settings, 0)
    assert json.loads((kept / "gardens" / "Main.json").read_text())["scenes"][0]["name"] == "Mine"
    assert json.loads((tmp_path / "gardens" / "Main.json").read_text())["scenes"][0]["name"] == "Saved"
    assert json.loads((tmp_path / "plugins-data" / "auto-mod.json").read_text()) == {"webhook": "mine", "on": True}
    assert not (tmp_path / "plugins-data" / "critter-catch.json").exists()
    assert not (tmp_path.parent / "evil.json").exists()
    assert settings.values == {"look/birthday": "05-01"}


def test_backups_wait_ten_minutes_and_never_go_while_live(made):
    acc, service, keys, now, _ = made
    keys.set_key(account.SESSION_REF, json.dumps({"session": "s", "expires_at": 1e12}))
    made_ = []
    service.answers[("PUT", "/v1/me/backups")] = lambda body, raw, headers: (made_.append(headers) or
                                                                             (201, {"id": "b1"}))
    service.answers[("GET", "/v1/me")] = (200, ME)
    live = [True]
    acc.busy = lambda: live[0]
    acc.something_changed()
    acc.tick()
    assert made_ == []  # live
    live[0] = False
    acc.tick()
    assert len(made_) == 1 and made_[0]["x-backup-blooms"] == "0"
    acc.something_changed()
    now[0] += 300
    acc.tick()
    assert len(made_) == 1  # within 10 minutes of the last
    now[0] += 301
    acc.tick()
    assert len(made_) == 2
    acc.set_auto_backup(False)
    acc.something_changed()
    now[0] += 9999
    acc.tick()
    assert len(made_) == 2


def test_ids_from_the_screen_cant_reach_another_path(made):
    acc, _, keys, _, _ = made
    keys.set_key(account.SESSION_REF, json.dumps({"session": "s", "expires_at": 1e12}))
    with pytest.raises(account.AccountError):
        acc.restore("../me")


def test_an_uploaded_picture_is_a_small_square_png(tmp_path):
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    path = tmp_path / "me.jpg"
    image = QImage(800, 400, QImage.Format.Format_RGB32)
    image.fill(0x336699)
    image.setText("GPS", "here")
    image.save(str(path), "JPEG")
    data = account.square_png(path)
    out = QImage.fromData(data)
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and (out.width(), out.height()) == (256, 256)
    assert b"GPS" not in data


def test_secrets_inside_links_and_stream_places_stay_out(tmp_path):
    (tmp_path / "gardens").mkdir()
    garden = {"scenes": [], "outputs": [{"type": "stream", "service": "custom", "server": "rtmp://in.example/live",
                                         "key_ref": "stream/custom"}],
              "sources": [
                  {"url": "https://streamelements.com/overlay/5f2a9c1e7b3d4a0012ab34cd/eyJhbGciOiJIUzI1NiJ9xyz"},
                  {"url": "https://overlays.example.com/alerts?token=abc123&theme=dark&sig=zz"},
                  {"url": "https://streamlabs.com/alert-box/v3/A1B2C3D4E5F6G7H8I9J0"},
                  {"url": "https://www.slothbloom.com/clock?size=big"},
                  {"note": "rtmps://live.example/app/sk_live_1234567890abcdef"},
                  {"openai_key": "sk-1", "credential": "c", "bearer": "b", "pin": "1234", "private_key": "p",
                   "monkey": "kept"}]}
    (tmp_path / "gardens" / "Main.json").write_text(json.dumps(garden))
    data, _ = account.make_backup(tmp_path, Settings())
    text = gzip.decompress(data).decode()
    for secret in ("rtmp", "in.example", "eyJhbG", "5f2a9c", "abc123", "sig=", "A1B2C3", "sk_live",
                   "sk-1", "credential", "bearer", "1234", "private_key"):
        assert secret not in text, secret
    assert "https://overlays.example.com/alerts?theme=dark" in text
    assert "https://www.slothbloom.com/clock?size=big" in text
    assert '"monkey":"kept"' in text


def test_discord_reuses_the_slothbloom_sign_in(monkeypatch):
    from sprigcast import slothbloom_ai
    from sprigcast.output import oauth_loopback

    monkeypatch.setattr(slothbloom_ai, "_access", lambda: "discord-token")
    sent = []
    monkeypatch.setattr(oauth_loopback, "post_form", lambda url, fields, who, **kw: (
        sent.append((url, fields)) or {"identity": "n", "place": "discord"}))
    assert account.identity_for("discord")["identity"] == "n"
    assert sent[0][0].endswith("/v1/identity") and sent[0][1] == {"service": "discord", "access_token": "discord-token"}

    def gone():
        raise slothbloom_ai.AIError("Sign in with Discord first")

    monkeypatch.setattr(slothbloom_ai, "_access", gone)
    with pytest.raises(account.NeedsSignIn):
        account.identity_for("discord")
