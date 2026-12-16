"""A local web page comes in at the size it's built for (user 2026-12-16)."""

from sprigcast.core.page_size import declared_size


def _page(tmp_path, html: str):
    path = tmp_path / "alert.html"
    path.write_text(html, encoding="utf-8")
    return path


def test_the_body_size_is_the_pages(tmp_path):
    assert declared_size(_page(tmp_path, "<style>html, body { margin: 0; width: 800px; height: 450px; }</style>")) \
        == (800, 450)


def test_a_viewport_with_both_sides(tmp_path):
    html = '<meta name="viewport" content="width=1080, height=1920"><style>body{width:10px;height:10px}</style>'
    assert declared_size(_page(tmp_path, html)) == (1080, 1920)


def test_the_first_box_when_the_body_says_nothing(tmp_path):
    html = "<style>body{margin:0} #alert { width: 640px; height: 260px; } .x { max-width: 9px; height: 9px }</style>"
    assert declared_size(_page(tmp_path, html)) == (640, 260)


def test_nothing_stated_or_no_file(tmp_path):
    assert declared_size(_page(tmp_path, "<style>body{width:100%;height:100vh}</style>")) is None
    assert declared_size(tmp_path / "gone.html") is None
