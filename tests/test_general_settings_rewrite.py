"""Linux: "general" settings stay found after another program writes the settings file (Dew's V1 check rows 2-3:
Settings showed Dark in Light and saved Dark back once the settings copy had stamped the file)."""

import subprocess
import sys
import time

import pytest
from PySide6.QtCore import QSettings

from sprigcast.core import systems


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the .ini name mix-up is Linux's")
def test_general_settings_survive_another_program_writing_the_file(app, tmp_path, monkeypatch) -> None:
    path = tmp_path / "SprigCast.conf"
    path.write_text("[%General]\ntheme=clearpond\n", encoding="utf-8")
    q = QSettings(str(path), QSettings.Format.IniFormat)
    monkeypatch.setattr(systems, "_general_watch", None)
    systems.mend_general_settings(q)
    q.sync()  # as SprigCast does long before the copy is made
    assert q.value("general/theme") == "clearpond"
    assert systems.keep_general_mended(q)
    time.sleep(1.1)  # a new modification time
    subprocess.run([sys.executable, "-c", "from PySide6.QtCore import QSettings as S; import sys; "
                    "s = S(sys.argv[1], S.Format.IniFormat); s.setValue('kept/at', 'now'); s.sync()", str(path)],
                   check=True)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and q.value("kept/at") != "now":
        app.processEvents()
        time.sleep(0.02)
    q.setValue("appearance/spacing", "normal")
    q.sync()
    assert q.value("kept/at") == "now"
    assert q.value("general/theme") == "clearpond"
