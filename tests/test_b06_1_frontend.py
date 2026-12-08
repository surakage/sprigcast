"""Dew's 0.6 build 1 list (frontend): Audio Split names, a wide card's Preview, Alerts' quicker opening."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication


def test_strip_device_names_drop_windows_kind():
    from sprigcast.app.audio_split_window import short_device

    assert short_device("Microphone (fifine Microphone)") == "fifine Microphone"
    assert short_device("Digital Audio Interface (fifine Audio Capture)") == "fifine Audio Capture"
    assert short_device("Elgato Wave:3") == "Elgato Wave:3"


def test_alerts_cards_are_made_when_their_tab_shows_and_save_the_same():
    QApplication.instance() or QApplication([])
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.app.source_preview import SampleGrab
    from sprigcast.store.alerts import AlertsSource as cls

    settings = {**cls.defaults, "raid_text": "{name} is here!"}
    dialog = SettingsDialog("Alerts", dict(cls.defaults), settings, None, cls=cls, grab=SampleGrab(cls))
    try:
        assert dialog._unbuilt  # most cards wait for their tab
        before = dialog.values()
        assert before["raid_text"] == "{name} is here!"
        box = dialog.fields["raid_text"]  # asked for: its card is made
        assert box is not None and dialog.values()["raid_text"] == "{name} is here!"
        dialog.build_all_cards()
        assert not dialog._unbuilt and dialog.values() == before
    finally:
        dialog.deleteLater()


def test_a_wide_card_previews_across_the_top():
    from sprigcast.app.source_preview import SampleGrab, wide_shape
    from sprigcast.store.alerts import AlertsSource
    from sprigcast.store.live_captions import LiveCaptionsSource as cls

    QApplication.instance() or QApplication([])
    w, h = wide_shape(SampleGrab(cls), lambda: dict(cls.defaults))
    assert w >= 2.4 * h
    # (user 2026-12-08 "not overbearing") the Alerts card is snug to its words now: it previews in the column
    assert wide_shape(SampleGrab(AlertsSource), lambda: dict(AlertsSource.defaults)) is None
