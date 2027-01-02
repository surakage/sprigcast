"""Stream details: read and change your title, category and so on, straight on Twitch, YouTube and Kick.

Nothing here runs by itself. The Stream details pop-up (app/stream_details_dialog.py) calls these on a worker
when it opens, when you look up a category and when you press Save. Each call goes straight to the platform's
official API and comes back; a failure is a DetailsError worded for the person and never touches going live.

Sign-ins:
- Twitch reuses the connected account (output/twitch_auth.py). Editing needs `channel:manage:broadcast`, so a
  connection made before it was asked for reconnects once.
- YouTube and Kick sign in once more for this, through the same browser sign-in as the stream key
  (output/service_signin.py, with keep=True). This one stays signed in: the tokens sit in the OS credential
  store ("youtube/oauth", "kick/oauth"), never in scenes.json. A new access token comes through SprigCast's
  sign-in helper, which holds the client secret. Sign out throws them away (and asks the service to forget them).

What each platform takes:
- Twitch: title, category, tags (PATCH helix/channels).
- Tags on YouTube sit on the stream's video, like its category; Kick's are custom_tags on the channel.
- YouTube: title, description, privacy and thumbnail of the stream that's live now, else the next one waiting.
  With none waiting, Save makes one that starts by itself when you go live, on your SprigCast stream key.
- Kick: title and category (PATCH public/v1/channels).
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from sprigcast.core.lang import tr
from sprigcast.output.keys import get_key, set_key

log = logging.getLogger(__name__)

TIMEOUT = 10
SERVICES = ("twitch", "youtube", "kick")
LABELS = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok",
          "youtube-bot": "YouTube bot", "kick-bot": "Kick bot"}


def base_service(service: str) -> str:
    """ "youtube-bot" -> "youtube": the bot accounts sign in through the same app as yours."""
    return service.removesuffix("-bot")
TITLE_MAX = {"twitch": 140, "youtube": 100, "kick": 100}
DESCRIPTION_MAX = 5000
PRIVACY = ("public", "unlisted", "private")
# YouTube's stream latency (liveBroadcast contentDetails.latencyPreference; user 2026-12-20 via Maple: "Low"). Low
# and Ultra low bring viewers closer to live and chat; Ultra low turns off captions and anything above 1080p there.
LATENCY = ("normal", "low", "ultraLow")
LATENCY_NAMES = {"normal": "Normal latency", "low": "Low latency", "ultraLow": "Ultra low latency"}
# YouTube's categories a video can be put in (the same everywhere). YouTube picks the game itself from what's
# played: its API has no way to name the game, so Gaming is as close as an app gets.
YOUTUBE_CATEGORIES = {"1": "Film & Animation", "2": "Autos & Vehicles", "10": "Music", "15": "Pets & Animals",
                      "17": "Sports", "19": "Travel & Events", "20": "Gaming", "22": "People & Blogs",
                      "23": "Comedy", "24": "Entertainment", "25": "News & Politics", "26": "Howto & Style",
                      "27": "Education", "28": "Science & Technology", "29": "Nonprofits & Activism"}
THUMB_MAX_BYTES = 2 * 1024 * 1024  # YouTube's limit for a custom thumbnail
TWITCH_TAGS_MAX, TWITCH_TAG_LEN = 10, 25
KICK_TAGS_MAX = 10  # as Kick's own stream settings take them (not written in Kick's API docs: read back after a save)

TWITCH_SCOPE = "channel:manage:broadcast"
YOUTUBE_API = "https://www.googleapis.com/youtube/v3"
YOUTUBE_UPLOAD = "https://www.googleapis.com/upload/youtube/v3"
KICK_API = "https://api.kick.com/public/v1"
KICK_API_V2 = "https://api.kick.com/public/v2"
TOKEN_REF = {"youtube": "youtube/oauth", "kick": "kick/oauth", "tiktok": "tiktok/oauth",  # TikTok: account only
             # The Chat Bot's own accounts (Tools > Chat Bot), kept apart from yours (user 2026-12-08)
             "youtube-bot": "youtube/bot-oauth", "kick-bot": "kick/bot-oauth"}
ACCOUNT_SETTING = "{}/details_account"  # QSettings: who's signed in for Stream details ("" = nobody). Not secret.

_refresh_lock = threading.Lock()  # Kick hands out a new refresh token each time: one refresh at a time


class DetailsError(Exception):
    """Something went wrong, worded for the person."""


class StartLocked(DetailsError):
    """YouTube won't let this broadcast's scheduled start change (it's live, or the start has passed)."""


class NeedsSignIn(DetailsError):
    """Not signed in (or the sign-in ran out): the pop-up shows Sign in."""


class ChatEnded(DetailsError):
    """YouTube's live chat for that stream has ended (403 liveChatEnded): the stream stopped, the sign-in is fine."""


@dataclass
class Details:
    title: str = ""
    category: str = ""  # its name (Twitch, Kick)
    category_id: str = ""
    tags: list[str] = field(default_factory=list)  # Twitch and Kick: the channel's; YouTube: the stream's video
    old_tags: list[str] = field(default_factory=list)  # as read, so tags nobody touched are never sent
    description: str = ""  # YouTube
    privacy: str = "public"  # YouTube
    broadcast_id: str = ""  # YouTube: the stream being edited, "" = none waiting (Save makes one)
    starts: str = ""  # YouTube: its scheduled start, which an update has to send back
    thumbnail: str = ""  # YouTube: the current thumbnail's web address, to show it
    from_last: bool = False  # YouTube: nothing scheduled, so from your last stream; Kick: from your last save
    vertical_key_name: str = ""  # YouTube Dual stream: what the vertical key is called in YouTube Studio
    video_category: str = ""  # YouTube: the category id (YOUTUBE_CATEGORIES); "" = leave it as it is
    unread: bool = False  # Kick sent nothing back, so what's typed is all there is (tags are always sent)
    keep_tags: bool = False  # Kick: leave the channel's tags as they are (an app changed only the title or category)
    language: str = ""  # Twitch: its code (TWITCH_LANGUAGES)
    old_language: str = ""  # as read, so a language nobody touched is never sent
    note: str = ""  # what didn't go through although the rest did (the thumbnail), or where these came from
    youtube_privacy: str = ""  # YouTube: what the waiting stream has there, when it isn't the choice shown
    latency: str = "normal"  # YouTube: LATENCY, your last saved choice (chosen_latency)
    waiting_setup: dict = field(default_factory=dict)  # YouTube: the waiting stream's contentDetails and status, as
    # read (an update of its latency has to send the rest back); {} = not read, so its latency is left alone


PRIVACY_SETTING = "youtube/privacy"  # QSettings: the YouTube privacy you last saved with ("public" until then)


def chosen_privacy() -> str:
    """The privacy a new YouTube stream gets: the one you last saved with, Public until you pick another. A new
    stream used to copy your last stream's, so one Unlisted stream made every next one Unlisted too (user,
    2026-11-27: "streamed unlisted a few times by mistake")."""
    try:
        from PySide6.QtCore import QSettings

        value = str(QSettings().value(PRIVACY_SETTING, "public") or "public")
    except Exception:  # noqa: BLE001
        value = "public"
    return value if value in PRIVACY else "public"


LATENCY_SETTING = "youtube/latency"  # QSettings: the YouTube latency you last saved with ("normal" until then)


def chosen_latency() -> str:
    """The latency a YouTube stream SprigCast makes or edits gets: the one you last saved with, Normal until then."""
    try:
        from PySide6.QtCore import QSettings

        value = str(QSettings().value(LATENCY_SETTING, "normal") or "normal")
    except Exception:  # noqa: BLE001
        value = "normal"
    return value if value in LATENCY else "normal"


def remember_latency(value: str) -> None:
    if value not in LATENCY:
        return
    try:
        from PySide6.QtCore import QSettings

        QSettings().setValue(LATENCY_SETTING, value)
    except Exception:  # noqa: BLE001
        pass


def remember_privacy(value: str) -> None:
    if value not in PRIVACY:
        return
    try:
        from PySide6.QtCore import QSettings

        QSettings().setValue(PRIVACY_SETTING, value)
    except Exception:  # noqa: BLE001
        pass


# Who's signed in, without opening the credential store --------------------------------------------------


def account(service: str) -> str:
    """The signed-in account for Stream details, "" when none. Cheap: QSettings only."""
    if service == "twitch":
        from sprigcast.output import twitch_auth

        try:
            login = twitch_auth.remembered_login()
        except Exception:  # noqa: BLE001
            login = None
        return login or ""
    try:
        from PySide6.QtCore import QSettings

        return str(QSettings().value(ACCOUNT_SETTING.format(service), "") or "")
    except Exception:  # noqa: BLE001
        return ""


_events = None


def account_events():
    """A Qt object whose `changed(str)` fires with the service ("youtube" or "kick") when its sign-in comes,
    goes or names its chat. Create it on the UI thread first (the Chat panel does), so signals land there."""
    global _events
    if _events is None:
        from PySide6.QtCore import QObject, Signal

        class _Events(QObject):
            changed = Signal(str)

        _events = _Events()
    return _events


def announce(service: str) -> None:
    if _events is not None:
        _events.changed.emit(service)


def _remember(service: str, name: str) -> None:
    try:
        from PySide6.QtCore import QSettings

        if str(QSettings().value(ACCOUNT_SETTING.format(service), "") or "") != name:
            QSettings().setValue(ACCOUNT_SETTING.format(service), name)
            if not service.endswith("-bot"):  # a bot account changes none of your chats
                announce(service)  # not on every hourly token renewal: only when who's signed in changes
            return
        QSettings().setValue(ACCOUNT_SETTING.format(service), name)
    except Exception:  # noqa: BLE001
        pass


def twitch_can_edit() -> bool:
    """Was Twitch connected with permission to change stream details? Reads the credential store: use a worker."""
    from sprigcast.output import twitch_auth

    tokens = twitch_auth._load()
    return bool(tokens) and TWITCH_SCOPE in (tokens.get("scope") or [])


# Tokens for YouTube and Kick ---------------------------------------------------------------------------


def save_tokens(service: str, reply: dict, name: str, renewed: bool = False) -> None:
    """Keep a sign-in (the helper's answer) for Stream details. Raises DetailsError without a refresh token."""
    if not reply.get("refresh_token"):
        raise DetailsError(tr("{label} didn't let SprigCast stay signed in. Sign in again.", label=LABELS[service]))
    tokens = {"access_token": reply["access_token"], "refresh_token": reply["refresh_token"],
              "expires_at": time.time() + int(reply.get("expires_in") or 3600) - 60, "account": name,
              "scope": str(reply.get("scope") or "")}  # what the sign-in allowed (Kick: chat and moderation)
    set_key(TOKEN_REF[service], json.dumps(tokens))
    _remember(service, name)
    # A renewal (about every hour) isn't a sign-in: the owner's log said "youtube signed in" 16 times (build 19).
    # Said at INFO all the same, so a log can show when each sign-in was saved (Dew, 2026-12-23: a lost Twitch
    # sign-in that two saves at once may have caused).
    log.info("stream details: %s %s", service, "sign-in renewed" if renewed else "signed in")


def sign_out(service: str) -> None:
    """Forget the sign-in here and ask the service to forget it too (best effort). Worker thread."""
    if service == "twitch":
        return  # Twitch's connection is shared with the stream key and chat: it's undone in Settings → Stream
    raw = get_key(TOKEN_REF[service])
    try:
        set_key(TOKEN_REF[service], "")
    except Exception:  # noqa: BLE001
        log.warning("stream details: couldn't clear the %s sign-in", service, exc_info=True)
    _remember(service, "")
    if service == "youtube":
        from sprigcast.output import youtube_viewers

        youtube_viewers.forget()
    if not service.endswith("-bot"):
        from sprigcast.output import viewer_counts

        viewer_counts.forget(service)
    if not raw:
        return
    try:
        token = json.loads(raw).get("refresh_token", "")
    except ValueError:
        return
    try:
        from sprigcast.output.oauth_loopback import post_form

        if service == "tiktok":  # TikTok's revoke takes the client secret, so it goes through the helper
            from sprigcast.output import service_signin

            post_form(service_signin.helper_url(), {"service": "tiktok", "grant_type": "revoke", "token": token},
                      "SprigCast's sign-in helper")
        else:
            google = base_service(service) == "youtube"
            url = ("https://oauth2.googleapis.com/revoke" if google
                   else f"https://id.kick.com/oauth/revoke?{urllib.parse.urlencode({'token': token})}")
            post_form(url, {"token": token} if google else {}, LABELS[service])
    except Exception:  # noqa: BLE001
        pass
    log.info("stream details: %s signed out", service)


def _tokens(service: str) -> dict:
    raw = get_key(TOKEN_REF[service])
    if not raw:
        _remember(service, "")
        raise NeedsSignIn(tr("Sign in to {label} to change your stream details.", label=LABELS[service]))
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise NeedsSignIn(tr("Sign in to {label} again.", label=LABELS[service])) from exc


def _refresh(service: str, old: dict) -> dict:
    from sprigcast.output import service_signin
    from sprigcast.output.oauth_loopback import HELPER_TIMEOUT, SignInError, post_form

    with _refresh_lock:
        latest = _tokens(service)
        if latest.get("access_token") != old.get("access_token") and time.time() < float(latest.get("expires_at", 0)):
            return latest  # another refresh finished while this one waited
        try:
            reply = post_form(service_signin.helper_url(), {"service": base_service(service), "grant_type": "refresh_token",
                                                             "refresh_token": latest.get("refresh_token", "")},
                              "SprigCast's sign-in helper", timeout=HELPER_TIMEOUT, tries=2)
        except SignInError as exc:
            raise DetailsError(str(exc)) from exc
        if "error" in reply or not reply.get("access_token"):
            status = reply.get("status")
            log.info("stream details: %s refresh refused (%s)", service, status)
            if status in (400, 401):  # the sign-in ran out or was taken back: sign in again
                set_key(TOKEN_REF[service], "")
                _remember(service, "")
                raise NeedsSignIn(tr("Your {label} sign-in ran out. Sign in again.", label=LABELS[service]))
            raise DetailsError(tr("Couldn't renew the {label} sign-in right now. Try again in a minute.", label=LABELS[service]))
        reply.setdefault("refresh_token", latest.get("refresh_token", ""))  # Google keeps the same one
        if not reply.get("scope"):
            reply["scope"] = latest.get("scope", "")
        save_tokens(service, reply, latest.get("account", ""), renewed=True)
        return _tokens(service)


def refresh_with_identity(service: str) -> dict:
    """Renew the kept sign-in asking the helper for an account identity note too (identity=1: TikTok's only way).
    The renewed sign-in is kept; returns {"identity", "identity_expires_in", "place", "name"} or {"error"}."""
    from sprigcast.output import service_signin
    from sprigcast.output.oauth_loopback import HELPER_TIMEOUT, SignInError, post_form

    with _refresh_lock:
        latest = _tokens(service)
        try:
            reply = post_form(service_signin.helper_url(), {"service": base_service(service), "grant_type": "refresh_token",
                                                             "refresh_token": latest.get("refresh_token", ""),
                                                             "identity": "1"},
                              "SprigCast's sign-in helper", timeout=HELPER_TIMEOUT, tries=2)
        except SignInError as exc:
            raise DetailsError(str(exc)) from exc
        if "error" in reply or not reply.get("access_token"):
            if reply.get("status") in (400, 401):
                set_key(TOKEN_REF[service], "")
                _remember(service, "")
                raise NeedsSignIn(tr("Your {label} sign-in ran out. Sign in again.", label=LABELS[service]))
            raise DetailsError(tr("Couldn't renew the {label} sign-in right now. Try again in a minute.", label=LABELS[service]))
        note = {k: reply.pop(k) for k in ("identity", "identity_expires_in", "place", "name") if k in reply}
        reply.setdefault("refresh_token", latest.get("refresh_token", ""))
        if not reply.get("scope"):
            reply["scope"] = latest.get("scope", "")
        save_tokens(service, reply, latest.get("account", ""), renewed=True)
    return note or {"error": "no_identity"}


def _access(service: str) -> dict:
    tokens = _tokens(service)
    if time.time() >= float(tokens.get("expires_at", 0)):
        tokens = _refresh(service, tokens)
    return tokens


def allowed(service: str, scope: str) -> bool:
    """Did the kept sign-in allow `scope`? Reads the credential store: use a worker."""
    try:
        return scope in str(_tokens(service).get("scope") or "").split()
    except DetailsError:
        return False


def access_token(service: str) -> str:
    """A working access token for the signed-in account (renewed if it ran out). Worker thread."""
    return str(_access(service)["access_token"])


# Web calls ---------------------------------------------------------------------------------------------


def _reason(raw: bytes) -> str:
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    error = body.get("error")
    if isinstance(error, dict):  # Google: {"error": {"message", "errors": [{"reason"}]}}
        reasons = [e.get("reason", "") for e in error.get("errors") or [] if isinstance(e, dict)]
        return " ".join(filter(None, [str(error.get("message", "")), *reasons]))
    said = str(body.get("message") or body.get("error_description") or error or "")
    # Kick puts what was wrong beside a bare "Bad Request": {"message", "errors": {field: [why]}} or "data"
    # (build 17: every timed message refused with only "Bad Request" in the log)
    details = []
    for key in ("errors", "data", "details"):
        extra = body.get(key)
        if isinstance(extra, dict):
            details += [f"{k}: {' '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in extra.items()
                        if not isinstance(v, dict)]
        elif isinstance(extra, list):
            details += [str(e.get("message") or e) if isinstance(e, dict) else str(e) for e in extra]
        elif isinstance(extra, str) and extra:
            details.append(extra)
    return " ".join(filter(None, [said, "(" + "; ".join(details)[:300] + ")" if details else ""]))


def _call(method: str, url: str, token: str, body: dict | None = None, *, headers: dict | None = None,
          data: bytes | None = None, who: str = "") -> dict:
    """One API call. 401 raises PermissionError (refresh and try again); other trouble DetailsError."""
    from sprigcast.output.oauth_loopback import HEADERS

    head = {"Authorization": f"Bearer {token}", "Accept": "application/json", **HEADERS, **(headers or {})}
    if body is not None:
        data = json.dumps(body).encode()
        head["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=head)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read()
            return json.loads(raw) if raw and raw.strip()[:1] in (b"{", b"[") else {}
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise PermissionError("token rejected") from exc
        reason = _reason(exc.read() or b"")
        log.info("stream details: %s answered %d to %s %s: %s", who, exc.code, method,
                 url.split("?")[0], reason[:400])
        raise _worded(who, exc.code, reason) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise DetailsError(f"Couldn't reach {who}. Check your internet and try again.") from exc


def _worded(who: str, code: int, reason: str) -> DetailsError:
    low = reason.lower()
    if "thumbnail" in low and ("permission" in low or "forbidden" in low or code == 403):
        return DetailsError("YouTube only takes custom thumbnails from verified channels (youtube.com/verify).")
    if "livestreamingnotenabled" in low or "not enabled for live streaming" in low:
        return DetailsError("Live streaming isn't on for this YouTube channel yet (youtube.com/features).")
    if "scheduledstarttime" in low:
        return StartLocked("YouTube wouldn't take the stream's start time.")
    if "livechatended" in low.replace(" ", "") or "no longer live" in low:
        # (Mike SC-QEEB52) YouTube switched off mid-stream: its chat ended, which isn't a sign-in problem
        return ChatEnded("That YouTube stream has ended, so its chat is closed.")
    if "quotaexceeded" in low.replace(" ", ""):
        return DetailsError("YouTube's daily limit for SprigCast is used up. Try again tomorrow.")
    if code == 403:
        return NeedsSignIn(tr("{who} said no. Sign in again and allow every permission it asks for.", who=who))
    if code == 429:
        return DetailsError(f"{who} asked SprigCast to slow down. Try again in a minute.")
    text = reason.strip().rstrip(".")
    return DetailsError(f"{who} said {code}" + (f": {text}." if text else "."))


def _with_token(service: str, call):
    """Run call(token) and, when the token was turned away, once more with a fresh one."""
    tokens = _access(service)
    try:
        return call(tokens["access_token"])
    except PermissionError:
        tokens = _refresh(service, tokens)
        try:
            return call(tokens["access_token"])
        except PermissionError as exc:
            raise NeedsSignIn(tr("Sign in to {label} again.", label=LABELS[service])) from exc


# Twitch ------------------------------------------------------------------------------------------------


def _twitch(call):
    """call(token, client_id, user_id) with the connected Twitch account, refreshing once when needed."""
    from sprigcast.output import twitch_auth

    cid = twitch_auth.client_id()
    tokens = twitch_auth._load()
    if not tokens:
        raise NeedsSignIn(tr("Sign in to {label} to change your stream details.", label="Twitch"))
    if TWITCH_SCOPE not in (tokens.get("scope") or []):
        raise NeedsSignIn("Sign in to Twitch again once (Settings › Going Live › Destinations), so SprigCast may change your stream details.")
    try:
        if time.time() >= float(tokens.get("expires_at", 0)):
            tokens = twitch_auth._refresh(tokens, cid)
        try:
            return call(tokens["access_token"], cid, tokens["user_id"])
        except PermissionError:
            tokens = twitch_auth._refresh(tokens, cid)
            return call(tokens["access_token"], cid, tokens["user_id"])
    except twitch_auth.TwitchAuthError as exc:
        raise NeedsSignIn(str(exc)) from exc
    except PermissionError as exc:
        raise NeedsSignIn("Sign in to Twitch again in Settings › Going Live › Destinations.") from exc


def _helix(method: str, path: str, token: str, cid: str, body: dict | None = None) -> dict:
    from sprigcast.output.twitch_auth import HELIX

    return _call(method, f"{HELIX}{path}", token, body, headers={"Client-Id": cid}, who="Twitch")


def clean_tags(text: str | list[str]) -> list[str]:
    """Twitch's tags from what was typed: split on commas or spaces, no #, no doubles, at most 10."""
    parts = text if isinstance(text, list) else text.replace(",", " ").split()
    tags: list[str] = []
    for part in parts:
        tag = "".join(ch for ch in str(part).strip().lstrip("#") if ch.isalnum())
        if tag and tag.lower() not in (t.lower() for t in tags):
            tags.append(tag)
    return tags


YOUTUBE_TAGS_MAX = 500  # letters for all tags together, as YouTube counts them


def split_tags(text: str | list[str]) -> list[str]:
    """YouTube's and Kick's tags from what was typed: split on commas (a tag may have spaces), no #, no doubles."""
    parts = text if isinstance(text, list) else text.split(",")
    tags: list[str] = []
    for part in parts:
        tag = " ".join(str(part).replace("#", " ").split())
        if tag and tag.lower() not in (t.lower() for t in tags):
            tags.append(tag)
    return tags


def youtube_tag_problem(tags: list[str]) -> str | None:
    size = sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)
    return f"YouTube takes {YOUTUBE_TAGS_MAX} letters of tags at most." if size > YOUTUBE_TAGS_MAX else None


def kick_tag_problem(tags: list[str]) -> str | None:
    return f"Kick takes at most {KICK_TAGS_MAX} tags." if len(tags) > KICK_TAGS_MAX else None


def tag_problem(tags: list[str]) -> str | None:
    if len(tags) > TWITCH_TAGS_MAX:
        return f"Twitch takes at most {TWITCH_TAGS_MAX} tags."
    long = next((t for t in tags if len(t) > TWITCH_TAG_LEN), None)
    if long:
        return f"Twitch tags are at most {TWITCH_TAG_LEN} letters ({long[:12]}… is longer)."
    return None


# The languages a Twitch stream can be in, by code, each as its own speakers write it (Twitch's language filter).
TWITCH_LANGUAGES = {
    "en": "English", "id": "Bahasa Indonesia", "ms": "Bahasa Melayu", "ca": "Català", "cs": "Čeština", "da": "Dansk",
    "de": "Deutsch", "es": "Español", "fr": "Français", "it": "Italiano", "hu": "Magyar", "nl": "Nederlands",
    "no": "Norsk", "pl": "Polski", "pt": "Português", "ro": "Română", "sk": "Slovenčina", "fi": "Suomi",
    "sv": "Svenska", "tl": "Tagalog", "vi": "Tiếng Việt", "tr": "Türkçe", "el": "Ελληνικά", "bg": "Български",
    "ru": "Русский", "uk": "Українська", "ar": "العربية", "hi": "हिन्दी", "th": "ภาษาไทย", "zh": "中文",
    "zh-hk": "粵語", "ja": "日本語", "ko": "한국어", "asl": "American Sign Language", "other": "Other",
}


def _twitch_load() -> Details:
    def call(token, cid, user_id):
        data = (_helix("GET", f"/channels?broadcaster_id={user_id}", token, cid).get("data") or [{}])[0]
        return Details(title=data.get("title", ""), category=data.get("game_name", ""),
                       category_id=str(data.get("game_id") or ""), tags=list(data.get("tags") or []),
                       language=data.get("broadcaster_language") or "",
                       old_language=data.get("broadcaster_language") or "")

    return _twitch(call)


def _twitch_save(details: Details) -> None:
    tags = clean_tags(details.tags)
    problem = tag_problem(tags)
    if problem:
        raise DetailsError(problem)
    body = {"title": details.title.strip()[:TITLE_MAX["twitch"]], "tags": tags}
    if details.category_id:
        body["game_id"] = details.category_id
    elif not details.category.strip():
        body["game_id"] = "0"  # no category
    if details.language and details.language != details.old_language:
        body["broadcaster_language"] = details.language

    def call(token, cid, user_id):
        _helix("PATCH", f"/channels?broadcaster_id={user_id}", token, cid, body)

    _twitch(call)


MARKER_MAX = 140  # Twitch's longest marker description


def twitch_marker(description: str) -> int | None:
    """A stream marker on the live Twitch stream now (POST helix/streams/markers, channel:manage:broadcast, which
    Stream details already asks for). Returns the marker's place in the stream (seconds), if Twitch says.
    Raises NeedsSignIn or DetailsError (not live: Twitch answers 404)."""
    def call(token, cid, user_id):
        body = {"user_id": user_id, "description": (description or "").strip()[:MARKER_MAX]}
        data = (_helix("POST", "/streams/markers", token, cid, body).get("data") or [{}])[0]
        return data.get("position_seconds")

    return _twitch(call)


def _twitch_search(text: str) -> list[tuple[str, str]]:
    query = urllib.parse.quote(text.strip())

    def call(token, cid, _user_id):
        found = _helix("GET", f"/search/categories?query={query}&first=12", token, cid).get("data") or []
        return [(str(c["id"]), c["name"]) for c in found if c.get("id") and c.get("name")]

    return _twitch(call)


# YouTube -----------------------------------------------------------------------------------------------


# What this SprigCast took from YouTube's shared daily limit since it opened (Dew 12-29: the limit ran out 24 minutes
# before a stream ended and the log couldn't say how much that PC had used). Costs from Google's quota table: a read
# 1, a write 50, a search 100, a chat stream 5. Said in the log at every 500 and when the limit runs out.
YOUTUBE_LOG_EVERY = 500
_youtube_lock = threading.Lock()
_youtube_spent: dict[str, int] = {}


def youtube_cost(method: str, path: str) -> int:
    if path.startswith("search"):
        return 100
    return 1 if method == "GET" else 50


def youtube_spent(units: int, what: str) -> None:
    """Count units of the shared YouTube limit (any thread)."""
    with _youtube_lock:
        before = sum(_youtube_spent.values())
        _youtube_spent[what] = _youtube_spent.get(what, 0) + units
        after = before + units
    if after // YOUTUBE_LOG_EVERY > before // YOUTUBE_LOG_EVERY:
        log.info("youtube: about %d units of the daily limit used since SprigCast opened (%s)", after,
                 youtube_spent_words())


def youtube_spent_words() -> str:
    with _youtube_lock:
        parts = sorted(_youtube_spent.items(), key=lambda kv: -kv[1])
    return ", ".join(f"{what} {units}" for what, units in parts) or "none"


def youtube_spent_total() -> int:
    with _youtube_lock:
        return sum(_youtube_spent.values())


def _yt(token: str, method: str, path: str, body: dict | None = None) -> dict:
    youtube_spent(youtube_cost(method, path), path.split("?", 1)[0])
    return _call(method, f"{YOUTUBE_API}/{path}", token, body, who="YouTube")


# Your newest YouTube subscribers are read by two things: the Activity tab (chat/follows.py) and subscriber alerts
# (output/youtube_subscribers.py). Each read costs 1 unit of the YouTube limit that every SprigCast shares (10,000 a
# day), and two readers on their own timers used ~1,680 a day for a stream running all day (it ran out at 1:56 AM
# CT, 2026-12-28). They share one answer now: a read younger than SUBSCRIBERS_SHARED_S is handed to the other one.
SUBSCRIBERS_SHARED_S = 110.0  # under both readers' 120 s: each finds the other's read, never a stale one twice
_subscribers_lock = threading.Lock()
_subscribers_read: tuple[float, list[dict]] | None = None  # (monotonic time, items), from the last good read


def youtube_recent_subscribers() -> list[dict]:
    """Your newest YouTube subscribers (only those who keep subscriptions public), newest first. Worker thread.
    A read from the last SUBSCRIBERS_SHARED_S is reused; a failed read is never kept (the next asks again)."""
    global _subscribers_read
    with _subscribers_lock:  # a second reader waits for the first one's answer instead of asking too
        now = time.monotonic()
        if _subscribers_read is not None and now - _subscribers_read[0] < SUBSCRIBERS_SHARED_S:
            return list(_subscribers_read[1])
        reply = _with_token("youtube", lambda token: _yt(
            token, "GET", "subscriptions?part=subscriberSnippet&myRecentSubscribers=true&maxResults=50"))
        items = [i for i in reply.get("items") or [] if isinstance(i, dict)]
        _subscribers_read = (time.monotonic(), items)
        return list(items)


def _youtube_streams_for_keys(token: str, *keys: str | None) -> list[dict | None]:
    """The channel's YouTube stream (id, snippet.title) for each key, None where a key isn't one of the channel's."""
    if not any(keys):
        return [None for _ in keys]
    streams = _yt(token, "GET", "liveStreams?part=id,cdn,snippet&mine=true&maxResults=50").get("items") or []
    return [next((s for s in streams if key and
                  ((s.get("cdn") or {}).get("ingestionInfo") or {}).get("streamName") == key), None) for key in keys]


def _youtube_broadcast(token: str, stream_id: str | None = None) -> dict | None:
    """The stream that's live now, else the soonest one waiting, else None. With a stream id (horizontal and
    vertical each go to YouTube on their own key), only the ones that key goes to."""
    part = "id,snippet,status,contentDetails"

    def mine(items: list) -> list:
        if not stream_id:
            return items
        return [b for b in items if (b.get("contentDetails") or {}).get("boundStreamId") == stream_id]

    live = _yt(token, "GET", f"liveBroadcasts?part={part}&broadcastStatus=active&broadcastType=all&maxResults=25")
    items = mine(live.get("items") or [])
    if items:
        return items[0]
    waiting = mine(_yt(token, "GET", f"liveBroadcasts?part={part}&broadcastStatus=upcoming&broadcastType=all"
                                     "&maxResults=50").get("items") or [])
    waiting.sort(key=lambda b: (b.get("snippet") or {}).get("scheduledStartTime") or "9999")
    return waiting[0] if waiting else None


def youtube_is_live(details: Details) -> bool:
    """YouTube shows this stream live now (its broadcast started), not only waiting."""
    status = ((details.waiting_setup or {}).get("status") or {}).get("lifeCycleStatus")
    return bool(details.broadcast_id) and status in ("live", "liveStarting")


def _youtube_last(token: str) -> dict | None:
    """Your most recent finished stream, or None."""
    try:
        done = _yt(token, "GET", "liveBroadcasts?part=id,snippet,status&broadcastStatus=completed"
                                 "&broadcastType=all&maxResults=10").get("items") or []
    except DetailsError:
        return None
    done.sort(key=lambda b: (b.get("snippet") or {}).get("actualEndTime")
              or (b.get("snippet") or {}).get("scheduledStartTime") or "", reverse=True)
    return done[0] if done else None


def _youtube_load(stream_key: str | None = None, vertical_key: str | None = None) -> Details:
    def call(token):
        main, vertical = _youtube_streams_for_keys(token, stream_key, vertical_key)
        vertical_name = ((vertical or {}).get("snippet") or {}).get("title", "") if vertical_key else ""
        if vertical_key and not vertical_name:
            vertical_name = "your vertical key"
        found = _youtube_broadcast(token, (main or {}).get("id"))
        from_last = False
        if found is None:
            # A reusable key with nothing scheduled: YouTube makes the stream when you go live and the API can't
            # read its settings ahead. Start from your last stream's details; Save sets up the next one with them.
            found = _youtube_last(token)
            from_last = True
        chosen = chosen_privacy()
        # what YouTube says of it (Dew 01-01: a waiting stream was gone 2 minutes later, nothing live)
        log.info("stream details: youtube's stream is %s", "none (nothing waiting or finished)" if found is None else
                 "none waiting, your last one's details" if from_last else
                 str((found.get("status") or {}).get("lifeCycleStatus") or "of unknown state"))
        if found is None:
            return Details(privacy=chosen, vertical_key_name=vertical_name, latency=chosen_latency())
        snippet, status = found.get("snippet") or {}, found.get("status") or {}
        try:  # the category sits on the stream's video
            video = (_yt(token, "GET", f"videos?part=snippet&id={found.get('id', '')}").get("items") or [{}])[0]
        except DetailsError:
            video = {}
        thumbs = snippet.get("thumbnails") or {}
        thumb = next((thumbs[k].get("url", "") for k in ("medium", "high", "default") if k in thumbs), "")
        there = status.get("privacyStatus") or chosen
        # Your choice, not your last stream's. A stream already waiting that YouTube has otherwise (it copies your
        # last one) shows your choice too, with a note: Save sets it.
        return Details(title=snippet.get("title", ""), description=snippet.get("description", ""),
                       privacy=chosen,
                       youtube_privacy="" if from_last or there == chosen else there,
                       broadcast_id="" if from_last else found.get("id", ""),
                       starts="" if from_last else snippet.get("scheduledStartTime", ""),
                       thumbnail="" if from_last else thumb, from_last=from_last,
                       video_category=str((video.get("snippet") or {}).get("categoryId") or ""),
                       tags=list((video.get("snippet") or {}).get("tags") or []),
                       old_tags=list((video.get("snippet") or {}).get("tags") or []),
                       vertical_key_name=vertical_name, latency=chosen_latency(),
                       waiting_setup={} if from_last else {"contentDetails": found.get("contentDetails") or {},
                                                           "status": status})

    return _with_token("youtube", call)


def _youtube_stream_id(token: str, stream_key: str | None) -> str:
    """The YouTube stream that SprigCast's key belongs to, else the first reusable one."""
    streams = _yt(token, "GET", "liveStreams?part=id,cdn,contentDetails&mine=true&maxResults=50").get("items") or []
    if stream_key:
        same = next((s for s in streams
                     if ((s.get("cdn") or {}).get("ingestionInfo") or {}).get("streamName") == stream_key), None)
        if same:
            return same["id"]
    usable = [s for s in streams if (s.get("contentDetails") or {}).get("isReusable", True)]
    if not usable:
        raise DetailsError("Your YouTube channel has no stream key yet. Add YouTube under Destinations and "
                           "sign in there first.")
    return usable[0]["id"]


def _soon() -> str:
    return (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _youtube_set_latency(token: str, broadcast_id: str, latency: str, found: dict) -> None:
    """A waiting stream gets your latency (YouTube only takes it before the stream starts). An update of
    contentDetails replaces all of it, so the stream's own other settings (as read: found) go back as they were."""
    details = dict(found.get("contentDetails") or {})
    if not details or details.get("latencyPreference") == latency:
        return  # gone, or already so: no call spent
    if (found.get("status") or {}).get("lifeCycleStatus") not in ("created", "ready", "testing"):
        log.info("stream details: youtube keeps this stream's latency (it has started)")
        return
    keep = ("enableAutoStart", "enableAutoStop", "enableDvr", "enableEmbed", "recordFromStart", "enableClosedCaptions",
            "closedCaptionsType", "projection", "monitorStream", "enableContentEncryption")
    body = {k: details[k] for k in keep if k in details}
    if latency == "ultraLow":  # YouTube refuses Ultra low with captions on
        body["enableClosedCaptions"] = False
        body.pop("closedCaptionsType", None)
    body["latencyPreference"] = latency
    try:
        _yt(token, "PUT", "liveBroadcasts?part=contentDetails", {"id": broadcast_id, "contentDetails": body})
        log.info("stream details: youtube stream set to %s", LATENCY_NAMES[latency])
    except DetailsError as exc:  # the rest is saved; the latency stays as YouTube has it
        log.info("stream details: youtube latency not changed: %s", exc)


def _youtube_save(details: Details, thumbnail: bytes | None, stream_key: str | None) -> None:
    """Save, then the thumbnail. Fills in broadcast_id (made when there was none) and note."""
    title = details.title.strip()[:TITLE_MAX["youtube"]]
    if not title:
        raise DetailsError("YouTube needs a title.")
    privacy = details.privacy if details.privacy in PRIVACY else "public"
    remember_privacy(privacy)  # the next stream starts from it
    latency = details.latency if details.latency in LATENCY else chosen_latency()
    remember_latency(latency)
    snippet = {"title": title, "description": details.description[:DESCRIPTION_MAX],
               "scheduledStartTime": details.starts or _soon()}

    def call(token):
        broadcast_id = details.broadcast_id
        if broadcast_id:
            # The start goes back exactly as YouTube sent it (an update has to carry it). Once a broadcast is
            # live, or its start has passed, YouTube refuses any start at all: then send none.
            sent = dict(snippet) if details.starts else {k: v for k, v in snippet.items() if k != "scheduledStartTime"}
            try:
                _yt(token, "PUT", "liveBroadcasts?part=snippet,status",
                    {"id": broadcast_id, "snippet": sent, "status": {"privacyStatus": privacy}})
            except StartLocked:
                if "scheduledStartTime" not in sent:
                    raise
                log.info("stream details: youtube keeps this stream's start, saving without it")
                sent = {k: v for k, v in sent.items() if k != "scheduledStartTime"}
                _yt(token, "PUT", "liveBroadcasts?part=snippet,status",
                    {"id": broadcast_id, "snippet": sent, "status": {"privacyStatus": privacy}})
        else:
            stream_id = _youtube_stream_id(token, stream_key)
            made = _yt(token, "POST", "liveBroadcasts?part=snippet,status,contentDetails",
                       {"snippet": snippet, "status": {"privacyStatus": privacy},
                        "contentDetails": {"enableAutoStart": True, "enableAutoStop": True,
                                           "latencyPreference": latency}})
            broadcast_id = details.broadcast_id = made["id"]
            details.starts = (made.get("snippet") or {}).get("scheduledStartTime") or snippet["scheduledStartTime"]
            _yt(token, "POST", f"liveBroadcasts/bind?id={broadcast_id}&part=id&streamId={stream_id}")
            log.info("stream details: youtube made a stream waiting on the SprigCast key (%s)", LATENCY_NAMES[latency])
            return
        if details.waiting_setup:
            _youtube_set_latency(token, broadcast_id, latency, details.waiting_setup)

    _with_token("youtube", call)
    missed = []
    tags = split_tags(details.tags)
    if details.video_category in YOUTUBE_CATEGORIES or tags or details.old_tags:
        def video_part(token):
            video = (_yt(token, "GET", f"videos?part=snippet&id={details.broadcast_id}").get("items") or [{}])[0]
            old = video.get("snippet") or {}
            category = details.video_category if details.video_category in YOUTUBE_CATEGORIES \
                else str(old.get("categoryId") or "20")
            if str(old.get("categoryId") or "") == category and list(old.get("tags") or []) == tags:
                return  # already there: no call spent
            keep = {k: old[k] for k in ("defaultLanguage", "defaultAudioLanguage") if old.get(k)}
            _yt(token, "PUT", "videos?part=snippet", {"id": details.broadcast_id, "snippet": {
                **keep, "title": title, "description": snippet["description"], "categoryId": category,
                "tags": tags}})

        try:
            _with_token("youtube", video_part)
            details.tags = details.old_tags = tags
        except DetailsError as exc:
            log.info("stream details: youtube category and tags not saved: %s", exc)
            missed.append(("category or tags", ""))
    if thumbnail:
        def upload(token):
            _call("POST", f"{YOUTUBE_UPLOAD}/thumbnails/set?videoId={details.broadcast_id}", token, data=thumbnail,
                  headers={"Content-Type": "image/jpeg"}, who="YouTube")

        try:
            _with_token("youtube", upload)
        except DetailsError as exc:  # the rest is saved: say what didn't go
            missed.append(("thumbnail", str(exc)))
    if missed:
        names = {name for name, _ in missed}  # whole lines, so Spanish and French find them (Bramble 01-01)
        line = tr("Saved, but not the category, tags or thumbnail.") if len(names) > 1 else \
            tr("Saved, but not the thumbnail.") if names == {"thumbnail"} else tr("Saved, but not the category or tags.")
        details.note = " ".join([line, *(why for _, why in missed if why)])


def thumbnail_bytes(path: str) -> bytes:
    """A picture as a JPEG YouTube takes: 16:9 at most 1280×720, under 2 MB. QImage works off the UI thread."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage

    image = QImage(path)
    if image.isNull():
        raise DetailsError("That picture couldn't be opened.")
    if image.width() > 1280 or image.height() > 720:
        image = image.scaled(1280, 720, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    for quality in (90, 80, 70, 55):
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.convertToFormat(QImage.Format.Format_RGB888).save(buffer, "JPG", quality)
        buffer.close()
        if data.size() <= THUMB_MAX_BYTES:
            return bytes(data.data())
    raise DetailsError("That picture is too big for a thumbnail (2 MB at most).")


# Kick --------------------------------------------------------------------------------------------------


KICK_FROM_LAST = {"all": "Kick didn't send your details, so these are what you last saved here.",
                  "title": "Kick didn't send your title, so it's the one you last saved here.",
                  "category": "Kick didn't send your category, so it's the one you last saved here."}
KICK_LAST_SETTING = "kick/details_last"  # QSettings: what SprigCast last saved to Kick (title etc.). Not secret.


def _kick_named(channel: dict) -> str:
    """The channel's category name; Kick sends an empty category (no name) while you're offline."""
    category = channel.get("category")
    return str(category.get("name") or "") if isinstance(category, dict) else ""


def _kick_channel(token: str) -> dict:
    """The signed-in channel. Kick answers for "you" with no query; the channel name (slug) is the fallback."""
    channels = _call("GET", f"{KICK_API}/channels", token, who="Kick").get("data") or []
    if not channels and account("kick"):
        slug = urllib.parse.quote(account("kick"))
        channels = _call("GET", f"{KICK_API}/channels?slug={slug}", token, who="Kick").get("data") or []
    channel = channels[0] if channels and isinstance(channels[0], dict) else {}
    slug = channel.get("slug")
    if slug and not (channel.get("stream_title") or _kick_named(channel)):  # asked by name, Kick may say more
        named = _call("GET", f"{KICK_API}/channels?slug={urllib.parse.quote(str(slug))}", token,
                      who="Kick").get("data") or []
        if named and isinstance(named[0], dict) and (named[0].get("stream_title") or _kick_named(named[0])):
            channel = named[0]
    stream = channel.get("stream") if isinstance(channel.get("stream"), dict) else {}
    # What came back, never the values (the stream part carries the stream key).
    category = channel.get("category") if isinstance(channel.get("category"), dict) else {}
    log.info("stream details: kick sent %d channel(s), fields %s, stream fields %s, category fields %s; title %s, "
             "category %s, tags %d, live %s", len(channels), sorted(channel), sorted(stream), sorted(category),
             "set" if channel.get("stream_title") else "empty", "named" if category.get("name") else "empty",
             len(stream.get("custom_tags") or channel.get("custom_tags") or []), bool(stream.get("is_live")))
    return channel


def _kick_last() -> Details | None:
    try:
        from PySide6.QtCore import QSettings

        raw = QSettings().value(KICK_LAST_SETTING, "") or ""
        last = json.loads(raw) if raw else None
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(last, dict) or last.get("account") != account("kick"):
        return None
    tags = [str(t) for t in last.get("tags") or [] if t]
    return Details(title=str(last.get("title") or ""), category=str(last.get("category") or ""),
                   category_id=str(last.get("category_id") or ""), tags=tags, old_tags=list(tags), from_last=True,
                   note=KICK_FROM_LAST["all"])


def _kick_keep(details: Details) -> None:
    try:
        from PySide6.QtCore import QSettings

        QSettings().setValue(KICK_LAST_SETTING, json.dumps({
            "account": account("kick"), "title": details.title.strip(), "category": details.category,
            "category_id": details.category_id, "tags": list(details.tags)}))
    except Exception:  # noqa: BLE001
        pass


def _kick_load() -> Details:
    def call(token):
        channel = _kick_channel(token)
        category = channel.get("category") if isinstance(channel.get("category"), dict) else {}
        stream = channel.get("stream") if isinstance(channel.get("stream"), dict) else {}
        tags = stream.get("custom_tags") or channel.get("custom_tags") or []
        tags = [str(t) for t in tags if t] if isinstance(tags, list) else []
        details = Details(title=channel.get("stream_title", "") or "", category=category.get("name", "") or "",
                          category_id=str(category.get("id") or ""), tags=tags, old_tags=list(tags))
        if not details.category:
            details.category_id = ""  # an id with no name is Kick's offline placeholder
        if not (details.title and details.category):  # offline, Kick leaves these out: fill from the last save
            last = _kick_last()
            if not details.title and not details.tags:
                details.unread = True  # Kick sends no tags offline either, so an empty box clears them
            filled = [name for name, missing in (("title", not details.title and last and last.title),
                                                 ("category", not details.category and last and last.category),
                                                 ("tags", not details.tags and last and last.tags)) if missing]
            log.info("stream details: kick left out the %s%s", " and ".join(
                n for n, empty in (("title", not details.title), ("category", not details.category)) if empty),
                f" (filled from your last save: {', '.join(filled)})" if filled else " (nothing saved here to fill in)")
            if last and filled:
                details.title = details.title or last.title
                if not details.category:
                    details.category, details.category_id = last.category, last.category_id
                if not details.tags:
                    details.tags, details.old_tags = list(last.tags), list(last.tags)
                # says only what Kick left out (Dew, build 18: "didn't send your details" while the title had come)
                details.from_last = True
                details.note = (KICK_FROM_LAST["title"] if filled == ["title"] else
                                KICK_FROM_LAST["category"] if filled == ["category"] else KICK_FROM_LAST["all"])
        return details

    return _with_token("kick", call)


def _kick_save(details: Details) -> None:
    body: dict = {"stream_title": details.title.strip()[:TITLE_MAX["kick"]]}
    if details.category_id:
        body["category_id"] = int(details.category_id)
    tags = split_tags(details.tags)
    # never sent when there were none and none were typed, nor when an app changed only the title or category
    # (Alder 01-01: an unread answer sent [] and would have cleared tags set on Kick's own site)
    if not details.keep_tags and (tags or details.old_tags or details.unread):
        body["custom_tags"] = tags

    def call(token):
        _call("PATCH", f"{KICK_API}/channels", token, body, who="Kick")
        if not body.get("custom_tags"):
            return None
        # Kick may keep fewer tags than it was sent without saying so (its rules aren't in its API docs): read back
        try:
            channel = _kick_channel(token)
        except DetailsError:
            return None
        stream = channel.get("stream") if isinstance(channel.get("stream"), dict) else {}
        kept = stream.get("custom_tags") or channel.get("custom_tags")
        return [str(t) for t in kept if t] if isinstance(kept, list) else None  # None: Kick said nothing

    kept = _with_token("kick", call)
    details.note = ""
    if kept is not None and kept:
        lost = [t for t in tags if t.lower() not in {k.lower() for k in kept}]
        if lost:
            log.info("stream details: Kick kept %d of the %d tags sent", len(kept), len(tags))
            named = ", ".join(f"'{t}'" for t in lost[:3])
            if len(lost) > 3:
                named = tr("{tags} and {n} more", tags=named, n=len(lost) - 3)
            details.note = tr("Saved, but Kick didn't keep {tags}.", tags=named)  # whole lines, so they translate
        tags = kept
    details.tags = details.old_tags = tags
    _kick_keep(details)


def _kick_search(text: str) -> list[tuple[str, str]]:
    query = urllib.parse.quote(text.strip())

    def call(token):
        try:
            found = _call("GET", f"{KICK_API}/categories?q={query}", token, who="Kick").get("data") or []
        except DetailsError:  # the first search was retired: the newer one
            found = _call("GET", f"{KICK_API_V2}/categories?name={query}&limit=12", token, who="Kick")
            found = found.get("data") or []
        if isinstance(found, dict):
            found = found.get("categories") or found.get("data") or []
        return [(str(c["id"]), c["name"]) for c in found if isinstance(c, dict) and c.get("id") and c.get("name")]

    return _with_token("kick", call)[:12]


# What the pop-up calls (on a worker) -------------------------------------------------------------------


def load(service: str, stream_key_ref: str | None = None, vertical_key_ref: str | None = None) -> Details:
    """YouTube: stream_key_ref is the horizontal destination's key (the stream it goes to is the one edited);
    vertical_key_ref the vertical destination's, which joins that stream through YouTube's Dual stream."""
    log.info("stream details: reading %s", service)
    if service == "youtube":
        return _youtube_load(get_key(stream_key_ref) if stream_key_ref else None,
                             get_key(vertical_key_ref) if vertical_key_ref else None)
    return {"twitch": _twitch_load, "kick": _kick_load}[service]()


def save(service: str, details: Details, thumbnail_path: str = "", stream_key_ref: str | None = None) -> Details:
    """Send the details to the platform. Returns them as saved (YouTube: with the stream it made)."""
    log.info("stream details: saving %s", service)
    if service == "twitch":
        _twitch_save(details)
    elif service == "kick":
        _kick_save(details)
    else:
        picture = thumbnail_bytes(thumbnail_path) if thumbnail_path else None
        key = get_key(stream_key_ref) if stream_key_ref and not details.broadcast_id else None
        details.note = ""
        _youtube_save(details, picture, key)
        details.youtube_privacy = ""  # YouTube has your choice now
    log.info("stream details: %s saved", service)
    return details


def search_categories(service: str, text: str) -> list[tuple[str, str]]:
    """(id, name) pairs matching what was typed."""
    if len(text.strip()) < 2:
        return []
    return {"twitch": _twitch_search, "kick": _kick_search}[service](text)
