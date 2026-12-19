SprigCast for Linux: test build
===============================

This is an early test build. SprigCast on Linux starts, draws blooms from images, text, video files and web
pages, records and streams. It uses your graphics card's encoder when it can: NVIDIA, or VA-API on Intel and
AMD graphics. Otherwise it uses the CPU encoder. Recordings can also be AV1.

Microphones, desktop sound and the sound of one app work, and so do webcams and capture cards. Global
hotkeys work in an X11 session; on Wayland they work only while SprigCast's window is in front. SprigCast
updates itself from inside the app.

Screen and window capture work too. In an X11 session you pick the screen or window in SprigCast. On
Wayland your desktop asks which screen or window to share the first time the leaf shows, and remembers it;
double-click the leaf to share another one.

Not on Linux yet: game capture and the virtual camera. They are being built.

What it needs
-------------
- Sound: PulseAudio 16 or newer, or PipeWire, with pulseaudio-utils (pactl and parec). Ubuntu 22.04 and
  newer have these already.
- Stream keys: GNOME Keyring or KWallet.
- Screen capture on Wayland: PipeWire 0.3.48 or newer and your desktop's screen-sharing portal
  (xdg-desktop-portal-gnome or -kde). Ubuntu 22.04 and newer have these already.
- Graphics card encoding (VA-API): your system's VA drivers (mesa-va-drivers on AMD, intel-media-driver
  on Intel).

Start it
--------
1. Unpack this folder anywhere you like.
2. Run the file named SprigCast inside it (double-click, or ./SprigCast in a terminal).

After the first start SprigCast is in your desktop's apps list too, with its own name and icon. If you move
the folder, start it once from the new place.


Send us what you find
---------------------
In SprigCast: Help, Export report. It saves one zip with your logs (stream keys and personal
details are scrubbed). Share it in the SlothBloom Discord: https://discord.gg/56RQ4XqmYh

Logs live in ~/.local/state/SprigCast/Logs.

More at https://sprigcast.slothbloom.com
