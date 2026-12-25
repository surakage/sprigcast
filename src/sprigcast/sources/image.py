"""A still image from disk (PNG, JPEG, WebP, ...). Settings: path.

The file is only decoded when the renderer asks for its pixels, and they go straight to the GPU:
nothing is kept in RAM afterwards. An image no scene on screen shows isn't decoded at all (it
sleeps, see Source.sleep); only its size is read from the file's header.

Qt decodes it (already loaded for the window), so Pillow is only loaded for formats Qt can't read.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast.core.source import Source, register

_MISSING = (64, 64)
ART_PREFIX = "art:"  # "art:sloth-ending.png" is a picture that ships with SprigCast (app/art), wherever it's installed
ART_FOLDER = Path(__file__).resolve().parents[1] / "app" / "art"


def resolve(path: str) -> Path:
    """The file a `path` setting means: a SprigCast picture for "art:<name>", else the path itself."""
    if path.startswith(ART_PREFIX):
        file = ART_FOLDER / Path(path[len(ART_PREFIX):]).name  # a bare name: never outside the art folder
        # The art ships as WebP, a tenth of the PNGs' size. Gardens and packs keep the .png name, which every version
        # of SprigCast knows.
        return file.with_suffix(".webp") if file.suffix == ".png" else file
    return Path(path)


def _missing() -> np.ndarray:
    """A magenta checkerboard, so a missing or unreadable file is easy to spot."""
    w, h = _MISSING
    yy, xx = np.mgrid[0:h, 0:w]
    checker = ((xx // 8 + yy // 8) % 2).astype(bool)
    frame = np.zeros((h, w, 4), dtype=np.uint8)
    frame[..., 3] = 255
    frame[checker] = (255, 0, 255, 255)
    return frame


# Bytes are read in Python, which lets go of Python's lock while it waits on the disk; Qt's own QFile open() inside
# QImageReader.size() holds it. A picture in an iCloud folder on a Mac took 3.5 minutes to open, and the whole window
# froze waiting for the lock a worker held while it waited (Maple, Mac build 21, 2026-12-19).
HEAD_BYTES = 1 << 20  # a picture's size is in its first bytes (a JPEG's can sit after a big EXIF block)
_DATALESS = 0x40000000  # SF_DATALESS (macOS): only a placeholder is here; opening it waits for the download
_waiting_said: set[str] = set()


def _bytes(path: Path, most: int | None = None) -> bytes | None:
    try:
        with open(path, "rb") as f:
            return f.read() if most is None else f.read(most)
    except (OSError, ValueError):
        return None


# The first time SprigCast touches a file in iCloud Drive (or Desktop, Documents, Downloads, a drive), macOS asks
# "SprigCast may use iCloud Drive?" and the file call waits until it's answered: on the window thread the whole
# window froze behind the question (Maple, Mac build 22). There a worker asks first; the window thread waits for it
# only a moment, and the picture comes once the question is answered.
_ASK_WAIT_S = 0.25
_asked: dict[str, threading.Event] = {}  # guarded folder -> set once macOS answered (or never needed to ask)
_asked_lock = threading.Lock()


def _guarded_folder(path: Path) -> str | None:
    """The folder macOS asks about before SprigCast may read this file, or None (not a Mac, or not one of them)."""
    import sys

    if sys.platform != "darwin":
        return None
    try:
        full = str(Path(path).expanduser().absolute())
    except (OSError, ValueError, RuntimeError):
        return None
    home = str(Path.home())
    for folder in (f"{home}/Library/Mobile Documents", f"{home}/Desktop", f"{home}/Documents", f"{home}/Downloads"):
        if full == folder or full.startswith(folder + "/"):
            return folder
    if full.startswith("/Volumes/"):
        parts = full.split("/")
        return "/".join(parts[:3]) if len(parts) > 2 else None
    return None


def waits_for_mac(path: Path) -> bool:
    """On the window thread: whether macOS is still asking if SprigCast may read this file's folder (then the file
    isn't touched here). Off the window thread always False: workers may wait for the answer."""
    folder = _guarded_folder(path)
    if folder is None or not _on_window_thread():
        return False
    with _asked_lock:
        answered = _asked.get(folder)
        first = answered is None
        if first:
            answered = _asked[folder] = threading.Event()
    if first:
        def ask() -> None:
            try:
                os.stat(path)  # macOS asks here, and this waits until it's answered (allowed or not)
            except (OSError, ValueError):
                pass
            answered.set()

        threading.Thread(target=ask, name="sprigcast-mac-ask", daemon=True).start()
    if answered.wait(_ASK_WAIT_S if first else 0):
        return False
    if first:
        import logging

        logging.getLogger(__name__).info("macOS is asking whether SprigCast may use %s: pictures there show once "
                                         "it's answered", "iCloud Drive" if folder.endswith("Mobile Documents")
                                         else Path(folder).name)
    return True


