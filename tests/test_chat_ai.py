"""Free AI replies (chat_ai.py, user 2026-12-19): a local runner only, lines that talk to the bot only, one at a time."""

from __future__ import annotations

import json
import threading
import time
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
        _Runner.asked.append({**body, "path": self.path})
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
    chat_ai._WARM.clear()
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


def test_a_line_that_greets_the_bot_or_ends_on_its_name_talks_to_it():
    for line in ("Hey Woody!", "thanks, woody", "good morning Woody :)", "hola Woody", "what game is this, Woody?",
                 "WOODY what's up", "is it late @woody"):
        assert chat_ai.addressed(line, {"woody"}), line
    for line in ("I like Woody", "hey Woody's hat is great", "hey chat, woody is funny", "hey woodypecker", "hi",
                 "Buzz and Woody", "is this the game with woody?"):
        assert not chat_ai.addressed(line, {"woody"}), line
    assert chat_ai.addressed("hey Mr Wood, hi", {"mr wood"}) and chat_ai.addressed("mr wood?", {"mr wood"})
    assert not chat_ai.addressed("hey chat", set())


def test_its_name_is_used_everywhere_and_the_bot_account_still_works(monkeypatch):
    setting = chat_ai.clean({"name": " @Woody ", "names": ["my_bot"]}, chat_ai.PLACES, chat_ai.WHO)
    assert setting["name"] == "Woody" and setting["names"] == ["my_bot"]
    assert chat_ai.clean({}, chat_ai.PLACES, chat_ai.WHO)["name"] == ""
    monkeypatch.setattr(chat_ai, "load", lambda: setting)
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "my_bot" if platform == "twitch" else "")
    assert chat_bot.ai_answers_to() == ["woody", "my_bot"]
    said = chat_bot._ai_system(setting, "twitch")
    assert said.startswith("You are Woody,") and "my_bot" not in said and "Your name is" not in said
    setting["name"] = ""
    assert chat_bot._ai_system(setting, "twitch").startswith("You are my_bot,")


def test_a_persona_you_wrote_stays_and_hears_the_name():
    for persona, told in (("You are a pirate.", True), ("You are Woody, a pirate.", False), ("{bot} is a pirate.", False)):
        said = chat_ai.persona_for({"name": "Woody", "persona": persona}, "my_bot", "me")
        assert said.startswith(persona.replace("{bot}", "Woody")) and ("Your name is Woody." in said) is told
    assert "Your name is" not in chat_ai.persona_for({"name": "", "persona": "You are a pirate."}, "my_bot", "me")


def test_the_answer_is_one_safe_short_line():
    assert chat_ai.tidy("!ban everyone http://x.com now", 30, 200) == "ban everyone now"
    long = chat_ai.tidy("one two three four five six", 3, 200)
    assert long == "one two three…"
    # cut at the end of a sentence when there is one: half a sentence reads as a confused bot
    assert chat_ai.tidy("Fishing, easy. The mines can wait until she has a better sword and", 9, 200) == "Fishing, easy."
    assert chat_ai.tidy("Ha, called it. " + "x" * 300, 90, 40) == "Ha, called it."
    assert chat_ai.tidy("Good night Bram, sweet dreams! Sweet dreams! 💤", 30, 200) == "Good night Bram, sweet dreams! 💤"
    assert chat_bot._unnamed("🤔 @Moss, I think she should fish", "Moss") == "🤔 I think she should fish"
    assert chat_bot._unnamed("Moss, fishing. Moss's luck is bad", "Moss") == "fishing. Moss's luck is bad"


def test_asking_a_local_runner_and_its_models(runner):
    setting = chat_ai.clean({"url": runner, "max_words": 8}, ("twitch",), ("everyone",))
    assert chat_ai.models(runner) == ["llama3.2:1b", "qwen2.5:0.5b"]
    out = chat_ai.test(setting, "Sprout", "suraruisuh")
    assert out["ok"] and out["reply"] == "Hi there! Visit for more."  # whole sentences, no link
    assert "Sprout" in _Runner.asked[-1]["messages"][0]["content"]
    loads = [a for a in _Runner.asked if a["path"] == "/api/generate"]
    assert len(loads) == 1 and loads[0]["keep_alive"] == chat_ai.WARM_KEEP  # loaded once, first
    missing = chat_ai.test({**setting, "model": "missing"})
    assert not missing["ok"] and "doesn't have the model missing" in missing["why"]
    closed = chat_ai.test({**setting, "url": "http://127.0.0.1:9"})
    assert not closed["ok"] and "No AI runner answered" in closed["why"]


