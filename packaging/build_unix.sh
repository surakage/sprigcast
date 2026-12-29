#!/usr/bin/env bash
# Builds the SprigCast test download for Linux or macOS, the way build_windows.ps1 does for Windows: a private
# copy of Python with SprigCast installed into it. No freezing step, so plugins and lazy imports work as they
# do from source. SprigCast draws with the Python engine on these systems (the C++ engine is Windows-only).
#
# Needs: uv on PATH. Output, in packaging/out:
#   Linux:  SprigCast-<version>-linux-<arch>.tar.gz    (unpack, run SprigCast/SprigCast)
#           SprigCast-<version>-linux-<arch>.AppImage  (the same, as one file: make it runnable and open it)
#   macOS:  SprigCast-<version>-macos-<arch>.zip       (unpack, open SprigCast.app; signed and notarized when
#           MACOS_SIGN_IDENTITY and the notary key are set, see macos_sign.sh, else signed ad hoc)
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
build="$here/build"
out="$here/out"
rm -rf "$build" "$out"
mkdir -p "$build" "$out"

case "$(uname -s)" in
  Linux) system=linux ;;
  Darwin) system=macos ;;
  *) echo "build_unix.sh builds on Linux and macOS only" >&2; exit 1 ;;
esac
arch="$(uname -m)"
[ "$arch" = "aarch64" ] && arch=arm64

# 1. A standalone Python 3.12 (the same builds uv uses), moved to build/python.
uv python install 3.12 --install-dir "$build/pythons"
home312="$(find "$build/pythons" -maxdepth 1 -type d -name 'cpython-3.12.*' | head -n 1)"
[ -x "$home312/bin/python3.12" ] || { echo "uv didn't install a standalone Python 3.12" >&2; exit 1; }
mv "$home312" "$build/python"
python="$build/python/bin/python3.12"

# 2. SprigCast and its locked dependencies into that Python.
(cd "$root" && uv export --frozen --no-dev --no-hashes --no-emit-project -o "$build/requirements.txt")
uv pip install --python "$python" --break-system-packages -r "$build/requirements.txt"
uv pip install --python "$python" --break-system-packages --no-deps "$root"
site="$("$python" -c "import sprigcast, os; print(os.path.dirname(os.path.dirname(sprigcast.__file__)))")"

# 2a. On Linux (x86_64), PyAV with VA-API in place of PyPI's (pyav_vaapi.json): AMD and Intel graphics cards encode
#     H.264 and HEVC. Same av version, same codecs and licence plus the VA-API encoders (checked when it was built).
#     libva itself stays the PC's own; its fallback copy is packed in step 4 for a PC without one.
vaapi_fallback=""
dmg=""  # the Mac disk image's name (step 4)
if [ "$system" = linux ] && [ "$arch" = x86_64 ] && [ -f "$here/pyav_vaapi.json" ]; then
  read -r tag wheel wheel_sha fallback fallback_sha want_av < <("$python" - "$here/pyav_vaapi.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print(d["tag"], d["wheel"]["name"], d["wheel"]["sha256"], d["fallback"]["name"], d["fallback"]["sha256"], d["av"])
PY
)
  locked="$("$python" -c "import importlib.metadata as m; print(m.version('av'))")"
  [ "$locked" = "$want_av" ] || { echo "uv.lock has av $locked but pyav_vaapi.json pins $want_av: build that version first" >&2; exit 1; }
  base="https://github.com/surakage/sprigcast/releases/download/$tag"
  mkdir -p "$build/vaapi"
  curl -fsSL --retry 4 -o "$build/vaapi/$wheel" "$base/$wheel"
  curl -fsSL --retry 4 -o "$build/vaapi/$fallback" "$base/$fallback"
  (cd "$build/vaapi" && printf '%s  %s\n%s  %s\n' "$wheel_sha" "$wheel" "$fallback_sha" "$fallback" | sha256sum -c -)
  uv pip install --python "$python" --break-system-packages --no-deps --reinstall "$build/vaapi/$wheel"
  vaapi_fallback="$build/vaapi/$fallback"
  echo "PyAV with VA-API: $tag"
fi