def not_here_yet(path: Path) -> bool:
    """Whether the file is only a cloud placeholder (iCloud on a Mac): reading it waits for the download. On the
    window thread also while macOS is still asking whether SprigCast may read it (waits_for_mac)."""
    if waits_for_mac(path):
        return True
    try:
        return bool(getattr(path.stat(), "st_flags", 0) & _DATALESS)
    except (OSError, ValueError):
        return False


def _on_window_thread() -> bool:
    import threading

    return threading.current_thread() is threading.main_thread()


# Two workers making a QImageReader at the same moment crashed SprigCast (pngtuber tiles, CI and here 1 run in 8:
# both in QImageReader(...) / size(), "Segmentation fault"). Readers are made one at a time; decoding runs side by side.
READER_LOCK = threading.Lock()


def _reader(data: bytes):
    """A reader over bytes already in memory (kept alive with it: the reader doesn't own its buffer)."""
    with READER_LOCK:
        return _make_reader(data)


def _make_reader(data: bytes):
    """The bytes sit in a buffer Qt makes itself (QDataStream's), never a QBuffer made here: Qt asks a buffer made in
    Python "is this overridden?" on every read, which waits for Python's lock while Qt holds its own picture lock. The
    window's thread takes those two the other way round (a button with a picture in its style, measured), so a picture
    read on a worker at that moment froze SprigCast for good (found 2026-12-22: 1 New Bloom test run in 8)."""
    from PySide6.QtCore import QByteArray, QDataStream
    from PySide6.QtGui import QImageReader

    stream = QDataStream(QByteArray(data))
    reader = QImageReader(stream.device())
    reader.setAutoTransform(True)  # honour a photo's rotation tag
    reader._stream = stream  # it owns the buffer
    return reader


def _size_from(data: bytes) -> tuple[int, int] | None:
    from PySide6.QtGui import QImageIOHandler

    with READER_LOCK:
        reader = _make_reader(data)
        size = reader.size()
    if not size.isValid():
        return None
    turned = reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90
    return (size.height(), size.width()) if turned else (size.width(), size.height())


def image_size(path: Path) -> tuple[int, int] | None:
    """The picture's size from its header (no decoding), or None if it can't be read.

    On the window thread a file that isn't downloaded yet isn't opened at all (None): the picture's size comes
    when a worker has decoded it."""
    if waits_for_mac(path):
        return None
    if _on_window_thread() and not_here_yet(path):
        if str(path) not in _waiting_said:
            _waiting_said.add(str(path))
            import logging

            logging.getLogger(__name__).info("picture %s is still downloading from iCloud: it shows once it's here",
                                             path.name)
        return None
    head = _bytes(path, HEAD_BYTES)
    if not head:
        return None
    try:
        size = _size_from(head)
        if size is None and len(head) >= HEAD_BYTES:
            whole = _bytes(path)
            size = _size_from(whole) if whole else None
        if size is not None:
            return size
    except ImportError:
        pass
    try:
        from PIL import Image

        with Image.open(path) as img:
            return img.size
    except (ImportError, OSError, ValueError):
        return None


# A huge picture is held at a size a PC can carry. A 12,000 x 12,000 PNG took 1.9 GB while it was decoded and
# kept 600 MB, and SprigCast was ended for memory on a 2.3 GB PC (sim PC, 2026-11-28). Above MOST_PIXELS it is
# scaled down as it is read (it still fills the same place in the bloom: the source keeps the file's own size);
# above REFUSE_PIXELS it isn't read at all, because even reading it once needs more than a small PC has.
MOST_PIXELS = 4096 * 4096  # 67 MB as RGBA; a 4K canvas is 8.3 million pixels
REFUSE_PIXELS = 100_000_000
_refused: set[str] = set()  # said once per file
_missing_said: set[tuple[str, str]] = set()  # (path, reason): said once


def fit_pixels(width: int, height: int) -> tuple[int, int]:
    """The size a picture of width x height is held at: its own, or scaled to MOST_PIXELS with its shape."""
    if width <= 0 or height <= 0 or width * height <= MOST_PIXELS:
        return width, height
    scale = (MOST_PIXELS / (width * height)) ** 0.5
    return max(1, int(width * scale)), max(1, int(height * scale))


