"""One encoder for several destinations that want the same picture.

Going live to Twitch and YouTube from the same canvas, at the same size, frame rate and bitrate,
used to run two identical encoders. Here one ``SharedStreamEncoder`` encodes and each destination
is a ``StreamLink``: its own connection, sender thread, reconnects and health, fed the same packets.

A link that falls behind (slow upload) skips packets until it has caught up and a keyframe comes,
so it never holds the encoder or the other destinations back. A link that drops reconnects on its
own and starts again at a fresh keyframe; the others carry on. With auto bitrate on, the encoder
follows the links' backlog, since they all share one bitrate: when several fall behind (the PC's own upload),
it lowers for all of them (as far as the second-worst asks); when one alone does (that service's own path), it may cost the others one small step
(LONE_LOWERS) and past that the slow link skips frames on its own instead of dragging the rest down.
"""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
from pathlib import Path

from sprigcast.core import privacy
from sprigcast.output.autopilot import Autopilot
from sprigcast.output.live_clock import LiveClock
from sprigcast.output.recorder import measured_kbps, rate_limits
from sprigcast.output.replay import ReplayBuffer, _Packet
from sprigcast.output.shared import FileTap
from sprigcast.output.stream import (
    CONNECT_TIMEOUT,
    GRACE_SECONDS,
    HEALTH_EVERY_S,
    HOLD_SECONDS,
    MAX_BACKLOG,
    RESUME_BACKLOG,
    RETRY_FIRST,
    SEND_TIMEOUT,
    SEVERITY,
    ended_with_the_stream,
    held_up,
    log_live,
    plain_reason,
    REFUSED_SAY,
    dropped_status,
    note_ended,
    note_refusal,
    refused_status,
    retry_plan,
    explain_connect,
    ingest_name,
    open_ingest,
    stream_url,
)

log = logging.getLogger(__name__)


class StallWatch:
    """Notices a connection the server has stopped reading. YouTube (horizontal) took nothing for 23 s while
    YouTube (vertical), on the same host, carried on: the 4 s backlog filled, 907 frames were dropped, and only
    then did Windows end the connection (-10053); the reconnect after it took 2 s (PC live 2026-11-25). A fresh
    connection is made once nothing has gone out for STALL_S with packets waiting, instead of waiting for that.

    Only time it was looking counts: SprigCast itself stopped for 10 s on a full PC, and the first look after it
    ended a connection Twitch had kept reading (Mikedog151, report SC-UAMXJJ, 2026-12-29)."""

    LOOK_S = 1.0  # the most one look adds (they come every 0.1 s)

    def __init__(self, stall_s: float | None = None):
        self.stall_s = STALL_S if stall_s is None else stall_s
        self._frames = -1
        self._looked = self._waited = 0.0

    def stalled(self, now: float, frames: int, backlog_bytes: int, live: bool) -> bool:
        since, self._looked = now - self._looked, now
        if not live or frames != self._frames or backlog_bytes <= 0:
            self._frames, self._waited = frames, 0.0  # sending, or nothing waiting to go (the encoder, not the network)
            return False
        self._waited += min(since, self.LOOK_S)
        return self._waited >= self.stall_s


RECENT_STOP_S = 90.0  # a place started again this soon after stopping: its site may still be ending the last one
_ended_at: dict[str, float] = {}  # a place's url (with its key; never logged) -> when its connection last closed


def _closed(name: str, url: str, began: float, how: str) -> None:
    """One line when a connection has closed: how long saying goodbye took (FCUnpublish and deleteStream go out
    as the connection closes). Twitch kept a tester's stream showing live after Stop, and a start 85 s later
    never connected (2026-11-22)."""
    _ended_at[url] = time.monotonic()
    # "after 0.0 s" read as the stream's length (Maple, build 9 Mac, 2026-12-11): it is the goodbye's
    log.info("stream %s: connection closed (%s); saying goodbye took %.1f s", name, how, time.perf_counter() - began)


SHARE_WITHIN = 0.4  # destinations whose bitrates are this close (of the higher one) share one encoder
NETWORK_BEHIND_S = 0.25  # a send buffer this full means the upload is what's waited on (not the encoder, not Python)
STALL_S = 5.0  # a live connection that sends nothing this long while packets wait is closed and made again
LONE_LOWERS = 0.8  # one link alone behind may lower a shared bitrate this far (of what's set), no further
# A place live this long while another sharing its encoder has never connected: the encoder drops to the live
# place's own bitrate until the other connects (Mike, report SC-VCHAVB: Twitch set lower went out at YouTube's 6000
# for a whole stream where YouTube never connected). Not at once: places connect a few seconds apart at the start.
WAIT_FOR_OTHERS_S = 15.0


def share_key(target) -> tuple | None:
    """What stream targets must have in common to share an encoder (the same picture); None when one can't."""
    if target.enhanced is not None:
        return None
    c = target.canvas
    size = target.size or (c.width, c.height)
    return c.id, tuple(size), min(target.fps or c.fps, c.fps)