# 2b. The VST helper (native/vsthost, core/vst.py) in sprigcast/engine, where core/vst.py looks for it.
cmake -S "$root/native/vsthost" -B "$build/vsthost" -DCMAKE_BUILD_TYPE=Release
cmake --build "$build/vsthost" --config Release --target SprigCastVst -j 4
mkdir -p "$site/sprigcast/engine"
cp "$build/vsthost/SprigCastVst" "$build/vsthost/VST3-SDK-LICENSE.txt" "$site/sprigcast/engine/"

# 2b2. Live captions' helper (native/captions, store/live_captions.py): the helper, whisper.cpp's and ggml's libraries
#      and the processor variants, in sprigcast/engine/captions, where live_captions.helper_path looks.
cmake -S "$root/native/captions" -B "$build/captions" -DCMAKE_BUILD_TYPE=Release
cmake --build "$build/captions" --config Release --target captions -j 4
rm -rf "$site/sprigcast/engine/captions"
mkdir -p "$site/sprigcast/engine/captions"
cp -R "$build/captions/out/." "$site/sprigcast/engine/captions/"
rm -f "$site/sprigcast/engine/captions/"*parakeet*
# 2b2'. Web pages (native/pages, SprigCastPages): CEF on the pinned stable Chromium (native/pages/cef.json), in
#       sprigcast/engine/pages, where app/cef_pages.py looks; Qt WebEngine is then left out (prune_linux.py,
#       prune_mac.py). On a Mac it is SprigCastPages.app (CEF's framework and helper apps inside), for this Mac's chip.
mkdir -p "$site/sprigcast/engine"
rm -rf "$site/sprigcast/engine/pages"
if [ "$system" = linux ]; then
  cef_platform=linux64; [ "$arch" = arm64 ] && cef_platform=linuxarm64
  read -r cef_url cef_sha1 < <("$python" "$root/native/pages/cef_pin.py" url "$cef_platform")
  cmake -S "$root/native/pages" -B "$build/pages" -DCMAKE_BUILD_TYPE=Release -DCEF_URL="$cef_url" -DCEF_SHA1="$cef_sha1"
  cmake --build "$build/pages" --config Release -j 4
  cp -R "$build/pages/out" "$site/sprigcast/engine/pages"
  find "$site/sprigcast/engine/pages/locales" -type f ! -name en-US.pak -delete
  strip --strip-unneeded "$site/sprigcast/engine/pages/libcef.so" "$site/sprigcast/engine/pages/SprigCastPages"
else
  cef_arch="$arch"
  cef_platform=macosarm64; [ "$cef_arch" = x86_64 ] && cef_platform=macosx64
  read -r cef_url cef_sha1 < <("$python" "$root/native/pages/cef_pin.py" url "$cef_platform")
  cmake -S "$root/native/pages" -B "$build/pages" -DCMAKE_BUILD_TYPE=Release -DCMAKE_OSX_ARCHITECTURES="$cef_arch" \
    -DCEF_URL="$cef_url" -DCEF_SHA1="$cef_sha1"
  cmake --build "$build/pages" --config Release -j 4
  mkdir -p "$site/sprigcast/engine/pages"
  cp -R "$build/pages/out/SprigCastPages.app" "$site/sprigcast/engine/pages/"
  cp "$build/pages/out/LICENSE.txt" "$site/sprigcast/engine/pages/"
  # Only US English page texts (other languages fall back to it), as on Windows and Linux. The framework's
  # Resources is a link to Versions/A/Resources, and find doesn't go into a link it is given unless told to (-H):
  # without it this found nothing and every Mac download carried all ~50 MB of Chromium's page texts.
  find -H "$site/sprigcast/engine/pages/SprigCastPages.app/Contents/Frameworks/Chromium Embedded Framework.framework/Resources" \
    -maxdepth 1 -type d -name '*.lproj' ! -name 'en.lproj' ! -name 'en_US.lproj' ! -name 'Base.lproj' -exec rm -rf {} +
fi
echo "Web page helper (CEF): $(du -sh "$site/sprigcast/engine/pages" | cut -f1)"