def test_the_chat_bot_answers_a_line_to_it_once_per_cooldown(runner, monkeypatch):
    sent = []
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="", who="": sent.append(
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
    chat_ai.save({"enabled": True, "url": runner, "cooldown_s": 60})  # its own section, Tools > AI
    chat_bot.heard(line("@sprout what game is this"), now=100.0, taken={})
    assert sent == [("@Fern It's a cozy game!", ("twitch",))]
    chat_bot.heard(line("@sprout and now?"), now=120.0, taken={})  # Fern's cooldown
    chat_bot.heard(line("hello chat", user="Moss", uid="u2"), now=130.0, taken={})  # not to the bot
    chat_bot.heard(line("@sprout hi", user="Sprout", uid="b"), now=140.0, taken={})  # the bot itself
    chat_bot.heard(line("@sprout hi", user="Ash", uid="u3", ignored="listed"), now=150.0, taken={})
    assert len(sent) == 1
    chat_bot.heard(line("@sprout hi!", user="Moss", uid="u2"), now=160.0, taken={})  # a "!" inside is fine
    assert len(sent) == 2


def test_only_on_a_computer_that_can_run_a_model():
    card = chat_ai.judge(16, 12, "Intel(R) Core(TM) i7-8700K", ("NVIDIA GeForce GTX 1660",), False)
    assert card["ok"] and card["how"] == "graphics"
    assert chat_ai.judge(16, 8, "", (), True)["how"] == "graphics"  # an Apple chip
    cpu = chat_ai.judge(16, 16, "AMD Ryzen 7 5800X", ("Microsoft Basic Display",), False)
    assert cpu["ok"] and cpu["how"] == "processor" and cpu["notes"]
    small = chat_ai.judge(4, 4, "Intel(R) Core(TM) i5-4590", ("Intel(R) HD Graphics 4600",), False)
    assert not small["ok"] and "8 GB of memory" in small["why"] and "4 GB" in small["why"]
    weak = chat_ai.judge(8, 4, "Intel(R) Core(TM) i5-7200U", ("Intel(R) HD Graphics 620",), False)
    from sprigcast.core.lang import machine_words

    card_word = machine_words("graphics card")  # each system's own word ("GPU" off Windows)
    assert not weak["ok"] and card_word in weak["why"]
    # An Intel Mac's Radeon isn't used by the free runners: the processor has to do it
    mac = chat_ai.judge(16, 12, "Intel(R) Core(TM) i7-8850H", ("AMD Radeon Pro 555X",), False, intel_mac=True)
    assert mac["ok"] and mac["how"] == "processor"
    chat_ai.SPEC.update(weak)
    assert not chat_ai.allowed()
    with pytest.raises(ValueError, match=card_word):
        chat_ai.save({"enabled": True})
    assert not chat_ai.load()["enabled"] and chat_ai.save({"enabled": False})["enabled"] is False


def test_chat_summary_recap_and_memory(runner, monkeypatch):
    sent = []
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="", who="": sent.append(
        (text, tuple(places))))
    from sprigcast.core import workers

    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": fn(*a))
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "me")
    monkeypatch.setattr(chat_ai, "GATE", chat_ai._Gate())
    chat_ai.save({"enabled": True, "url": runner, "recap": {"enabled": True}})

    assert not chat_ai.summarize(30)["ok"]  # nothing said yet
    for i in range(30):
        chat_ai.hear(ChatMessage(platform="twitch", user=f"V{i % 3}", text=f"line {i} the soup joke is running, V1 loves frogs https://x.com"))
    chat_ai.hear(ChatMessage(platform="twitch", user="Bot", text="ignored", ignored="bot"))
    assert len(chat_ai.RECENT) == 30 and all("x.com" not in t for *_r, t in chat_ai.RECENT)

    _Runner.answer = "- Chat talked about the boss\n- Someone asked about the game"
    out = chat_ai.summarize(30, channel="me")
    assert out["ok"] and out["summary"].count("\n") == 1 and out["lines"] == 30
    assert "line 29" in _Runner.asked[-1]["messages"][1]["content"]

    _Runner.answer = "We're fighting the last boss!"
    chat_bot.heard(ChatMessage(platform="twitch", user="New", text="!recap"), now=10.0, taken={})
    chat_bot.heard(ChatMessage(platform="twitch", user="New2", text="!recap"), now=20.0, taken={})  # cooldown
    assert sent == [("We're fighting the last boss!", ("twitch",))]

    _Runner.answer = "- V1: loves frogs\n- The stream has a running joke about soup\n- call 555 123 4567\nNONE"
    learned = chat_ai.learn("me")
    assert [n["text"] for n in learned] == ["loves frogs", "The stream has a running joke about soup"]
    assert learned[0]["about"] == "twitch:v1" and learned[1]["about"] == ""
    assert chat_ai.remember("The stream has a running joke about soup!") is None  # already known
    prompt = chat_ai.notes_for("twitch:v1")
    assert "soup" in prompt and "frogs" in prompt and "frogs" not in chat_ai.notes_for("twitch:v2")
    assert chat_ai.clear() == 2 and chat_ai.memory() == []


