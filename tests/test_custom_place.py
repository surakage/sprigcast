"""(Dew, build 18, B3; Petal) Custom RTMP: a name box first, and Active off until there's a key (Save turned it off
without a word)."""

from PySide6.QtWidgets import QApplication

from sprigcast.core.scene import Canvas, SceneCollection
from test_stream_dialog import fake_keyring  # noqa: F401  (the fixture)


def test_custom_rtmp_waits_for_its_key_and_keeps_its_name(fake_keyring, caplog):  # noqa: F811
    QApplication.instance() or QApplication([])
    from sprigcast.app.stream_dialog import StreamPage

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    d = StreamPage(col)
    caplog.set_level("INFO")
    d._add()
    d.service.setCurrentIndex(d.service.findData("custom"))
    place = d.outputs[-1]
    assert not place.enabled and not d.enabled.isChecked()
    assert "Custom RTMP starts off until it has a stream key" in caplog.text
    assert d.place_name.isVisibleTo(d) or not d.isVisible()
    d.place_name.setText("Studio Box")
    d.place_name.textEdited.emit("")
    d.server.setText("rtmp://mine.example/live")
    d.server.textEdited.emit("")
    assert not place.enabled
    d.key.setText("abc123")
    d.key.textEdited.emit("")
    assert place.enabled and d.enabled.isChecked() and "has a stream key now, so it's Active" in caplog.text
    assert d.list.item(d.list.currentRow()).text().startswith("Studio Box")
    assert d.apply_to(col)
    assert col.outputs[-1].name == "Studio Box" and col.outputs[-1].enabled
