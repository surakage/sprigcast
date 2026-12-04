# dmgbuild settings for the Mac disk image (packaging/build_unix.sh): SprigCast.app beside an Applications
# shortcut on the window make_dmg_background.py draws. Run as
#   dmgbuild -s dmg_settings.py -D app=<SprigCast.app> -D background=<background.tiff> "SprigCast" <out.dmg>
# The icon spots match make_dmg_background.APP and APPLICATIONS (a test checks they stay in step).
import os.path

application = defines["app"]  # noqa: F821 - dmgbuild passes -D values in as "defines"
background = defines["background"]  # noqa: F821

format = "UDZO"  # compressed, opens on every macOS SprigCast runs on
files = [application]
icon = os.path.join(application, "Contents", "Resources", "SprigCast.icns")  # the mounted disk's icon
symlinks = {"Applications": "/Applications"}
# No hide_extensions: dmgbuild hides it by writing com.apple.FinderInfo onto SprigCast.app, which breaks
# "codesign --verify --deep --strict" on the app (and on the copy dragged into Applications). Finder already
# shows an app as "SprigCast" without it.
icon_locations = {os.path.basename(application): (170, 190), "Applications": (470, 190)}

window_rect = ((200, 120), (640, 400))
default_view = "icon-view"
show_status_bar = False
show_tab_view = False
show_toolbar = False
show_pathbar = False
show_sidebar = False
icon_size = 128
text_size = 13
