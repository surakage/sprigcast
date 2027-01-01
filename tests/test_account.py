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


def _shelf(tmp_path, main_scenes, other=None):
    """A config folder as SprigCast keeps it: Main in scenes.json, the rest in gardens/, the list in gardens.json."""
    (tmp_path / "gardens").mkdir(exist_ok=True)
    (tmp_path / "paths").mkdir(exist_ok=True)
    (tmp_path / "plugins-data").mkdir(exist_ok=True)
    (tmp_path / "scenes.json").write_text(json.dumps(main_scenes))
    gardens = [{"id": "garden-1", "name": "Main", "file": "scenes.json"}]
    if other is not None:
        (tmp_path / "gardens" / "garden-test.json").write_text(json.dumps(other))
        gardens.append({"id": "garden-test", "name": "Test", "file": "gardens/garden-test.json"})
    (tmp_path / "paths" / "path-1.json").write_text(json.dumps(
        {"outputs": [{"type": "stream", "server": "rtmp://live.example/app", "key_ref": "stream/twitch"}]}))
    (tmp_path / "gardens.json").write_text(json.dumps(
        {"garden": "garden-1", "gardens": gardens, "path": "path-1",
         "paths": [{"id": "path-1", "name": "Main", "file": "paths/path-1.json"}]}))


def test_a_backup_holds_gardens_and_plugin_settings_but_no_secrets_or_viewer_data(tmp_path):
    _shelf(tmp_path, {"scenes": [{"name": "Live"}, {"name": "BRB"}], "stream_key": "live_123",
                      "sources": [{"api_key": "x"}]})
    (tmp_path / "plugins-data" / "auto-mod.json").write_text(json.dumps({"on": True, "webhook": "https://x"}))
    (tmp_path / "plugins-data" / "bot-defense.json").write_text(json.dumps({"offline_lock": True,
                                                                           "offline_locked": True}))
    (tmp_path / "plugins-data" / "critter-catch.json").write_text(json.dumps({"viewers": ["someone"]}))
    settings = Settings({"look/holiday_effects_on": True, "general/theme": "dark", "control/password": "pw",
                         "twitch/oauth": "t"})
    data, counts = account.make_backup(tmp_path, settings)
    body = json.loads(gzip.decompress(data))
    text = json.dumps(body)
    assert counts == {"blooms": 2, "plugins": 2, "gardens": 1, "garden": "Main"}
    for secret in ("live_123", "api_key", "webhook", "pw", "offline_locked", "someone", "twitch/oauth",
                   "rtmp://live.example"):
        assert secret not in text
    assert body["options"] == {"look/holiday_effects_on": True, "general/theme": "dark"}


def test_the_backup_holds_only_the_open_garden(tmp_path):
    """(User 2026-12-31: "back up for the current garden not all the gardens") Main in scenes.json is open; Test
    and the old .bak/.before copies stay out. Paths (stream and recording settings) go in."""
    _shelf(tmp_path, {"scenes": [{"name": "Main 1"}, {"name": "Main 2"}, {"name": "Main 3"}]},
           {"scenes": [{"name": "Test 1"}]})
    for spare in ("garden-test.bak.json", "garden-test.before-one-list.json"):
        (tmp_path / "gardens" / spare).write_text(json.dumps({"scenes": [{"name": "old"}] * 9}))
    data, counts = account.make_backup(tmp_path, Settings())
    body = json.loads(gzip.decompress(data))
    assert body["version"] == 3 and body["garden"] == {"id": "garden-1", "name": "Main", "file": "scenes.json"}
    assert sorted(body["files"]) == ["paths/path-1.json", "scenes.json"]
    assert counts["blooms"] == 3 and counts["garden"] == "Main"
    assert body["files"]["paths/path-1.json"]["outputs"][0] == {"type": "stream", "key_ref": "stream/twitch"}
    index = json.loads((tmp_path / "gardens.json").read_text())
    index["garden"] = "garden-test"  # Test open now: only Test goes in
    (tmp_path / "gardens.json").write_text(json.dumps(index))
    body = json.loads(gzip.decompress(account.make_backup(tmp_path, Settings())[0]))
    assert body["garden"]["name"] == "Test" and "scenes.json" not in body["files"]