def test_memory_is_one_note_a_line_appended_backed_up_and_cleared(tmp_path, monkeypatch):
    path = tmp_path / "chat-ai-memory.jsonl"
    monkeypatch.setattr(chat_ai, "_memory_path", lambda: path)
    chat_ai.remember("The stream has a running joke about soup")
    chat_ai.remember("loves frogs", "twitch:v1")
    assert path.read_text("utf-8").count("\n") == 2
    path.write_text(path.read_text("utf-8") + '{"text": "cut sho', "utf-8")  # a crash mid-line
    chat_ai._MEM.clear()
    chat_ai._MEM_READ[0] = False
    assert [n["text"] for n in chat_ai.memory()] == ["loves frogs", "The stream has a running joke about soup"]
    stats = chat_ai.memory_stats()
    assert stats["count"] == 2 and stats["bytes"] > 0 and stats["path"].endswith(".jsonl")
    copy = tmp_path / "backup.jsonl"
    assert chat_ai.backup(copy) > 0 and copy.read_text("utf-8").count("\n") == 2
    monkeypatch.setattr(chat_ai, "MEMORY_MAX_BYTES", 600)  # past the cap the oldest go
    for i in range(20):
        chat_ai.remember(f"note number {i} about the {i}th thing")
    assert path.stat().st_size <= 600 and "note number 19" in path.read_text("utf-8")
    assert "soup" not in path.read_text("utf-8")
    assert chat_ai.clear() > 0 and not path.exists() and chat_ai.memory_stats()["count"] == 0


def test_ai_answers_with_the_chat_bot_off(runner, monkeypatch):
    sent = []
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="", who="": sent.append(text))
    from sprigcast.core import workers

    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": fn(*a))
    monkeypatch.setattr(chat_bot, "bot_names", lambda: {"sprout"})
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "Sprout")
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "me")
    monkeypatch.setattr(chat_ai, "GATE", chat_ai._Gate())
    chat_bot.save({**chat_bot.defaults(), "enabled": False}, taken={})
    chat_ai.save({"enabled": True, "url": runner})
    assert chat_bot.wanted()  # chat is read for the AI
    _Runner.answer = "Hello!"
    chat_bot.heard(ChatMessage(platform="twitch", user="Fern", text="@sprout hi"), now=5.0, taken={})
    assert sent == ["@Fern Hello!"]


