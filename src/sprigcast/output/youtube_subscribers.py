"""New YouTube subscribers as stream events (a "follow" from YouTube), for Alerts and the other event plugins.

YouTube's live chat says nothing when someone subscribes, so this asks the Data API for the channel's newest
subscribers (subscriptions?myRecentSubscribers: 1 unit of the day's 10,000) every POLL_S, only while you're
streaming, something wants stream events and you're signed in to YouTube (Settings › Going Live › Destinations). The first answer of
each stream is who was there already: no alerts for them. Only subscribers who keep their subscriptions public are
listed (YouTube's rule), so some new subscribers never show. Nothing personal goes to the log.
"""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, QTimer, Signal

log = logging.getLogger(__name__)

POLL_S = 90
KEEP = 500  # ids remembered, so a subscriber listed again isn't new again


def new_subscribers(items: list, known: set[str] | None) -> tuple[list, set[str]]:
    """YouTube's subscription items -> (the new ones as StreamEvents, every id seen now). known None: the first read
    of a stream, which only notes who's there."""
    from sprigcast.events import StreamEvent

    seen: set[str] = set()
    fresh = []
    for item in items or []:
        snippet = (item or {}).get("subscriberSnippet") or {}
        channel = str(snippet.get("channelId") or "")
        if not channel:
            continue
        seen.add(channel)
        if known is not None and channel not in known:
            fresh.append(StreamEvent(kind="follow", platform="youtube", user=str(snippet.get("title") or ""),
                                     user_id=channel, id=f"yt-sub-{channel}"))
    return list(reversed(fresh)), seen  # YouTube lists the newest first: alerts go oldest first


def _read() -> list:
    from sprigcast.output import stream_details as sd

    def call(token: str) -> list:
        reply = sd._yt(token, "GET", "subscriptions?part=subscriberSnippet&myRecentSubscribers=true&maxResults=50")
        return reply.get("items") or []

    return sd._with_token("youtube", call)


class SubscriberWatch(QObject):
    """Runs while asked to (start/stop); reads on a helper thread, pushes events on the UI thread."""

    _read_done = Signal(object, str)  # items (None on failure), why

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._known: set[str] | None = None
        self._stream_since: float | None = None
        self._reading = False
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_S * 1000)
        self._timer.timeout.connect(self._tick)
        self._read_done.connect(self._done)

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()
            QTimer.singleShot(0, self._tick)

    def stop(self) -> None:
        self._timer.stop()
        self._known, self._stream_since = None, None

    def _tick(self) -> None:
        from sprigcast.output import stream_details
        from sprigcast.plugin_hooks import output_since

        from sprigcast.chat.youtube import sending_to_youtube

        since = output_since("stream")
        if since is None or not sending_to_youtube() or not stream_details.account("youtube"):
            self._known, self._stream_since = None, None  # off air: the next stream starts from who's there then
            return
        if since != self._stream_since:
            self._known, self._stream_since = None, since
        if self._reading:
            return
        self._reading = True

        def run():
            try:
                self._read_done.emit(_read(), "")
            except Exception as exc:  # noqa: BLE001 (signed out, offline, quota): tried again next time
                self._read_done.emit(None, type(exc).__name__)

        threading.Thread(target=run, name="youtube-subscribers", daemon=True).start()

    def _done(self, items, why: str) -> None:
        from sprigcast.events import EVENTS

        self._reading = False
        if items is None:
            log.info("youtube subscribers: not read (%s)", why)
            return
        if self._stream_since is None:  # stopped meanwhile
            return
        fresh, seen = new_subscribers(items, self._known)
        self._known = set(list((self._known or set()) | seen)[-KEEP:])
        for event in fresh:
            EVENTS.push(event)
