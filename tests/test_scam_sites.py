"""Scam sites (chat/scam_sites.py): the daily phishing list, checked in memory, kept private and light."""

import hashlib
import io
import logging

import pytest

from sprigcast.chat import scam_sites

LIST = b"# Phishing.Database\nfree-nitro-gift.com\nwww.steamcommunlty.ru\n\n1.2.3.4\nsub.bad-login.net\n" \
       b"evil.twitch.tv\nyoutube.com\n"
SUM = hashlib.sha256(LIST).hexdigest()


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class Opener:
    def __init__(self, body=LIST, digest=SUM, fail=False):
        self.body, self.digest, self.fail, self.asked = body, digest, fail, []

    def __call__(self, url, timeout=0):
        self.asked.append(url)
        if self.fail:
            raise OSError("offline")
        if url == scam_sites.SUM_URL:
            return Response(f"{self.digest} *phishing-domains-ACTIVE.txt\n".encode())
        return Response(self.body)


@pytest.fixture(autouse=True)
def fresh(tmp_path):
    scam_sites.clear(paths=(None, None))
    scam_sites._BUSY[0] = False
    yield (tmp_path / "scam-sites.bin", tmp_path / "scam-sites.json")
    scam_sites.clear(paths=(None, None))


def test_nothing_matches_until_a_list_is_loaded():
    assert not scam_sites.has("free-nitro-gift.com")
    assert scam_sites.loaded() == 0


def test_a_listed_host_and_its_subdomains_match(fresh):
    assert scam_sites.refresh(now=1e6, opener=Opener(), paths=fresh)
    assert scam_sites.has("free-nitro-gift.com")
    assert scam_sites.has("gift.free-nitro-gift.com")
    assert scam_sites.has("www.steamcommunlty.ru") and scam_sites.has("steamcommunlty.ru")
    assert scam_sites.has("sub.bad-login.net")
    assert not scam_sites.has("bad-login.net")  # only the listed subdomain
    assert not scam_sites.has("example.com")
    assert scam_sites.loaded() == 5  # IP and comment skipped


def test_big_sites_are_never_called_scams(fresh):
    scam_sites.refresh(now=1e6, opener=Opener(), paths=fresh)
    assert not scam_sites.has("youtube.com")
    assert not scam_sites.has("evil.twitch.tv")


def test_the_list_is_saved_and_loaded_back_without_a_download(fresh):
    scam_sites.refresh(now=1e6, opener=Opener(), paths=fresh)
    scam_sites._HASHES = None
    opener = Opener(fail=True)
    assert not scam_sites.refresh(now=1e6 + 60, opener=opener, paths=fresh)
    assert opener.asked == []  # not due: read from disk only
    assert scam_sites.has("free-nitro-gift.com")


def test_same_checksum_fetches_nothing_more(fresh):
    scam_sites.refresh(now=1e6, opener=Opener(), paths=fresh)
    opener = Opener()
    scam_sites.refresh(now=1e6 + scam_sites.EVERY_S + 1, opener=opener, paths=fresh)
    assert opener.asked == [scam_sites.SUM_URL]


def test_an_unchanged_list_is_asked_about_once_a_day(fresh):
    """The 24/7 Mac asked the list's site again every minute, all day (0.7 test build 8, 2026-12-30)."""
    scam_sites.refresh(now=1e6, opener=Opener(), paths=fresh)
    later = 1e6 + scam_sites.EVERY_S + 1
    scam_sites.refresh(now=later, opener=Opener(), paths=fresh)
    ran = []
    assert not scam_sites.refresh_if_due(now=later + 60, run=lambda job, name="": ran.append(name))
    opener = Opener()
    scam_sites.refresh(now=later + 2 * scam_sites.RETRY_S, opener=opener, paths=fresh)  # read again from the disk
    assert ran == [] and opener.asked == []
    scam_sites.refresh(now=later + scam_sites.EVERY_S + 1, opener=opener, paths=fresh)
    assert opener.asked == [scam_sites.SUM_URL]


def test_a_list_that_does_not_match_its_checksum_is_thrown_away(fresh):
    scam_sites.refresh(now=1e6, opener=Opener(), paths=fresh)
    bad = Opener(body=LIST + b"twitch-login.example\n", digest="0" * 64)
    assert not scam_sites.refresh(now=1e6 + scam_sites.EVERY_S + 1, opener=bad, paths=fresh)
    assert scam_sites.loaded() == 5
    assert not scam_sites.has("twitch-login.example")


def test_offline_keeps_the_last_list_and_waits_an_hour(fresh):
    scam_sites.refresh(now=1e6, opener=Opener(), paths=fresh)
    later = 1e6 + scam_sites.EVERY_S + 1
    assert not scam_sites.refresh(now=later, opener=Opener(fail=True), paths=fresh)
    assert scam_sites.has("free-nitro-gift.com")
    opener = Opener()
    scam_sites.refresh(now=later + 60, opener=opener, paths=fresh)
    assert opener.asked == []


def test_refresh_if_due_starts_one_worker_at_a_time():
    started = []
    assert scam_sites.refresh_if_due(now=1e6, run=lambda job, name="": started.append(job))
    assert not scam_sites.refresh_if_due(now=1e6, run=lambda job, name="": started.append(job))  # still busy
    assert len(started) == 1


def test_refresh_if_due_is_quiet_when_fresh(fresh):
    scam_sites.refresh(now=1e6, opener=Opener(), paths=fresh)
    started = []
    assert not scam_sites.refresh_if_due(now=1e6 + 60, run=lambda job, name="": started.append(job))
    assert started == []


def test_clear_forgets_the_list_and_deletes_its_files(fresh):
    scam_sites.refresh(now=1e6, opener=Opener(), paths=fresh)
    assert fresh[0].exists() and fresh[1].exists()
    scam_sites.clear(paths=fresh)
    assert not fresh[0].exists() and not fresh[1].exists()
    assert not scam_sites.has("free-nitro-gift.com")


def test_a_huge_download_is_refused():
    with pytest.raises(ValueError):
        scam_sites.parse(iter([b"x" * (scam_sites.MAX_BYTES + 1)]))


def test_the_log_never_names_a_host(fresh, caplog):
    caplog.set_level(logging.INFO)
    scam_sites.refresh(now=1e6, opener=Opener(), paths=fresh)
    scam_sites.has("free-nitro-gift.com")
    assert "nitro" not in caplog.text


def test_a_big_list_is_sorted_in_pieces_and_stays_sorted_and_unique(monkeypatch):
    """Maple, build 17: one sort of 387,842 domains held the window 440 ms while live. Pieces then a merge give the
    same sorted, unique hashes."""
    monkeypatch.setattr(scam_sites, "PIECE", 7)
    lines = [f"site{n % 40}.example\n".encode() for n in range(100)]
    got = scam_sites.parse(iter(lines))
    assert list(got) == sorted({scam_sites._key(f"site{n}.example") for n in range(40)})