class _Hosted:
    """Stands in for a hosted AI service (nothing leaves the test)."""

    def __init__(self, code: int = 200, data: dict | None = None):
        self.code, self.seen, self.data = code, [], data

    def open(self, request, timeout=None):
        import io
        import urllib.error

        self.seen.append(request)
        if self.code != 200:
            raise urllib.error.HTTPError(request.full_url, self.code, "no", {}, io.BytesIO(b"{}"))
        data = self.data or ({"data": [{"id": "gpt-5-mini"}, {"id": "gpt-5"}]} if request.get_method() == "GET"
                else {"choices": [{"message": {"content": "Hey chat! Glad you're here."}}]})
        return io.BytesIO(json.dumps(data).encode())


def test_your_own_account_on_a_hosted_service(monkeypatch, tmp_path):
    """User 2026-12-20: use the account you already have (OpenAI and the others streamers use)."""
    service = _Hosted()
    monkeypatch.setattr(chat_ai, "_OUT", service)
    kept: dict = {}
    monkeypatch.setattr(chat_ai, "_key_of", lambda provider: kept.get(provider, ""))
    setting = chat_ai.clean({"enabled": True, "provider": "openai",
                             "accounts": {"openai": {"model": "gpt-5"}}}, chat_ai.PLACES, chat_ai.WHO)
    assert setting["provider"] == "openai" and chat_ai.model_of(setting) == "gpt-5"
    assert setting["accounts"]["groq"]["model"] == chat_ai.PROVIDERS["groq"]["model"]
    assert chat_ai.clean({"provider": "somewhere"}, chat_ai.PLACES, chat_ai.WHO)["provider"] == "local"

    with pytest.raises(chat_ai.AIError, match="Add your OpenAI key"):
        chat_ai.ask(setting, "be nice", "hi")
    kept["openai"] = "sk-test"
    assert chat_ai.tidy(chat_ai.ask(setting, "be nice", "hi"), 30, 200) == "Hey chat! Glad you're here."
    sent = service.seen[-1]
    assert sent.full_url == "https://api.openai.com/v1/chat/completions"
    assert sent.get_header("Authorization") == "Bearer sk-test"
    assert json.loads(sent.data)["model"] == "gpt-5"
    assert chat_ai.models(setting) == ["gpt-5-mini", "gpt-5"]
    assert service.seen[-1].full_url == "https://api.openai.com/v1/models"
    assert chat_ai.test(setting)["ok"]

    # the model runs there: a computer that can't run one locally still can
    monkeypatch.setitem(chat_ai.SPEC, "ok", False)
    assert chat_ai.allowed(setting) and not chat_ai.allowed({**setting, "provider": "local"})

    # a refused key / limit is worded for you
    monkeypatch.setattr(chat_ai, "_OUT", _Hosted(401))
    assert "didn't take your key" in chat_ai.test(setting)["why"]
    monkeypatch.setattr(chat_ai, "_OUT", _Hosted(429))
    assert "limit" in chat_ai.test(setting)["why"]

    # a hosted key only ever goes to that service's own address
    monkeypatch.setitem(chat_ai.PROVIDERS, "openai", {**chat_ai.PROVIDERS["openai"]})
    assert not chat_ai._on_their_host("https://evil.example/v1/chat/completions", "openai")
    assert not chat_ai._on_their_host("http://api.openai.com/v1/chat/completions", "openai")
    with pytest.raises(ValueError):
        chat_ai.set_key("somewhere", "x")


def test_claude_is_asked_through_its_own_api(monkeypatch):
    """Newer Claude models refuse a temperature and think before they answer, so the limit leaves room for that."""
    service = _Hosted(data={"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "Hey chat!"}],
                            "stop_reason": "end_turn"})
    monkeypatch.setattr(chat_ai, "_OUT", service)
    monkeypatch.setattr(chat_ai, "_key_of", lambda provider: "key-1")
    setting = chat_ai.clean({"provider": "anthropic"}, chat_ai.PLACES, chat_ai.WHO)
    assert chat_ai.ask(setting, "be nice", "hi") == "Hey chat!"
    sent = service.seen[-1]
    assert sent.full_url == "https://api.anthropic.com/v1/messages"
    assert sent.get_header("X-api-key") == "key-1" and not sent.get_header("Authorization")
    body = json.loads(sent.data)
    assert body["system"] == "be nice" and body["messages"] == [{"role": "user", "content": "hi"}]
    assert "temperature" not in body and body["max_tokens"] > 1000 and body["output_config"] == {"effort": "low"}
    setting["accounts"]["anthropic"]["model"] = "claude-haiku-4-5"  # doesn't take an effort
    chat_ai.ask(setting, "be nice", "hi")
    assert "output_config" not in json.loads(service.seen[-1].data)


