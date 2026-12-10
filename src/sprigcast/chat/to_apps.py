"""Chat for apps: each line the Chat panel gets goes to connected apps that asked for chat (Control API group
"chat", high volume, so only apps that ask for it by name get it), and the last 50 lines read are kept for
chat.recent, so an app opened mid-stream starts with the chat so far.

The phone chat page (sprigcast/phone/, Tools → Phone Chat) is the first such app: it shows the merged chat and
answers with chat.send. While an app wants chat, chat is read even with the Chat panel off screen (the hub's
"apps" reason), and only then: nothing is read or kept for apps that aren't there.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

KEEP = 50  # lines chat.recent can give
LINES: deque[dict[str, Any]] = deque(maxlen=KEEP)
STATES: dict[str, str] = {}  # platform -> the reader's state ("live", "waiting: ...") while chat is read


def line(message: Any) -> dict[str, Any]:
    """A ChatMessage as apps get it (chat.received): plain text, no pictures."""
    return {"platform": message.platform, "id": message.id, "user": message.user, "userId": message.user_id,
            "text": message.text, "color": message.color, "badges": list(message.badges), "action": message.action,
            "notice": message.notice, "kind": message.kind, "amountText": message.amount, "time": round(message.at, 3)}


def recent(count: int = KEEP) -> list[dict[str, Any]]:
    return list(LINES)[-max(0, count):] if count else []


class ChatToApps:
    """Wires a ChatHub to the control server: lines out as events, and the hub reading while an app wants chat."""

    def __init__(self, hub: Any, send: Callable[[str, dict[str, Any]], None]):
        self.hub, self.send = hub, send
        self.on = False
        hub.message.connect(self._message)
        hub.deleted.connect(self._deleted)
        hub.cleared.connect(self._cleared)
        hub.changed.connect(self._states)

    def wanted(self, on: bool) -> None:
        """An app asked for chat (or the last one that did left)."""
        if on == self.on:
            return
        self.on = on  # (lines stay kept: a phone opened mid-stream shows the chat so far, not an empty page)
        self.hub.want("apps", on)
        log.info("chat: %s", "an app wants chat, so chat is read" if on else "no app wants chat any more")

    def _message(self, message: Any) -> None:
        # Kept whenever chat is read (the Chat panel reads it too), not only while an app wants it: the phone page
        # asks for the last lines when it opens, and opened mid-stream it showed nothing until someone wrote
        # (user 2026-12-09: "the chat does not show on phone"). 50 short lines.
        out = line(message)
        LINES.append(out)
        if self.on:
            self.send("chat.received", out)

    def _deleted(self, platform: str, message_id: str) -> None:
        for i, kept in enumerate(LINES):
            if kept["platform"] == platform and kept["id"] == message_id:
                del LINES[i]
                break
        if self.on:
            self.send("chat.deleted", {"platform": platform, "id": message_id})

    def _cleared(self, platform: str, user_id: str) -> None:
        keep = [k for k in LINES if k["platform"] != platform or (user_id and k["userId"] != user_id)]
        LINES.clear()
        LINES.extend(keep)
        if self.on:
            self.send("chat.cleared", {"platform": platform, "userId": user_id})

    def _states(self) -> None:
        STATES.clear()
        STATES.update({p: s for p, s in getattr(self.hub, "states", {}).items() if p in getattr(self.hub, "readers", {})})
