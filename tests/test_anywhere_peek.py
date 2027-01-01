"""Peek (anywhere_peek.py): small JPEGs from screenshot.take's PNGs, the last meter peaks, at most every 2 s."""

import base64

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage

from sprigcast import anywhere_peek as peek
from sprigcast.control.native import ApiError


def _png(w=320, h=180):
    image = QImage(w, h, QImage.Format.Format_RGB888)
    image.fill(QColor("#336699"))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return base64.b64encode(bytes(data)).decode()


class FakeApi:
    def __init__(self):
        self.asked = []

    def screenshot_take(self, data):
        self.asked.append(data)
        return {"shots": [{"shape": "wide", "bloom": "Game", "png": _png()},
                          {"shape": "tall", "bloom": "Game", "png": _png(180, 320)}]}


def test_peek_gives_small_pictures_and_meters(qapp, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(peek.time, "monotonic", lambda: clock[0])
    peek._last["at"] = 0.0
    peek.remember({"mic": (-12.34, -20.0)})
    api = FakeApi()
    out = peek.get(api, {})
    assert api.asked == [{"shape": "both", "width": 320, "save": False, "data": True}]
    assert [s["shape"] for s in out["shots"]] == ["wide", "tall"]
    assert all(len(base64.b64decode(s["jpeg"])) <= peek.MOST_BYTES for s in out["shots"])
    assert base64.b64decode(out["shots"][0]["jpeg"])[:2] == b"\xff\xd8"
    assert out["meters"] == {"mic": -12.3}
    clock[0] += 1
    with pytest.raises(ApiError):
        peek.get(api, {})
    clock[0] += 1
    assert peek.get(api, {})["shots"]