def test_restoring_one_garden_leaves_the_others_as_they_are(tmp_path):
    _shelf(tmp_path, {"scenes": [{"name": "Main now"}]}, {"scenes": [{"name": "Test now"}]})
    backup = gzip.compress(json.dumps({"format": account.FORMAT, "version": 3,
                                       "garden": {"id": "garden-test", "name": "Test",
                                                  "file": "gardens/garden-test.json"},
                                       "paths": [], "files": {"gardens/garden-test.json": {"scenes": [{"name": "Saved"}]}},
                                       "plugins": {}, "options": {}}).encode())
    account.put_backup(backup, tmp_path, Settings(), 0)
    assert json.loads((tmp_path / "scenes.json").read_text())["scenes"][0]["name"] == "Main now"  # untouched
    assert json.loads((tmp_path / "gardens" / "garden-test.json").read_text())["scenes"][0]["name"] == "Saved"
    index = json.loads((tmp_path / "gardens.json").read_text())
    assert [g["name"] for g in index["gardens"]] == ["Main", "Test"] and index["garden"] == "garden-test"
    # a garden this PC doesn't have, whose file name is taken here: added beside the others, nothing overwritten
    other = gzip.compress(json.dumps({"format": account.FORMAT, "version": 3,
                                      "garden": {"id": "garden-9", "name": "Stream Night", "file": "scenes.json"},
                                      "paths": [], "files": {"scenes.json": {"scenes": [{"name": "Night"}]}},
                                      "plugins": {}, "options": {}}).encode())
    account.put_backup(other, tmp_path, Settings(), 1)
    index = json.loads((tmp_path / "gardens.json").read_text())
    assert [g["name"] for g in index["gardens"]] == ["Main", "Test", "Stream Night"]
    added = index["gardens"][2]
    assert added["file"] != "scenes.json" and index["garden"] == "garden-9"
    assert json.loads((tmp_path / added["file"]).read_text())["scenes"][0]["name"] == "Night"
    assert json.loads((tmp_path / "scenes.json").read_text())["scenes"][0]["name"] == "Main now"


def test_a_gardens_backups_make_room_among_themselves(made):
    """(Dew) three kept: backing up Test again replaces Test's older one, never Main's."""
    acc, service, keys, now, config = made
    now[0] = 1_800_000_000.0
    acc._q().setValue(account.MADE_KEY, account.VERSION)
    _shelf(config, {"scenes": []}, {"scenes": []})
    index = json.loads((config / "gardens.json").read_text())
    index["garden"] = "garden-test"
    (config / "gardens.json").write_text(json.dumps(index))
    keys.set_key(account.SESSION_REF, json.dumps({"session": "s", "expires_at": 1e12}))
    old = now[0] - 3600
    kept = [{"id": "3", "made": (old + 20) * 1000, "label": "Garden: Test"},
            {"id": "2", "made": (old + 10) * 1000, "label": "Garden: Test"},
            {"id": "1", "made": old * 1000, "label": "Garden: Main"}]
    service.answers[("GET", "/v1/me")] = (200, {**ME, "backups": kept})
    service.answers[("DELETE", "/v1/me/backups/2")] = (200, {"ok": True})
    service.answers[("PUT", "/v1/me/backups")] = lambda body, raw, headers: (201, {"id": "4"})
    acc.refresh()
    acc.back_up_now()
    asked = [(a[0], a[1]) for a in service.asked]
    assert ("DELETE", "/v1/me/backups/2") in asked  # Test's oldest, not Main's
    put = next(a for a in service.asked if a[0] == "PUT")
    assert put[4]["x-backup-label"] == "Garden: Test"


