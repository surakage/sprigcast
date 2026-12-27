"""(user 12-27) A plugin's sample shows on Build only while its right-click Show Sample is on, or for a Preview."""
import time
from types import SimpleNamespace

from sprigcast.app import main_window


def test_samples_hidden_until_shown():
    window = SimpleNamespace(_samples_shown={"b"}, _previewing={"c": ("moment", time.monotonic() + 5),
                                                                "d": ("moment", time.monotonic() - 1)})
    window._shown_samples = lambda: window._samples_shown
    samples = {k: (None, k) for k in "abcd"}
    got = main_window.MainWindow._samples_on(window, samples)
    assert set(got) == {"b", "c"}  # b switched on, c previewing; a never asked, d's preview is over
