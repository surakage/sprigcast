"""winget (Windows) and Homebrew (Mac) install files for a public SprigCast version (user, 2026-12-09, A2).

Usage: package_managers.py <version> <folder with the release's files> <out folder> [--base URL]

Reads the release's SHA256.txt and SHA256-macos-*.txt (the installer workflow writes them) and writes:
  winget/Slothbloom.SprigCast.yaml, .installer.yaml, .locale.en-US.yaml   (a winget-pkgs submission)
  homebrew/sprigcast.rb                                                    (a cask for a Homebrew tap)
Downloads point at the website (--base, default https://sprigcast.slothbloom.com/download), never GitHub: people
see these addresses in `winget show` and in the cask. The website hands out the same files as the release.
Nothing is submitted from here: the files go with the run, and the winget/Homebrew pull requests are made by hand.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

PACKAGE_ID = "Slothbloom.SprigCast"
APP_ID = "{6F0D2B1E-5C83-4E8B-9D57-3A2C5F1B7E44}_is1"  # sprigcast.iss AppId: what Apps & features lists
SITE = "https://sprigcast.slothbloom.com"
DEFAULT_BASE = f"{SITE}/download"
SUMMARY = "A lightweight streaming app with horizontal and vertical canvases and easy multistreaming."
DESCRIPTION = ("SprigCast streams and records with a horizontal and a vertical canvas at once, sends one stream to "
               "Twitch, YouTube, Kick and more together, and stays light enough for older PCs.")
TAGS = ["streaming", "recording", "multistream", "twitch", "youtube", "obs-alternative"]
MANIFEST_VERSION = "1.9.0"
MIN_MACOS = ":sonoma"  # macOS 14+ (MEMORY: compatibility)


def hashes(text: str) -> dict[str, str]:
    """'<sha256>  <file>' (or '<sha256> *<file>') lines -> {file: sha256}."""
    found = {}
    for line in text.splitlines():
        match = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if match:
            found[Path(match.group(2)).name] = match.group(1).lower()
    return found


def all_hashes(folder: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    for path in sorted(folder.glob("SHA256*.txt")):
        found.update(hashes(path.read_text(encoding="utf-8-sig")))
    return found


def winget(version: str, sha: dict[str, str], base: str) -> dict[str, str]:
    setup = f"SprigCast-Setup-{version}.exe"
    if setup not in sha:
        raise SystemExit(f"{setup} isn't in the release's SHA256.txt")
    url = f"{base}/{version}/{setup}"
    head = f"# Created by SprigCast's packaging/package_managers.py\nPackageIdentifier: {PACKAGE_ID}\nPackageVersion: {version}\n"
    tail = f"ManifestVersion: {MANIFEST_VERSION}\n"
    installers = ""
    # Setup installs just for you by default (no admin prompt) or for everyone with /ALLUSERS; /NOCAMERA=1 so an
    # install nobody watches never waits on Windows' permission prompt (Settings > Output > Virtual camera sets it up).
    for scope, switch in (("user", "/CURRENTUSER"), ("machine", "/ALLUSERS")):
        installers += (f"- Architecture: x64\n  Scope: {scope}\n  InstallerUrl: {url}\n  InstallerSha256: {sha[setup].upper()}\n"
                       f"  InstallerSwitches:\n    Custom: {switch} /NOCAMERA=1\n")
    installer = (head + "InstallerType: inno\nUpgradeBehavior: install\nMinimumOSVersion: 10.0.17763.0\n"
                 f"ProductCode: '{APP_ID}'\nAppsAndFeaturesEntries:\n- DisplayName: SprigCast\n  Publisher: Slothbloom\n"
                 f"  ProductCode: '{APP_ID}'\nInstallers:\n{installers}ManifestType: installer\n" + tail)
    tags = "".join(f"- {t}\n" for t in TAGS)
    locale = (head + "PackageLocale: en-US\nPublisher: Slothbloom\n"
              f"PublisherUrl: {SITE}\nPublisherSupportUrl: {SITE}\nPackageName: SprigCast\nPackageUrl: {SITE}\n"
              f"License: GPL-3.0\nLicenseUrl: {SITE}/source\nShortDescription: {SUMMARY}\nDescription: {DESCRIPTION}\n"
              f"ReleaseNotesUrl: {SITE}/changelog\nTags:\n{tags}ManifestType: defaultLocale\n" + tail)
    root = head + "DefaultLocale: en-US\nManifestType: version\n" + tail
    return {f"{PACKAGE_ID}.yaml": root, f"{PACKAGE_ID}.installer.yaml": installer,
            f"{PACKAGE_ID}.locale.en-US.yaml": locale}


def cask(version: str, sha: dict[str, str], base: str) -> str:
    arm, intel = f"SprigCast-{version}-macos-arm64.dmg", f"SprigCast-{version}-macos-x86_64.dmg"
    missing = [name for name in (arm, intel) if name not in sha]
    if missing:
        raise SystemExit(f"No SHA-256 for {', '.join(missing)} (SHA256-macos-*.txt)")
    return f'''# Created by SprigCast's packaging/package_managers.py
cask "sprigcast" do
  arch arm: "arm64", intel: "x86_64"

  version "{version}"
  sha256 arm:   "{sha[arm]}",
         intel: "{sha[intel]}"

  url "{base}/#{{version}}/SprigCast-#{{version}}-macos-#{{arch}}.dmg"
  name "SprigCast"
  desc "{SUMMARY.rstrip('.')}"
  homepage "{SITE}"

  livecheck do
    url "{SITE}"
    regex(/SprigCast[._-]v?(\\d+(?:\\.\\d+)+)[._-]macos/i)
  end

  depends_on macos: ">= {MIN_MACOS}"

  app "SprigCast.app"

  zap trash: [
    "~/Library/Application Support/Slothbloom/SprigCast",
    "~/Library/Caches/Slothbloom/SprigCast",
    "~/Library/Preferences/Slothbloom/SprigCast",
    "~/Library/Preferences/com.slothbloom.SprigCast.plist",
  ]
end
'''


def main() -> int:
    args = sys.argv[1:]
    base = DEFAULT_BASE
    if "--base" in args:
        i = args.index("--base")
        base = args[i + 1].rstrip("/")
        del args[i:i + 2]
    version, folder, out = args[0].removeprefix("v"), Path(args[1]), Path(args[2])
    sha = all_hashes(folder)
    (out / "winget").mkdir(parents=True, exist_ok=True)
    for name, text in winget(version, sha, base).items():
        (out / "winget" / name).write_text(text, encoding="utf-8")
    (out / "homebrew").mkdir(parents=True, exist_ok=True)
    (out / "homebrew" / "sprigcast.rb").write_text(cask(version, sha, base), encoding="utf-8")
    print(f"winget and Homebrew files for {version} in {out} (downloads from {base})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
