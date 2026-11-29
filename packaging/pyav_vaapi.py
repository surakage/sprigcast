"""PyAV with VA-API for the Linux download (.github/workflows/pyav-vaapi.yml).

PyPI's av wheel carries an FFmpeg built by pyav-ffmpeg's script without VA-API, so AMD and Intel graphics cards
can't encode on Linux the way OBS lets them. The workflow builds the same FFmpeg from the same pyav-ffmpeg tag
with --enable-vaapi added, then the same PyAV against it. This file holds its two small steps:

    python pyav_vaapi.py patch <pyav-ffmpeg>/scripts/build-ffmpeg.py
        adds --enable-vaapi (and --disable-xlib, as PyPI's build has no X11) to FFmpeg's configure line
    python pyav_vaapi.py check <pypi-codecs.json> <pyav version>
        run by the Python that has the new wheel: same av version, every codec PyPI's wheel has, the VA-API
        encoders, and the same licence as PyPI's FFmpeg
    python pyav_vaapi.py dump <out.json>
        run by a Python with PyPI's wheel: writes its codecs and licence for "check"
"""
from __future__ import annotations

import ctypes
import glob
import json
import os
import sys

ANCHOR = '"--enable-zlib",'
VAAPI_ENCODERS = ("h264_vaapi", "hevc_vaapi")


def patch(script: str) -> None:
    text = open(script, encoding="utf-8").read()
    if "--enable-vaapi" in text:
        print("build-ffmpeg.py already has --enable-vaapi")
        return
    if text.count(ANCHOR) != 1:
        raise SystemExit(f"build-ffmpeg.py changed: expected one {ANCHOR} line to add --enable-vaapi after")
    line = next(l for l in text.splitlines() if ANCHOR in l)
    indent = line[: len(line) - len(line.lstrip())]
    # --disable-xlib: libva-devel pulls libX11 into the image, and FFmpeg would then link libva-x11 and libX11,
    # which PyPI's build doesn't (its image has no X11). VA-API reaches the card through DRM (/dev/dri) anyway.
    text = text.replace(
        line,
        f'{line}\n{indent}"--enable-vaapi" if plat == "Linux" else "--disable-vaapi",\n{indent}"--disable-xlib",',
    )
    open(script, "w", encoding="utf-8").write(text)
    print("added --enable-vaapi to FFmpeg's configure line")


def _ffmpeg() -> tuple[str, str]:
    """The licence and configure line of the FFmpeg the imported av carries."""
    import av

    here = os.path.dirname(av.__file__)
    found = glob.glob(os.path.join(os.path.dirname(here), "av.libs", "libavcodec*"))
    if not found:
        raise SystemExit("no libavcodec in av.libs")
    lib = ctypes.CDLL(found[0])
    lib.avcodec_license.restype = ctypes.c_char_p
    lib.avcodec_configuration.restype = ctypes.c_char_p
    return lib.avcodec_license().decode(), lib.avcodec_configuration().decode()


def dump(out: str) -> None:
    import av

    licence, configure = _ffmpeg()
    data = {"av": av.__version__, "codecs": sorted(av.codecs_available), "licence": licence, "configure": configure}
    json.dump(data, open(out, "w"), indent=1)
    print(f"PyPI's av {av.__version__}: {len(data['codecs'])} codecs, {licence}")


def check(pypi_json: str, version: str) -> None:
    import av

    pypi = json.load(open(pypi_json))
    licence, configure = _ffmpeg()
    have = set(av.codecs_available)
    problems = []
    if av.__version__ != version:
        problems.append(f"av is {av.__version__}, not {version}")
    lost = sorted(set(pypi["codecs"]) - have)
    if lost:
        problems.append("codecs PyPI's wheel has and this one lacks: " + ", ".join(lost))
    missing = [name for name in VAAPI_ENCODERS if name not in have]
    if missing:
        problems.append("no VA-API encoders: " + ", ".join(missing))
    if licence != pypi["licence"]:
        problems.append(f"licence changed: PyPI's is {pypi['licence']!r}, this one is {licence!r}")
    print("configure:", configure)
    print("licence:", licence)
    print("new codecs:", ", ".join(sorted(have - set(pypi["codecs"]))))
    if problems:
        raise SystemExit("\n".join(problems))
    print(f"av {av.__version__} with VA-API: OK ({len(have)} codecs, all of PyPI's kept)")


if __name__ == "__main__":
    command, *rest = sys.argv[1:] or ["?"]
    if command == "patch" and len(rest) == 1:
        patch(rest[0])
    elif command == "dump" and len(rest) == 1:
        dump(rest[0])
    elif command == "check" and len(rest) == 2:
        check(rest[0], rest[1])
    else:
        raise SystemExit(__doc__)
