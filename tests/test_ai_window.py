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

    def run(job, back):
        try:
            back(job(), None)
        except Exception as exc:  # noqa: BLE001
            back(None, exc)

    from sprigcast.app.ai_window import AIWindow

    w = AIWindow(None, run=run)
    yield w
    w._keep_later.stop()
    w.deleteLater()
    chat_ai.SPEC.clear()


def test_settings_are_kept_as_you_change_them(window):
    assert window.spec_note.isHidden() and window.spec_notes.text() == "Keep to a small model."
    window.ai_on.setChecked(True)
    window.names.setText("sprout, Sproutbot")
    window.cooldown.setValue(90)
    window.recap_on.setChecked(True)
    assert window._keep()
    kept = chat_ai.load()
    assert kept["enabled"] and kept["names"] == ["sprout", "sproutbot"] and kept["cooldown_s"] == 90
    assert kept["recap"]["enabled"]


def test_a_computer_that_cant_run_a_model_greys_every_tab(window):
    window._spec_known({"ok": False, "why": "AI replies need at least 8 GB of memory.", "notes": []}, None)
    assert not window.pages.isEnabled() and "8 GB" in window.spec_note.text() and not window.spec_note.isHidden()


def test_test_and_find_models_answer_in_the_window(window, monkeypatch):
    monkeypatch.setattr(chat_ai, "test", lambda setting, bot, channel: {"ok": True, "reply": "Hi chat!", "why": "",
                                                                        "ms": 900})
    window._test()
    assert "Hi chat!" in window.test_words.text() and window.steps.isHidden()
    monkeypatch.setattr(chat_ai, "models", lambda url: ["qwen2.5:0.5b", "llama3.2:1b"])
    window._find_models()
    assert window.model.count() == 2 and window.model.currentText() == "llama3.2:1b"
    monkeypatch.setattr(chat_ai, "models", lambda url: (_ for _ in ()).throw(chat_ai.AIError("No AI runner answered")))
    window._find_models()
    assert "No AI runner" in window.note.text()


def test_sum_up_chat_shows_the_points(window, monkeypatch):
    monkeypatch.setattr(chat_ai, "summarize", lambda minutes, bot, channel: {
        "ok": True, "summary": "- Talked about the boss fight\n- Asked about the next stream", "why": "", "lines": 42})
    window.show_page(1)
    window._sum_up()
    assert "•  Talked about the boss fight" in window.summary.text() and "42" in window.summary_count.text()


def test_memory_notes_are_added_changed_and_forgotten(window):
    window.show_page(2)
    window.new_note.setText("Our community is called the Sprouts")
    window._add_note()
    rows = [window.notes.itemAt(i).widget() for i in range(window.notes.count())
            if window.notes.itemAt(i).widget() is not None and hasattr(window.notes.itemAt(i).widget(), "note_id")]
    assert len(rows) == 1 and rows[0].text.text() == "Our community is called the Sprouts"
    window._change_note(rows[0].note_id, "We're the Sprouts")
    assert chat_ai.memory()[0]["text"] == "We're the Sprouts"
    window._forget(None)
    assert chat_ai.memory() == []
