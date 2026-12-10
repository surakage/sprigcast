"""A page leaf's refused requests and failing video reach the log (YouTube's "Something went wrong" after ~40 s
left nothing in it: Dew, 0.6 test builds 4-5). Only status, host and kind: never a path or query."""

from sprigcast.app import browser_host, page_requests


def test_the_page_says_refused_requests_and_video_errors_as_console_errors():
    js = page_requests.NET_JS
    assert 'observe({type: "resource", buffered: true})' in js and "responseStatus" in js
    assert "s >= 400" in js and "host(e.name)" in js and "e.name}" not in js  # the host only
    assert "HTMLMediaElement" in js and "v.error.code" in js
    assert browser_host.NET_JS is js


def test_its_lines_are_logged_with_the_page_errors():
    words = browser_host.console_words("SprigCast: a request came back 403: rr3---sn-abc.googlevideo.com (fetch)")
    assert words == "SprigCast: a request came back 403: rr3---sn-abc.googlevideo.com (fetch)"
