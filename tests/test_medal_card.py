"""The medallion card (user 2026-12-24 "i prefer this design, starts with the picture medallion then animates out to
show the card and if there is a message it animates like a slide down after"): every look has its own ring, the card
fills its box, long names and messages are never cut, and the entrance runs medal, bar, message."""
import numpy as np
import pytest

from sprigcast.core import cards, medal_art, medal_card, people_card, seasons, style

LONG = "xX_TheLegendaryCozyFernWhisperer_Xx"
SAID = ("Been here since the very first stream and I still can't believe how far this little garden has come, "
        "thank you for every single cozy night!")
CARDS = [name for name in style.LOOKS if name != "Just Numbers"]


@pytest.fixture(scope="module")
def qt():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _look(name: str) -> style.Style:
    return cards.look_of(style.apply_look({}, style.LOOKS[name], {}))


def _alpha(image) -> np.ndarray:
    image = image.convertToFormat(image.Format.Format_RGBA8888)
    return np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine() // 4, 4)[
        :, :image.width(), 3].copy()  # (a copy: the converted picture is gone when this returns)


def _alert(look, name="Fern", said="", **entrance):
    shown = cards.Words(cards.marked(name), eyebrow="Resub", chip="Twitch")
    return people_card.paint_spotlight(760, shown, people_card.Person(name), "Subscribed again · 6 Months", look,
                                       1.0, height=cards.H, quote=said, **entrance)


def test_every_season_and_built_in_look_has_its_own_ring(qt):
    kinds = set(seasons.SEASONS) | set(style.SCENES)
    assert all(medal_art.has_ring(kind) for kind in kinds), sorted(k for k in kinds if not medal_art.has_ring(k))
    assert kinds <= set(medal_card.REACH)
    for name in CARDS:
        look = _look(name)
        assert medal_card.wanted(look) and medal_card.kind_of(look) in kinds, name
    assert not medal_card.wanted(_look("Just Numbers"))  # no card: the numbers by themselves, as before
    assert not medal_card.wanted(cards.look_of({"custom_look": "corners: pixel 6; inner: 6 #0b1a12",
                                                "card_color": "#0b1a12e6"}))  # a frame written out by hand stays


def test_the_ring_pictures_reach_as_far_as_the_card_plans_for(qt):
    """REACH sizes the medal so the ring touches the box's edge: it must match the pictures that ship."""
    from PySide6.QtGui import QImage

    for path in sorted(medal_art.RING_DIR.glob("*.webp")):
        if path.stem == "neon":  # (its drawn glow reaches further than its picture)
            continue
        alpha = _alpha(QImage(str(path)))
        ys, xs = np.nonzero(alpha > 8)
        unit, mid = alpha.shape[1] / 3.1, (alpha.shape[1] - 1) / 2
        reach = ((mid - xs.min()) / unit, (mid - ys.min()) / unit, (xs.max() - mid) / unit, (ys.max() - mid) / unit)
        assert np.allclose(reach, medal_card.REACH[path.stem], atol=0.015), (path.stem, [round(r, 2) for r in reach])
        assert path.stat().st_size < 60_000, path.name  # kept light


@pytest.mark.parametrize("name", CARDS)
def test_the_card_fills_its_box_in_every_look(qt, name):
    look = _look(name)
    words = cards.Words("Ads in 1:30", "Grab a snack", badge="hourglass", eyebrow="Ad Break", vine=0.5)
    pictures = [_alert(look), _alert(look, LONG, SAID),
                cards.paint(cards.card_width([words], look), words, look=look)]
    for image in pictures:
        ys, xs = np.nonzero(_alpha(image) > 8)
        empty = (xs.min(), ys.min(), image.width() - 1 - xs.max(), image.height() - 1 - ys.max())
        assert max(empty) <= 4, (name, empty)


def test_a_long_name_and_a_long_message_are_never_cut(qt):
    from PySide6.QtGui import QFont

    font = QFont("Nunito")
    font.setPixelSize(50)
    lines, fitted, _metrics, _step = medal_card.fit(f"{cards.MARK}{LONG}{cards.MARK}", font, 420, 80, 2, 16, 1.12)
    assert "".join(word for line in lines for word, _ in line) == LONG  # whole, on two lines
    assert all(marked for line in lines for _, marked in line) and fitted.pixelSize() >= 16
    font.setPixelSize(23)
    lines, _fitted, _metrics, _step = medal_card.fit(f"“{SAID}”", font, 560, 55, 6, 11, 1.3)
    shown = "".join(word for line in lines for word, _ in line)
    assert "…" not in shown and shown.replace(" ", "") == f"“{SAID}”".replace(" ", "")


def test_a_very_long_message_gets_more_of_the_box_and_is_still_whole(qt, monkeypatch):
    """(user 2026-12-10: every message shows in full) Text to Speech reads up to 500 letters."""
    seen = []
    real = medal_card.fit
    monkeypatch.setattr(medal_card, "fit", lambda text, *a: seen.append((text, real(text, *a))) or seen[-1][1])
    said = ("word " * 100)[:499]
    for name in ("Christmas", "Night Canopy Pixel", "Glass"):
        seen.clear()
        _alert(_look(name), "Fern", said)
        text, (lines, *_rest) = next(one for one in seen if one[0].startswith("“word"))
        shown = "".join(word for line in lines for word, _ in line)
        assert "…" not in shown and shown.replace(" ", "") == text.replace(" ", ""), name


def test_the_scene_keeps_clear_of_a_long_name(qt):
    """(user 2026-12-24 "each piece and design is fighting for a space") where a long name runs to the bar's end
    the scene's shapes are wiped away under it: the same card with and without them differs only past the words."""
    look = _look("Night Canopy")
    short, long_ = np.array(_alpha(_alert(look))), np.array(_alpha(_alert(look, LONG)))
    assert short.shape == long_.shape  # (same box whatever the name)


