"""Tools → AI (0.7 groundwork, user 2026-12-19): its own section on sprigcast/chat_ai.py, greyed with why on a
computer that can't run a model, settings kept as you change them, Test / Sum Up on a worker, and the Memory tab."""

import pytest

chat_ai = pytest.importorskip("sprigcast.chat_ai")


@pytest.fixture
def window(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast import community

    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    chat_ai._DATA.clear()
    chat_ai._MEM.clear()
    chat_ai._MEM_READ[0] = False
    monkeypatch.setattr(chat_ai, "can_run", lambda fresh=False: {"ok": True, "why": "", "how": "graphics",
                                                                  "notes": ["Keep to a small model."]})
    chat_ai.SPEC.clear()

    def closed(where, timeout=6.0):
        raise chat_ai.AIError("No AI runner answered there. Is Ollama (or your runner) open?")

    monkeypatch.setattr(chat_ai, "models", closed)

    def run(job, back):
        try:
            back(job(), None)
        except Exception as exc:  # noqa: BLE001
            back(None, exc)

    from sprigcast.app.ai_window import AIWindow

    w = AIWindow(None, run=run)
    yield w
    w._keep_later.stop()
    w._look_again.stop()
    w.deleteLater()
    chat_ai.SPEC.clear()


def test_settings_are_kept_as_you_change_them(window):
    assert window.spec_note.isHidden() and window.spec_notes.text() == "Keep to a small model."
    window.ai_on.setChecked(True)
    window.name.setText("Woody")
    window.names.setText("sprout, Sproutbot")
    window.cooldown.setValue(90)
    window.recap_on.setChecked(True)
    assert window._keep()
    kept = chat_ai.load()
    assert kept["enabled"] and kept["names"] == ["sprout", "sproutbot"] and kept["cooldown_s"] == 90
    assert kept["recap"]["enabled"] and kept["name"] == "Woody" and "@woody" in window.state_words.text()


def test_a_computer_that_cant_run_a_model_greys_only_the_free_part(window):
    """(user 2026-12-20) My Own Account runs on the service, not this computer: it stays usable."""
    window._spec_known({"ok": False, "why": "AI replies need at least 8 GB of memory.", "notes": []}, None)
    assert "8 GB" in window.spec_note.text() and not window.spec_note.isHidden()
    assert not window.steps.isEnabled() and window.url.isEnabled() and window.own_box.isEnabled() and window.pages.isEnabled()
    # (Lichen, 0.7 build 1) the free part looks off and Test waits, until My Own Account is picked; (Hemlock
    # 12-25) off by its own off colours, no fade on top that made Get Ollama unreadable
    assert window.steps.graphicsEffect() is None and not window.test_button.isEnabled()
    assert all(":disabled" in words.styleSheet() for words in window.step_words)
    window.use.group.button(1).click()
    assert window.test_button.isEnabled()
    window.use.group.button(0).click()
    assert not window.test_button.isEnabled()


def test_my_own_account_keeps_the_service_model_and_key(window, monkeypatch):
    """(user 2026-12-20 "if they already have an account for the known AI ... like openai") the key goes to the
    password store (chat_ai.set_key), never into chat-ai.json; the service and its model are kept."""
    keys = {}
    monkeypatch.setattr(chat_ai, "set_key", lambda p, key: keys.__setitem__(p, key) if key else keys.pop(p, None))
    monkeypatch.setattr(chat_ai, "has_key", lambda p: p in keys)
    window.use.group.button(1).click()
    assert window.own_box.isVisibleTo(window) and not window.local_box.isVisibleTo(window)
    window.service.setCurrentIndex(window.service.findData("anthropic"))
    window.key.setText("sk-test-123")
    window._keep_key()
    assert keys == {"anthropic": "sk-test-123"} and window.key.text() == ""
    assert "saved" in window.key.placeholderText().lower() and not window.forget_key.isHidden()
    window.own_model.setCurrentText("claude-haiku-5-5")
    window.ai_on.setChecked(True)
    assert window._keep()
    kept = chat_ai.load()
    assert kept["provider"] == "anthropic" and kept["accounts"]["anthropic"]["model"] == "claude-haiku-5-5"
    assert "sk-test-123" not in str(kept)
    window._forget_key()
    assert keys == {} and window.forget_key.isHidden()
    window.use.group.button(0).click()
    window._keep()
    assert chat_ai.load()["provider"] == "local"


def test_test_and_load_models_answer_in_the_window(window, monkeypatch):
    monkeypatch.setattr(chat_ai, "test", lambda setting, bot, channel: {"ok": True, "reply": "Hi chat!", "why": "",
                                                                        "ms": 900})
    monkeypatch.setattr(chat_ai, "models", lambda where, timeout=6.0: ["qwen2.5:0.5b", "llama3.2:1b"])
    window._look_for_runner()
    assert window.model.count() == 2 and window.model.currentText() == "llama3.2:1b" and not window.steps.isHidden()
    window._test()
    assert "Hi chat!" in window.test_words.text() and window.steps.isHidden()
    window.model.setCurrentText("gemma3:1b")  # one it doesn't have yet: the steps are back, to download it
    assert not window.steps.isHidden() and not window.download.isHidden()
    window.use.group.button(1).click()
    monkeypatch.setattr(chat_ai, "models", lambda where: ["gpt-5-mini"])
    window._find_models()
    assert window.own_model.currentText() == "gpt-5-mini" and "Found 1" in window.note.text()
    monkeypatch.setattr(chat_ai, "models", lambda where: (_ for _ in ()).throw(chat_ai.AIError("Add your key first.")))
    window._find_models()
    assert "key first" in window.note.text()


def test_sum_up_chat_shows_the_points(window, monkeypatch):
    monkeypatch.setattr(chat_ai, "summarize", lambda minutes, bot, channel: {
        "ok": True, "summary": "- Talked about the boss fight\n- Asked about the next stream", "why": "", "lines": 42})
    window.show_page(3)
    window._sum_up()
    assert "•  Talked about the boss fight" in window.summary.text() and "42" in window.summary_count.text()


def test_memory_is_locked_and_can_only_be_backed_up_or_cleared(window, monkeypatch, tmp_path):
    """(user 2026-12-19) no note rows to edit: the file's size, Back Up… and Clear Memory."""
    import json

    window.show_page(4)
    assert window.memory_size.text().startswith("Empty") and not window.clear_memory.isEnabled()
    chat_ai.remember("Our community is called the Sprouts")
    chat_ai.remember("Running joke: the cat steals the cam")
    window.fill_memory()
    assert window.memory_size.text().startswith("2 notes") and window.back_up.isEnabled()
    assert not hasattr(window, "new_note")  # nothing to type into
    copy = tmp_path / "backup.jsonl"
    from PySide6.QtWidgets import QFileDialog

    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(copy), ""))
    window._back_up()
    lines = [json.loads(line) for line in copy.read_text(encoding="utf-8").splitlines()]
    assert [n["text"] for n in lines] == ["Our community is called the Sprouts", "Running joke: the cat steals the cam"]
    monkeypatch.setattr("sprigcast.app.message.confirm", lambda *a, **k: True)
    window._clear_memory()
    assert chat_ai.memory() == [] and "Cleared 2 notes" in window.note.text()


