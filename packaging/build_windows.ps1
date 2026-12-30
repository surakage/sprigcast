# Builds the SprigCast installer on Windows: a private copy of Python with SprigCast installed into it,
# wrapped by Inno Setup. No freezing (PyInstaller) step, so plugins, lazy imports and "Start with
# Windows" (which runs pythonw.exe -m sprigcast.app.main) work exactly as they do from source.
#
# Needs: uv and Inno Setup 6.7+ (iscc) on PATH. Output: packaging\out\SprigCast-Setup-<version>.exe
#
#   build_windows.ps1                    everything
#   build_windows.ps1 -Stage files       the app's files in packaging\build only
#   build_windows.ps1 -Stage installer   the installer from those files
# The release workflow builds in two stages when it signs, so SprigCast's own programs are signed before Setup
# packs them (windows-installer.yml).
param([ValidateSet("all", "files", "installer")] [string] $Stage = "all")
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true  # a failing uv or iscc stops the build too
$root = Split-Path -Parent $PSScriptRoot
$build = Join-Path $PSScriptRoot "build"
$out = Join-Path $PSScriptRoot "out"
$python = Join-Path $build "python\python.exe"

# 4. The wizard's brand art, then the installer.
function Build-Installer {
    & $python (Join-Path $PSScriptRoot "make_wizard_images.py") (Join-Path $build "wizard")
    $version = (& $python -c "import importlib.metadata as m; print(m.version('sprigcast'))").Trim()
    # The name people see ("Beta 0.3", "Version 1"); the file name and Windows' version number stay numeric.
    $shown = (& $python -c "import sprigcast; print(sprigcast.display_version())").Trim()
    New-Item -ItemType Directory -Force $out | Out-Null
    iscc "/DAppVersion=$version" "/DAppShown=$shown" "/DBuildDir=$build" "/O$out" (Join-Path $PSScriptRoot "sprigcast.iss")
    Get-ChildItem $out
}
if ($Stage -eq "installer") {
    if (-not (Test-Path $python)) { throw "No app files in $($build): run -Stage files first" }
    Build-Installer
    return
}

Remove-Item -Recurse -Force $build, $out -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $build, $out | Out-Null

# 1. A standalone Python 3.12 (the same builds uv uses), copied to build\python.
$pyRoot = Join-Path $build "pythons"
uv python install 3.12 --install-dir $pyRoot
# uv also makes a "cpython-3.12-..." junction pointing at the real "cpython-3.12.N-..." folder: take the folder.
$home312 = Get-ChildItem $pyRoot -Directory |
    Where-Object { $_.Name -like "cpython-3.12.*" -and -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) } |
    Select-Object -First 1
if (-not $home312 -or -not (Test-Path (Join-Path $home312.FullName "python.exe"))) {
    throw "No standalone Python 3.12 found in $pyRoot"
}
Move-Item $home312.FullName (Join-Path $build "python")
Remove-Item -Recurse -Force $pyRoot

# 2. SprigCast and its locked dependencies into that Python.
Push-Location $root
uv export --frozen --no-dev --no-hashes --no-emit-project -o (Join-Path $build "requirements.txt")
Pop-Location
uv pip install --python $python --break-system-packages -r (Join-Path $build "requirements.txt")
uv pip install --python $python --break-system-packages --no-deps $root

# 2a. The command-line tools (pyproject [project.scripts]). uv's .exe launchers hold this build folder's path to
#     python.exe, so on a user's PC they fail with "uv trampoline failed to canonicalize script path" (PC test,
#     2026-11-17). Small .cmd files run the Python next to them instead, wherever SprigCast is installed.
$scripts = Join-Path $build "python\Scripts"
Remove-Item (Join-Path $scripts "sprigcast*.exe") -Force -ErrorAction SilentlyContinue
$tools = @{
    "sprigcast-check" = "sprigcast.tools.check"
    "sprigcast-teststream" = "sprigcast.tools.teststream"
    "sprigcast-memcheck" = "sprigcast.tools.memcheck"
}
foreach ($tool in $tools.Keys) {
    $line = "@`"%~dp0..\python.exe`" -c `"import sys; from $($tools[$tool]) import main; sys.exit(main())`" %*"
    Set-Content -Path (Join-Path $scripts "$tool.cmd") -Value $line -Encoding ascii
}