def test_the_entrance_runs_medal_then_bar_then_message(qt):
    from sprigcast import plugin_store  # noqa: F401  (the store's plugins are importable)
    from sprigcast.store import alerts

    steps = [alerts.entrance(n / alerts.ENTER_STEPS) for n in range(1, alerts.ENTER_STEPS + 1)]
    assert steps[0][0] > 0 and steps[0][1] == 0 and steps[0][2] == 0  # the medal alone first
    assert steps[-1] == (1.0, 1.0, 1.0)
    grown = next(n for n, step in enumerate(steps) if step[1] >= 1.0)
    assert all(step[2] == 0 for step in steps[:grown])  # the message waits for the bar
    look = _look("Winter")
    medal_only = _alpha(_alert(look, said="Hi!", pop=1.0, grow=0.0, drop=0.0))
    whole = _alpha(_alert(look, said="Hi!"))
    assert not medal_only[:, 400:].any() and whole[:, 400:].any()
    assert not _alpha(_alert(look, said="Hi!", drop=0.0))[190:, 400:].any()  # no message yet: nothing under the bar


def test_a_new_card_follows_the_calendar_and_older_looks_still_read(qt):
    blank = cards.look_of({})
    assert blank.season == seasons.for_date(__import__("datetime").date.today())
    assert cards.look_of({"card_color": "#224466"}).season is None  # a colour picked by hand stays
    assert _look("Night Canopy").scene == "canopy" and _look("Night Canopy").season is None
    for name in ("Glass", "Plain", "Clean", "Neon", "Cozy", "Village Post", "Night Canopy Pixel"):
        saved = dict(style.LOOKS[name])
        saved["custom_look"] = "\n".join(l for l in saved["custom_look"].split("\n") if not l.startswith("scene:"))
        assert cards.look_of(saved).scene == _look(name).scene != ""  # saved before the medallion card


def test_the_entrance_paints_its_scene_once(qt, monkeypatch):
    """(Hemlock 2026-12-25, Mike's 4-core PC) the bar's scene is painted once for the whole entrance and kept; each
    picture shows as much of it as the bar has grown."""
    monkeypatch.setattr(medal_card, "_KEPT", {})
    painted = []
    real = medal_art.scene2
    monkeypatch.setattr(medal_art, "scene2", lambda *a, **k: (painted.append(1), real(*a, **k)))
    look = _look("Winter")
    grown = [_alpha(_alert(look, name="Mossy Fern", said="Hi!", pop=1.0, grow=g, drop=d))
             for g, d in ((0.3, 0.0), (0.6, 0.0), (1.0, 0.0), (1.0, 0.5))]
    assert len(painted) == 1
    assert (grown[0] > 0).sum() < (grown[1] > 0).sum() < (grown[2] > 0).sum() < (grown[3] > 0).sum()  # it still grows


def test_the_medal_never_pops_past_its_box():
    """(user 2026-12-25, test build 4: "most of the overlays on the test still cut") the entrance's pop overshoots;
    the medal swells only as far as its ring still shows whole in the box."""
    from sprigcast.core import style
    from sprigcast.core import medal_card as mc

    look = style.resolve({}, calendar=True)
    spec = mc.Spec(title="SprigTester", line="Followed", badge="heart")
    for pop in (1.0, 1.1, 1.2):
        img = mc.paint(760, 220, spec, look, 1.0, pop, 0.0, 0.0)
        w, h = img.width(), img.height()
        edges = [(x, 0) for x in range(0, w, 2)] + [(x, h - 1) for x in range(0, w, 2)] + [(0, y) for y in range(h)]
        assert sum(img.pixelColor(x, y).alpha() > 60 for x, y in edges) <= 4, pop


@pytest.mark.parametrize("words", ["Starting Now", "We're Starting Any Second Now", "Supercalifragilistic", "Go!"])
@pytest.mark.parametrize("plugin", ["countdown", "stream_timer"])
def test_words_at_zero_stay_on_one_line(plugin, words, monkeypatch):
    """(Petal 12-31) A Countdown's "Starting Now" broke as "Startin / g Now": its box was measured for smaller words
    than it drew."""
    import importlib

    from sprigcast.core import cards

    module = importlib.import_module(f"sprigcast.store.{plugin}")
    look = cards.look_of({})
    fitted = []
    real = medal_card.fit
    monkeypatch.setattr(medal_card, "fit", lambda *a, **k: fitted.append(real(*a, **k)) or fitted[-1])
    if plugin == "countdown":
        width = module.card_width("0:00", "0:00", "", True, look, words)
        module.paint(words, "", {}, False, None, 1.0, width)
    else:
        module.paint(words, "", {}, False, 1.0, module.timer_width("0:00", words, "", look))
    assert ["".join(t for t, _ in line) for line in fitted[0][0]] == [words]


def test_cut_or_broken_words_are_in_the_log_without_the_words(caplog):
    medal_card._NOTED.clear()
    with caplog.at_level("INFO", logger=medal_card.__name__):
        medal_card._note_fit("Starting Now", [[("Startin", False)], [("g Now", False)]], 200.0)
        medal_card._note_fit("Starting Now", [[("Startin", False)], [("g Now", False)]], 200.0)
        medal_card._note_fit("Starting Now", [[("Starting ", False)], [("Now", False)]], 300.0)
    assert [r.getMessage() for r in caplog.records] == [
        "card words broken inside a word: 12 letters in 200 px, on 2 lines"]