def bitrate_groups(targets: list) -> list[tuple[int, bool, list]]:
    """Destinations wanting the same picture, split into encoders by bitrate: (kbps, auto-pilot, targets).

    One encoder serves every destination whose own bitrate is within SHARE_WITHIN of the encoder's, and the
    encoder never goes above what any of them accepts (its service's limit, target.max_kbps). The highest
    bitrates go first, so each encoder runs as high as its destinations allow: YouTube 9000, Kick 8000 (its limit)
    and Twitch 6000 (its limit) share one at 6000. Three destinations had three encoders before (PC 2026-11-18:
    the card's video engine at 90%, and auto-pilot lowering every stream for it); within 25% Twitch still had
    its own (2026-11-19 soak: 80% with five encodes). Far apart (2500 and 9000) they keep their own encoders,
    since the higher one would look much worse at the lower bitrate."""
    groups: list[list] = []  # [kbps, members]
    for t in sorted(targets, key=lambda t: -int(t.bitrate_kbps)):
        want = int(t.bitrate_kbps)
        ceiling = int(getattr(t, "max_kbps", 0) or 0) or want
        for group in groups:
            kbps = min(group[0], ceiling)
            if all(abs(int(m.bitrate_kbps) - kbps) <= SHARE_WITHIN * max(int(m.bitrate_kbps), kbps)
                   for m in [*group[1], t]):
                group[0] = kbps
                group[1].append(t)
                break
        else:
            groups.append([min(want, ceiling), [t]])
    return [(kbps, all(bool(m.auto_bitrate) for m in members), members) for kbps, members in groups]


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def places_now(links) -> str:
    """"; each place: Twitch 0.1 s behind, sending 4,980 kbps; Kick 3.1 s behind, sending 1,210 kbps (6,190 in all)":
    with every bitrate step, so a log can tell one slow place from the home upload being full (New Year live, build
    17: Kick took the shared bitrate to 1750 with Twitch fine, and what was sent in all wasn't in the log)."""
    parts, total = [], 0.0
    for link in links:
        try:
            kbps = float(link.measure_kbps())
        except Exception:  # noqa: BLE001 - a log detail is never worth a stream step
            kbps = None
        total += kbps or 0.0
        sent = f", sending {kbps:,.0f} kbps" if kbps is not None else ""
        parts.append(f"{link.name} {link.backlog_seconds():.1f} s behind{sent}")
    return f"; each place: {'; '.join(parts)} ({total:,.0f} in all)" if parts else ""


