"""One-click layouts (user 2026-12-16 "get live faster ... build up their blooms with less hassle"): the bloom's
camera and its main picture (a game, screen, page, picture or video) put in a common place in one click, made for the
canvas's own shape. Everything else stays where it is, and one Undo puts it all back."""

from __future__ import annotations

from sprigcast.core.edit import cover

# key -> (label, what it does): in the order the menu lists them
LAYOUTS = (
    ("cam_corner", "Cam in the Corner", "The game or screen fills the canvas, with the camera small in a corner."),
    ("game_cam", "Game and Cam", "The game or screen big with the camera beside it (room left for chat), or stacked on a tall canvas."),
    ("just_chatting", "Just Chatting", "The camera fills the canvas."),
)
CAMERA_KINDS = ("camera", "android_screen")
MAIN_KINDS = ("game_capture", "display_capture", "window_capture", "browser", "media", "image")
EDGE = 0.025  # the corner camera's gap from the edges, a share of the canvas's shorter side


def roles(items, kinds: dict[str, str], sizes: dict) -> tuple[int | None, int | None]:
    """(camera index, main picture index): the top-most shown camera, and the biggest shown game, screen, page or
    picture (games and screens first). A leaf with no picture yet can't be placed, so it isn't picked."""
    def ready(i):
        size = sizes.get(items[i].source)
        return items[i].visible and not items[i].locked and size and size[0] and size[1]

    cams = [i for i in range(len(items) - 1, -1, -1) if kinds.get(items[i].source) in CAMERA_KINDS and ready(i)]
    mains = [i for i in range(len(items)) if kinds.get(items[i].source) in MAIN_KINDS and ready(i)]

    def weight(i):
        size = sizes[items[i].source]
        return (MAIN_KINDS.index(kinds[items[i].source]) >= 3, -(size[0] * size[1]))

    return (cams[0] if cams else None), (min(mains, key=weight) if mains else None)


def _put(item, size, box) -> None:
    """Cover a box (x, y, w, h) exactly, cropping evenly what sticks out."""
    x, y, w, h = box
    item.rotation, item.scale_y, item.bounds = 0.0, None, "off"
    item.crop, item.scale = cover(size, (max(1, round(w)), max(1, round(h))))
    item.x, item.y = x, y


def _fit_width(item, size, x, y, w) -> float:
    """The whole picture across a width (nothing cropped); its height on the canvas."""
    item.rotation, item.scale_y, item.bounds, item.crop = 0.0, None, "off", (0, 0, 0, 0)
    item.scale = w / size[0]
    item.x, item.y = x, y
    return size[1] * item.scale


def arrange(scene, key: str, area: tuple[float, float, float, float], kinds: dict[str, str], sizes: dict) -> int:
    """Lay the scene out as `key` inside the shown area (x, y, w, h). Returns how many leaves moved (0: nothing to
    lay out, nothing changed). The camera ends up above the main picture."""
    items = scene.items
    cam, main = roles(items, kinds, sizes)
    if key == "just_chatting":
        main = None
    if cam is None and main is None:
        return 0
    ox, oy, cw, ch = area
    tall = ch > cw
    cam_item = items[cam] if cam is not None else None
    main_item = items[main] if main is not None else None
    cam_size = sizes[cam_item.source] if cam_item else None
    main_size = sizes[main_item.source] if main_item else None
    if key == "just_chatting":
        _put(cam_item, cam_size, (ox, oy, cw, ch))
    elif key == "cam_corner" or cam_item is None or main_item is None:
        if main_item is not None:
            _put(main_item, main_size, (ox, oy, cw, ch))
        if cam_item is not None:
            gap = EDGE * min(cw, ch)
            if main_item is None:
                _put(cam_item, cam_size, (ox, oy, cw, ch))
            elif tall:  # top right, square: a tall canvas's bottom is where the app's own buttons sit
                side = cw * 0.4
                _put(cam_item, cam_size, (ox + cw - gap - side, oy + gap * 4, side, side))
            else:  # bottom right, 16:9
                w = cw * 0.26
                _put(cam_item, cam_size, (ox + cw - gap - w, oy + ch - gap - w * 9 / 16, w, w * 9 / 16))
    elif key == "game_cam":
        if tall:  # the whole game across the bottom, the camera filling everything above it
            h = min(ch * 0.6, main_size[1] * cw / main_size[0])
            if h >= ch * 0.6:  # a tall picture: cover the bottom part instead
                _put(main_item, main_size, (ox, oy + ch - h, cw, h))
            else:
                _fit_width(main_item, main_size, ox, oy + ch - h, cw)
            _put(cam_item, cam_size, (ox, oy, cw, ch - h))
        else:  # the game big at the top left, the camera beside it; the strip left free fits chat or a ticker
            w = cw * 0.75
            if _fit_width(main_item, main_size, ox, oy, w) > ch:  # a taller-than-wide picture: cover the left
                _put(main_item, main_size, (ox, oy, w, ch))
            _put(cam_item, cam_size, (ox + w, oy, cw - w, (cw - w) * 3 / 4))
    else:
        return 0
    moved = 2 if (cam_item is not None and main_item is not None) else 1
    if cam is not None and main is not None and cam < main:  # the camera on top
        items.insert(main, items.pop(cam))
    return moved
