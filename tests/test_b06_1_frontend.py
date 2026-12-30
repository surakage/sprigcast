"""Dew's 0.6 build 1 list (frontend): App Split names, a wide card's Preview, Alerts' quicker opening."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication


def test_strip_device_names_drop_windows_kind():
    from sprigcast.app.app_split_page import short_device

    assert short_device("Microphone (fifine Microphone)") == "fifine Microphone"
    assert short_device("Digital Audio Interface (fifine Audio Capture)") == "fifine Audio Capture"
    assert short_device("Elgato Wave:3") == "Elgato Wave:3"


def test_a_wide_card_previews_across_the_top():
    from sprigcast.app.source_preview import SampleGrab, wide_shape
    from sprigcast.store.alerts import AlertsSource
    from sprigcast.store.live_captions import LiveCaptionsSource as cls

    QApplication.instance() or QApplication([])
    w, h = wide_shape(SampleGrab(cls), lambda: dict(cls.defaults))
    assert w >= 2.4 * h
    # (user 2026-12-08 "not overbearing") the Alerts card is snug to its words now: it previews in the column
    assert wide_shape(SampleGrab(AlertsSource), lambda: dict(AlertsSource.defaults)) is None
