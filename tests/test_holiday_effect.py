"""The small holiday effect in the top bar and the birthday surprise (user 2026-12-27)."""

import datetime as dt
import os
import random

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402
from shiboken6 import delete, isValid  # noqa: E402

from sprigcast.app import holiday_effect as he  # noqa: E402


@pytest.fixture
def app(monkeypatch):
    from sprigcast.render import card

    monkeypatch.setattr(card, "RENDERER", "")  # (an engine test before these may have named the CI's llvmpipe)
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("HolidayEffectTest")
    QSettings().clear()
    yield app
    for effect in list(he._shown):  # (none of these windows outlive their test)
        if isValid(effect):
            effect.deleteLater()
    he._shown.clear()
    # Deleted now, not at some later test's first event loop: a lights-window test that opened a menu right after
    # these (the same CI group since 2026-12-28) ended Python with a segmentation fault.
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    QSettings().clear()


def test_auto_follows_the_calendar_and_the_birthday():
    assert he.effect_for(he.AUTO, dt.date(2026, 12, 27)) == "snow"
    assert he.effect_for(he.AUTO, dt.date(2027, 2, 10)) == "hearts"
    assert he.effect_for(he.AUTO, dt.date(2027, 10, 28)) == "bats"
    assert he.effect_for(he.AUTO, dt.date(2027, 3, 26)) == "eggs"  # Easter 2027 is 28 March
    assert he.effect_for(he.AUTO, dt.date(2027, 3, 17)) == "clovers"  # not on the cards' calendar
    assert he.effect_for(he.AUTO, dt.date(2027, 3, 18)) == "petals"
    assert he.effect_for(he.AUTO, dt.date(2024, 3, 30)) == "eggs"
    assert he.effect_for(he.AUTO, dt.date(2027, 7, 4)) == "fireworks"
    assert he.effect_for(he.AUTO, dt.date(2027, 7, 5)) == "summer"
    assert he.effect_for(he.AUTO, dt.date(2027, 11, 11)) == "veterans"
    assert he.effect_for(he.AUTO, dt.date(2027, 12, 24)) == "christmas"
    assert he.effect_for(he.AUTO, dt.date(2027, 7, 1), born=(7, 1)) == "confetti"
    assert he.effect_for(he.OFF, dt.date(2026, 12, 27)) is None
    assert he.effect_for("leaves", dt.date(2027, 7, 1)) == "leaves"


def test_every_day_of_the_year_shows_something():
    day = dt.date(2028, 1, 1)
    shown = {he.effect_for(he.AUTO, day + dt.timedelta(days=i)) for i in range(366)}
    assert shown == set(he.EFFECTS)


@pytest.mark.parametrize("effect", list(he.EFFECTS))
def test_each_effect_is_a_light_mix_that_shows_all_its_looks(app, effect):
    """(user 2026-12-30: more variety) Several looks each, few pieces, small pictures; the ones that stay in place
    are never cut by the bar's edge."""
    QSettings().setValue(he.KEY, effect)
    window = QWidget()
    window.resize(1600, 44)
    bar = he.HolidayEffect(window)
    window.show()
    bar.restart()
    looks = {id(piece.frames): piece.frames for piece in bar._pieces}
    assert len(looks) >= 3 and len(bar._pieces) <= 32
    assert all(not frame.isNull() for frames in looks.values() for frame in frames)
    assert sum(f.width() * f.height() * 4 for frames in looks.values() for f in frames) < 150_000
    for _ in range(200):
        bar._tick()
        for piece in bar._pieces:
            if piece.move in (he.TWINKLE, he.POP):
                assert piece.box.top() >= 0 and piece.box.bottom() <= 44
    window.close()