def test_read_the_setup_guide_opens_over_the_ai_window(window):
    """(user 2026-12-21, 0.7 build 1 "pressing read setup guide does nothing it blinks") the AI window is modal: the
    guide belongs to it, so it opens on top and takes clicks, on the AI page, without a Go There back to itself."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMainWindow

    from sprigcast.app.ai_window import AIWindow

    main = QMainWindow()
    main.show()
    card = AIWindow(main, run=lambda job, back: None)
    seen = {}

    def press():
        card._open_guide()
        QApplication.processEvents()
        guide = card._help_window
        page = guide.page()
        seen.update(parent=guide.parent(), shown=guide.isVisible(), title=page.title if page else "",
                    go=guide.go.isVisible())
        guide.close()
        card.reject()

    QTimer.singleShot(0, press)
    card.exec()
    assert seen["parent"] is card and seen["shown"]
    assert seen["title"] == "AI for your chat" and not seen["go"]
    assert getattr(main, "_help_window", None) is None
    card._keep_later.stop()
    main.close()


def test_the_window_says_whether_chat_gets_answers(window, monkeypatch):
    """User 2026-12-22: Ollama was set up, but nothing said the switch was off or that no name was set."""
    from sprigcast import chat_bot

    monkeypatch.setattr(chat_bot, "bot_names", set)
    assert window.state_words.text().startswith("Off")
    window.ai_on.setChecked(True)
    window._keep()
    assert "@bot" in window.state_words.text()  # with no names at all, there's still one to ask with
    window.names.setText("sprout")
    window._keep()
    assert "@sprout" in window.state_words.text()
    chat_ai.went("No AI runner answered there.")
    window._show_state()
    assert "No AI runner answered" in window.state_words.text()


def test_the_summary_made_by_itself_is_shown_and_its_settings_kept(window):
    window.auto_minutes.setCurrentIndex(0)
    window.auto_post.setChecked(True)
    window._keep()
    assert chat_ai.load()["auto"] == {"enabled": True, "minutes": 10, "post": True}
    chat_ai.AUTO.update(summary="- Soup", lines=9, minutes=30, at=0.0)
    window.show_page(3)
    assert "Soup" in window.summary.text() and "9 chat lines" in window.summary_count.text()


def test_slothbloom_ai_signs_in_and_shows_whats_left(window, monkeypatch):
    from sprigcast import slothbloom_ai

    state = {"signed_in": False, "member": False, "usage": None, "why": ""}
    monkeypatch.setattr(slothbloom_ai, "status", lambda fresh=False: dict(state))
    monkeypatch.setattr(slothbloom_ai, "sign_out", lambda: state.update(signed_in=False, member=False, usage=None))
    window.use.group.button(2).click()
    assert window.member_box.isVisibleTo(window) and not window.local_box.isVisibleTo(window)
    assert not window.discord_in.isHidden() and window.discord_out.isHidden() and not window.test_button.isEnabled()
    assert window._keep() and chat_ai.load()["provider"] == "slothbloom"
    limits = {"replies": 5000, "summaries": 200, "notes": 400}
    state.update(signed_in=True, member=True, usage={"left": {**limits, "replies": 4812}, "limits": limits,
                                                     "renews": 1798761600, "paused": False})
    window._look_for_member(True)
    assert window.meter["replies"][0].text() == "4,812 of 5,000 left" and window.meter["replies"][1].value() == 4812
    assert "January 1" in window.member_words.text() and window.test_button.isEnabled()
    assert window.discord_in.isHidden() and window.get_member.isHidden() and not window.discord_out.isHidden()
    state["usage"]["paused"] = True
    window._look_for_member()
    assert "Paused for everyone" in window.member_words.text()
    window._discord_sign_out()
    assert not window.discord_in.isHidden() and window.meters.isHidden()


def test_join_in_is_off_until_turned_on(window):
    window.show_page(2)
    assert not window.join_on.isChecked() and not window.join_minutes.isEnabled()
    window.join_on.setChecked(True)
    window.join_minutes.setCurrentIndex(window.join_minutes.findData(5))
    window.join_asks.setChecked(False)
    assert "about 48 messages" in window.join_uses.text()
    assert window._keep()
    assert chat_ai.load()["join"] == {"enabled": True, "minutes": 5, "answers": True, "asks": False}


def test_the_chat_bot_page_keeps_its_switches(window):
    window.show_page(1)
    assert not window.voice_on.isChecked() and not window.voice["first"].isEnabled() and window.knows.isChecked()
    window.voice_on.setChecked(True)
    window.voice["levels"].setChecked(False)
    assert window.voice["first"].isEnabled() and "Turn on Levels" in window.voice_off["levels"].text()
    assert "Never both" in window.voice_how.text()
    assert window._keep()
    kept = chat_ai.load()["voice"]
    assert kept["enabled"] and kept["first"] and not kept["levels"]


def test_show_an_example_never_goes_to_chat(window, monkeypatch):
    monkeypatch.setattr(chat_ai, "own_words", lambda setting, system, words, who: f"{words} Hooray!")
    window._example()
    assert "Hooray!" in window.example_words.text()
    monkeypatch.setattr(chat_ai, "own_words", lambda setting, system, words, who: "")
    window._example()
    assert "as written" in window.example_words.text()


def test_the_setup_steps_tick_off_by_themselves(window, monkeypatch):
    """(user 2026-12-22 "no point of having someone set it up and then nothing happens") the window looks for Ollama
    itself, picks a model that's there, and downloads one when there's none."""
    first, second = window.step_marks
    assert first.text() == "1" and not window.download.isEnabled() and not window.get_ollama.isHidden()
    has: list[str] = []
    monkeypatch.setattr(chat_ai, "models", lambda where, timeout=6.0: list(has))
    window._look_for_runner()
    assert first.text() == "✓" and second.text() == "2" and window.download.isEnabled()
    asked = []

    def pull(setting, heard, stop):
        asked.append(setting["model"])
        heard(0.5)
        has.append(chat_ai.DEFAULT_MODEL)

    monkeypatch.setattr(chat_ai, "pull", pull)
    window._download()
    assert asked == [chat_ai.DEFAULT_MODEL] and second.text() == "✓" and window.download.isHidden()
    assert window.pulling.isHidden() and "Press Test" in window.note.text()
    monkeypatch.setattr(chat_ai, "test", lambda *a: {"ok": True, "reply": "Hi!", "why": "", "ms": 5})
    window._test()
    assert "turn on AI Replies" in window.note.text()


def test_a_download_that_fails_says_why(window, monkeypatch):
    def pull(setting, heard, stop):
        raise chat_ai.AIError("There isn't enough free disk space for this model.")

    monkeypatch.setattr(chat_ai, "pull", pull)
    window._download()
    assert "disk space" in window.note.text() and window._stop_pull is None and window.pulling.isHidden()


@pytest.mark.parametrize("picked, there, now", [("llama3.2:1b", ["llama3.2:latest"], "llama3.2:latest"),
                                                ("llama3.2:1b", ["qwen3:4b", "llama3.2:3b"], "llama3.2:3b"),
                                                ("llama3.2:1b", ["gemma3:1b"], "gemma3:1b"),
                                                ("mistral", ["gemma3:1b", "mistral:latest"], "mistral:latest")])
def test_a_model_that_is_not_there_is_never_left_picked(window, monkeypatch, picked, there, now):
    window.model.setCurrentText(picked)
    monkeypatch.setattr(chat_ai, "models", lambda where, timeout=6.0: there)
    window._look_for_runner()
    assert window.model.currentText() == now and window._keep() and chat_ai.load()["model"] == now


def test_an_address_is_kept_the_way_it_is_called(window):
    window.url.setText("192.168.1.20:11434/v1")
    window._address_changed()
    assert window.url.text() == "http://192.168.1.20:11434"
    window._spec_known({"ok": False, "why": "Too old.", "notes": []}, None)
    assert window.test_button.isEnabled()  # another computer runs it
    window.url.setText("https://example.com")
    window._address_changed()
    assert "home network" in window.note.text() and window.url.text() == "https://example.com"


def test_taking_a_message_over_turns_it_on_and_keeps_single_thank_yous(window):
    from sprigcast import chat_bot

    data = chat_bot.load()
    data["first"]["enabled"] = data["thanks"]["enabled"] = False
    chat_bot.save(data, {})
    window.ai_on.setChecked(True)
    window.voice_on.setChecked(True)
    window._keep()
    assert chat_bot.load()["first"]["enabled"] and all(chat_bot.load()["thanks"]["on"].values())
    chat_bot.set_message("raid", by="bot")
    window.data = chat_ai.load()
    window._keep()
    assert not chat_ai.load()["voice"]["raid"] and chat_ai.load()["voice"]["follow"]
    window.voice["thanks"].setChecked(False)
    window._keep()
    assert not any(chat_ai.load()["voice"][k] for k in chat_ai.THANKS)
