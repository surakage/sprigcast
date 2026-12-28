"""(user 12-27) A plugin's sample shows on Build only while its right-click Show Sample is on, or for a Preview."""
import time
from types import SimpleNamespace

from sprigcast.app import main_window


def test_samples_hidden_until_shown():
    window = SimpleNamespace(_samples_shown={"b"}, _previewing={"c": ("moment", time.monotonic() + 5),
                                                                "d": ("moment", time.monotonic() - 1)},
                             collection=SimpleNamespace(sources=[SimpleNamespace(id="e", name="Alerts")]))
    window._shown_samples = lambda: window._samples_shown
    samples = {k: (None, k) for k in "abcd"}
    got = main_window.MainWindow._samples_on(window, samples)
    assert set(got) == {"b", "c"}  # b switched on, c previewing; a never asked, d's preview is over


def test_a_plugin_drawing_its_own_card_gets_the_edge_only_and_its_card_follows():
    """Alerts, Roll Call... draw their Build card themselves: Show Sample holds it up, the canvas adds the edge."""
    from sprigcast.core import showing

    window = SimpleNamespace(_samples_shown={"e"}, _previewing={}, _all_samples={},
                             collection=SimpleNamespace(sources=[SimpleNamespace(id="e", name="Alerts")]))
    window._shown_samples = lambda: window._samples_shown
    assert main_window.MainWindow._samples_on(window, {}) == {"e": (None, "Alerts")}
    assert main_window.MainWindow._edge_only(window) == {"e"}
    old = showing.EDITING, showing.SAMPLES
    try:
        showing.EDITING, showing.SAMPLES = True, {"e"}
        assert showing.editing("e") and not showing.editing("f")
        card = showing.Showing(owner="f")
        assert card.step(False) == 0.0  # Show Sample off: not held up in Build
    finally:
        showing.EDITING, showing.SAMPLES = old
