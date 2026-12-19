"""The file pickers (Open, Save, Choose Folder) count as a question the streamer answers in their own time.

(Mikedog151, build 20) "the window held 1.2-4.9 s" at QFileDialog.getOpenFileName, 19 times while he looked for a
sound file, and "6.1 s" choosing a picture: the system's own file window keeps the beat from coming while it's up,
so his browsing read as SprigCast stuck. pacing.waiting_on_user() tells the watch it isn't.
"""

from __future__ import annotations

import functools

PICKERS = ("getOpenFileName", "getOpenFileNames", "getSaveFileName", "getExistingDirectory", "getOpenFileUrl",
           "getOpenFileUrls", "getSaveFileUrl", "getExistingDirectoryUrl")


def quiet_file_pickers() -> None:
    """Wrap QFileDialog's own pickers once, for every caller in the app."""
    from PySide6.QtWidgets import QFileDialog

    from sprigcast.core import pacing

    for name in PICKERS:
        picker = getattr(QFileDialog, name, None)
        if picker is None or getattr(picker, "_sprigcast_quiet", False):
            continue

        @functools.wraps(picker)
        def quiet(*args, _picker=picker, **kwargs):
            with pacing.waiting_on_user():
                return _picker(*args, **kwargs)

        quiet._sprigcast_quiet = True
        setattr(QFileDialog, name, staticmethod(quiet))