@pytest.mark.parametrize("effect", ["bats", "history", "fireworks", "christmas"])
def test_pieces_stay_off_the_name_and_sparkles_off_the_buttons(app, effect):
    """(the PC check of 0.7 test build 13) Pieces drifted over the word SprigCast, and the few stars of the quiet
    months were mostly behind buttons."""
    from PySide6.QtWidgets import QPushButton

    QSettings().setValue(he.KEY, effect)
    window = QWidget()
    window.resize(1600, 71)
    title, button = QWidget(window), QPushButton("Go Live", window)
    bar = he.HolidayEffect(window, title=title)
    bar._rng = random.Random(20)  # (the same run each time, and one that failed before the painted box was checked)
    window.show()
    title.setGeometry(0, 0, 150, 71)  # laid out after the pieces were made
    button.setGeometry(600, 10, 500, 50)
    title.show()
    bar.restart()
    for _ in range(60):
        bar._tick()
    behind = 0
    for _ in range(900):
        bar._tick()
        for piece in bar._pieces:
            assert piece.box.left() > 150
            if piece.move in (he.TWINKLE, he.POP):
                behind += piece.box.intersects(button.geometry())
    assert behind == 0
    window.close()


@pytest.mark.parametrize("effect", ["fireworks", "history", "snow"])
def test_the_pieces_stay_still_where_the_cpu_draws(app, monkeypatch, effect):
    """(the Linux check of 0.7 test build 13: over half a core with no graphics card)"""
    from sprigcast.render import card

    monkeypatch.setattr(card, "RENDERER", "")  # not known before the engine's first picture
    QSettings().setValue(he.KEY, effect)
    window = QWidget()
    window.resize(1200, 71)
    bar = he.HolidayEffect(window)
    monkeypatch.setattr(window, "isActiveWindow", lambda: True)
    window.show()
    bar.restart()
    assert bar._timer.isActive()
    monkeypatch.setattr(card, "RENDERER", "llvmpipe (LLVM 17.0.6, 256 bits)")
    bar._tick()
    assert not bar._timer.isActive()
    assert bar._pieces and all(bar._seen(piece) == 1 for piece in bar._pieces)  # all of them show
    bar.restart()  # another pick in Settings
    assert bar._pieces and not bar._timer.isActive()
    window.resize(900, 71)
    app.processEvents()
    assert not bar.grab().toImage().isNull() and not bar._timer.isActive()
    monkeypatch.setattr(card, "RENDERER", "NVIDIA GeForce RTX 3060")
    other = he.HolidayEffect(window)
    other.show()
    other.restart()
    assert other._timer.isActive()
    window.close()


def test_a_29_february_birthday_still_comes_in_other_years():
    assert he.is_birthday(dt.date(2027, 2, 28), born=(2, 29))
    assert not he.is_birthday(dt.date(2028, 2, 28), born=(2, 29))
    assert he.is_birthday(dt.date(2028, 2, 29), born=(2, 29))


def test_the_switch_turns_every_effect_off(app):
    QSettings().setValue(he.KEY, "snow")
    assert he.chosen() == "snow"
    QSettings().setValue(he.ON_KEY, False)
    assert he.chosen() == he.OFF


def test_a_weak_pc_moves_it_half_as_often_but_just_as_fast(app, monkeypatch):
    from sprigcast.app import lowend

    QSettings().setValue(he.KEY, "snow")
    fell = {}
    for weak in ([], ["an older processor"]):
        monkeypatch.setitem(lowend._WEAK, "it", weak)
        window = QWidget()
        window.resize(800, 4000)
        effect = he.HolidayEffect(window)
        monkeypatch.setattr(window, "isActiveWindow", lambda: True)  # (this system may not put it in front)
        window.show()
        effect.restart()
        every = effect._timer.interval()
        assert every == (he.WEAK_TICK_MS if weak else he.TICK_MS)
        piece = next(p for p in effect._pieces if p.move == "fall")  # (a sparkle stays in place)
        piece.y, piece.speed = 0.0, 20.0
        effect._tick()
        fell[every] = piece.y / every
        window.close()
    assert fell[he.TICK_MS] == pytest.approx(fell[he.WEAK_TICK_MS])