def test_restoring_keeps_a_copy_first_and_keeps_this_computers_secrets(tmp_path):
    _shelf(tmp_path, {"scenes": [{"name": "Mine"}]})
    (tmp_path / "plugins-data" / "auto-mod.json").write_text(json.dumps({"on": False, "webhook": "mine"}))
    backup = gzip.compress(json.dumps({"format": account.FORMAT, "version": 2,
                                       "files": {"scenes.json": {"scenes": [{"name": "Saved"}]},
                                                 "gardens/garden-b.json": {"scenes": []},
                                                 "../evil.json": {}, "gardens/../../evil.json": {},
                                                 "plugins-data/x.json": {}},
                                       "plugins": {"auto-mod.json": {"on": True}, "critter-catch.json": {}},
                                       "options": {"look/birthday": "05-01", "control/password": "x"}}).encode())
    settings = Settings({"look/birthday": "01-01"})
    kept = account.put_backup(backup, tmp_path, settings, 0)
    assert json.loads((kept / "scenes.json").read_text())["scenes"][0]["name"] == "Mine"
    assert (kept / "gardens.json").is_file() and (kept / "paths" / "path-1.json").is_file()
    assert json.loads((tmp_path / "scenes.json").read_text())["scenes"][0]["name"] == "Saved"
    assert (tmp_path / "gardens" / "garden-b.json").is_file()
    assert json.loads((tmp_path / "plugins-data" / "auto-mod.json").read_text()) == {"webhook": "mine", "on": True}
    assert not (tmp_path / "plugins-data" / "critter-catch.json").exists()
    assert not (tmp_path / "plugins-data" / "x.json").exists()
    assert not (tmp_path.parent / "evil.json").exists()
    assert settings.values == {"look/birthday": "05-01"}


def test_an_old_backup_without_main_is_never_put_in_place(tmp_path):
    _shelf(tmp_path, {"scenes": [{"name": "Mine"}]})
    old = gzip.compress(json.dumps({"format": account.FORMAT, "version": 1,
                                    "gardens": {"garden-test.json": {"scenes": []}}}).encode())
    with pytest.raises(account.AccountError, match="older version"):
        account.put_backup(old, tmp_path, Settings(), 0)
    assert json.loads((tmp_path / "scenes.json").read_text())["scenes"][0]["name"] == "Mine"


def test_two_step_changes_read_the_account_again(made):
    """(User's build 14 try) two-step went on, but the page kept saying off and "None yet"."""
    acc, service, keys, _, _ = made
    keys.set_key(account.SESSION_REF, json.dumps({"session": "s", "expires_at": 1e12}))
    view = {**ME, "two_step": False, "recovery_codes_left": 0}
    service.answers[("GET", "/v1/me")] = lambda body, raw, headers: (200, dict(view))
    acc.refresh()

    def confirm(body, raw, headers):
        view.update(two_step=True, recovery_codes_left=10)
        return 200, {"two_step": True, "recovery_codes": ["A"] * 10, "session": "s2", "session_expires_in": 9999}

    service.answers[("POST", "/v1/me/two-step/confirm")] = confirm
    acc.two_step_confirm("123456")
    assert acc.state()["account"]["two_step"] is True and acc.state()["account"]["recovery_codes_left"] == 10
    assert service.asked[-1][3] == "s2"  # read with the new session
    view.update(two_step=False)
    acc.refresh()
    service.answers[("POST", "/v1/me/two-step/setup")] = lambda body, raw, headers: (
        view.update(two_step=True) or (400, {"error": "already_on"}))
    with pytest.raises(account.AccountError, match="already on"):
        acc.two_step_setup()
    assert acc.state()["account"]["two_step"] is True  # the refusal put the page right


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


def test_the_last_account_seen_is_kept_sealed_on_this_pc(made):
    """(User 2026-12-31 "the account load is not instant") shown at once at the next start; the file says nothing."""
    acc, service, keys, _, config = made
    keys.set_key(account.SESSION_REF, json.dumps({"session": "s", "expires_at": 1e12}))
    service.answers[("GET", "/v1/me")] = (200, {**ME, "name": "Suraruisuh"})
    acc.refresh()
    acc.remember(picture=b"PICTURE")
    raw = (config / account.SEEN_FILE).read_bytes()
    assert b"Suraruisuh" not in raw and b"PICTURE" not in raw
    later = account.Account(config=config, call=service, keys=keys, settings=Settings(), clock=lambda: 1000.0)
    seen = later.state()
    assert seen["account"] is None and seen["seen"]["name"] == "Suraruisuh" and seen["seen_picture"] == b"PICTURE"
    (config / account.SEEN_FILE).write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))  # changed: not opened
    assert account.Account(config=config, call=service, keys=keys, settings=Settings()).remembered() == (None, b"")
    later.sign_out()
    assert not (config / account.SEEN_FILE).exists() and not keys.get_key(account.SEEN_REF)