class SharedStreamEncoder(FileTap, ReplayBuffer):
    """Encodes a canvas once for several StreamLinks. Keeps no replay (seconds=0) unless clips borrow it.

    A recording set to "Same as stream" writes these packets to its file too (FileTap). Whoever uses the
    encoder holds it ("stream", "recording"): when the stream ends while the recording goes on, the encoder
    keeps running until the recording lets go, then `on_last_let_go` takes it off the picture and stops it.
    """

    clips_rest = False  # the stream ended and the clips' next encoder fills up: this one only keeps (SharedReplay)
    eases = False  # a stream steers its bitrate instead (auto-pilot, backlog)

    def __init__(self, canvas, fps: int, bitrate_kbps: int, codec: str, start_time: float, out_size=None,
                 encoder=None, auto_bitrate: bool = False, audio_track: str = "stream",
                 extra_tracks: tuple[str, ...] = ()):
        from sprigcast.core.scene import EncoderSettings

        # extra_tracks: sound tracks a "Same as stream" recording or clips keep besides the stream's own (Settings →
        # Recording → Sound tracks), encoded here too so they share this picture instead of encoding it again
        # (user 2026-12-15). The places get only the first.
        extra = tuple(t for t in extra_tracks if t not in (audio_track, "clips")) if audio_track == "stream" else ()
        super().__init__(f"stream-{canvas.id}", canvas.width, canvas.height, fps, bitrate_kbps, codec, start_time,
                         0.0, "flv", encoder or EncoderSettings(), out_size, tracks=(audio_track, *extra))
        self._init_file_tap((audio_track,))
        self.audio_track = audio_track  # the mixer track it encodes: "stream", or "vod" for VOD-safe places
        # The stream's encoder, not a replay: it keeps no clips unless they borrow it (light-PC test 2026-11-19
        # read "sprigcast-replay-stream-horizontal" as a replay buffer running with clips off).
        self._thread.name = f"sprigcast-encoder-{canvas.id}"
        # Named for what it is in the log ("stream-horizontal: written by the engine"): the replay class's own name
        # ("replay-stream-horizontal") read as a replay buffer running that the user never turned on (2026-11-21).
        self.path = Path(f"stream-{canvas.id}.flv")
        self.source_id = canvas.id  # the canvas it encodes
        self.links: list[StreamLink] = []
        self.holders: set[str] = {"stream"}
        self.on_last_let_go = None  # set when the stream has ended but a recording still holds the encoder
        self._hold_lock = threading.Lock()
        self.autopilot = Autopilot(bitrate_kbps) if auto_bitrate and self.encoder.rate_control != "cqp" else None
        self._want_kbps = self._applied_kbps = bitrate_kbps
        self._autopilot_at = 0.0
        self._cap_kbps: int | None = None  # while a place sharing it has never connected (share_cap)
        self._cap_at = 0.0

    def audio_kinds(self, *tracks: str) -> tuple[str, ...]:
        """As ReplayBuffer's, with the Clips mix read as the stream's own: clips borrow this encoder only while
        they hear what the stream hears (MainWindow._clip_stream_encoders)."""
        return super().audio_kinds(*(self.audio_track if t == "clips" else t for t in tracks))

    @property
    def current_kbps(self) -> int:
        kbps = self.autopilot.current_kbps if self.autopilot else self.bitrate_kbps
        return min(kbps, self._cap_kbps) if self._cap_kbps else kbps

    @property
    def _send_kbps(self) -> int:
        """The bitrate to encode at: the auto-pilot's (or what's set), no higher than share_cap's."""
        return min(self._want_kbps, self._cap_kbps) if self._cap_kbps else self._want_kbps

    def share_cap(self, now: float) -> int | None:
        """The live places' own bitrate while another place sharing this encoder has never connected, when that is
        lower than the shared one; None otherwise. A place that went live once and is reconnecting keeps the
        shared bitrate (it is coming back)."""
        if getattr(self, "_fixed_rate", False):
            return None  # x264 with Steady bitrate can't change it mid-stream (it stays as set)
        links = list(self.links)
        went = [link for link in links if link._first_live_at]
        waiting = [link for link in links if not link._first_live_at and not link.connected]
        if not went or not waiting or now - min(link._first_live_at for link in went) < WAIT_FOR_OTHERS_S:
            return None
        own = max(int(getattr(link, "own_kbps", 0) or 0) or int(self.bitrate_kbps) for link in went)
        return own if own < int(self.bitrate_kbps) else None

    def _look_at_cap(self, now: float) -> None:
        if now - self._cap_at < 1.0:
            return
        self._cap_at = now
        cap = self.share_cap(now)
        if cap == self._cap_kbps:
            return
        went = [link.name for link in self.links if link._first_live_at]
        waiting = [link.name for link in self.links if not link._first_live_at]
        if cap is not None:
            log.info("shared stream %s: %s not connected yet, so %s goes out at %d kbps (its own) instead of %d",
                     self.label, _names(waiting), _names(went), cap, self.bitrate_kbps)
        else:
            log.info("shared stream %s: back to %d kbps shared", self.label, self.bitrate_kbps)
        self._cap_kbps = cap

    @property
    def label(self) -> str:
        """For the log: the canvas and who the encoder sends to (a canvas can have two shared encoders)."""
        names = ", ".join(link.name for link in list(self.links))
        return f"{self.canvas_id} ({names})" if names else self.canvas_id

    def request_keyframe(self) -> None:
        self._force_key = True  # read on the encoder thread before the next frame

    def _video_options(self) -> dict[str, str]:
        from sprigcast.output.recorder import video_options

        opts = video_options(self.codec, self.encoder, self.bitrate_kbps, hrd=self.autopilot is None)
        # x264's strict CBR signalling (Steady bitrate) keeps its bitrate from changing mid-stream: share_cap waits
        self._fixed_rate = "nal-hrd" in opts
        # A link (re)joining asks for a keyframe: make it a clean IDR a new viewer can start from.
        if self.codec in ("h264_nvenc", "libx264"):
            opts["forced-idr"] = "1"
        elif self.codec in ("h264_amf", "h264_qsv") and opts:
            opts["forced_idr"] = "1"
        return opts

    def _open(self):
        result = super()._open()
        self._applied_kbps = self.bitrate_kbps
        self._applied_limits = None  # a fresh encoder starts with the set bitrate's limits
        return result

    def _keep(self, p: _Packet) -> None:
        if self.seconds > 0:  # clips kept here while live ("Same as stream", output/shared.py SharedReplay)
            super()._keep(p)

    def _wants_last_packets(self) -> bool:
        """At stop: a destination still sending, clips kept, or a "Same as stream" file take the last packets."""
        return any(link._ready for link in self.links) or self.seconds > 0 or self.file_path is not None

    def hold(self, who: str) -> None:
        with self._hold_lock:
            self.holders.add(who)
        self.links_changed()

    def links_changed(self) -> None:
        """A link connected or dropped. With no destination taking the packets and nobody else using them (a
        "Same as stream" recording, clips), encoding is wasted work: the encoder rests (paused) until a link is
        back. The 3-way test on 2026-11-18 kept an encoder busy for 10 min for a Kick that never connected."""
        if self.clips_rest:
            return
        with self._hold_lock:
            wanted = any(link._ready for link in self.links) or self.holders != {"stream"} or self.seconds > 0 \
                or self.file_path is not None or self._templates is None  # not open yet: links wait for it
            if wanted and self.paused_since is not None:
                self.resume()
                log.info("shared stream %s: a destination is connected again, encoding", self.label)
            elif not wanted and self.paused_since is None and self.links:
                self.pause()
                log.info("shared stream %s: no destination is connected, encoding rests", self.label)

    def let_go(self, who: str) -> bool:
        """`who` is done with the encoder. Returns True when nobody else holds it (then on_last_let_go runs)."""
        with self._hold_lock:
            self.holders.discard(who)
            last = not self.holders
            finish, self.on_last_let_go = (self.on_last_let_go, None) if last else (None, self.on_last_let_go)
        if finish is not None:
            finish()
        else:
            self.links_changed()
        return last

    def _on_packet(self, p: _Packet) -> None:
        if self.seconds > 0 and self.links:
            # Clips kept here move this packet's bytes to their ring file right after; the links get their own
            # packet holding the same bytes (no copy), so a link behind by more than the clip length never reads
            # bytes the ring has written over, and sending never waits on the disk.
            sent = _Packet(p.kind, p.data, p.pts, p.dts, p.time_base, p.keyframe)
            for link in self.links:
                link.offer(sent)
        else:
            for link in self.links:
                link.offer(p)
        if self.file_path is not None:
            self._to_file(p)

    def _steer(self) -> None:
        now = time.monotonic()
        self._look_at_cap(now)
        if self.autopilot is None or now - self._autopilot_at < 1.0:
            return
        self._autopilot_at = now
        live = [link for link in self.links if link.connected and now - link._connected_at >= GRACE_SECONDS]
        if not live:
            return
        behind, link = self.steering_backlog([(link.backlog_seconds(), link) for link in live])
        from sprigcast.output.autopilot import pc_busy, pc_froze, sending_share

        # The share of the last second each link spent sending: little while behind on a PC at 99% = busy, not the
        # network (all links looked at each time, so each has its last reading)
        busy = pc_busy(self)
        shares = {one.name: sending_share(self, now, one.mux_seconds, busy, one.name) for one in live}
        sending = shares.get(link.name) if link is not None else None
        if pc_froze():
            sending = 0.0  # the PC stood still a moment ago: what fell behind meanwhile isn't the upload's doing
        kbps = self.autopilot.update(now, behind, sending)
        if kbps is not None:
            from sprigcast.output.autopilot import why_lowered

            why = (f" ({link.name} behind {link.backlog_seconds():.2f} s; {why_lowered(self, sending)})"
                   if kbps < self._want_kbps and link else "")
            # Written out, not as a template: the log holds back an 11th line of one template a minute, and that hid
            # four bitrate steps ("and 4 more like it held back", New Year live, build 17)
            log.info(f"shared stream {self.label}: auto-pilot bitrate {kbps} kbps{why}{places_now(live)}")
            self._want_kbps = kbps

    def steering_backlog(self, backlogs: list[tuple[float, "StreamLink"]]) -> tuple[float, "StreamLink | None"]:
        """The backlog the shared bitrate follows, and whose it is. Several links behind: the PC's own upload,
        so the worst one. One link alone behind: that service's own path (PC soak 2026-11-19: Kick at 0.41 s
        with YouTube at 0), so it may lower the bitrate to LONE_LOWERS of what's set and no further; past that
        the bitrate follows the next link, and the slow one skips frames until it catches up."""
        from sprigcast.output.autopilot import BEHIND_S, CLEAR_S, FAR_BEHIND_S

        ranked = sorted(backlogs, key=lambda b: -b[0])
        held = self._held_for(ranked)
        if held != getattr(self, "_held_said", None):
            self._held_said = held
            if held is not None:
                log.info("shared stream %s: %s alone is %.1f s behind; the bitrate stays at %d kbps (no step up) "
                         "while it skips frames", self.label, held, ranked[0][0], self.autopilot.current_kbps)
        if held is not None:
            return max(ranked[1][0], (CLEAR_S + BEHIND_S) / 2), ranked[0][1]
        if len(ranked) < 2:
            return ranked[0]
        if ranked[1][0] > BEHIND_S:
            # Several behind: the PC's upload, so all come down, but by the second-worst: the worst may be far
            # behind on its own path too, and following it cut everyone in half (PC live 2026-11-21: YouTube 2 s
            # behind with Kick at 0.8 s took the four places from 6000 to 3072 kbps; Twitch showed Unstable).
            return ranked[1]
        if self.autopilot.current_kbps > self.autopilot.target_kbps * LONE_LOWERS:
            return min(ranked[0][0], FAR_BEHIND_S), ranked[0][1]  # a small step, never a big one, for one link
        return ranked[1]

    def _held_for(self, ranked) -> str | None:
        """The link that alone is behind once the bitrate is as low as one link may take it: the bitrate is held
        there, never stepped up by the others' clear buffers while that link is still behind (24/7 Mac, build 16:
        Twitch 1 to 4 s behind, the bitrate went back up from 3200 to 4000 following Kick's empty buffer, and
        Twitch dropped 356 frames)."""
        from sprigcast.output.autopilot import BEHIND_S, CLEAR_S

        if len(ranked) < 2 or ranked[1][0] > BEHIND_S or ranked[0][0] <= CLEAR_S or self.autopilot is None:
            return None
        if self.autopilot.current_kbps > self.autopilot.target_kbps * LONE_LOWERS:
            return None
        return getattr(ranked[0][1], "name", "a link")

    def _python_wants_packets(self) -> bool:
        return super()._python_wants_packets() or any(not link._engine_may_send() for link in self.links)

    def _writer_before(self, writer) -> None:
        """The engine's writer encodes (packets mode): the bitrate steered here goes to it before the next picture."""
        self._steer()
        step = self._next_rate()
        if step is not None:
            k, peak, buffer = step
            try:
                writer.set_bitrate(k, peak or 0, buffer or 0)
            except Exception as exc:  # noqa: BLE001
                log.warning("shared stream: couldn't change the bitrate to %d kbps: %s", k, exc)
            self._applied_kbps, self._applied_limits = k, (peak, buffer)
        super()._writer_before(writer)

    def _next_rate(self) -> tuple[int, int, int] | None:
        from sprigcast.output.recorder import next_rate

        limits = getattr(self, "_applied_limits", None)
        if limits is None:
            limits = self._applied_limits = rate_limits(self.codec, self.encoder, self._applied_kbps)
        return next_rate(self.codec, self.encoder, (self._applied_kbps, *limits), self._send_kbps)

    def _write_video(self, container, stream, frame, pts: int | None = None) -> None:
        self._steer()
        if self._send_kbps != self._applied_kbps:
            k = self._send_kbps
            if self._direct is not None:
                try:
                    self._direct.set_bitrate(k)
                except Exception as exc:
                    log.warning("shared stream: couldn't change the bitrate to %d kbps: %s", k, exc)
                self._applied_kbps = k
        if self._direct is None and (step := self._next_rate()) is not None:
            k, peak, buffer = step
            ctx = stream.codec_context
            ctx.bit_rate = k * 1000
            if peak:
                ctx.max_bit_rate, ctx.rc_buffer_size = peak * 1000, buffer * 1000
            self._applied_kbps, self._applied_limits = k, (peak, buffer)
        super()._write_video(container, stream, frame, pts)