def too_large(path: Path, size: tuple[int, int] | None) -> bool:
    """Whether the picture is past REFUSE_PIXELS; the log says so once, with what to do."""
    if size is None or size[0] * size[1] <= REFUSE_PIXELS:
        return False
    if str(path) not in _refused:
        _refused.add(str(path))
        import logging

        logging.getLogger(__name__).warning(
            "picture %s is %d x %d (%d megapixels): too large to load. Save a copy under 10,000 pixels a side "
            "and use that", path.name, size[0], size[1], size[0] * size[1] // 1_000_000)
    return True


def load_rgba(path: Path) -> np.ndarray | None:
    """The picture as H x W x 4 RGBA bytes (scaled to MOST_PIXELS if it is larger), or None if it can't be read
    or is too large to load."""
    size = image_size(path)
    if too_large(path, size):
        return None
    held = fit_pixels(*size) if size is not None else None
    scaled = held is not None and held != size
    try:
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QImage, QImageIOHandler

        data = _bytes(path)
        if not data:
            return None
        reader = _reader(data)
        if scaled:
            turned = reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90
            reader.setScaledSize(QSize(held[1], held[0]) if turned else QSize(*held))  # in the file's own turn
        image = reader.read()
        if not image.isNull():
            image = image.convertToFormat(QImage.Format.Format_RGBA8888)
            w, h = image.width(), image.height()
            rows = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(h, image.bytesPerLine())
            return rows[:, : w * 4].reshape(h, w, 4).copy()
    except ImportError:
        pass
    try:
        from PIL import Image  # formats Qt has no plugin for

        with Image.open(path) as img:
            if scaled:
                img.draft("RGB", held)  # a JPEG is decoded smaller to begin with
                img = img.resize(held)
            return np.asarray(img.convert("RGBA"), dtype=np.uint8).copy()
    except (ImportError, OSError, ValueError):
        return None


DECODE_ASIDE = True  # a picture shown again is decoded on a worker (tests turn it off)


@register("image")
class ImageSource(Source):
    sleeps = True  # an image no scene on screen shows keeps no texture; it is decoded again when shown
    slow_wake = True  # a bloom switch waits the tick it takes to decode it again, so it never pops in late

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._size = _MISSING
        self._pending = True  # the compositor needs the pixels (again)
        self._decoding = None  # a Future: the picture being decoded on a worker after a wake (DECODE_ASIDE)
        self._measure()

    def _path(self) -> Path:
        return resolve(str(self.settings.get("path", "")))

    def _measure(self) -> None:
        self._size = image_size(self._path()) or _MISSING
        self._pending = True
        self._decoding = None  # another picture now: a decode of the old one is let go

    def update(self, settings: dict[str, Any]) -> None:
        old = self.settings.get("path")
        super().update(settings)
        if settings.get("path") != old:
            self._measure()
            if DECODE_ASIDE and not self.asleep:  # another picture by bloom: decoded off the render thread
                from sprigcast.core import workers

                self._decoding = workers.picture(load_rgba, self._path(), name="picture decode")

    def wake(self) -> None:
        self._pending = True  # the texture was dropped while nothing showed this image
        # Decoded again on a worker: a switch to a bloom full of pictures decoded them all in one frame on the PC
        # (2026-11-17 heavy run, "sources" 75-88 ms). Until it's there the switch keeps showing the old bloom
        # (slow_wake: Engine._still_waking waits for its texture), so it never pops in late.
        if DECODE_ASIDE:
            from sprigcast.core import workers

            self._decoding = workers.picture(load_rgba, self._path(), name="picture decode")

    def why_missing(self) -> str:
        """Why the picture can't be shown, as the Sources list and the Control API word it."""
        name = str(self.settings.get("path", "") or "").strip()
        if not name:
            return "no picture picked"
        path = self._path()
        if waits_for_mac(path):
            return "waiting for macOS to let SprigCast read it"
        if not path.is_file():
            return "file not found"
        size = image_size(path)
        if size is not None and size[0] * size[1] > REFUSE_PIXELS:
            return f"too large to load ({size[0]:,} x {size[1]:,}): use a copy under 10,000 pixels a side"
        return "can't be read as a picture"

    def _say_missing(self) -> None:
        """The reason goes in the source's state, and in the log once per file and reason: a 12,000 x 12,000
        picture showed the checker with state "ok" and nothing in the log (sim PC, 2026-11-28)."""
        self.status = why = self.why_missing()
        said = (str(self.settings.get("path", "")), why)
        if said not in _missing_said:
            _missing_said.add(said)
            import logging

            logging.getLogger(__name__).warning("picture source %s shows the missing-picture pattern: %s",
                                                self.id, why)

    def sleep(self) -> None:
        self._decoding = None  # a decode still running is let go when it ends

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    def video_frame(self) -> np.ndarray | None:
        if not self._pending:
            return None
        decoding = self._decoding
        if decoding is not None:
            if not decoding.done():
                return None
            self._decoding = None
            try:
                frame = decoding.result()
            except Exception:  # noqa: BLE001 (logged by the worker)
                frame = None
        elif DECODE_ASIDE:
            # Its first picture on a worker too (asked here, when something first shows it, so pictures nothing shows
            # are never decoded): decoded on the render thread, one picture held a frame 215.9 ms on a light PC
            # (Mikedog151, 2026-11-23).
            from sprigcast.core import workers

            self._decoding = workers.picture(load_rgba, self._path(), name="picture decode")
            return None
        else:
            frame = load_rgba(self._path())
        self._pending = False
        if frame is None:
            self._say_missing()
            frame = _missing()
        else:
            self.status = "ok"
        shape = (frame.shape[1], frame.shape[0])
        if fit_pixels(*self._size) != shape:  # (a picture held smaller keeps its own size: its place in the bloom)
            self._size = shape
        return frame  # the GPU texture keeps the pixels; no copy stays in RAM
