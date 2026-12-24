"""The free AI as people really set it up (user 2026-12-22 "make sure the free works no point of having someone set it
up and then nothing happens or it bugs out"): addresses as they're typed, runners that think, stop or refuse."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from sprigcast import chat_ai


class _Ollama(BaseHTTPRequestHandler):
    asked: list = []
    replies: list = []  # (status, body) for each question; the last one stays

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.asked.append((self.path, body))
        if self.path == "/api/generate":
            return self._send(200, {"done": True})
        status, found = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if found == "cut":  # closed in the middle of its answer
            self.send_response(200)
            self.send_header("Content-Length", "500")
            self.end_headers()
            self.wfile.write(b'{"choices": [')
            return None
        return self._send(status, found)

    def _send(self, status, found):
        data = found if isinstance(found, bytes) else json.dumps(found).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


def says(words: str, finish: str = "stop") -> tuple[int, dict]:
    return 200, {"choices": [{"message": {"content": words}, "finish_reason": finish}]}


@pytest.fixture
def ollama():
    server = HTTPServer(("127.0.0.1", 0), _Ollama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _Ollama.asked, _Ollama.replies = [], [says("Hi chat!")]
    chat_ai._THINKS.clear()
    chat_ai._WARM.clear()
    yield chat_ai.clean({"url": f"http://127.0.0.1:{server.server_port}"}, chat_ai.PLACES, chat_ai.WHO)
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("typed, called", [
    ("127.0.0.1:11434", "http://127.0.0.1:11434"), ("http://localhost:11434/", "http://127.0.0.1:11434"),
    ("http://0.0.0.0:11434", "http://127.0.0.1:11434"), ("http://127.0.0.1:1234/v1", "http://127.0.0.1:1234"),
    ("http://127.0.0.1:11434/api/chat", "http://127.0.0.1:11434"), ("Gaming-PC:11434", "http://gaming-pc:11434"),
    ("http://[::1]:11434", "http://[::1]:11434"), ("192.168.1.20:11434", "http://192.168.1.20:11434")])
def test_addresses_as_people_type_them(typed, called):
    assert chat_ai.runner_address(typed) == called and chat_ai.local(called)


def test_never_a_runner_on_the_internet():
    for typed in ("example.com", "https://api.openai.com/v1", "8.8.8.8:11434", "0x08080808", "ftp://127.0.0.1", "http://[bad"):
        assert not chat_ai.local(chat_ai.runner_address(typed))


def test_another_computer_at_home_can_run_it_for_an_older_one():
    chat_ai.SPEC.update(ok=False, why="Too little memory.")
    assert not chat_ai.allowed(chat_ai.clean({}, chat_ai.PLACES, chat_ai.WHO))
    assert chat_ai.allowed(chat_ai.clean({"url": "192.168.1.20:11434"}, chat_ai.PLACES, chat_ai.WHO))


def test_a_model_that_thinks_first_still_answers(ollama):
    _Ollama.replies = [says("<think>They want a hello.</think>\n\nHi chat!")]
    assert chat_ai.test(ollama)["reply"] == "Hi chat!"
    assert _Ollama.asked[-1][1]["reasoning_effort"] == "none"
    _Ollama.replies = [says("", "length"), says("Hello again!")]  # it thinks whatever it's told: it gets room for it
    assert chat_ai.test(ollama)["reply"] == "Hello again!"
    assert _Ollama.asked[-1][1]["max_tokens"] > chat_ai.THINK_ROOM


def test_an_older_runner_that_does_not_know_the_thinking_switch(ollama):
    _Ollama.replies = [(400, {"error": "invalid reasoning value"}), says("Hi chat!")]
    assert chat_ai.test(ollama)["ok"] and "reasoning_effort" not in _Ollama.asked[-1][1]
    count = len(_Ollama.asked)
    assert chat_ai.test(ollama)["ok"] and len(_Ollama.asked) == count + 1  # remembered


@pytest.mark.parametrize("reply, why", [
    ((200, "cut"), "No AI runner answered"), ((200, b"[]"), "couldn't be read"), ((200, b"not json"), "couldn't be read"),
    ((500, {"error": "model requires more system memory (5.6 GiB) than is available (2.1 GiB)"}), "enough free memory"),
    ((500, {"error": {"message": "llama runner process has terminated"}}), "runner process has terminated"),
    ((404, {"error": "model not found"}), "doesn't have the model"), (says(""), "answered with nothing")])
def test_what_goes_wrong_is_said_plainly(ollama, reply, why):
    _Ollama.replies = [reply]
    found = chat_ai.test(ollama)
    assert not found["ok"] and why in found["why"]


def test_after_it_failed_the_model_gets_its_loading_time_again(ollama):
    assert chat_ai.test(ollama)["ok"] and chat_ai.test(ollama)["ok"]
    loads = [path for path, _body in _Ollama.asked].count("/api/generate")
    _Ollama.replies = [(200, "cut"), says("Back!")]  # Ollama restarted: the model isn't in memory any more
    chat_ai.test(ollama)
    assert chat_ai.test(ollama)["ok"]
    assert loads == 1 and [path for path, _body in _Ollama.asked].count("/api/generate") == 2


def test_a_summary_has_the_questions_as_they_were_asked(ollama):
    from sprigcast.chat import ChatMessage

    chat_ai.save({**ollama, "enabled": True})
    _Ollama.replies = [says("- The boss is hard\n- Pebble plays bass")]
    for user, text in (("Fern", "that boss is hard"), ("Pebble", "what charm build is that?"), ("Ash", "nice one"),
                       ("Mossy", "@sprout are you real?")):
        chat_ai.hear(ChatMessage(platform="twitch", user=user, text=text))
    assert chat_ai.summarize(30, "sprout", "moplet")["summary"].splitlines()[-1] == '- Pebble asked: "what charm build is that?"'


def test_downloading_a_model(ollama):
    steps = [{"status": "pulling manifest"}, {"status": "pulling", "digest": "a", "total": 100, "completed": 50},
             {"status": "pulling", "digest": "a", "total": 100, "completed": 100}]
    _Ollama.replies = [(200, "\n".join(json.dumps(s) for s in [*steps, {"status": "success"}]).encode())]
    shares = []
    chat_ai.pull(ollama, shares.append)
    assert shares == [None, 0.5, 1.0] and _Ollama.asked[-1] == ("/api/pull", {"model": chat_ai.DEFAULT_MODEL, "stream": True})
    for words, why in (("pull model manifest: file does not exist", "no model called"),
                       ("write: no space left on device", "disk space"), ("dial tcp: no such host", "internet")):
        _Ollama.replies = [(200, json.dumps({"error": words}).encode())]
        with pytest.raises(chat_ai.AIError, match=why):
            chat_ai.pull(ollama)
    _Ollama.replies = [(200, json.dumps(steps[1]).encode())]  # it just ends
    with pytest.raises(chat_ai.AIError, match="stopped"):
        chat_ai.pull(ollama)
    stop = threading.Event()
    stop.set()
    with pytest.raises(chat_ai.AIError, match="^$"):
        chat_ai.pull(ollama, None, stop)