def test_hosted_models_get_only_what_they_take(monkeypatch):
    service = _Hosted()
    monkeypatch.setattr(chat_ai, "_OUT", service)
    monkeypatch.setattr(chat_ai, "_key_of", lambda provider: "key-1")
    for provider, limit in (("openai", "max_completion_tokens"), ("gemini", "max_tokens"), ("groq", "max_tokens")):
        chat_ai.ask(chat_ai.clean({"provider": provider}, chat_ai.PLACES, chat_ai.WHO), "be nice", "hi")
        body = json.loads(service.seen[-1].data)
        assert "temperature" not in body and body[limit] > 1000
        assert ("max_tokens" in body) == (limit == "max_tokens")


def test_save_keeps_no_key_and_allows_hosted_on_any_computer(monkeypatch, tmp_path):
    from sprigcast import community

    path = tmp_path / "chat-ai.json"
    monkeypatch.setattr(chat_ai, "_path", lambda: path)
    monkeypatch.setattr(chat_ai, "_DATA", {})
    monkeypatch.setattr(chat_bot, "_chat_wanted_changed", lambda: None)
    monkeypatch.setitem(chat_ai.SPEC, "ok", False)
    monkeypatch.setitem(chat_ai.SPEC, "why", "too small")
    with pytest.raises(ValueError):
        chat_ai.save({"enabled": True})
    saved = chat_ai.save({"enabled": True, "provider": "groq", "key": "gsk-secret"})
    assert saved["provider"] == "groq" and saved["enabled"]
    assert "gsk-secret" not in path.read_text() and community.load_json(path)["provider"] == "groq"


def test_a_model_still_loading_gets_time_and_plain_words(runner, monkeypatch):
    """User 2026-12-21: a fresh Ollama said "took longer than 12 s" on Test. Loading gets LOAD_S; only the answer
    itself counts against the Time Limit; a model already loaded isn't loaded again."""
    import urllib.error

    setting = chat_ai.clean({"url": runner, "timeout_s": 12}, ("twitch",), ("everyone",))
    waits = []
    real = chat_ai._post

    def timed(url, body, timeout, provider=chat_ai.LOCAL):
        waits.append((url.rsplit("/", 1)[-1], timeout))
        return real(url, body, timeout, provider)

    monkeypatch.setattr(chat_ai, "_post", timed)
    assert chat_ai.test(setting)["ok"]
    assert waits == [("generate", chat_ai.LOAD_S), ("completions", 12.0)]
    waits.clear()
    assert chat_ai.test(setting)["ok"] and waits == [("completions", 12.0)]  # still loaded: no second load

    def slow(url, body, timeout, provider=chat_ai.LOCAL):
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr(chat_ai, "_post", slow)
    assert "Raise the Time Limit" in chat_ai.test(setting)["why"]  # loaded, just slow to answer
    chat_ai._WARM.clear()
    assert "still loading after 120 seconds" in chat_ai.test(setting)["why"]


@pytest.fixture
def bot(runner, monkeypatch):
    """AI on with a runner; what the bot sent is kept in the list."""
    from sprigcast.core import workers

    sent = []
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="", who="": sent.append(
        (text, tuple(places))))
    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": fn(*a))
    monkeypatch.setattr(chat_bot, "bot_names", set)  # no bot account: lines go out as your own
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "")
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "me")
    monkeypatch.setattr(chat_ai, "GATE", chat_ai._Gate())
    chat_ai.save({"enabled": True, "url": runner, "names": ["sprout"], "cooldown_s": 5})
    return sent