def test_a_backup_within_ten_minutes_waits_and_is_no_trouble(made):
    """(Dew, build 16) a restart within 10 minutes asked too early and showed "Backup Didn't Work"."""
    acc, service, keys, now, _ = made
    now[0] = 1_800_000_000.0  # the service's times are epoch milliseconds
    acc._q().setValue(account.MADE_KEY, account.VERSION)  # this PC already made a whole (version 2) one
    keys.set_key(account.SESSION_REF, json.dumps({"session": "s", "expires_at": 1e12}))
    service.answers[("GET", "/v1/me")] = (200, {**ME, "backups": [{"id": "1", "made": (now[0] - 240) * 1000}]})
    acc.refresh()  # a fresh start: the last backup's time comes from the account's own list
    with pytest.raises(account.TooSoon) as waited:
        acc.back_up_now()
    assert waited.value.next_at == now[0] + 360 and waited.value.ago == 240
    assert not [a for a in service.asked if a[0] == "PUT"]  # no early call
    acc.something_changed()
    assert acc._backup_due == now[0] + 360
    now[0] += 360
    service.answers[("PUT", "/v1/me/backups")] = (429, {"error": "too_soon"})  # the service knows a newer one
    acc.tick()
    assert acc.problem == "" and acc._backup_due > now[0]


# Devices and Sign In a Phone (2027-01-01) ------------------------------------------------------------------

def _signed_in(keys):
    keys.set_key(account.SESSION_REF, json.dumps({"session": "s", "expires_at": 1e12}))


def test_sign_in_and_reads_say_this_computers_kind_never_its_name(made):
    acc, service, _, _, _ = made
    service.answers[("POST", "/v1/session")] = (200, {"session": "s", "session_expires_in": 9999, "account": ME})
    acc.sign_in("twitch")
    sent = service.asked[-1][2]
    assert sent["device"] == account.device_kind() and sent["device"] in ("windows", "mac", "linux")
    service.answers[("GET", "/v1/me")] = (200, {**ME, "devices": [{"id": "d1", "kind": "windows", "this": True}]})
    acc.refresh()
    assert service.asked[-1][4] == {"x-device-kind": account.device_kind()}
    assert acc.devices() == [{"id": "d1", "kind": "windows", "this": True}]


def test_no_device_list_from_an_older_service_hides_the_card(made):
    acc, service, keys, _, _ = made
    _signed_in(keys)
    service.answers[("GET", "/v1/me")] = (200, ME)
    acc.refresh()
    assert acc.devices() is None


def test_phone_code_steps_and_the_answer(made):
    acc, service, keys, _, _ = made
    _signed_in(keys)
    service.answers[("POST", "/v1/me/phone-code")] = lambda body, raw, headers: (
        (201, {"id": "c" * 22, "code": "K7M4P2XD", "link": "https://account.slothbloom.com/p#K7M4P2XD",
               "expires_at": 2000}) if body.get("code") == "123456" else (401, {"error": "code_needed"}))
    with pytest.raises(account.CodeNeeded):
        acc.phone_code()
    made_code = acc.phone_code("123 456")
    assert made_code["code"] == "K7M4P2XD" and made_code["link"].endswith("#K7M4P2XD")
    service.answers[("GET", "/v1/me/phone-code/" + "c" * 22)] = (200, {"state": "asking", "kind": "iphone"})
    assert acc.phone_code_state("c" * 22) == {"state": "asking", "kind": "iphone"}
    service.answers[("POST", f"/v1/me/phone-code/{'c' * 22}/allow")] = (200, {"state": "allowed"})
    service.answers[("GET", "/v1/me")] = (200, ME)
    acc.phone_allow("c" * 22)
    service.answers[("POST", f"/v1/me/phone-code/{'c' * 22}/deny")] = (200, {"state": "denied"})
    acc.phone_deny("c" * 22)
    with pytest.raises(account.AccountError):
        acc.phone_code_state("../../me")