# 2b'. The engine's parts without Direct3D (native/core: player, mixer, sound filters, writers) in sprigcast/engine,
#      where sprigcore.parts_path() looks: sound, files, recordings and streams run on the engine's threads.
cmake -S "$root/native/core" -B "$build/core" -DCMAKE_BUILD_TYPE=Release
cmake --build "$build/core" --config Release --target sprigcore -j 4
cp "$build"/core/libsprigcore.* "$site/sprigcast/engine/"

# 2b2. Live captions' helper (native/captions, store/live_captions.py): the helper, whisper.cpp's and ggml's libraries
#      and the processor variants, in sprigcast/engine/captions, where live_captions.helper_path looks.
cmake -S "$root/native/captions" -B "$build/captions" -DCMAKE_BUILD_TYPE=Release
cmake --build "$build/captions" --config Release --target captions -j 4
rm -rf "$site/sprigcast/engine/captions"
mkdir -p "$site/sprigcast/engine/captions"
cp -R "$build/captions/out/." "$site/sprigcast/engine/captions/"
rm -f "$site/sprigcast/engine/captions/"*parakeet*

# 2c. Android Screen's phone sound helper (android/sound), as build_windows.ps1 and phone-sound.yml build it: the
#     small jar SprigCast copies to the phone, next to android_screen.py where sources/android_screen.py looks.
sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
if [ -n "$sdk" ] && [ -d "$sdk/platforms" ] && [ -d "$sdk/build-tools" ] && command -v javac >/dev/null; then
  platform=$(ls -d "$sdk"/platforms/android-* 2>/dev/null | grep -E 'android-[0-9]+$' | sort -t- -k2 -n | tail -1)
  tools=$(ls -d "$sdk"/build-tools/* 2>/dev/null | grep -E '/[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1)
  [ -n "$platform" ] && [ -f "$platform/android.jar" ] && [ -x "$tools/d8" ] || { echo "The Android SDK has no platform or no d8" >&2; exit 1; }
  rm -rf "$build/sound"; mkdir -p "$build/sound/classes"
  javac -source 8 -target 8 -nowarn -encoding UTF-8 -classpath "$platform/android.jar" -d "$build/sound/classes" \
    $(find "$here/../android/sound/src" -name '*.java')
  "$tools/d8" --release --min-api 30 --output "$build/sound/sprigcast-sound.jar" $(find "$build/sound/classes" -name '*.class')
  cp "$build/sound/sprigcast-sound.jar" "$site/sprigcast/sources/"
  echo "Phone sound helper: $(wc -c < "$build/sound/sprigcast-sound.jar") bytes ($(basename "$platform"), build tools $(basename "$tools"))"
else
  echo "warning: no Android SDK (ANDROID_HOME) or javac: Android Screen won't bring the phone's sound" >&2
fi

# 3. Leave out what never runs on a user's PC: pip, Tk, tests, headers.
"$python" -m pip uninstall -y pip >/dev/null 2>&1 || true
rm -rf "$build/python/include" "$build/python/share" "$build/python/lib/python3.12/test" \
       "$build/python/lib/python3.12/tkinter" "$build/python/lib/python3.12/idlelib" \
       "$build/python/lib/python3.12/ensurepip" "$build/python/lib"/libtcl* "$build/python/lib"/libtk* \
       "$build/python/lib"/tcl* "$build/python/lib"/tk* "$build/python/lib"/itcl* "$build/python/lib"/thread*
rm -rf "$site/pip" "$site"/pip-*.dist-info
# Qt's own texts and Chromium's in other languages, and Qt's developer tools. Qt's own words (file picker buttons,
# a text box's menu) stay for the languages SprigCast speaks: the same files the Windows build keeps (prune.py
# QT_WORDS), so the two never drift apart.
qt="$site/PySide6"
keep_qm="$("$python" -I "$here/qt_words.py")"
for f in "$qt"/Qt/translations/*.qm; do
  [ -e "$f" ] || continue
  case " $keep_qm " in *" $(basename "$f") "*) ;; *) rm -f "$f" ;; esac
done
echo "Qt's own words kept: $(cd "$qt/Qt/translations" 2>/dev/null && ls $keep_qm 2>/dev/null | tr '\n' ' ')"
rm -f "$qt"/assistant "$qt"/designer "$qt"/linguist "$qt"/lrelease "$qt"/lupdate \
      "$qt"/qmlls "$qt"/qmlformat "$qt"/qmllint "$qt"/qmlcachegen "$qt"/qmltyperegistrar "$qt"/qmlimportscanner \
      "$qt"/balsam "$qt"/balsamui "$qt"/qsb "$qt"/svgtoqml
find "$qt" -path '*qtwebengine_locales*' -name '*.pak' ! -name 'en-US.pak' -delete 2>/dev/null || true
# Linux: the X11 helper libraries Qt's xcb plugin needs that a stock desktop may lack (Ubuntu has no
# libxcb-cursor, so under "Ubuntu on Xorg" Qt found no platform plugin and SprigCast didn't start). They go in
# Qt's own lib folder, which libQt6XcbQpa looks in first ($ORIGIN). Copied from the build image (Ubuntu 22.04,
# older than any desktop that runs this, and libxcb keeps its ABI).
if [ "$system" = linux ]; then
  for lib in libxcb-cursor.so.0 libxcb-icccm.so.4 libxcb-image.so.0 libxcb-keysyms.so.1 libxcb-render-util.so.0 \
             libxcb-util.so.1; do
    from="$( (/sbin/ldconfig -p || ldconfig -p) 2>/dev/null | awk -v n="$lib" '$1 == n && /x86-64/ { print $NF; exit }')"
    [ -n "$from" ] && [ -e "$from" ] || { echo "$lib isn't on the build machine: install it before building" >&2; exit 1; }
    cp -L "$from" "$qt/Qt/lib/$lib"
  done
  # Each one must now load from the download, not the build machine.
  for lib in libxcb-cursor.so.0 libxcb-image.so.0 libxcb-util.so.1; do
    ldd "$qt/Qt/lib/libQt6XcbQpa.so.6" | grep -q "$lib => $qt/Qt/lib/$lib" \
      || { echo "Qt's xcb library doesn't load the bundled $lib" >&2; exit 1; }
  done
  echo "X11 libraries bundled for Qt's xcb plugin (libxcb-cursor and five more)"
fi
find "$build/python" -type d \( -name tests -o -name test \) -path '*site-packages*' -prune -exec rm -rf {} + 2>/dev/null || true
# macOS: each Qt library keeps only this Mac's copy (PySide6's Mac wheels hold an Intel and an Apple-chip copy of
# everything, Qt WebEngine alone 530 MB), and only the Qt modules SprigCast uses stay, as on Windows (prune.py's
# lists). On the 6.12 wheels that takes PySide6 from 1.1 GB to under 0.4 GB. Runs before signing, so every file
# Apple sees is the one that ships.
if [ "$system" = macos ]; then
  "$python" -I "$here/prune_mac.py" "$build/python" "$arch"
fi
# Linux: the same Qt modules as Windows and Mac (prune_linux.py). The Linux download kept all of PySide6 until
# test build 48 (600 MB unpacked); this takes it to about 335 MB.
if [ "$system" = linux ]; then
  "$python" -I "$here/prune_linux.py" "$build/python"
fi
# The games' big pictures (87 MB) aren't in the download: a game fetches them when it's added (art_packs.py). The
# same packs as the Windows build makes, which its workflow puts on the art-packs release.
"$python" "$here/art_packs.py" make "$build/art-packs"
"$python" "$here/art_packs.py" take-out "$build/python/lib/python3.12/site-packages/sprigcast/store/assets" "$build/art-packs/packs.json"

# SprigCast's license and every bundled part's license.
# Compiled ahead, as the Windows installer's files are: without it every start compiled each file again (start-up
# was slower, and the compiling made the garbage whose collection on the warm-up thread crashed build 16 on Linux).
# unchecked-hash: used whatever the unpacked files' times say.
"$python" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$build/python/lib/python3.12" >/dev/null || true
# The compiled code in one file, in the order the start uses it (make_codepack.py says why).
"$python" "$here/make_codepack.py"

"$python" "$here/notices.py" "$build/python" "$root" || echo "notices.py: not written on this system yet"
[ -f "$build/python/LICENSE.txt" ] || cp "$root/LICENSE" "$build/python/LICENSE.txt"

# A test build says so, with its run number and commit, in the version SprigCast shows and logs
# (sprigcast.build_label). A tester build (TESTER_TAG test-0.5-3) also carries its number and its tag, and a private
# build run by hand with BUILD_NAME ("V1 build 5") shows that name instead of the run number.
if [ -n "${GITHUB_RUN_ID:-}" ] && [[ "${GITHUB_REF:-}" != refs/tags/v* ]]; then
  TESTER_TAG="${TESTER_TAG:-}" BUILD_NAME="${BUILD_NAME:-}" "$python" - "$site/sprigcast/build.json" <<'PY'
import importlib.metadata as m, json, os, re, sys
stamp = {"kind": "test", "run": os.environ["GITHUB_RUN_ID"], "commit": os.environ.get("GITHUB_SHA", "")[:7]}
name = " ".join(os.environ.get("BUILD_NAME", "").split())[:40]  # a private build's name: "V1 build 5"
if name:
    stamp["name"] = name
tag = os.environ.get("TESTER_TAG", "").strip()
match = re.fullmatch(r"test-(\d+)\.(\d+)-(\d+)", tag)
if match:
    own = ".".join(m.version("sprigcast").split(".")[:2])
    if f"{match[1]}.{match[2]}" != own:
        sys.exit(f"Tester tag {tag} doesn't match this version ({own}): use test-{own}-N")
    stamp["test"], stamp["tag"] = int(match[3]), tag
open(sys.argv[1], "w", encoding="utf-8").write(json.dumps(stamp))
PY
fi
version="$("$python" -c "import importlib.metadata as m; print(m.version('sprigcast'))")"
shown="$("$python" -c "import sprigcast; print(sprigcast.build_label())")"

# 4. The download.
if [ "$system" = linux ]; then
  app="$build/SprigCast"
  mkdir -p "$app"
  mv "$build/python" "$app/python"
  if [ -n "$vaapi_fallback" ]; then
    # libva, libva-drm and libdrm from the build image, used only on a PC that has none (the launcher checks).
    mkdir -p "$app/lib"
    tar -C "$app/lib" -xzf "$vaapi_fallback"
    mv "$app/lib/libva-fallback" "$app/lib/va-fallback"
  fi
  cat > "$app/SprigCast" <<'SH'
#!/bin/sh
# Starts SprigCast with the Python next to this file, wherever the folder was unpacked.
#   SprigCast --python ARGS   runs that Python with ARGS instead (for checks: SprigCast --python -c "import av")
here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
# Graphics-card encoding (VA-API) needs libva and libdrm. Most desktops have them; on one that doesn't, the copies
# in lib/va-fallback are used. Never both: the PC's own libva must match its own graphics drivers.
fallback="$here/lib/va-fallback"
if [ -d "$fallback" ]; then
  known="$( (/sbin/ldconfig -p || ldconfig -p) 2>/dev/null)"
  has() {
    case "$known" in *"$1"*) return 0 ;; esac
    for d in /usr/lib64 /usr/lib /usr/lib/x86_64-linux-gnu /lib/x86_64-linux-gnu; do [ -e "$d/$1" ] && return 0; done
    return 1
  }
  extra=""
  has libva-drm.so.2 || extra="$fallback/va"
  has libdrm.so.2 || extra="${extra:+$extra:}$fallback/drm"
  [ -n "$extra" ] && export LD_LIBRARY_PATH="$extra${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
if [ "${1:-}" = "--python" ]; then
  shift
  exec "$here/python/bin/python3.12" "$@"
fi
# (its own path: SprigCast keeps its entry in the desktop's apps list pointing here)
# (from the AppImage, the AppImage file itself: APPIMAGE names it, so the entry and updates point at that file)
SPRIGCAST_LAUNCHER="${APPIMAGE:-$here/SprigCast}" exec "$here/python/bin/python3.12" -m sprigcast.app.main "$@"
SH
  chmod +x "$app/SprigCast"
  # Wayland's screen and window capture: SprigCastPipeWire reads the stream the desktop's screen-sharing portal
  # hands over (unix/linux_pipewire_screen.c). It links the desktop's own libpipewire-0.3, which every Wayland
  # desktop that shares screens has. CI builds must have it; a local build without the headers leaves it out.
  if pkg-config --exists libpipewire-0.3 2>/dev/null; then
    # shellcheck disable=SC2046
    # (-Werror on CI only: a newer distro's PipeWire headers may add a warning to someone's local build)
    cc -O2 -Wall ${GITHUB_ACTIONS:+-Werror} $(pkg-config --cflags libpipewire-0.3) -o "$app/SprigCastPipeWire" \
      "$here/unix/linux_pipewire_screen.c" $(pkg-config --libs libpipewire-0.3)
    floor="$(objdump -T "$app/SprigCastPipeWire" 2>/dev/null | grep -o 'GLIBC_[0-9.]*' | sort -uV | tail -1)"
    echo "Wayland screen-share helper built (SprigCastPipeWire, needs ${floor:-glibc ?}, PipeWire $(pkg-config --modversion libpipewire-0.3)+)"
    "$app/SprigCastPipeWire" --check
  elif [ -n "${GITHUB_ACTIONS:-}" ]; then
    echo "libpipewire-0.3 headers are missing (apt install libpipewire-0.3-dev)" >&2
    exit 1
  else
    echo "No libpipewire-0.3 headers: this build has no Wayland screen capture" >&2
  fi
  cp "$app/python/LICENSE.txt" "$app/LICENSE.txt"
  cp "$here/unix/README-linux.txt" "$app/README.txt"
  name="SprigCast-$version-linux-$arch.tar.gz"
  tar -C "$build" -czf "$out/$name" SprigCast
  launcher="$app/SprigCast"
  # The same folder as one AppImage file (upgrade A1, 2026-12-09): double-click and run on any distro, nothing to
  # unpack, and no sandbox (Flatpak's would cut off v4l2loopback, the helpers and /dev/video). The static runtime
  # appimagetool now writes needs no libfuse2. Shipped next to the .tar.gz while copies of that update themselves.
  tool="${APPIMAGETOOL:-appimagetool}"
  if command -v "$tool" >/dev/null 2>&1; then
    appdir="$build/SprigCast.AppDir"
    rm -rf "$appdir"
    cp -al "$app" "$appdir"  # hard links: no second copy on disk
    cat > "$appdir/AppRun" <<'SH'
#!/bin/sh
# The AppImage's way in: the folder download's own launcher (it reads APPIMAGE for the apps list and updates).
exec "$(dirname "$(readlink -f "$0")")/SprigCast" "$@"
SH
    chmod +x "$appdir/AppRun"
    printf '%s\n' "[Desktop Entry]" "Type=Application" "Name=SprigCast" "Comment=Stream and record" "Exec=SprigCast" \
      "Icon=sprigcast" "Terminal=false" "Categories=AudioVideo;Video;Recorder;" "StartupWMClass=sprigcast" \
      > "$appdir/sprigcast.desktop"
    QT_QPA_PLATFORM=offscreen "$app/python/bin/python3.12" -I "$here/make_icon.py" "$appdir/sprigcast.png"
    appimage="SprigCast-$version-linux-$arch.AppImage"
    ARCH="$arch" "$tool" --no-appstream --comp zstd "$appdir" "$out/$appimage"
    rm -rf "$appdir"
    echo "AppImage: $appimage, $(du -h "$out/$appimage" | cut -f1)"
  elif [ -n "${GITHUB_ACTIONS:-}" ]; then
    echo "appimagetool is missing (the workflow downloads it into APPIMAGETOOL)" >&2
    exit 1
  else
    echo "No appimagetool: this build has no AppImage" >&2
  fi
else
  app="$build/SprigCast.app"
  mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
  mv "$build/python" "$app/Contents/Resources/python"
  # The app's main program: a small native launcher, so Apple can sign and notarize it (macos_sign.sh). It also
  # turns SprigCast Camera's system extension on and off (SprigCast --camera install, macos_camera_install.m).
  clang -O2 -Wall -fobjc-arc -mmacosx-version-min=11.0 -DSPRIGCAST_CAMERA -framework Foundation \
    -framework SystemExtensions -o "$app/Contents/MacOS/SprigCast" "$here/unix/macos_launcher.c" \
    "$here/unix/macos_camera_install.m"
  # Desktop sound (sources on a Mac): a small helper that taps what the Mac plays (Core Audio process tap,
  # macOS 14.2+). It runs as its own process next to the launcher and is signed and notarized with the app.
  if [ -f "$here/unix/mac_desktop_audio.m" ]; then
    clang -fobjc-arc -O2 -mmacosx-version-min=14.0 -framework Foundation -framework CoreAudio \
      -framework AudioToolbox -o "$app/Contents/MacOS/SprigCastDesktopAudio" "$here/unix/mac_desktop_audio.m"
  fi
  # Display and Window Capture on a Mac: a small ScreenCaptureKit helper (sources/mac_screen.py), its own process,
  # signed and notarized with the app. It needs AppKit, so it is a background-only app of its own in
  # Contents/Helpers (LSUIElement): a plain program in Contents/MacOS took the app's Info.plist and put a second
  # SprigCast in the Dock for as long as a Window capture leaf existed (row 196).
  screen_app="$app/Contents/Helpers/SprigCastScreen.app"
  mkdir -p "$screen_app/Contents/MacOS"
  clang -fobjc-arc -O2 -Wall -Werror=unguarded-availability-new -mmacosx-version-min=14.0 \
    -framework Foundation -framework ScreenCaptureKit \
    -framework CoreMedia -framework CoreVideo -framework CoreGraphics -framework AppKit \
    -o "$screen_app/Contents/MacOS/SprigCastScreen" "$here/unix/mac_screen.m"
  sed -e "s/@VERSION@/$version/g" "$here/unix/mac_screen_Info.plist" > "$screen_app/Contents/Info.plist"
  plutil -lint "$screen_app/Contents/Info.plist" >/dev/null
  # Camera move on a Mac (sources/camera_control.py): a plugged-in USB webcam's own pan, tilt and zoom, through
  # the USB Video Class's controls. Its own process next to the launcher, signed and notarized with the app.
  clang -fobjc-arc -O2 -Wall -Werror=unguarded-availability-new -mmacosx-version-min=14.0 \
    -framework Foundation -framework AVFoundation -framework IOKit \
    -o "$app/Contents/MacOS/SprigCastCameraMove" "$here/unix/mac_camera_move.m"
  # SprigCast Camera (output/mac_camera.py): a camera extension apps list as a webcam, and the helper that feeds it
  # SprigCast's frames. Both are always compiled, so every build checks them; the camera goes into the app only
  # with the Developer ID provisioning profiles a system extension needs (desktop-builds.yml, macos_sign.sh).
  camera_flags=(-fobjc-arc -O2 -Wall -Werror=unguarded-availability-new -mmacosx-version-min=14.0
                -framework Foundation -framework CoreMediaIO -framework CoreMedia -framework CoreVideo)
  clang "${camera_flags[@]}" -o "$build/camera-extension" "$here/unix/mac_camera_extension.m"
  clang "${camera_flags[@]}" -o "$build/SprigCastCameraFeed" "$here/unix/mac_camera_feed.m"
  if [ -n "${MACOS_SIGN_IDENTITY:-}" ] && [ -f "${MACOS_PROFILE_APP_FILE:-}" ] && [ -f "${MACOS_PROFILE_CAMERA_FILE:-}" ]; then
    # The team ID the extension's Mach service name starts with (CI's MACOS_SIGN_IDENTITY is a SHA-1, not a name).
    security cms -D -i "$MACOS_PROFILE_APP_FILE" > "$build/app-profile.plist"
    team="$(/usr/libexec/PlistBuddy -c 'Print :TeamIdentifier:0' "$build/app-profile.plist")"
    [ -n "$team" ] || { echo "The app's provisioning profile names no team" >&2; exit 1; }
    ext="$app/Contents/Library/SystemExtensions/com.slothbloom.sprigcast.camera.systemextension"
    mkdir -p "$ext/Contents/MacOS"
    cp "$build/camera-extension" "$ext/Contents/MacOS/com.slothbloom.sprigcast.camera"
    sed -e "s/@VERSION@/$version/g" -e "s/@BUILD@/${GITHUB_RUN_NUMBER:-1}/g" -e "s/@TEAM_ID@/$team/g" \
      "$here/unix/mac_camera_Info.plist" > "$ext/Contents/Info.plist"
    cp "$MACOS_PROFILE_CAMERA_FILE" "$ext/Contents/embedded.provisionprofile"
    cp "$build/SprigCastCameraFeed" "$app/Contents/MacOS/SprigCastCameraFeed"
    echo "SprigCast Camera built in (camera extension and its feed helper)"
  else
    echo "No signing certificate or no provisioning profiles: this build has no SprigCast Camera"
  fi
  sed -e "s/@VERSION@/$version/g" -e "s/@SHOWN@/$shown/g" "$here/unix/Info.plist" > "$app/Contents/Info.plist"
  # The app's icon in Finder, the Dock and Launchpad (CFBundleIconFile), drawn from data/logo.svg like the .ico.
  QT_QPA_PLATFORM=offscreen "$app/Contents/Resources/python/bin/python3.12" -I "$here/make_icon.py" \
    "$app/Contents/Resources/SprigCast.icns"
  [ -s "$app/Contents/Resources/SprigCast.icns" ] || { echo "The app icon (SprigCast.icns) wasn't made" >&2; exit 1; }
  echo "App icon: SprigCast.icns, $(wc -c < "$app/Contents/Resources/SprigCast.icns") bytes"
  cp "$app/Contents/Resources/python/LICENSE.txt" "$app/Contents/Resources/LICENSE.txt"
  if [ -n "${MACOS_SIGN_IDENTITY:-}" ]; then
    # Signed with the Developer ID certificate, and notarized when the notary key is there (macos_sign.sh).
    "$here/macos_sign.sh" "$app"
  else
    # No developer certificate here: signed "ad hoc" so Apple chips will run it at all.
    codesign --force --deep --sign - "$app" >/dev/null 2>&1 || echo "codesign: the app is left unsigned"
  fi
  name="SprigCast-$version-macos-$arch.zip"
  mkdir "$build/pack"
  mv "$app" "$build/pack/SprigCast.app"
  app="$build/pack/SprigCast.app"
  if xcrun stapler validate "$app" >/dev/null 2>&1; then
    # Notarized: macOS opens it like any app.
    cp "$here/unix/README-macos.txt" "$build/pack/README.txt"
  else
    # Not notarized (a PR run, or no Apple keys): add the "Open Anyway" steps before "Send us what you find".
    awk -v steps="$here/unix/README-macos-not-notarized.txt" \
      '/^Send us what you find/{while ((getline l < steps) > 0) print l} {print}' \
      "$here/unix/README-macos.txt" > "$build/pack/README.txt"
  fi
  ditto -c -k --sequesterRsrc "$build/pack" "$out/$name"  # ditto keeps the links and the signature a Mac app needs
  launcher="$app/Contents/MacOS/SprigCast"

  # The disk image people download: SprigCast beside an Applications shortcut, on a window that says to drag
  # one onto the other. The .zip stays beside it: in-app updates (update_unix.py) download the zip.
  dmg="SprigCast-$version-macos-$arch.dmg"
  QT_QPA_PLATFORM=offscreen "$app/Contents/Resources/python/bin/python3.12" -I "$here/make_dmg_background.py" \
    "$build/dmg-art"
  # One .tiff holding both sizes, so a Retina screen gets the sharp picture.
  tiffutil -cathidpicheck "$build/dmg-art/background.png" "$build/dmg-art/background@2x.png" \
    -out "$build/dmg-art/background.tiff"
  uvx --from "dmgbuild==1.6.7" dmgbuild -s "$here/unix/dmg_settings.py" -D app="$app" \
    -D background="$build/dmg-art/background.tiff" "SprigCast" "$out/$dmg"
  if [ -n "${MACOS_SIGN_IDENTITY:-}" ]; then
    "$here/macos_sign.sh" "$out/$dmg"  # signed, and notarized and stapled when the notary key is there
  fi
  echo "Disk image: $dmg, $(du -h "$out/$dmg" | cut -f1)"
fi

(cd "$out" && {
  for f in "$name" ${dmg:+"$dmg"} ${appimage:+"$appimage"}; do command -v sha256sum >/dev/null && sha256sum "$f" || shasum -a 256 "$f"; done
} > "SHA256-$system-$arch.txt")
echo "Built $out/$name ($shown), $(du -h "$out/$name" | cut -f1)"
echo "$launcher" > "$build/launcher.txt"