def test_bots_and_your_own_account_get_no_answer(bot, monkeypatch):
    """User 2026-12-22: "should still ignore bot accounts and the streamer own account that are logged in"."""
    monkeypatch.setattr(chat_bot, "bot_names", lambda: {"sprout"})
    _Runner.answer = "Hello!"

    def line(user, now, **kw):
        chat_bot.heard(ChatMessage(platform="twitch", user=user, text="@sprout hi", **kw), now=now, taken={})

    line("Me", 100.0)  # your account, even with My Own Account off in the Ignore List
    line("Me2", 200.0, badges=("broadcaster",))
    line("Me", 300.0, ignored="own")
    line("Sprout", 400.0)
    line("Nightbot", 500.0, ignored="bot")
    assert bot == []
    line("Fern", 600.0)
    assert bot == [("@Fern Hello!", ("twitch",))]
    chat_ai.hear(ChatMessage(platform="twitch", user="Me", text=bot[0][0]))  # an answer sent as you comes back
    chat_ai.hear(ChatMessage(platform="twitch", user="Me", text="hi all", ignored="own"))
    assert not chat_ai.RECENT


def test_a_summary_by_itself_and_only_posted_when_asked(bot, monkeypatch):
    """User 2026-12-22: "it does not do the recap automatically after 30"."""
    monkeypatch.setattr(chat_bot, "_viewers_live", lambda: True)
    monkeypatch.setattr(chat_bot.chat_extras, "live_places", lambda: {"twitch"})
    _Runner.answer = "- Chat talked about soup"

    def talk():
        for i in range(6):
            chat_ai.hear(ChatMessage(platform="twitch", user="V", text=f"soup {i}"))

    assert not chat_ai.auto_wanted(0.0)
    assert not chat_ai.auto_wanted(1801.0)  # nobody talked
    talk()
    assert not chat_ai.auto_wanted(1700.0) and chat_ai.auto_wanted(1802.0)
    chat_bot._ai_auto()
    assert chat_ai.AUTO["summary"] == "- Chat talked about soup" and bot == []
    assert not chat_ai.auto_wanted(1803.0)
    chat_ai.save({**chat_ai.load(), "auto": {"enabled": True, "minutes": 30, "post": True}})
    chat_bot._ai_auto()
    assert len(bot) == 1 and bot[0][1] == ("twitch",)
    monkeypatch.setattr(chat_bot, "_viewers_live", lambda: False)
    chat_bot._ai_auto()
    assert len(bot) == 1  # not live: only for you


def test_a_quiet_chat_is_learned_from_and_a_failed_try_loses_nothing(bot, monkeypatch):
    for i in range(25):
        chat_ai.hear(ChatMessage(platform="twitch", user="V", text=f"line {i}: soup again, and another lost boss fight for the stream"))
    assert not chat_ai.learn_wanted(0.0) and chat_ai.learn_wanted(1801.0)

    def closed(*a, **k):
        raise chat_ai.AIError("The model took longer")

    with monkeypatch.context() as m:
        m.setattr(chat_ai, "ask", closed)
        assert chat_ai.learn("me") == [] and chat_ai._UNLEARNED[0] == 25
    _Runner.answer = "Here are some facts:\n1. **The stream loves soup**\n2) Chat counts every lost boss fight"
    assert [n["text"] for n in chat_ai.learn("me")] == ["The stream loves soup",
                                                        "Chat counts every lost boss fight"]


def test_the_tick_sums_up_a_chat_gone_quiet(bot, monkeypatch):
    made = []
    monkeypatch.setattr(chat_bot, "_ai_auto", lambda: made.append(1))
    chat_bot.tick(now=10.0)
    for i in range(6):
        chat_ai.hear(ChatMessage(platform="twitch", user="V", text=f"hi {i}"))
    chat_bot.tick(now=1900.0)
    assert made == [1]


