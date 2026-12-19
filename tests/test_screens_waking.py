"""Owner's PC, build 19 (Dew + Oak): ~750 ms "graphics card stalled" lines and window holds came as Windows woke the
monitors. Lines that judge a stall say that instead of blaming the card."""

from sprigcast.app.health_word import HealthJudge, Second
from sprigcast.core import screens


def test_the_first_notice_is_the_state_now_and_a_change_is_remembered(monkeypatch):
    monkeypatch.setattr(screens, "_seen_first", False)
    monkeypatch.setattr(screens, "changed_at", -1e9)
    screens.heard(1, now=100.0)  # Windows answers registering with the state as it is
    assert not screens.changed_within(10, now=101.0)
    screens.heard(0, now=200.0)
    assert screens.state == "off" and screens.changed_within(6, now=203.0)
    screens.heard(0, now=300.0)  # the same again: no change
    assert screens.changed_at == 200.0
    screens.heard(1, now=400.0)
    assert screens.state == "on" and not screens.changed_within(6, now=410.0)


def test_busy_names_the_screens_not_the_card():
    judge = HealthJudge(settle_s=0)
    seconds = [Second(fps=59, target=60, late=5, render_ms=3, gpu=15, cpu=10, screens=i == 9) for i in range(10)]
    for one in seconds:
        word, cause = judge.feed(one)
    assert word == "Busy" and cause.startswith("50 frames drawn late in the last 10 s, while the screens were")
    assert "graphics card" not in cause


def test_other_systems_install_nothing(monkeypatch):
    monkeypatch.setattr(screens.sys, "platform", "linux")
    assert screens.install(0) is False