class StreamLink(LiveClock):
    """One destination of a SharedStreamEncoder: a connection with its own sender, reconnects and health.

    Looks like a Streamer to the rest of the app (status, health(), summary(), stats()...).
    """

    def __init__(self, name: str, server: str, key: str, shared: SharedStreamEncoder, bandwidth_test: bool = False,
                 open_container=None):
        self.name = name
        self.shared = shared
        self.bandwidth_test = bandwidth_test
        self._url = stream_url(server, key, bandwidth_test)
        self._key = key
        privacy.remember_secret(key, self._url)  # never in a log line
        self._open_container = open_container or self._default_open
        self.output_id: str | None = None
        self.connected = False
        self.status = "connecting"
        self.reconnects = 0
        self.refused = 0  # tries in a row the server ended as they started (note_refusal)
        self.frames = self.dropped = self.bytes_out = 0
        self._lost: str | None = None  # set by link_lost: this connection is ended and made again
        from sprigcast.output.link_watch import WATCH

        WATCH.add(self)  # a quiet stream can't tell a dead connection by itself (link_watch.py)
        self.mux_seconds = self.longest_stall = 0.0
        # Time the send buffer held NETWORK_BEHIND_S or more: "waiting on the network". mux_seconds (time handing
        # packets to FFmpeg) also counts waiting for Python's lock after each send, which a busy garden makes
        # 41% where the upload had room to spare (PC soak 2026-11-20: 0 dropped, backlog 0; 2% with Python idle).
        self.behind_seconds = 0.0
        self._sent_at: float | None = None
        self.started_at = time.monotonic()
        self.error: str | None = None
        self._q: queue.Queue = queue.Queue()
        self._backlog_bytes = 0
        self._ready = False  # connected and has stream headers: packets are wanted
        self._started = False  # the first keyframe went out (everything before it is skipped)
        self._congested = False
        self.peak_backlog = 0.0  # the most picture that waited to go out, in seconds (summary's held_up)
        self.delay_s = 0.0  # Settings → Stream → Quality → Stream delay
        self._delay_line = None
        self._sender = None  # the engine sends this connection itself (sprigcore.StreamLinkSender)
        self._zero = 0.0  # seconds of the first packet sent on this connection
        self._connected_at = 0.0
        self._first_live_at = 0.0  # the first time it went live: the summary averages from here, reconnects or not
        self._health: tuple | None = None
        self._held: tuple[str, str, float] | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"sprigcast-link-{name}", daemon=True)

    # Streamer look-alike -----------------------------------------------------------------

    @property
    def fps(self) -> int:
        return self.shared.fps

    @property
    def out_width(self) -> int:
        return self.shared.out_width

    @property
    def out_height(self) -> int:
        return self.shared.out_height

    @property
    def bitrate_kbps(self) -> int:
        return self.shared.bitrate_kbps

    @property
    def current_kbps(self) -> int:
        return self.shared.current_kbps

    @property
    def autopilot(self):
        return self.shared.autopilot

    @property
    def codec(self) -> str:
        return self.shared.codec

    @property
    def encoder(self):
        return self.shared.encoder

    @property
    def _direct(self):
        return self.shared._direct

    @property
    def encode_seconds(self) -> float:
        return self.shared.encode_seconds * self.frames / max(1, self.shared.frames)

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def push_audio(self, block) -> None:  # the shared encoder takes the audio
        pass

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        note_ended(self)
        sender = self._sender
        if sender is not None and self._ready and self.delay_s > 0:
            self.status = f"ending: sending the last {self.delay_s:g} s"

            def finish_sender():
                sender.finish()  # the engine sends the delayed part at its times, then closes; _session_engine ends
                self._thread.join(self.delay_s + 5)
                self._stop.set()
                self._thread.join(timeout)

            threading.Thread(target=finish_sender, name=f"sprigcast-end-{self.name}", daemon=True).start()
            return
        line = self._delay_line
        if line is not None and self._ready and self.delay_s > 0:
            # Ending with a stream delay: the delayed part still goes out (like OBS), in the background.
            self.status = f"ending: sending the last {self.delay_s:g} s"

            def finish():
                line.finish(self.delay_s + 5)
                self._q.put(None)  # after everything released: the link sends it all, then ends
                self._thread.join(timeout)
                self._stop.set()

            threading.Thread(target=finish, name=f"sprigcast-end-{self.name}", daemon=True).start()
            return
        self._stop.set()
        self._q.put(None)
        self._thread.join(timeout)

    def backlog_seconds(self) -> float:
        # Against the bitrate set, not the lowered one: the same bytes waiting read as more seconds after each step
        # down, and that alone asked for the next (5400 -> 4320 -> 2592 kbps, PC live 2026-11-21).
        return self._backlog_bytes * 8 / (max(1, self.bitrate_kbps) * 1000)

    def redact(self, text: str) -> str:
        return privacy.mask(text, [self._key])

    def measure_kbps(self) -> float:
        """Output bitrate over about the last few seconds (call it about once a second)."""
        return measured_kbps(self, time.monotonic())

    def stats(self) -> dict:
        total = self.frames + self.dropped
        running = max(1e-6, time.monotonic() - self.started_at)
        return {
            "frames": self.frames,
            "dropped": self.dropped,
            "dropped_pct": 100 * self.dropped / total if total else 0.0,
            "encode_ms": 1000 * self.shared.encode_seconds / max(1, self.shared.frames),
            "budget_ms": 1000 / self.fps,
            "network_pct": 100 * self.behind_seconds / running,
            "sending_pct": 100 * self.mux_seconds / running,
            "longest_stall_s": self.longest_stall,
            "megabytes": self.bytes_out / 1e6,
            "backlog_s": self.backlog_seconds(),
            "size": f"{self.out_width}×{self.out_height}",
            "fps": self.fps,
        }

    def health(self) -> tuple[str, str]:
        now = time.monotonic()
        level, reason = self._measure_health(now)
        held = self._held
        if held and now < held[2] and SEVERITY[held[0]] >= SEVERITY[level] and self.connected:
            return held[0], held[1]
        if level != "good" and self.connected:
            self._held = (level, reason, now + HOLD_SECONDS)
        return level, reason

    def _measure_health(self, now: float) -> tuple[str, str]:
        last = self._health
        said = getattr(self, "_health_said", None)
        if last is not None and said is not None and 0 <= now - last[0] < HEALTH_EVERY_S and self.connected:
            # Asked again within the second (the Live card and Garden check each ask): the same answer, not one
            # judged over a few ms, where 1 frame lost of 1 read as "dropping 100% of frames".
            return said
        sample = (now, self.frames, self.dropped, self.behind_seconds)  # waiting on the network (mux_seconds counts lock waits too)
        self._health = sample
        self._health_said = said = self._judge_health(now, last, sample)
        return said

    def _judge_health(self, now: float, last, sample) -> tuple[str, str]:
        if not self.connected:
            return ("warning" if self.status.startswith(("connecting", "reconnecting")) else "bad"), self.status
        if last is None or now <= last[0] or now - self._connected_at < GRACE_SECONDS:
            return "good", f"live, {self.delay_s:g} s delay" if self.delay_s > 0 else "live"
        sent, lost = sample[1] - last[1], sample[2] - last[2]
        loss = lost / max(1, sent + lost)
        # Named by what held it up, as a stream of its own does: frames dropped while the upload wasn't the wait
        # are the shared encoder's, and "upload too slow" sent streamers to lower a bitrate that wasn't the cause.
        behind = self.backlog_seconds()
        # Picture piling up to be sent is the connection too, as for a stream of its own (stream.py _judge_health):
        # frames are let go here only for that backlog.
        waiting_on_network = ((sample[3] - last[3]) / (now - last[0]) > 0.5 or behind >= NETWORK_BEHIND_S
                              or bool(getattr(self, "_congested", False)))
        why = "upload too slow for this bitrate" if waiting_on_network else "encoder overloaded"
        if loss > 0.05:
            return "bad", f"dropping {loss:.0%} of frames: {why}"
        if lost:
            return "warning", f"falling behind: {why}"
        if behind > 1.0:
            return "warning", f"network slow, {behind:.1f} s behind"
        return "good", f"live, {self.delay_s:g} s delay" if self.delay_s > 0 else "live"

    def summary(self) -> str:
        total = self.frames + self.dropped
        if not total:
            return f"{self.name}: never connected ({self.status})"
        loss = self.dropped / total
        running = max(1e-6, time.monotonic() - self.started_at)
        waiting = self.behind_seconds / running
        # From the first time it went live: since the last reconnect only, a stream that reconnected 8 minutes
        # before the end read 2127 kbps where it had carried about 390 (Mikedog151, 2026-11-24)
        live_s = max(1e-6, time.monotonic() - (self._first_live_at or self.started_at))
        # Bytes sent hold the sound and the FLV wrapping too: Zoosie (build 15) read "averaged 2861 kbps (set
        # 2400)" as the encoder overshooting, where 2400 picture + 320 sound + wrapping is about that
        sound = int(getattr(getattr(self.shared, "encoder", None), "audio_kbps", 0) or 0)
        # (Dew, build 20: Kick set 4500 went out at 5000 with YouTube, and the summary said "set 5000") its own
        # setting, and the shared encoder's bitrate when that isn't it
        own = int(getattr(self, "own_kbps", 0) or 0) or int(self.bitrate_kbps)
        set_text = f"set {own} + {sound} sound" if sound else f"set {own}"
        # Only places that went live: one that never connected shared nothing (SC-VCHAVB: "sent at 6000 to share
        # YouTube's encoder" where YouTube never connected and the encoder ran at Twitch's own bitrate)
        went = {link.name for link in list(getattr(self.shared, "links", ()) or ()) if getattr(link, "_first_live_at", 0)}
        others = [name for name in list(getattr(self, "shares_with", ()) or ()) if name in went]
        if own != int(self.bitrate_kbps) and others:
            set_text += f"; sent at {self.bitrate_kbps} to share {_names(others)}'s encoder"
        average = f"averaged {self.bytes_out * 8 / 1000 / live_s:.0f} kbps ({set_text})"
        line = (f"{self.name}: {self.dropped} of {total} frames dropped ({loss:.1%}), {average}, sharing an encoder; "
                f"waiting on the network {waiting:.0%} of the time (sending {self.mux_seconds / running:.0%}), "
                f"longest stall {self.longest_stall:.1f} s")
        if self.reconnects:
            line += f"; {self.reconnects} reconnects"
        line += self.short_note()
        if loss > 0.01 and waiting > 0.5:
            line += ". Your upload can't keep up: lower this output's bitrate"
        elif loss > 0.01 and held_up(self):
            line += (f". The drops came while the connection was held up ({held_up(self)}): the frames waiting to be "
                     "sent were let go so the stream could catch up")
        return line + "."

    # Encoder thread: packets in ----------------------------------------------------------

    def offer(self, p: _Packet) -> None:
        if not self._ready or self._sender is not None:  # the engine's sender takes its packets from the writer
            return
        if p.kind not in ("video", "audio"):
            return  # a track kept only for a recording or clips (extra_tracks): places get the first
        if not self._started:
            if not (p.kind == "video" and p.keyframe):
                return  # a connection starts at a keyframe
            self._started, self._zero = True, p.seconds
        if self._congested:
            if self.backlog_seconds() < RESUME_BACKLOG and p.kind == "video" and p.keyframe:
                self._congested = False  # caught up: carry on from this keyframe
            else:
                if p.kind == "video":
                    self.dropped += 1
                return
        elif self.backlog_seconds() > MAX_BACKLOG:
            self._congested = True
            self.peak_backlog = max(self.peak_backlog, self.backlog_seconds())
            if len(self.shared.links) < 2:  # alone on its encoder: a keyframe now lets it rejoin soon
                self.shared.request_keyframe()
            # With others on the same encoder it waits for the next regular keyframe: forcing one each time a slow
            # place fell behind gave every place extra keyframes, bursts of bitrate on top of an upload already
            # short (PC live 2026-11-21: YouTube fell behind again and again while Twitch, Kick and Facebook were
            # fine, and Twitch showed Unstable).
            if p.kind == "video":
                self.dropped += 1
            return
        size = len(p.data or b"") or p.size
        line = self._delay_line
        if line is not None:
            line.put((p, size))
            return
        self._backlog_bytes += size
        self._q.put((p, size))

    def _release(self, item) -> None:  # from the DelayLine, once the delay has passed
        self._backlog_bytes += item[1]
        self._q.put(item)

    # Link thread: connect, send, reconnect -----------------------------------------------

    def _default_open(self, url: str):
        return open_ingest(url)

    def _await_encoder(self) -> None:
        deadline = time.monotonic() + 10
        while self.shared._templates is None:  # the encoder is still opening
            if self._stop.wait(0.05) or time.monotonic() > deadline:
                raise RuntimeError("the shared encoder did not start")

    def _engine_may_send(self) -> bool:
        """Nothing stands in for the connection (a test's own container) and it isn't turned off."""
        return (self._open_container == self._default_open and type(self)._default_open is _OPEN_INGEST
                and not os.environ.get("SPRIGCAST_NO_NATIVE_LINK"))

    def _engine_writer(self):
        """The shared encoder's writer when the engine can send this connection itself (packets mode, interface
        39), else None: PyAV sends it from this thread as before (SPRIGCAST_NO_NATIVE_LINK=1 too)."""
        if not self._engine_may_send():
            return None
        writer = getattr(self.shared, "writer", None)
        return writer if writer is not None and getattr(writer, "packets", False) and hasattr(writer, "link") else None

    def _session_engine(self, writer) -> None:
        """One connection sent by the engine: a thread of its own connects, packs and sends the writer's packets
        (native/core/src/writer.cpp Link), so no packet waits for Python's lock on its way out. This thread only
        reads its numbers; when it drops, _run tries again as before."""
        import av.logging as avlog

        base = (self.frames, self.dropped, self.bytes_out, self.mux_seconds, self.behind_seconds)
        sender = None
        old = avlog.get_level()
        louder = old is None or old > avlog.WARNING
        if louder:
            avlog.set_level(avlog.WARNING)
        try:
            # The reason a connect fails is in what FFmpeg logs (explain_connect), said on the engine's thread:
            # every thread's lines are kept while it connects.
            with avlog.Capture(False) as logs:
                from sprigcast.output import tls_bridge  # rtmps on a Mac, and to YouTube anywhere: Python's TLS

                sender = writer.link(tls_bridge.through(self._url), self.bitrate_kbps, delay_s=self.delay_s, max_backlog_s=MAX_BACKLOG,
                                     resume_backlog_s=RESUME_BACKLOG, connect_timeout_s=CONNECT_TIMEOUT,
                                     send_timeout_s=SEND_TIMEOUT, behind_s=NETWORK_BEHIND_S, place=self._url)
                while (stats := sender.stats()).state_name == "connecting":
                    if self._stop.wait(0.02):
                        return
                said = [str(line[2]).strip() for line in logs if str(line[2]).strip()]
            if stats.state_name == "failed":
                detail = " | FFmpeg: " + " / ".join(said[-4:]) if said else ""
                why = plain_reason((stats.error_text or "no answer").removeprefix("couldn't connect: "))
                raise ConnectionError(f"couldn't connect to {ingest_name(self._url)}: {why}{detail}")
            self._sender = sender
            self._started = self._congested = False
            self._ready = True
            self.shared.links_changed()
            def numbers():
                stats = sender.stats()
                self.frames, self.dropped = base[0] + stats.frames, base[1] + stats.dropped
                self.bytes_out = base[2] + stats.bytes
                self.mux_seconds, self.behind_seconds = base[3] + stats.send_seconds, base[4] + stats.behind_seconds
                self.longest_stall = max(self.longest_stall, stats.longest_send)
                self._backlog_bytes, self._congested = stats.backlog_bytes, bool(stats.congested)
                if self.connected:
                    self.peak_backlog = max(self.peak_backlog, self.backlog_seconds())
                return stats

            watch = StallWatch()
            while True:
                stats = numbers()
                state = stats.state_name
                if state == "failed":
                    raise RuntimeError(stats.error_text or "the connection dropped")
                if state == "finished":
                    return
                if self._lost:
                    raise RuntimeError(self._lost)
                if watch.stalled(time.monotonic(), stats.frames, stats.backlog_bytes, self.connected):
                    raise RuntimeError(f"the server took nothing for {watch.stall_s:.0f} s; connecting again")
                if state == "live" and not self.connected:
                    self._zero = stats.first_seconds
                    self.connected, self._connected_at, self.status = True, time.monotonic(), "live"
                    self._first_live_at = self._first_live_at or self._connected_at
                    log_live(self)
                if self._stop.wait(0.1):
                    numbers()  # as they stand at the end, for the summary
                    return
        finally:
            if louder:
                avlog.set_level(old)
            self._ready = False
            self.connected = False
            self._sender = None
            self._backlog_bytes = 0
            self.shared.links_changed()
            if sender is not None:
                closing = time.perf_counter()
                sender.close()
                _closed(self.name, self._url, closing, "engine")

    def _connect(self):
        out = self._open_container(self._url)
        self._await_encoder()
        video_t, audio_t = self.shared._templates[:2]
        streams = self.shared._ask(lambda: {"video": out.add_stream_from_template(video_t),
                                            "audio": out.add_stream_from_template(audio_t)})
        if self._open_container == self._default_open:
            try:
                with explain_connect(self._url):
                    out.start_encoding()  # connect now, on this thread, not at the first packet
            except Exception:
                try:
                    out.close()
                except Exception:  # noqa: BLE001, S110 - it never connected: nothing to end
                    pass
                raise
        return out, streams

    def _send(self, out, streams, p: _Packet) -> None:
        import av

        offset = round(self._zero / p.time_base)
        if p.pts is not None and p.pts < offset:
            return  # audio from just before the first keyframe
        packet = av.Packet(p.payload())
        packet.pts = None if p.pts is None else p.pts - offset
        packet.dts = None if p.dts is None else p.dts - offset
        if packet.pts is not None and packet.dts is not None and packet.dts > packet.pts:
            packet.dts = packet.pts  # never decoded after it's shown (AMD on a Radeon R2 ran a frame ahead)
        packet.time_base = p.time_base
        packet.is_keyframe = p.keyframe
        packet.stream = streams[p.kind]
        began = time.perf_counter()
        out.mux(packet)
        done = time.perf_counter()
        waited = done - began
        self.mux_seconds += waited
        self.longest_stall = max(self.longest_stall, waited)
        if self._sent_at is not None and self.backlog_seconds() >= NETWORK_BEHIND_S:
            self.behind_seconds += done - self._sent_at
        self._sent_at = done
        self.bytes_out += packet.size
        if p.kind == "video":
            self.frames += 1
        if not self.connected:
            self.connected, self._connected_at, self.status = True, time.monotonic(), "live"
            self._first_live_at = self._first_live_at or self._connected_at
            log_live(self)

    def link_lost(self, reason: str) -> None:
        """The server stopped answering (link_watch): end this connection so _run makes a new one."""
        if self.connected:
            self._lost = reason

    def _session(self) -> None:
        self._lost = None
        if self._engine_may_send():
            self._await_encoder()
            writer = self._engine_writer()
            if writer is not None:
                self._session_engine(writer)
                return
        out = None
        try:
            out, streams = self._connect()
            self._started, self._congested = False, False
            if self.delay_s > 0:
                from sprigcast.output.delay import DelayLine

                self._delay_line = DelayLine(self.delay_s, self._release, f"delay-{self.name}")
            self._ready = True
            self.shared.links_changed()
            self.shared.request_keyframe()
            while not self._stop.is_set():
                item = self._q.get()
                if item is None:
                    return
                if self._lost:
                    self._backlog_bytes -= item[1]
                    raise RuntimeError(self._lost)
                p, size = item
                try:
                    self._send(out, streams, p)
                finally:
                    self._backlog_bytes -= size
        finally:
            self._ready = False
            self.connected = False
            self.shared.links_changed()
            if self._delay_line is not None:
                self._delay_line.close()
                self._delay_line = None
            self._drain()
            if out is not None:
                closing = time.perf_counter()
                try:
                    out.close()
                    _closed(self.name, self._url, closing, "goodbye sent")
                except Exception as exc:
                    log.info("link %s: closing: %s", self.name, self.redact(str(exc)))
                    _closed(self.name, self._url, closing, "goodbye failed")

    def _drain(self) -> None:
        while True:
            try:
                item = self._q.get_nowait()
            except queue.Empty:
                break
            if item is not None:
                self._backlog_bytes -= item[1]

    def _run(self) -> None:
        from sprigcast.core.pacing import ABOVE_NORMAL, raise_thread_priority

        raise_thread_priority(ABOVE_NORMAL)  # a starved sender looks like a slow network
        delay = RETRY_FIRST
        while not self._stop.is_set():
            self.status = "connecting" if not self.reconnects else f"reconnecting (try {self.reconnects})"
            ended = _ended_at.get(self._url)
            if not self.reconnects and ended is not None and time.monotonic() - ended < RECENT_STOP_S:
                self.status = "connecting (the site may still be ending your last stream)"
                log.info("stream %s: started %.0f s after its last connection closed", self.name,
                         time.monotonic() - ended)
            began, sent = time.monotonic(), self.bytes_out
            try:
                self._session()
                self.status = "stopped"
                return
            except Exception as exc:
                message = self.redact(str(exc) or exc.__class__.__name__)
                if ended_with_the_stream(self, message):
                    return
                log.warning("stream %s dropped: %s", self.name, message)
                if time.monotonic() - began > 60:
                    delay = RETRY_FIRST
                self.reconnects += 1
                hint, delay, after = retry_plan(message, self.bytes_out, delay)
                # "Was live in this try" counts like "sent something": six places that had only just come back
                # were reset before sending anything new, so the refusals after it weren't seen as following a
                # live stream, and the waits grew to 40 s and 60 s with the server free (sim PC, 2026-11-28).
                was_live = self.bytes_out > sent or getattr(self, "_connected_at", 0.0) >= began
                delay, after = note_refusal(self, message, was_live, delay, after)
                self.status = (refused_status(self, message, delay) if self.refused >= REFUSED_SAY else
                               dropped_status(self, message, hint, delay, self.bytes_out > sent))
                if self._stop.wait(delay):
                    self.status = "stopped"
                    return
                delay = after


_OPEN_INGEST = StreamLink._default_open
