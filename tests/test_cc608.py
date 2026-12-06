"""Closed captions inside the stream (output/cc608.py, writer.cpp sc_writer_captions)."""

from sprigcast.output import cc608


def test_bytes_carry_odd_parity_and_controls_go_twice():
    assert cc608.odd(0x14) == 0x94 and cc608.odd(0x25) == 0x25 and cc608.odd(0x00) == 0x80
    pairs = cc608.line_pairs("Hi")
    ru2, cr, pac = (bytes((cc608.odd(a), cc608.odd(b))) for a, b in (cc608.RU2, cc608.CR, cc608.PAC_ROW15))
    assert pairs == ru2 * 2 + cr * 2 + pac * 2 + bytes((cc608.odd(ord("H")), cc608.odd(ord("i"))))
    # A second row inside the same line costs only a carriage return (V1 build 8: the codes made the CC line late).
    two = cc608.line_pairs("a" * 30 + " " + "b" * 30)
    assert two.count(ru2 * 2) == 1 and two.count(pac * 2) == 1 and two.count(cr * 2) == 2
    assert all(bin(b).count("1") % 2 == 1 for b in pairs)
    assert len(cc608.line_pairs("abc")) % 2 == 0  # an odd row is padded


def test_lines_wrap_into_rows_of_32_and_odd_characters_are_swapped():
    long = "the quick brown fox jumps over the lazy dog and keeps running"
    assert all(len(r) <= 32 for r in cc608.rows(long)) and " ".join(cc608.rows(long)) == long
    assert cc608.plain("café “hi” ~*") == "cafe \"hi\" -x"


class _Writer:
    def __init__(self, ok=True):
        self.got, self.ok = [], ok

    def captions(self, pairs):
        self.got.append(pairs)
        return self.ok


def test_say_reaches_every_open_writer_and_clear_blanks_once(monkeypatch):
    a, b = _Writer(), _Writer(ok=False)
    cc608.attach(a)
    cc608.attach(b)
    try:
        assert cc608.say("hello there") == 1
        assert a.got == [cc608.line_pairs("hello there")]
        monkeypatch.setattr(cc608.time, "monotonic", lambda: cc608._said_at + 10)
        assert cc608.clear(4.0) and a.got[-1] == cc608.clear_pairs()
        assert not cc608.clear(4.0)  # once per quiet spell
    finally:
        cc608.detach(a)
        cc608.detach(b)


def test_words_go_out_as_they_settle_and_the_line_finishes_once(monkeypatch):
    """V1 build 8: the CC line came ~2.5 s after the card. Words two hearings agree on go out at once (never the
    newest), the finished line sends only what's left, and nothing is sent twice."""
    a = _Writer()
    cc608.attach(a)
    try:
        assert cc608.hearing("hello there my") == 0  # nothing to agree with yet
        assert cc608.hearing("Hello there, my friend") == 1
        assert a.got[-1] == cc608.words_pairs(["Hello", "there,", "my"])[0]  # "friend" may still change
        assert cc608.hearing("hello there my friend") == 0  # "friend" isn't settled: it's the newest
        assert cc608.say("Hello there, my friends.") == 1
        assert a.got[-1] == cc608.words_pairs(["friends."], len("Hello there, my"))[0]
        assert len(a.got) == 2
        # The next line starts afresh: its own roll-up, nothing carried over.
        assert cc608.say("Next one") == 1 and a.got[-1] == cc608.line_pairs("Next one")
        # A hearing that goes another way than the words sent stops sending; the finished line fills in the rest.
        cc608.hearing("we are going")
        cc608.hearing("we are going to")
        sent = len(a.got)
        cc608.hearing("he is gone now")
        assert len(a.got) == sent
        assert cc608.say("we are going to go") == 1 and len(a.got) == sent + 1
    finally:
        cc608.detach(a)
        cc608.say("")


def test_a_writer_learns_at_once_that_the_stream_has_captions():
    """V1 build 8: ffprobe didn't list closed captions; the first line came long after its look at the start."""
    a, b = _Writer(), _Writer()
    cc608.attach(a)
    try:
        cc608.wanted(True)
        assert a.got == [cc608.clear_pairs()]
        cc608.attach(b)  # a recording started while captions listen
        assert b.got == [cc608.clear_pairs()]
        cc608.wanted(True)  # already on: nothing more
        assert len(a.got) == 1
    finally:
        cc608.wanted(False)
        cc608.detach(a)
        cc608.detach(b)