# 2b. The virtual camera (a DirectShow camera plus a Windows 11 media source) next to the sprigcast
#     package, 64-bit and 32-bit (32-bit apps only see 32-bit cameras).
cmake -S (Join-Path $root "native\camera") -B (Join-Path $build "camera") -A x64
cmake --build (Join-Path $build "camera") --config Release
cmake -S (Join-Path $root "native\camera") -B (Join-Path $build "camera32") -A Win32
cmake --build (Join-Path $build "camera32") --config Release
$camDir = Join-Path $build "python\Lib\site-packages\sprigcast\camera"
New-Item -ItemType Directory -Force $camDir | Out-Null
Copy-Item (Join-Path $build "camera\Release\sprigcast_camera.dll") $camDir
Copy-Item (Join-Path $build "camera32\Release\sprigcast_camera32.dll") $camDir

# 2b2. The native engine (native/core, docs/native-engine.md) next to the sprigcast package. The default;
#      SPRIGCAST_ENGINE=python or safe mode starts the old Python engine instead.
cmake -S (Join-Path $root "native\core") -B (Join-Path $build "core") -A x64
cmake --build (Join-Path $build "core") --config Release
& ctest --test-dir (Join-Path $build "core") -C Release --output-on-failure
if ($LASTEXITCODE -ne 0) { throw "The native engine's checks failed" }
$engineDir = Join-Path $build "python\Lib\site-packages\sprigcast\engine"
New-Item -ItemType Directory -Force $engineDir | Out-Null
Copy-Item (Join-Path $build "core\Release\sprigcore.dll") $engineDir
Copy-Item (Join-Path $build "core\Release\SprigCastCapture.exe") $engineDir
# The engine reads ASIO audio interfaces with Steinberg's ASIO SDK headers (GPLv3 option): its license goes beside it.
Copy-Item (Join-Path $root "native\third_party\asiosdk\LICENSE.txt") (Join-Path $engineDir "ASIO-SDK-LICENSE.txt")
# The VST helper (native/vsthost, core/vst.py): VST3 plugins as a sound filter, each in a program of its own.
cmake -S (Join-Path $root "native\vsthost") -B (Join-Path $build "vsthost") -A x64
cmake --build (Join-Path $build "vsthost") --config Release --target SprigCastVst
if ($LASTEXITCODE -ne 0) { throw "The VST helper didn't build" }
Copy-Item (Join-Path $build "vsthost\Release\SprigCastVst.exe") $engineDir
Copy-Item (Join-Path $build "vsthost\Release\VST3-SDK-LICENSE.txt") $engineDir
# Live captions' helper (native/captions, store/live_captions.py): the helper, whisper.cpp's and ggml's DLLs and the
# processor variants, in engine\captions.
cmake -S (Join-Path $root "native\captions") -B (Join-Path $build "captions") -A x64
cmake --build (Join-Path $build "captions") --config Release --target captions
if ($LASTEXITCODE -ne 0) { throw "The captions helper didn't build" }
$captionsDir = Join-Path $engineDir "captions"
if (Test-Path $captionsDir) { Remove-Item -Recurse -Force $captionsDir }
New-Item -ItemType Directory -Force $captionsDir | Out-Null
Get-ChildItem (Join-Path $build "captions\out") -File | Where-Object { $_.Extension -in ".exe", ".dll", ".txt" -and $_.Name -notlike "*parakeet*" } |
    Copy-Item -Destination $captionsDir

# 2b2'. Web pages (native/pages, SprigCastPages): CEF on the pinned stable Chromium (native/pages/cef.json), in
#       engine\pages, where app/cef_pages.py looks. Qt WebEngine is then left out of the download (prune.py).
#       Only US English page texts are kept (other languages fall back to it), as with Qt WebEngine before.
$cef = (& $python (Join-Path $root "native\pages\cef_pin.py") url windows64).Split(" ")
if ($LASTEXITCODE -ne 0 -or $cef.Count -ne 2) { throw "CEF's build index didn't answer" }
cmake -S (Join-Path $root "native\pages") -B (Join-Path $build "pages") -A x64 "-DCEF_URL=$($cef[0])" "-DCEF_SHA1=$($cef[1])"
cmake --build (Join-Path $build "pages") --config Release
if ($LASTEXITCODE -ne 0) { throw "The web page helper didn't build" }
$pagesDir = Join-Path $engineDir "pages"
if (Test-Path $pagesDir) { Remove-Item -Recurse -Force $pagesDir }
Copy-Item -Recurse (Join-Path $build "pages\out") $pagesDir
Get-ChildItem (Join-Path $pagesDir "locales") -File | Where-Object { $_.Name -ne "en-US.pak" } | Remove-Item -Force
Get-ChildItem $pagesDir -File | Where-Object { $_.Extension -in ".lib", ".pdb", ".exp", ".ilk" } | Remove-Item -Force
# DirectX's newer shader compiler (dxcompiler.dll, dxil.dll, about 26 MB) is only for WebGPU on Direct3D 12; WebGPU falls
# back to d3dcompiler_47.dll (kept) without it, and nothing else in a page uses it.
Get-ChildItem $pagesDir -File | Where-Object { $_.Name -in "dxcompiler.dll", "dxil.dll" } | Remove-Item -Force
"{0:N0} MB" -f ((Get-ChildItem -Recurse -File $pagesDir | Measure-Object Length -Sum).Sum / 1MB) | ForEach-Object { "Web page helper (CEF): $_" }

