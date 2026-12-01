"""HDR capture cards: the "HDR game to SDR" look follows the picture by itself (user 2026-12-01).

A console in HDR through a capture card sends PQ (HDR10) or HLG pictures; shown as they are they look washed out
and grey (the PC's HD60 X with a PS5, 2026-11-24). The Mood filter's "HDR game to SDR" look puts them right
(tester/hdr-look-45465228828-2026-11-24.md). Until now the streamer had to know that and add it.

Now, when a camera or capture card tags its picture HDR (the engine reads it from the device, media.cpp; Python's
reader from the frame), SprigCast adds that Mood filter itself, marked AUTO, and takes it off again when the
picture is SDR. It's an ordinary filter the streamer sees in Filters: switching it off keeps it off, and removing
it while the picture is HDR stops the following for that source (FOLLOW in its settings).

Same on Windows, macOS and Linux.
"""

from __future__ import annotations

import logging

from sprigcast.core.scene import Filter, SourceConfig, new_filter_id

log = logging.getLogger(__name__)

AUTO = "auto_hdr"  # in a Mood filter's settings: SprigCast added it for an HDR picture
FOLLOW = "hdr_follow"  # in a source's settings: False once the streamer removed the one SprigCast added
LOOK = "hdr_sdr"
NAME = "HDR game to SDR"
PQ, HLG = 1, 2  # sc_media_info.hdr; 0 is SDR or untagged

_added: set[str] = set()  # source ids SprigCast gave the filter to this run


def hdr_of_trc(trc) -> int:
    """FFmpeg's transfer number (a frame's color_trc) as PQ, HLG or 0."""
    try:
        value = int(trc or 0)
    except (TypeError, ValueError):
        return 0
    return PQ if value == 16 else HLG if value == 18 else 0  # AVCOL_TRC_SMPTE2084, AVCOL_TRC_ARIB_STD_B67


def _lists(source: SourceConfig) -> list[list[Filter]]:
    return [source.filters, *source.canvas_filters.values()]


def _own_look(source: SourceConfig) -> bool:
    """The streamer's own HDR look (not SprigCast's): nothing to add."""
    return any(f.kind == "lut" and f.settings.get("look") == LOOK and not f.settings.get(AUTO)
               for filters in _lists(source) for f in filters)


def _auto(source: SourceConfig) -> list[tuple[list[Filter], Filter]]:
    return [(filters, f) for filters in _lists(source) for f in filters if f.kind == "lut" and f.settings.get(AUTO)]


def follow(source: SourceConfig, hdr: int) -> bool:
    """Add or take off SprigCast's HDR look as the picture is HDR or SDR. True when the source changed."""
    if source.kind != "camera" or source.settings.get(FOLLOW) is False:
        return False
    auto = _auto(source)
    if hdr:
        if auto or _own_look(source):
            return False
        if source.id in _added:  # it was added this run and is gone: the streamer removed it
            source.settings[FOLLOW] = False
            log.info("%s: the HDR look was removed; it isn't added again for this source", source.id)
            return True
        from sprigcast.core.filters import filter_kind

        kind = filter_kind("lut")
        settings = dict(kind.defaults) if kind is not None else {}
        settings.update({"look": LOOK, "amount": 100, AUTO: True})
        taken = {f.id for filters in _lists(source) for f in filters}
        for filters in _lists(source):
            filters.append(Filter(id=new_filter_id(taken), kind="lut", name=NAME, settings=settings))
        _added.add(source.id)
        log.info("%s: the picture is HDR (%s): the HDR game to SDR look is on", source.id,
                 "PQ" if hdr == PQ else "HLG")
        return True
    if not auto:
        return False
    for filters, f in auto:
        filters.remove(f)
    _added.discard(source.id)
    log.info("%s: the picture is SDR again: the HDR look is off", source.id)
    return True