def test_it_lets_clicks_through_sits_under_the_buttons_and_rests_while_busy(app):
    busy = {"on": False}
    QSettings().setValue(he.KEY, "snow")
    window = QWidget()
    window.resize(800, 60)
    button = QWidget(window)
    effect = he.HolidayEffect(window, busy=lambda: busy["on"])
    window.show()
    window.activateWindow()
    effect.restart()
    assert effect.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert window.children().index(effect) < window.children().index(button)  # drawn first: under the buttons
    assert effect._pieces and effect.geometry() == window.rect()
    if window.isActiveWindow():  # (offscreen Qt makes it the active window)
        assert effect._timer.isActive()
    busy["on"] = True
    effect.refresh()
    assert not effect._timer.isActive()
    QSettings().setValue(he.ON_KEY, False)
    he.setting_changed()
    assert not effect._pieces and not effect._timer.isActive()
    window.close()


def test_a_tick_repaints_only_small_boxes(app):
    QSettings().setValue(he.KEY, "snow")
    window = QWidget()
    window.resize(1600, 60)
    effect = he.HolidayEffect(window)
    window.show()
    effect.restart()
    effect._tick()
    asked = []
    effect.update = lambda region=None: asked.append(region)  # noqa: E731
    effect._tick()
    area = sum(r.width() * r.height() for r in asked[0])
    assert area < 1600 * 60 / 4
    window.close()


def test_the_birthday_words_fit_and_the_fireworks_close_themselves(app):
    from sprigcast.app.birthday_fireworks import LENGTH_S, TICK_MS, BirthdayFireworks, word_points

    points = word_points("Happy Birthday!", 1280, 720, 8)
    assert len(points) > 100
    xs, ys = [x for x, _ in points], [y for _, y in points]
    assert min(xs) > 0 and max(xs) < 1280 and min(ys) > 0 and max(ys) < 720
    window = QWidget()
    window.resize(1280, 720)
    window.show()
    show = BirthdayFireworks(window, seed=1)
    show.start()
    assert show.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    darkest = 0
    for _ in range(int((LENGTH_S + 0.5) * 1000 / TICK_MS)):
        show._tick()
        darkest = max(darkest, show._dark)
    assert darkest > 100 and show._dark == 0  # dims behind the words, clear again at the end
    assert not show.isVisible()
    window.close()


def test_the_birthday_plays_once_a_year(app, monkeypatch):
    today = dt.date.today()
    QSettings().setValue(he.BIRTHDAY_KEY, f"{today.month:02d}-{today.day:02d}")
    made = []
    from sprigcast.app import birthday_fireworks

    monkeypatch.setattr(birthday_fireworks.BirthdayFireworks, "start", lambda self: made.append(self))
    window = QWidget()
    window.resize(800, 600)
    effect = he.HolidayEffect(window)
    window.show()
    effect._maybe_birthday(window)
    effect._fireworks = None
    effect._maybe_birthday(window)
    assert len(made) == 1
    assert QSettings().value(he.SHOWN_KEY) == str(today.year)
    window.close()