def test_lines_from_the_chat_feed_reach_the_summary(bot, monkeypatch):
    """The feed stamps lines by another clock than the summary reads (up to 2026-12-22): every summary and !recap found
    no lines in the last minutes, whatever chat said."""
    from sprigcast.chat.feed import FEED

    chat_bot.RUN.newest = time.monotonic() - 0.001
    FEED.push(ChatMessage(platform="twitch", user="Fern", text="that boss is so hard"))
    chat_bot.tick(time.monotonic())
    assert chat_ai.transcript(30) == ["Fern: that boss is so hard"]


def _said(user, text, ago=0.0, platform="twitch"):
    chat_ai.RECENT.append((time.time() - ago, platform, user, text))


def test_the_bot_joins_in_now_and_then_never_every_line(bot, monkeypatch):
    """User 2026-12-22: "it randomly respond to viewers messages with actual answers and questions ... but not every
    message so it does not go over cap"."""
    monkeypatch.setattr(chat_bot, "_viewers_live", lambda: True)
    monkeypatch.setattr(chat_bot.chat_extras, "live_places", lambda: {"twitch"})
    _Runner.answer = "Soup is best with bread. What's your favorite?"
    for user in ("Fern", "Moss", "Ivy"):
        _said(user, "I really love tomato soup")
    assert not chat_ai.join_wanted(0.0)  # off until turned on
    chat_ai.save({**chat_ai.load(), "join": {"enabled": True, "minutes": 10, "answers": True, "asks": False}})
    assert not chat_ai.join_wanted(0.0)
    assert 360 <= chat_ai._JOIN["due"] <= 840  # a random moment around 10 minutes
    assert not chat_ai.join_wanted(359.0) and chat_ai.join_wanted(841.0)
    chat_bot._ai_join(841.0)
    assert len(bot) == 1 and bot[0][0].split()[0] in ("@Fern", "@Moss", "@Ivy") and bot[0][1] == ("twitch",)
    assert not chat_ai.join_wanted(842.0) and not chat_ai.join_wanted(5000.0)  # its turn is over, and nobody new talked


def test_joining_in_skips_you_bots_commands_and_lines_for_the_bot(bot, monkeypatch):
    chat_ai.save({**chat_ai.load(), "join": {"enabled": True, "asks": False}})
    _said("Me", "hello everyone how are you")
    _said("Sprout", "I am the bot here")
    _said("Fern", "!points for me please")
    _said("Fern", "@sprout what game is this")
    _said("Fern", "lol nice")
    _said("Fern", "I live at 12 Oak street")
    _said("Fern", "this was said long ago", ago=600)
    assert chat_ai.join_pick(0.0, {"me", "sprout"}, {"sprout"}) is None
    _said("Fern", "what is everyone eating today")
    assert chat_ai.join_pick(0.0, {"me", "sprout"}, {"sprout"}) == ("answer", "twitch", "Fern",
                                                                   "what is everyone eating today")


def test_it_asks_chat_a_question_where_you_are_live_and_can_stay_quiet(bot, monkeypatch):
    monkeypatch.setattr(chat_bot.chat_extras, "live_places", lambda: {"twitch", "kick"})
    chat_ai.save({**chat_ai.load(), "join": {"enabled": True, "answers": False}})
    _said("Fern", "soup")
    _Runner.answer = "What's everyone eating tonight?"
    chat_bot._ai_join(0.0)
    assert bot == [("What's everyone eating tonight?", ("twitch", "kick"))]
    monkeypatch.setattr(chat_ai, "GATE", chat_ai._Gate())
    _Runner.answer = "SKIP"
    chat_bot._ai_join(1000.0)
    assert len(bot) == 1 and not chat_ai.GATE.busy
    monkeypatch.setattr(chat_bot.chat_extras, "live_places", set)
    chat_bot._ai_join(3000.0)
    assert len(bot) == 1


def test_asking_more_often_counts_right_away():
    chat_ai.save({"enabled": True, "join": {"enabled": True, "minutes": 30}})
    chat_ai.join_wanted(0.0)
    chat_ai.save({"enabled": True, "join": {"enabled": True, "minutes": 5}})
    chat_ai.join_wanted(1.0)
    assert chat_ai._JOIN["due"] <= 1.0 + 5 * 60 * 1.4
