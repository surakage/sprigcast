"""The status drop-down under the header's status pill (0.8 flat, Petal set 6)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_a_place_line_says_only_what_is_measured():
    from sprigcast.app import status_drop as sd

    ready = sd.place_line("Twitch", "twitch", None, output_id="a")
    assert (ready["sub"], ready["rate"], ready["level"]) == ("Ready", "", "off")
    fine = sd.place_line("YouTube", "youtube", {"size": "1920x1080", "fps": 60, "backlog_s": 0.2}, 6000, 6000)
    assert (fine["sub"], fine["rate"], fine["level"]) == ("1080p · 60 fps", "6,000 kbps", "good")
    short = sd.place_line("TikTok", "tiktok", {"size": "720x1280", "fps": 30, "backlog_s": 2.5}, 2100, 3000)
    assert (short["sub"], short["rate"], short["level"]) == ("Upload Is Short", "2,100 of 3,000 kbps", "watch")
    bad = sd.place_line("TikTok", "tiktok", {"size": "720x1280", "fps": 30, "backlog_s": 2.5}, 2100, 3000, True)
    assert bad["sub"] == "Dropping Frames · Upload Is Short" and bad["level"] == "bad"


def test_dropping_frames_only_while_it_still_drops():
    from sprigcast.app.status_drop import DROP_WINDOW_S, PlaceWatch

    watch = PlaceWatch()
    assert not watch.dropping("a", 5)  # one reading: nothing to compare
    assert watch.dropping("a", 9)
    for _ in range(DROP_WINDOW_S):
        last = watch.dropping("a", 9)
    assert not last  # none lost for a whole minute


def test_the_panel_offers_the_troubled_place_and_garden_check():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import status_drop as sd

    app = QApplication.instance() or QApplication([])
    opened = []
    places = [sd.place_line("Twitch", "twitch", {"size": "1280x720", "fps": 60}, 4500, output_id="a"),
              sd.place_line("TikTok", "tiktok", {"size": "720x1280", "fps": 30}, 2100, 3000, True, "c")]
    drop = sd.StatusDrop(lambda: {"word": "Struggling", "cause": "TikTok dropped frames.", "places": places,
                                  "pc": {"CPU": ("34%", "")}}, opened.append, lambda: opened.append("garden"))
    drop.refresh()
    assert drop.word.text() == "Struggling" and drop.places_bar.note.text() == "2 Live"
    assert drop.numbers["CPU"].text() == "34%" and drop.numbers["Disk"].text() == "—"
    assert not drop.place_button.isHidden() and drop.place_button.text() == "TikTok Settings"
    drop.place_button.click()
    assert opened == ["c"]
    drop.deleteLater()
    app.processEvents()


def test_a_place_that_cant_go_live_says_why_not_ready():
    """(Petal, build 16) Twitch said Ready with no stream key while the pill said Offline: it says what the
    Destinations card says."""
    from sprigcast.app import status_drop as sd

    keyless = sd.place_line("Twitch", "twitch", None, output_id="a", issue="Needs a stream key")
    assert (keyless["sub"], keyless["level"]) == ("Needs a Stream Key", "watch")
