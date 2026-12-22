"""Pictures read on a worker while the window measures itself (2026-12-22: the two froze each other for good)."""

import subprocess
import sys
from pathlib import Path

RACE = """
import faulthandler, sys, threading
faulthandler.dump_traceback_later(25, exit=True)
from pathlib import Path
from PySide6.QtWidgets import QApplication, QPushButton
from sprigcast.sources import image
app = QApplication([])
picture = Path(sys.argv[1])
data, done = picture.read_bytes(), threading.Event()
sys.setswitchinterval(1e-5)
def read():
    while not done.is_set():
        assert image._size_from(data)
readers = [threading.Thread(target=read, daemon=True) for _ in range(2)]
for r in readers: r.start()
for i in range(400):
    button = QPushButton("Words")
    button.setStyleSheet(f"QPushButton {{ image: url({picture.as_posix()}); padding: {i % 7}px; }}")
    button.sizeHint()
done.set()
for r in readers: r.join(5)
print("ok", flush=True)
import os; os._exit(0)
"""


def test_reading_a_picture_never_freezes_the_window(tmp_path):
    from PIL import Image

    picture = tmp_path / "p.png"
    Image.new("RGBA", (40, 24), (10, 200, 90, 255)).save(picture)
    done = subprocess.run([sys.executable, "-c", RACE, str(picture)], capture_output=True, text=True, timeout=60,
                          cwd=Path(__file__).parents[1])
    assert done.returncode == 0 and "ok" in done.stdout, done.stderr[-2000:]


def test_a_picture_is_read_from_memory_with_its_size_and_turn(tmp_path):
    from PIL import Image

    from sprigcast.sources import image

    picture = tmp_path / "p.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6  # turned a quarter
    Image.new("RGB", (60, 20), (200, 30, 30)).save(picture, exif=exif)
    assert image.image_size(picture) == (20, 60)
    assert image.load_rgba(picture).shape == (60, 20, 4)