# 2b3. Android Screen's phone sound helper (android/sound, SprigCast's own Java), compiled with the Android SDK the
#      build machine has (GitHub's Windows runners come with one) into the small jar SprigCast copies to a phone.
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { $env:ANDROID_SDK_ROOT }
if ($sdk -and (Test-Path (Join-Path $sdk "platforms")) -and (Test-Path (Join-Path $sdk "build-tools"))) {
    $platform = Get-ChildItem (Join-Path $sdk "platforms") -Directory |
        Where-Object { $_.Name -match '^android-(\d+)$' -and [int]$Matches[1] -ge 31 -and (Test-Path (Join-Path $_.FullName "android.jar")) } |
        Sort-Object { [int]($_.Name -replace '^android-', '') } | Select-Object -Last 1
    $buildTools = Get-ChildItem (Join-Path $sdk "build-tools") -Directory |
        Where-Object { $_.Name -match '^\d+\.\d+\.\d+$' -and (Test-Path (Join-Path $_.FullName "d8.bat")) } |
        Sort-Object { [version]$_.Name } | Select-Object -Last 1
    if (-not $platform -or -not $buildTools) { throw "The Android SDK has no platform 31+ or no build tools with d8" }
    $soundBuild = Join-Path $build "sound"
    $classes = Join-Path $soundBuild "classes"
    New-Item -ItemType Directory -Force $classes | Out-Null
    $javac = if ($env:JAVA_HOME) { Join-Path $env:JAVA_HOME "bin\javac.exe" } else { "javac" }
    $sources = Get-ChildItem (Join-Path $root "android\sound\src") -Recurse -Filter *.java | ForEach-Object { $_.FullName }
    & $javac -source 8 -target 8 -nowarn -encoding UTF-8 -classpath (Join-Path $platform.FullName "android.jar") -d $classes $sources
    $classFiles = Get-ChildItem $classes -Recurse -Filter *.class | ForEach-Object { $_.FullName }
    $jar = Join-Path $soundBuild "sprigcast-sound.jar"
    & (Join-Path $buildTools.FullName "d8.bat") --release --min-api 30 --output $jar $classFiles
    if (-not (Test-Path $jar)) { throw "The phone sound helper didn't build" }
    Copy-Item $jar (Join-Path $build "python\Lib\site-packages\sprigcast\sources")
    Write-Host "Phone sound helper: $((Get-Item $jar).Length) bytes ($($platform.Name), build tools $($buildTools.Name))"
} else {
    Write-Warning "No Android SDK (ANDROID_HOME): Android Screen won't bring the phone's sound"
}

# 2c. SprigCast.exe next to python312.dll: the app runs as SprigCast.exe, so other tools can recognise it.
#     Built against the bundled Python's headers, before step 3 removes them.
& $python (Join-Path $PSScriptRoot "make_icon.py") (Join-Path $build "sprigcast.ico")
cmake -S (Join-Path $root "native\launcher") -B (Join-Path $build "launcher") -A x64 `
    "-DPY_HOME=$((Join-Path $build 'python') -replace '\\', '/')" `
    "-DSPRIGCAST_ICON=$((Join-Path $build 'sprigcast.ico') -replace '\\', '/')"
cmake --build (Join-Path $build "launcher") --config Release
Copy-Item (Join-Path $build "launcher\Release\SprigCast.exe") (Join-Path $build "python")

