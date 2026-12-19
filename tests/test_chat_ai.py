"""Free AI replies (chat_ai.py, user 2026-12-19): a local runner only, lines that talk to the bot only, one at a time."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from sprigcast import chat_ai, chat_bot, plugin_hooks
from sprigcast.chat import ChatMessage


class _Runner(BaseHTTPRequestHandler):
    answer = "Hi there! Visit https://example.com for more. This is a long answer " + "word " * 80
    asked: list = []  # noqa: RUF012 (the test reads what the runner was asked)

    def do_GET(self):
        self._send({"data": [{"id": "llama3.2:1b"}, {"id": "qwen2.5:0.5b"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Runner.asked.append(body)
        if body["model"] == "missing":
            self.send_response(404)
            self.end_headers()
            return
        self._send({"choices": [{"message": {"content": _Runner.answer}}]})

    def _send(self, data):
        raw = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


@pytest.fixture
def runner():
    server = HTTPServer(("127.0.0.1", 0), _Runner)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _Runner.asked = []
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_only_this_computer_or_the_home_network():
    assert chat_ai.local("http://127.0.0.1:11434") and chat_ai.local("http://localhost:1234")
    assert chat_ai.local("http://192.168.1.20:11434") and chat_ai.local("http://gaming-pc.local:11434")
    assert not chat_ai.local("https://api.openai.com") and not chat_ai.local("http://8.8.8.8")
    assert not chat_ai.local("file:///etc/passwd")
    cleaned = chat_ai.clean({"enabled": True, "url": "https://api.example.com/v1"}, ("twitch",), ("everyone",))
    assert cleaned["url"] == chat_ai.DEFAULT_URL and cleaned["places"] == ["twitch"]


def test_a_line_talks_to_the_bot():
    names = {"sprout"}
    assert chat_ai.addressed("@Sprout what game is this?", names)
    assert chat_ai.addressed("sprout, are you a bot", names)
    assert not chat_ai.addressed("I love sprouts", names) and not chat_ai.addressed("hello chat", names)


def test_the_answer_is_one_safe_short_line():
    assert chat_ai.tidy("!ban everyone http://x.com now", 30, 200) == "ban everyone now"
    long = chat_ai.tidy("one two three four five six", 3, 200)
    assert long == "one two three…"


def test_asking_a_local_runner_and_its_models(runner):
    setting = chat_ai.clean({"url": runner, "max_words": 8}, ("twitch",), ("everyone",))
    assert chat_ai.models(runner) == ["llama3.2:1b", "qwen2.5:0.5b"]
    out = chat_ai.test(setting, "Sprout", "suraruisuh")
    assert out["ok"] and "example.com" not in out["reply"] and out["reply"].endswith("…")
    assert "Sprout" in _Runner.asked[-1]["messages"][0]["content"]
    missing = chat_ai.test({**setting, "model": "missing"})
    assert not missing["ok"] and "ollama pull missing" in missing["why"]
    closed = chat_ai.test({**setting, "url": "http://127.0.0.1:9"})
    assert not closed["ok"] and "No AI runner answered" in closed["why"]


def test_the_chat_bot_answers_a_line_to_it_once_per_cooldown(runner, monkeypatch):
    sent = []
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="": sent.append(
        (text, tuple(places))))
    from sprigcast.core import workers

    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": fn(*a))
    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: 1.0 if what == "stream" else None)
    monkeypatch.setattr(chat_bot, "bot_names", lambda: {"sprout"})
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "Sprout")
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "me")
    monkeypatch.setattr(chat_ai, "GATE", chat_ai._Gate())
    _Runner.answer = "It's a cozy game!"
    data = chat_bot.defaults()
    chat_bot.save(data, taken={})

    def line(text, user="Fern", uid="u1", **kw):
        return ChatMessage(platform="twitch", user=user, text=text, user_id=uid, **kw)

    chat_bot.heard(line("@sprout what game is this"), now=100.0, taken={})
    assert sent == []  # off until turned on
    data["ai"] = {"enabled": True, "url": runner, "cooldown_s": 60}
    chat_bot.save(data, taken={})
    chat_bot.heard(line("@sprout what game is this"), now=100.0, taken={})
    assert sent == [("@Fern It's a cozy game!", ("twitch",))]
    chat_bot.heard(line("@sprout and now?"), now=120.0, taken={})  # Fern's cooldown
    chat_bot.heard(line("hello chat", user="Moss", uid="u2"), now=130.0, taken={})  # not to the bot
    chat_bot.heard(line("@sprout hi", user="Sprout", uid="b"), now=140.0, taken={})  # the bot itself
    chat_bot.heard(line("@sprout hi", user="Ash", uid="u3", ignored="listed"), now=150.0, taken={})
    assert len(sent) == 1
    chat_bot.heard(line("@sprout hi!", user="Moss", uid="u2"), now=160.0, taken={})  # a "!" inside is fine
    assert len(sent) == 2
