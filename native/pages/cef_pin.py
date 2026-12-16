"""The CEF build SprigCastPages is made with (native/pages/cef.json), looked up in CEF's own build index.

    python native/pages/cef_pin.py url <platform>     prints "<url> <sha1>" for the pinned version
                                                      (platform: windows64, linux64, linuxarm64, macosx64, macosarm64)
    python native/pages/cef_pin.py newest             prints the newest stable version
    python native/pages/cef_pin.py bump               pins the newest stable version; prints it if it changed

Standard library only. CEF's index (cef-builds.spotifycdn.com) is what CEF's own download page reads.
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

INDEX = "https://cef-builds.spotifycdn.com/index.json"
BUILDS = "https://cef-builds.spotifycdn.com/"
PIN = Path(__file__).with_name("cef.json")


def index() -> dict:
    with urllib.request.urlopen(INDEX, timeout=60) as answer:
        return json.load(answer)


def newest(builds: dict, platform: str = "windows64") -> str:
    return next(b["cef_version"] for b in builds[platform]["versions"] if b.get("channel") == "stable")


def minimal(builds: dict, platform: str, version: str) -> tuple[str, str]:
    for build in builds[platform]["versions"]:
        if build["cef_version"] == version:
            file = next(f for f in build["files"] if f["type"] == "minimal")
            return BUILDS + file["name"], file["sha1"]
    raise SystemExit(f"CEF {version} has no {platform} build in CEF's index")


def main(argv: list[str]) -> int:
    pin = json.loads(PIN.read_text())
    what = argv[1] if len(argv) > 1 else ""
    if what == "url" and len(argv) > 2:
        url, sha1 = minimal(index(), argv[2], pin["version"])
        print(url, sha1)
    elif what == "newest":
        print(newest(index()))
    elif what == "bump":
        builds = index()
        version = newest(builds)
        for platform in ("windows64", "linux64", "macosx64", "macosarm64"):
            minimal(builds, platform, version)  # every system has it before it is pinned
        if version != pin["version"]:
            pin["version"] = version
            PIN.write_text(json.dumps(pin, indent=2) + "\n")
            print(version)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
