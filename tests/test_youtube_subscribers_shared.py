"""The Activity tab and subscriber alerts share one read of your newest YouTube subscribers (output/stream_details.py)."""

from sprigcast.output import stream_details, youtube_subscribers


def test_two_readers_share_one_read_and_a_failure_is_not_kept(monkeypatch):
    calls = []
    clock = [1000.0]

    def fake_with_token(platform, call):
        calls.append(platform)
        if len(calls) == 2:
            raise OSError("offline")
        return {"items": [{"subscriberSnippet": {"channelId": "UC1", "title": "Moss"}}]}

    monkeypatch.setattr(stream_details, "_with_token", fake_with_token)
    monkeypatch.setattr(stream_details.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(stream_details, "_subscribers_read", None)
    first = youtube_subscribers._read()  # alerts' reader
    clock[0] += 60
    second = stream_details.youtube_recent_subscribers()  # the Activity tab's, a minute later
    assert calls == ["youtube"] and first == second and first[0]["subscriberSnippet"]["channelId"] == "UC1"
    clock[0] += stream_details.SUBSCRIBERS_SHARED_S
    try:
        stream_details.youtube_recent_subscribers()
        raise AssertionError("the failed read should raise")
    except OSError:
        pass
    assert len(calls) == 2
    assert stream_details.youtube_recent_subscribers()[0]["subscriberSnippet"]["title"] == "Moss"
    assert len(calls) == 3  # asked again after the failure, nothing stale reused


def test_both_readers_keep_the_same_pace():
    from sprigcast.chat import follows

    assert youtube_subscribers.POLL_S * 1000 == follows.EVERY_MS["youtube"]
    assert stream_details.SUBSCRIBERS_SHARED_S < youtube_subscribers.POLL_S