# 3. Leave out what never runs on a user's PC (tests, caches, headers, pip itself).
$py = Join-Path $build "python"
# (Libraries' test folders and type hints go in prune.py. Compiled __pycache__ files stay: Program Files
# can't be written to, so without them Python would recompile every module on every start. They are made
# further down, with compileall.)
Remove-Item -Recurse -Force (Join-Path $py "include") -ErrorAction SilentlyContinue
# Unused Qt modules, plugins and tools, WebEngine's debug resources and other languages, Tk, pip and
# OpenCV's FFmpeg (prune.py says why each is safe). The build checks the app still starts afterwards.
uv run --no-project --with pefile python (Join-Path $PSScriptRoot "prune.py") $py
# The games' big pictures (87 MB) aren't in the download: a game fetches them when it's added (art_packs.py). The
# workflow puts these packs on the art-packs release before a build is published.
$packs = Join-Path $build "art-packs"
& $python (Join-Path $PSScriptRoot "art_packs.py") make $packs
if ($LASTEXITCODE -ne 0) { throw "The games' pictures couldn't be packed" }
& $python (Join-Path $PSScriptRoot "art_packs.py") take-out (Join-Path $py "Lib\site-packages\sprigcast\store\assets") (Join-Path $packs "packs.json")
if ($LASTEXITCODE -ne 0) { throw "The games' pictures couldn't be taken out" }
# SprigCast's license and every bundled part's license (notices.py): LICENSE.txt and THIRD-PARTY-NOTICES.txt in
# the installed folder.
& $python (Join-Path $PSScriptRoot "notices.py") $py $root
# Every Python file compiled ahead. Nothing did this on Windows: only what the build's own start check happened
# to load had a compiled file, and an update clears SprigCast's own, so the first start after every update
# compiled the rest while the window waited (5.8 s frozen on the user's PC, 5.6 s of it CPU, 2026-11-28).
# unchecked-hash: a compiled file is used whatever times Setup gives the files, without opening its source as well
# (checked-hash read every source to compare: twice the files for the PC's virus scanner on a cold start, 5-11 s
# starts on the user's PC, 2026-12-12). Setup replaces the whole folder on update, and store plugins run from the
# user's own Plugins folder, compiled there, so nothing here changes without its compiled file. Linux and macOS
# have compiled this way since their first builds.
& $python -m compileall -q -f -j 0 --invalidation-mode unchecked-hash (Join-Path $py "Lib") | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "compileall: some files did not compile (they compile on first use)" }
# The compiled code in one file, in the order the start uses it: a slow disk took about 54 ms for each of 500 files
# (make_codepack.py; 90 s to open on a tester's PC, 2026-12-27).
& $python (Join-Path $PSScriptRoot "make_codepack.py")
if ($LASTEXITCODE -ne 0) { throw "code.pack could not be made" }
# A test build (any build that isn't from a v* tag) says so, with its run number and commit, in the version
# SprigCast shows and logs (sprigcast.build_label), so reports and logs can tell builds apart.
# A tester build (TESTER_TAG test-0.5-3) also carries its number, "Beta 0.5 test build 3", and its tag, which the
# tester updater compares (user, 2026-11-27). The tag's version must be the app's own.
if ($env:GITHUB_RUN_ID -and -not ($env:GITHUB_REF -like "refs/tags/v*")) {
    $stamp = @{ kind = "test"; run = $env:GITHUB_RUN_ID; commit = $env:GITHUB_SHA.Substring(0, 7) }
    # A private build run by hand with BUILD_NAME ("V1 build 5") shows that name instead of the run number.
    $name = ("$env:BUILD_NAME".Trim() -replace '\s+', ' ')
    if ($name) { $stamp.name = $name.Substring(0, [Math]::Min(40, $name.Length)) }
    $tag = "$env:TESTER_TAG".Trim()
    if ($tag -match '^test-(\d+)\.(\d+)-(\d+)$') {
        $own = (& $python -c "import importlib.metadata as m; v = m.version('sprigcast').split('.'); print(v[0] + '.' + v[1])").Trim()
        if ("$($Matches[1]).$($Matches[2])" -ne $own) { throw "Tester tag $tag doesn't match this version ($own): use test-$own-N" }
        $stamp.test = [int]$Matches[3]
        $stamp.tag = $tag
    }
    $stamp = $stamp | ConvertTo-Json -Compress
    Set-Content -Path (Join-Path $py "Lib\site-packages\sprigcast\build.json") -Value $stamp -Encoding utf8
}
# Every file this version installs: the next update deletes what it no longer ships (manifest.py).
& $python (Join-Path $PSScriptRoot "manifest.py") $py

if ($Stage -eq "all") { Build-Installer }