def test_signing_out_another_device_keeps_this_one(made):
    acc, service, keys, _, _ = made
    _signed_in(keys)
    service.answers[("DELETE", "/v1/me/devices/" + "d" * 22)] = (200, {**ME, "devices": []})
    acc.sign_out_device("d" * 22)
    assert acc.signed_in()
    service.answers[("DELETE", "/v1/me/devices/" + "e" * 22)] = (200, {"ok": True})
    acc.sign_out_device("e" * 22)  # this computer's own row
    assert not acc.signed_in()


def test_signed_out_from_another_device_signs_out_here(made):
    acc, service, keys, _, _ = made
    _signed_in(keys)
    service.answers[("GET", "/v1/me")] = (401, {"error": "signed_out_elsewhere"})
    with pytest.raises(account.SignedOut):
        acc.refresh()
    assert not acc.signed_in()


def test_a_delete_without_a_recent_sign_in_can_wait_a_day_and_be_stopped(made):
    acc, service, keys, _, _ = made
    _signed_in(keys)

    def delete(body, raw, headers):
        if body.get("confirm") == "DELETE":
            return 202, {"deleted": False, "deleting_at": 5000}
        return 401, {"error": "sign_in_again", "can_wait": True}

    service.answers[("DELETE", "/v1/me")] = delete
    service.answers[("GET", "/v1/me")] = (200, {**ME, "deleting_at": 5000})
    with pytest.raises(account.SignInAgain) as asked:
        acc.delete_account()
    assert asked.value.can_wait
    assert acc.signed_in()
    assert acc.delete_account(wait=True) == 5000
    assert acc.signed_in() and acc.account["deleting_at"] == 5000
    service.answers[("POST", "/v1/me/keep")] = (200, {**ME, "deleting_at": 0})
    assert acc.keep_account()["deleting_at"] == 0
    service.answers[("DELETE", "/v1/me")] = (200, {"deleted": True})
    assert acc.delete_account() == 0
    assert not acc.signed_in()


def test_chat_names_go_only_while_a_phone_is_signed_in_and_only_on_a_change(made):
    acc, service, keys, now, _ = made
    _signed_in(keys)
    now[0] = 1.8e9
    got = []
    service.answers[("PUT", "/v1/me/chat")] = lambda body, raw, headers: (got.append(body), (200, {"chat": body}))[1]
    names = {"twitch": "sura", "kick": "sura-k", "youtube": "@Sura", "tiktok": "x"}
    acc.account = {**ME, "devices": [{"id": "d1", "kind": "windows", "this": True}]}
    acc.share_chat(names, live=True)
    assert got == []  # no phone: nothing goes
    acc.account = {**ME, "devices": [{"id": "d1", "kind": "windows"}, {"id": "d2", "kind": "iphone"}]}
    acc.share_chat(names, live=True)
    assert got == [{"twitch": "sura", "kick": "sura-k", "youtube": "@Sura", "live": True}]
    acc.share_chat(names, live=True)
    assert len(got) == 1  # nothing changed
    now[0] += 10
    acc.share_chat({**names, "kick": "other"}, live=True)
    assert len(got) == 1  # a name change waits out the 30 s
    acc.share_chat(names, live=False)
    assert got[-1]["live"] is False  # the stream ending goes at once
    now[0] += 86401
    acc.share_chat(names, live=False)
    assert len(got) == 3  # once a day, so the names stay fresh
    acc.account = {**ME, "devices": [{"id": "d1", "kind": "windows"}]}
    acc.share_chat(names, live=False)
    assert got[-1] == {}  # the last phone went: removed