def test_new_year_fireworks_play_only_the_first_time_it_opens_in_the_year(app, monkeypatch):
    from sprigcast.app import birthday_fireworks

    made, now = [], {"day": dt.date(2027, 1, 3)}

    class Day(dt.date):
        @classmethod
        def today(cls):
            return now["day"]

    monkeypatch.delenv("SPRIGCAST_NO_FIREWORKS")
    monkeypatch.setattr(he._dt, "date", Day)
    monkeypatch.setattr(birthday_fireworks.BirthdayFireworks, "start", lambda self: made.append(self._words))

    def opened(day):
        now["day"] = day
        window = QWidget()
        window.resize(800, 600)
        effect = he.HolidayEffect(window)
        monkeypatch.setattr(window, "isActiveWindow", lambda: True)
        window.show()
        effect.restart()
        effect.refresh()
        window.close()

    opened(dt.date(2027, 1, 3))
    assert made == ["Happy New Year!"]
    for day in (dt.date(2027, 1, 3), dt.date(2027, 1, 4), dt.date(2027, 12, 31)):
        opened(day)
    assert len(made) == 1  # never again that year
    opened(dt.date(2028, 1, 1))
    assert len(made) == 2
    opened(dt.date(2029, 5, 1))  # first got SprigCast (or came back) in May
    QSettings().setValue(he.ON_KEY, False)
    opened(dt.date(2030, 1, 1))
    QSettings().setValue(he.ON_KEY, True)
    opened(dt.date(2030, 1, 2))
    assert len(made) == 2


def test_a_closed_windows_bar_does_not_break_the_next_save(app):
    window = QWidget()
    effect = he.HolidayEffect(window)
    delete(window)
    assert effect in he._shown and not isValid(effect)
    he.setting_changed()  # (it raised "already deleted")


def test_left_open_overnight_it_picks_the_new_days_effect(app, monkeypatch):
    window = QWidget()
    window.resize(800, 60)
    effect = he.HolidayEffect(window)
    effect.restart()
    effect._day = dt.date.today() - dt.timedelta(days=1)
    monkeypatch.setattr(he, "effect_for", lambda *_a: "bats")
    effect.refresh()
    assert effect._effect == "bats" and effect._day == dt.date.today()


def test_going_live_ends_the_birthday_surprise(app):
    busy = {"on": False}
    today = dt.date.today()
    QSettings().setValue(he.BIRTHDAY_KEY, f"{today.month:02d}-{today.day:02d}")
    window = QWidget()
    window.resize(800, 600)
    effect = he.HolidayEffect(window, busy=lambda: busy["on"])
    window.show()
    effect._maybe_birthday(window)
    show = effect._fireworks
    assert show.isVisible()
    busy["on"] = True
    effect.refresh()
    assert not isValid(show) or not show.isVisible()
    window.close()


@pytest.mark.parametrize("how", ["click", "esc"])
def test_a_click_or_esc_ends_the_fireworks(app, how):
    from PySide6.QtTest import QTest

    from sprigcast.app.birthday_fireworks import BirthdayFireworks

    window = QWidget()
    window.resize(800, 600)
    window.show()
    show = BirthdayFireworks(window, seed=1)
    show.start()
    if how == "click":
        QTest.mouseClick(window, Qt.MouseButton.LeftButton)
    else:
        QTest.keyClick(window, Qt.Key.Key_Escape)
    assert not isValid(show) or not show.isVisible()
    window.close()


def test_settings_saves_the_birthday_and_hides_the_day_without_a_month(app):
    from sprigcast.app.settings_window import SettingsWindow
    from sprigcast.core.scene import Canvas, SceneCollection

    w = SettingsWindow(SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)]),
                       default_recordings_folder="C:/Videos", encoder="NVENC")
    w.show()
    w.open_tab("Look/Theme")
    assert w.birth_day.isHidden() and not w.holiday_effect.parentWidget().isHidden()
    w.birth_month.setCurrentIndex(w.birth_month.findData(2))
    assert not w.birth_day.isHidden()
    w.birth_day.setCurrentIndex(28)
    w.holiday_on.setChecked(False)
    assert w.holiday_effect.parentWidget().isHidden()  # nothing to pick while they're off
    w._save_look()
    assert he.birthday() == (2, 29) and he.chosen() == he.OFF
    w.birth_month.setCurrentIndex(0)
    w._save_look()
    assert he.birthday() is None and w.birth_day.isHidden()
    app.processEvents()
    assert w.birth_month.geometry().right() == w.birth_month.parentWidget().rect().right()  # no gap where the day was
    w.close()
