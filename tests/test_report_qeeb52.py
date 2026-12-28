"""Mike's 60-minute stream on 0.7 test build 5 (report SC-QEEB52, AMD E2-7110): YouTube switched off mid-stream left
the Chat Bot posting into its closed chat, and a place's pop-up held the window while the network was listed."""

import threading

import pytest

from sprigcast.app import phone_server
from sprigcast.chat import moderation
from sprigcast.output import stream_details as sd


def test_an_ended_youtube_chat_is_worded_and_gets_no_more_lines(monkeypatch):
    assert isinstance(sd._worded("YouTube", 403, "The specified live chat is no longer live. liveChatEnded"),
                      sd.ChatEnded)  # not "sign in again": the sign-in is fine
    monkeypatch.setattr(sd, "_with_token", lambda service, call: call("tok"))
    posts = []

    def yt(token, method, path, body=None):
        if method == "GET":
            return {"items": [{"liveStreamingDetails": {"activeLiveChatId": "chat-1"}}]}
        posts.append(path)
        raise sd._worded("YouTube", 403, "The specified live chat is no longer live. liveChatEnded")

    monkeypatch.setattr(sd, "_yt", yt)
    moderation._yt_chats.clear()
    monkeypatch.setattr(moderation, "_yt_ended", set())
    for _ in range(3):
        with pytest.raises(moderation.ModerationError, match="has ended"):
            moderation.say("youtube", "vid-gone", "hi")
    assert len(posts) == 1 and moderation.youtube_ended("vid-gone")  # asked YouTube once, then never again
    assert moderation.youtube_one_per_chat(["vid-gone", "vid-live"]) == ["vid-live"]


def test_the_phone_address_is_looked_up_off_the_windows_thread(monkeypatch, tmp_path):
    server = phone_server.PhoneServer(tmp_path)
    server.address, server._servers = "192.168.1.20", [object()]
    looked = []
    done = threading.Event()

    def lan_address():
        looked.append(threading.current_thread() is threading.main_thread())
        done.set()
        return "192.168.1.77"

    monkeypatch.setattr(phone_server, "lan_address", lan_address)
    server.follow_address()
    assert done.wait(5) and looked == [False]
    for _ in range(100):
        if server.address == "192.168.1.77":
            break
        threading.Event().wait(0.02)
    assert server.address == "192.168.1.77"
