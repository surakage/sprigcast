"""Closed captions inside the stream (output/cc608.py, writer.cpp sc_writer_captions)."""

from sprigcast.output import cc608


def test_bytes_carry_odd_parity_and_controls_go_twice():
    assert cc608.odd(0x14) == 0x94 and cc608.odd(0x25) == 0x25 and cc608.odd(0x00) == 0x80
    pairs = cc608.line_pairs("Hi")
    ru2, cr, pac = (bytes((cc608.odd(a), cc608.odd(b))) for a, b in (cc608.RU2, cc608.CR, cc608.PAC_ROW15))
    assert pairs == ru2 * 2 + cr * 2 + pac * 2 + bytes((cc608.odd(ord("H")), cc608.odd(ord("i"))))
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
