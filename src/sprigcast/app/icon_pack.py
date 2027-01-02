"""The Version 1 icon pack (Petal's set, mockups/icons.html, approved 2026-12-02 as icon style B).

Each icon is a 24 x 24 drawing in two tones: lines, a lighter fill for its body ("T_") and small solid parts ("S_").
Drawn two ways, each once per colour and size and then cached (icons.py):
- line: on a plain or round button, in one colour, the body filled faintly (20 %);
- tile: white body and dark lines on a small rounded tile in the icon's own colour with a lit top edge.
Icons never change between Dark and Light (user 2026-12-02: same icon scheme).
"""
from __future__ import annotations

PATHS = {
    'menu': '<path d="M4 7h16M4 12h16M4 17h16" stroke-width="2.6"/>',
    'search': '<circle T_ cx="10.5" cy="10.5" r="6" stroke-width="2.4"/><path d="M15.2 15.2L20 20" stroke-width="2.6"/>',
    'record': '<circle T_ cx="12" cy="12" r="8.5"/><circle S_ cx="12" cy="12" r="3.8"/>',
    'live': '<circle S_ cx="12" cy="12" r="2.6"/><path d="M8 8.2a5.4 5.4 0 0 0 0 7.6M16 8.2a5.4 5.4 0 0 1 0 7.6M5.2 5.4a9.4 9.4 0 0 0 0 13.2M18.8 5.4a9.4 9.4 0 0 1 0 13.2"/>',
    'clip': '<path T_ d="M4 9.5h16v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M4 9.5l.6-3.2a1.6 1.6 0 0 1 1.9-1.3l12.6 2.4M9 5.6l-1 3.9M14 6.6l-1 2.9"/>',
    'shot': '<path T_ d="M3.5 8.5a2 2 0 0 1 2-2h2.2l1.5-2.2h5.6l1.5 2.2h2.2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><circle cx="12" cy="12.8" r="3.6"/>',
    'vcam': '<rect T_ x="3" y="6.5" width="12.5" height="11" rx="2.6"/><path T_ d="M15.5 10.5l5.5-3v9l-5.5-3z"/>',
    'sound': '<path T_ d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4.2 4.2 0 0 1 0 6M18.2 6.5a8 8 0 0 1 0 11"/>',
    'mute': '<path T_ d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>',
    'mic': '<rect T_ x="9" y="3" width="6" height="11.5" rx="3"/><path d="M5.8 11.5a6.2 6.2 0 0 0 12.4 0M12 17.8v3"/>',
    'add': '<circle T_ cx="12" cy="12" r="8.5"/><path d="M12 8v8M8 12h8"/>',
    'edit': '<path T_ d="M15.5 4.5l4 4L9 19H5v-4z"/><path d="M13 7l4 4"/>',
    'bloom': '<g T_><circle cx="12.00" cy="7.00" r="3.5"/><circle cx="16.76" cy="10.45" r="3.5"/><circle cx="14.94" cy="16.05" r="3.5"/><circle cx="9.06" cy="16.05" r="3.5"/><circle cx="7.24" cy="10.45" r="3.5"/></g><circle S_ cx="12" cy="12" r="2"/>',
    'sprig': '<path d="M12 21c0-5-1-9 0-13.5"/><path T_ d="M12 12.5c2-4 5-6 8.5-6.5-1 3.5-4.5 6-8.5 6.5z"/><path T_ d="M11.7 16c-2-3.5-4.8-5-8.2-5 1.2 3.2 4.4 5 8.2 5z"/>',
    'leaf': '<path T_ d="M5 19C5 10 10 5 19.5 4.5 19.5 14 14 19 5 19z"/><path d="M5 19l9-9"/>',
    'garden': '<path T_ d="M6 14h12l-1.4 6.2a1 1 0 0 1-1 .8H8.4a1 1 0 0 1-1-.8z"/><path d="M12 14V8"/><path T_ d="M12 9c1.4-2.8 3.5-4 6-4.2-.7 2.6-3.1 4-6 4.2zM12 10.5c-1.3-2.2-3.2-3.3-5.5-3.3.8 2.2 2.9 3.3 5.5 3.3z"/>',
    'dest': '<path T_ d="M3.5 11.2L20.5 4 15 20.5l-3.6-7z"/><path d="M11.4 13.5L20.5 4"/>',
    'chat': '<path T_ d="M4 6.5a2.5 2.5 0 0 1 2.5-2.5h11A2.5 2.5 0 0 1 20 6.5v7a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 4v-4A2.5 2.5 0 0 1 4 13.5z"/><circle S_ cx="8.5" cy="10" r="1.1"/><circle S_ cx="12" cy="10" r="1.1"/><circle S_ cx="15.5" cy="10" r="1.1"/>',
    'hotkey': '<rect T_ x="3" y="6" width="18" height="12" rx="2.6"/><path d="M7 10h.01M10.3 10h.01M13.7 10h.01M17 10h.01M8 14h8"/>',
    'palette': '<path T_ d="M12 3.5a8.5 8.5 0 1 0 0 17c1.3 0 1.8-1 1.3-2-.6-1.3.2-2.5 1.6-2.5h2a3.6 3.6 0 0 0 3.6-3.6C20.5 7.4 16.7 3.5 12 3.5z"/><circle S_ cx="7.8" cy="11" r="1.2"/><circle S_ cx="10.5" cy="7.4" r="1.2"/><circle S_ cx="15" cy="7.8" r="1.2"/>',
    'mixer': '<path d="M6 4v16M12 4v16M18 4v16"/><rect T_ x="3.8" y="12" width="4.4" height="3.6" rx="1.2"/><rect T_ x="9.8" y="6.5" width="4.4" height="3.6" rx="1.2"/><rect T_ x="15.8" y="14" width="4.4" height="3.6" rx="1.2"/>',
    'monitor': '<rect T_ x="3" y="4.5" width="18" height="12" rx="2.2"/><path d="M12 16.5v3.5M8 20h8"/>',
    'plug': '<path T_ d="M7 9h10v3a5 5 0 0 1-10 0z"/><path d="M9.5 9V4.5M14.5 9V4.5M12 17v3.5"/>',
    'home': '<path T_ d="M4 10.5L12 4l8 6.5V19a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 19z"/><path d="M10 20.5v-5h4v5"/>',
    'filters': '<circle T_ cx="9" cy="9.5" r="5"/><circle T_ cx="15" cy="9.5" r="5"/><circle T_ cx="12" cy="14.5" r="5"/>',
    # (user 2026-12-04, Send Feedback) Something Broke and An Idea
    'bug': '<ellipse T_ cx="12" cy="13.5" rx="5" ry="6.2"/><path d="M12 7.3v12.4M7 13.5H3.5M20.5 13.5H17M7.6 9.6 4.8 7.4'
           'M16.4 9.6l2.8-2.2M7.6 17.4l-2.8 2.2M16.4 17.4l2.8 2.2"/><path T_ d="M9.2 7.6a2.8 2.8 0 0 1 5.6 0z"/>',
    'bulb': '<path T_ d="M12 3.2a6.2 6.2 0 0 0-3.6 11.3c.7.5 1.1 1.3 1.1 2.1v.6h5v-.6c0-.8.4-1.6 1.1-2.1A6.2 6.2 0 0 0 12 3.2z"/>'
            '<path d="M9.8 20.3h4.4"/>',
    # (user 2026-12-04 "change icon") a sound's filters: a funnel, read at a glance on the 16 px strip button
    'funnel': '<path S_ d="M3.2 4.2h17.6l-6.6 7.9v5.9l-4.4 2.6v-8.5z"/>',  # solid: no outline (user: "remove stroke")
    'shapes': '<rect T_ x="3.5" y="3.5" width="10" height="10" rx="2"/><circle T_ cx="15" cy="15" r="5.5"/>',
    'eye': '<path T_ d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    'fade': '<rect T_ x="3" y="5" width="11" height="11" rx="2"/><rect x="10" y="8" width="11" height="11" rx="2"/>',
    'health': '<path T_ d="M12 20s-8-4.6-8-10.4A4.4 4.4 0 0 1 12 7a4.4 4.4 0 0 1 8 2.6C20 15.4 12 20 12 20z"/><path d="M5.5 12.5h3l1.5-2.5 2 4.5 1.5-2h3"/>',
    'lock': '<rect T_ x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5M12 14.5v2.5"/>',
    # (user 2026-12-06 "the lock should show unlock and lock") the shackle swung open
    'unlock': '<rect T_ x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 7.7-1.6M12 14.5v2.5"/>',
    # (user 2026-12-06 "chat walkers need a better icon") a critter's paw print
    'walkers': '<path T_ d="M12 11.2c-2.9 0-6 3.7-6 6.4 0 1.9 1.5 2.7 3.2 2.7 1.1 0 1.9-.6 2.8-.6s1.7.6 2.8.6c1.7 0 3.2-.8 3.2-2.7 0-2.7-3.1-6.4-6-6.4z"/><ellipse T_ cx="5.2" cy="10.4" rx="1.9" ry="2.3"/><ellipse T_ cx="9.2" cy="6.2" rx="1.9" ry="2.5"/><ellipse T_ cx="14.8" cy="6.2" rx="1.9" ry="2.5"/><ellipse T_ cx="18.8" cy="10.4" rx="1.9" ry="2.3"/>',
    # (user 2026-12-27) the motion filters that were the Move plugin: Glide, Slide, Bounce, Pan & Zoom
    'glide': '<rect T_ x="3" y="13" width="7.5" height="7.5" rx="1.8"/><path d="M8.5 9.5C10 6 13 4.6 18.6 5.4M15.6 2.6l3.4 2.9-2.8 3.4"/>',
    'slide': '<path d="M3.5 12h17"/><circle T_ cx="14.5" cy="12" r="4"/><path d="M3.5 8.5v7"/>',
    'bounce': '<circle T_ cx="17" cy="7.5" r="3.6"/><path d="M3.5 20h17M4.5 12.5c1.6 1 2.8 3.6 3.4 7.3.7-4.4 2.4-7.6 5.2-9.4"/>',
    'panzoom': '<circle T_ cx="12" cy="12" r="3.6"/><path d="M12 5.6V2.8M12 21.2v-2.8M5.6 12H2.8M21.2 12h-2.8M10.3 4.4L12 2.7l1.7 1.7'
               'M10.3 19.6l1.7 1.7 1.7-1.7M4.4 10.3L2.7 12l1.7 1.7M19.6 10.3l1.7 1.7-1.7 1.7"/>',
    # (Petal pc-08 alerts) Alerts' cards: Gift, Bits, Hype Train
    'gift': '<rect T_ x="4" y="10" width="16" height="10" rx="1.5"/><path d="M3 7h18v3H3zM12 7v13M12 7c-4 0-5-4-2.5-4S12 7 12 7z'
            'M12 7c4 0 5-4 2.5-4S12 7 12 7z"/>',
    'gem': '<path T_ d="M7 4h10l4 5-9 11L3 9z"/><path d="M3 9h18M9 9l3 11 3-11"/>',
    'train': '<rect T_ x="5" y="4" width="14" height="13" rx="3"/><path d="M5 11h14M8 17l-2 3M16 17l2 3"/>'
             '<circle S_ cx="9" cy="14" r="1"/><circle S_ cx="15" cy="14" r="1"/>',
    'folder': '<path T_ d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    'trash': '<path T_ d="M6 7.5h12l-1 12a1.5 1.5 0 0 1-1.5 1.4h-7A1.5 1.5 0 0 1 7 19.5z"/><path d="M4.5 7.5h15M9.5 7.5V5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2.5M10.5 11v6M13.5 11v6"/>',
    'pin': '<path T_ d="M9 3.5h6l-1 5 3.5 3.5h-11L10 8.5z"/><path d="M12 12v8.5"/>',
    'grip': '<g S_><circle cx="9" cy="6.5" r="1.6"/><circle cx="15" cy="6.5" r="1.6"/><circle cx="9" cy="12" r="1.6"/><circle cx="15" cy="12" r="1.6"/><circle cx="9" cy="17.5" r="1.6"/><circle cx="15" cy="17.5" r="1.6"/></g>',
    # The leaf quick bar over a picked leaf in Build (user 2026-12-16 "quick bar with words")
    'place-fit': '<rect T_ x="3" y="5" width="18" height="14" rx="2"/><rect x="7.5" y="8.5" width="9" height="7" rx="1"/>',
    'place-fill': '<rect T_ x="3" y="5" width="18" height="14" rx="2"/><path d="M9 9.5L6 7.5M15 9.5l3-2M9 14.5l-3 2M15 14.5l3 2"/>',
    'place-center': '<rect T_ x="3" y="5" width="18" height="14" rx="2"/><path d="M12 9v6M9 12h6"/>',
    'place-align': '<path d="M4.5 4v16"/><rect T_ x="7.5" y="6" width="12" height="4.6" rx="1.3"/><rect T_ x="7.5" y="13.4" width="8" height="4.6" rx="1.3"/>',
    'place-crop': '<path d="M7 3v14h14M3 7h14v14"/>',
    'thirds': '<rect T_ x="3" y="5" width="18" height="14" rx="2"/><path d="M9 5v14M15 5v14M3 9.7h18M3 14.3h18"/>',
    'align-left': '<path d="M4.5 4v16"/><rect T_ x="7.5" y="6" width="12" height="4.6" rx="1.3"/><rect T_ x="7.5" y="13.4" width="8" height="4.6" rx="1.3"/>',
    'align-hmid': '<path d="M12 3v18"/><rect T_ x="5" y="6" width="14" height="4.6" rx="1.3"/><rect T_ x="7.5" y="13.4" width="9" height="4.6" rx="1.3"/>',
    'align-right': '<path d="M19.5 4v16"/><rect T_ x="4.5" y="6" width="12" height="4.6" rx="1.3"/><rect T_ x="8.5" y="13.4" width="8" height="4.6" rx="1.3"/>',
    'align-top': '<path d="M4 4.5h16"/><rect T_ x="6" y="7.5" width="4.6" height="12" rx="1.3"/><rect T_ x="13.4" y="7.5" width="4.6" height="8" rx="1.3"/>',
    'align-vmid': '<path d="M3 12h18"/><rect T_ x="6" y="5" width="4.6" height="14" rx="1.3"/><rect T_ x="13.4" y="7.5" width="4.6" height="9" rx="1.3"/>',
    'align-bottom': '<path d="M4 19.5h16"/><rect T_ x="6" y="4.5" width="4.6" height="12" rx="1.3"/><rect T_ x="13.4" y="8.5" width="4.6" height="8" rx="1.3"/>',
    # Chat's right-click menu and user card (mockups/v1.html, screen "Right-click, user card")
    'reply': '<path d="M10 7L5 12l5 5M5 12h9a5 5 0 0 1 5 5v1"/>',
    'hide': '<path T_ d="M3.5 12s3.5-6 8.5-6 8.5 6 8.5 6-3.5 6-8.5 6-8.5-6-8.5-6z"/><path d="M4 4l16 16"/>',
    'copy': '<rect T_ x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
    'clock': '<circle T_ cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/>',
    'ban': '<circle T_ cx="12" cy="12" r="8"/><path d="M6.5 6.5l11 11"/>',
    'block': '<circle T_ cx="9" cy="8.5" r="3.2"/><path d="M3.5 19c.6-3 2.8-4.6 5.5-4.6 1.4 0 2.6.4 3.6 1.2M15.5 15.5l5 5M20.5 15.5l-5 5"/>',
    # Menus (mockups/v1.html, screen "Menu"): the line icons beside each entry
    'wrench': '<path T_ d="M14.8 3.6a4.6 4.6 0 0 0-4.1 6.3l-6.3 6.3a1.9 1.9 0 0 0 2.7 2.7l6.3-6.3a4.6 4.6 0 0 0 6.3-4.1l-2.9 2.9-2.7-.8-.8-2.7z"/>',
    'info': '<circle T_ cx="12" cy="12" r="8.5"/><path d="M12 11v5.5"/><circle S_ cx="12" cy="7.9" r="1.1"/>',
    'out': '<path d="M12 14.5V4M7.5 8.5L12 4l4.5 4.5"/><path T_ d="M4 13.5v5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5v-5"/>',
    'in': '<path d="M12 4v10.5M7.5 10L12 14.5l4.5-4.5"/><path T_ d="M4 13.5v5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5v-5"/>',
    'power': '<path d="M12 3.5v8"/><path d="M7 6.5a7.2 7.2 0 1 0 10 0"/>',
    'undo': '<path d="M8.5 5.5L4 10l4.5 4.5"/><path d="M4.5 10H15a5 5 0 0 1 0 10h-3"/>',
    'redo': '<path d="M15.5 5.5L20 10l-4.5 4.5"/><path d="M19.5 10H9a5 5 0 0 0 0 10h3"/>',
    'refresh': '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.8 4.2v4.6h-4.6"/>',
    'flag': '<path T_ d="M5.5 4.5h12l-2.2 4.2 2.2 4.3h-12z"/><path d="M5.5 4.5V21"/>',
    # (user 2026-12-04: Record and Pause as icons alone) two bars: pause; a triangle: carry on
    'pause': '<rect S_ x="6.5" y="5" width="4" height="14" rx="1.4"/><rect S_ x="13.5" y="5" width="4" height="14" rx="1.4"/>',
    'play': '<path S_ d="M8 5.2v13.6c0 .8.9 1.3 1.6.8l10-6.8c.6-.4.6-1.2 0-1.6l-10-6.8C8.9 3.9 8 4.4 8 5.2z"/>',
    'stop': '<rect S_ x="6" y="6" width="12" height="12" rx="2"/>',
    'next': '<path S_ d="M5.5 6.2v11.6c0 .7.8 1.1 1.4.7l8-5.8c.5-.4.5-1.1 0-1.4l-8-5.8c-.6-.4-1.4 0-1.4.7z"/><rect S_ x="16.2" y="5.5" width="2.6" height="13" rx="1"/>',
    'previous': '<path S_ d="M18.5 6.2v11.6c0 .7-.8 1.1-1.4.7l-8-5.8c-.5-.4-.5-1.1 0-1.4l8-5.8c.6-.4 1.4 0 1.4.7z"/><rect S_ x="5.2" y="5.5" width="2.6" height="13" rx="1"/>',
    # (user 2026-12-20 "utilize icons where needed to save space on smaller screens") Chat's Emotes, Shield and Paste
    # a Link as icons on a short chat card
    'smile': '<circle T_ cx="12" cy="12" r="8.5"/><circle S_ cx="9" cy="10" r="1.2"/><circle S_ cx="15" cy="10" r="1.2"/>'
             '<path d="M8.2 14a4.4 4.4 0 0 0 7.6 0"/>',
    'shield': '<path T_ d="M12 3.2l7 2.8v5.4c0 4.4-3 7.8-7 9.4-4-1.6-7-5-7-9.4V6z"/><path d="M9 12l2.2 2.2L15.2 10"/>',
    'link': '<path T_ d="M10.2 13.8a3.6 3.6 0 0 0 5.1 0l3.1-3.1a3.6 3.6 0 0 0-5.1-5.1l-1.4 1.4"/>'
            '<path T_ d="M13.8 10.2a3.6 3.6 0 0 0-5.1 0l-3.1 3.1a3.6 3.6 0 0 0 5.1 5.1l1.4-1.4"/>',
}

# The tile colours (top, bottom, edge and lines), as in the mockups.
TILE = {
    "green": ("#6fe3a3", "#2fae6b", "#155c38"),
    "blue": ("#8cc2ff", "#3d7fd6", "#1b3f73"),
    "violet": ("#cfa6ff", "#8a55d6", "#46257a"),
    "amber": ("#ffd27a", "#e09a2a", "#7a4a0c"),
    "teal": ("#7fe6d9", "#2aa596", "#0f544c"),
    "orange": ("#ffb27a", "#e8702e", "#7a330c"),
    "slate": ("#c4d2ca", "#7f948a", "#36443d"),
    "rose": ("#ff9ab8", "#e43a72", "#7a1238"),
    "red": ("#ffa29b", "#e2463d", "#76150f"),  # (Dew's sweep 55) Remove's own: the same red as every other trash
    "lime": ("#d8f08a", "#8cbf26", "#3d5a08"),  # Chat (the colour sheet's own job for it: bring Chat back)
    # (user 2026-12-04 "edit, details, add and sound need there own color") Edit's own: pencil yellow, no longer
    # Cancel's slate
    "yellow": ("#ffe880", "#d6b10c", "#6b5500"),
    # (user 2026-12-04) Clip and Screenshot each their own: magenta and cocoa
    "magenta": ("#f39ad8", "#c2369b", "#5e0f48"),
    "cocoa": ("#d8a985", "#8f5e3c", "#45291a"),
    # (user 2026-12-20) a switch that's off, as the place tiles' grey off (platform_logos.off): never a job's colour
    "off": ("#b9bfbc", "#6f7774", "#2f3533"),
}

def _colour_blind() -> bool:
    import sys

    theme = sys.modules.get("sprigcast.app.theme")  # (this pack is plain data: theme only when it's loaded)
    return theme is not None and getattr(theme, "colors_in_use", "") == "colorblind"


if _colour_blind():  # (Petal's job set, user "looks good") Add / on blue, Remove orange-red
    TILE["green"] = ("#86cbf0", "#56b4e9", "#1f5f8a")
    TILE["red"] = ("#e27a2c", "#c85500", "#6b2d00")

# (user 2026-12-04 "the icons need a make over ... the actual icons for each leaf") Leaf kinds in the pack's own
# style, so every leaf tile reads as one set: a white body with dark lines, the same weight as the camera and mic.
LEAF_PATHS = {
    'type': '<path T_ d="M5 4.5h14v4.2h-1.7l-.7-1.8h-3.2v11.2l1.9.7v1.7H8.7v-1.7l1.9-.7V6.9H7.4l-.7 1.8H5z"/>',
    'picture': '<rect T_ x="3" y="4.5" width="18" height="15" rx="2.6"/><circle S_ cx="8.6" cy="9.4" r="1.7"/>'
               '<path d="M3.6 17.2l5.2-5.2 3.6 3.6 2.6-2.6 5.4 5.4"/>',
    'window': '<rect T_ x="3" y="4.5" width="18" height="15" rx="2.6"/><path d="M3 9h18"/>'
              '<circle S_ cx="6.2" cy="6.8" r=".9"/><circle S_ cx="8.9" cy="6.8" r=".9"/>',
    'gamepad': '<path T_ d="M7.2 7.5h9.6a4.2 4.2 0 0 1 4.1 4.8l-.6 4a2.7 2.7 0 0 1-4.8 1.2l-1.3-2H9.8l-1.3 2a2.7 2.7 0 0 1'
               '-4.8-1.2l-.6-4a4.2 4.2 0 0 1 4.1-4.8z"/><path d="M8 10.3v3.4M6.3 12h3.4"/>'
               '<circle S_ cx="15.6" cy="10.9" r="1.05"/><circle S_ cx="17.6" cy="13.1" r="1.05"/>',
    'phone': '<rect T_ x="6.8" y="2.8" width="10.4" height="18.4" rx="2.6"/><path d="M10.6 5.7h2.8"/>'
             '<circle S_ cx="12" cy="18.1" r=".95"/>',
    'phonescreen': '<rect T_ x="6.8" y="2.8" width="10.4" height="18.4" rx="2.6"/><path S_ d="M10.4 8.8v6.4l5-3.2z"/>',
    'capturecard': '<rect T_ x="2.8" y="7.5" width="14.4" height="10" rx="2.2"/><path T_ d="M17.2 10.5h3.8v4h-3.8z"/>'
                   '<path d="M6 14.5h7.5"/><circle S_ cx="6.2" cy="10.6" r=".95"/>',
    'slides': '<rect T_ x="6.5" y="3.5" width="14" height="11" rx="2.2"/><rect T_ x="3.5" y="7.5" width="14" height="12" rx="2.2"/>'
              '<path d="M5.6 17.4l3.4-3.8 2.6 2.7 1.7-1.7 2.4 2.8"/>',
    'globe': '<circle T_ cx="12" cy="12" r="8.6"/><path d="M3.6 12h16.8M12 3.4c-3.1 3-3.1 14.2 0 17.2M12 3.4c3.1 3 3.1 14.2 0 17.2"/>',
    'appsound': '<rect T_ x="3" y="4.5" width="18" height="15" rx="2.6"/><path d="M3 8.7h18M8 12.6v3.6M11 11.3v6.2M14 12.6v3.6M17 13.5v1.8"/>',
    'note': '<path d="M9.2 17.4V6.2l10-2.2v11"/><circle T_ cx="6.7" cy="17.4" r="2.6"/><circle T_ cx="16.7" cy="15" r="2.6"/>',
    'layers': '<path T_ d="M12 3.4l8.8 4.5L12 12.4 3.2 7.9z"/><path T_ d="M5.6 11.1L3.2 12.3l8.8 4.5 8.8-4.5-2.4-1.2"/>'
              '<path d="M5.6 15.3l-2.4 1.2 8.8 4.5 8.8-4.5-2.4-1.2"/>',
    'film': '<rect T_ x="3" y="4.5" width="18" height="15" rx="2.6"/><path S_ d="M10 8.8v6.4l5.2-3.2z"/>',
}
# (user 2026-12-05 "each plugins need better icons") the store plugins' leaves, in the same set
PLUGIN_PATHS = {
    'cup': '<path T_ d="M4.5 8h12v6.2a4.6 4.6 0 0 1-4.6 4.6H9.1a4.6 4.6 0 0 1-4.6-4.6z"/>'
           '<path d="M16.5 9.6h1.4a2.4 2.4 0 0 1 0 4.8h-1.6M8.2 3.6v2M11.8 3.6v2M4 21h13"/>',
    'adbreak': '<rect T_ x="3" y="5" width="18" height="13" rx="2.6"/><path d="M6.8 15l2.2-6.4 2.2 6.4M7.5 13h3"/>'
               '<path d="M13.6 8.6v6.4h1.4a3.2 3.2 0 0 0 0-6.4z"/><path d="M9 21h6"/>',
    'hourglass': '<path T_ d="M6.5 3.5h11v2.8a5.5 5.5 0 0 1-3 4.9L13 12l1.5.8a5.5 5.5 0 0 1 3 4.9v2.8h-11v-2.8a5.5 5.5 0 0 1 3-4.9L11 12'
                 'l-1.5-.8a5.5 5.5 0 0 1-3-4.9z"/><path S_ d="M9 18.8c0-1.6 1.3-2.6 3-3.2 1.7.6 3 1.6 3 3.2z"/>',
    'stopwatch': '<circle T_ cx="12" cy="13.5" r="7.2"/><path d="M12 13.5V9.6M10 3.5h4M12 3.5v2.8M18 6.6l1.4-1.4"/>'
                 '<circle S_ cx="12" cy="13.5" r="1.1"/>',
    'calendar': '<rect T_ x="3.5" y="5" width="17" height="15.5" rx="2.6"/><path d="M3.5 9.8h17M8 3.2v3.6M16 3.2v3.6"/>'
                '<circle S_ cx="8" cy="13.6" r="1.05"/><circle S_ cx="12" cy="13.6" r="1.05"/><circle S_ cx="16" cy="13.6" r="1.05"/>'
                '<circle S_ cx="8" cy="17" r="1.05"/><circle S_ cx="12" cy="17" r="1.05"/>',
    'album': '<rect T_ x="3" y="3" width="18" height="18" rx="2.6"/><circle cx="12" cy="12" r="5"/><circle S_ cx="12" cy="12" r="1.4"/>',
    'disc': '<circle T_ cx="12" cy="12" r="8.6"/><circle cx="12" cy="12" r="2.6"/><path d="M12 5.6a6.4 6.4 0 0 1 6.4 6.4"/>',
    'skull': '<path T_ d="M12 3.2a7.6 7.6 0 0 0-7.6 7.6c0 2.6 1.3 4.6 3.3 5.8V19a1.6 1.6 0 0 0 1.6 1.6h5.4A1.6 1.6 0 0 0 16.3 19v-2.4'
             'c2-1.2 3.3-3.2 3.3-5.8A7.6 7.6 0 0 0 12 3.2z"/><circle S_ cx="9" cy="11.4" r="1.8"/><circle S_ cx="15" cy="11.4" r="1.8"/>'
             '<path d="M10.4 20.4v-2.2M13.6 20.4v-2.2"/>',
    'target': '<circle T_ cx="12" cy="12" r="8.6"/><circle cx="12" cy="12" r="5"/><circle S_ cx="12" cy="12" r="1.7"/>',
    'drop': '<path T_ d="M12 3.2c3.2 4 6.3 7.6 6.3 11a6.3 6.3 0 0 1-12.6 0c0-3.4 3.1-7 6.3-11z"/><path d="M9.2 14.6a2.9 2.9 0 0 0 2.4 2.8"/>',
    'captions': '<rect T_ x="3" y="5" width="18" height="14" rx="2.6"/>'
                '<path d="M10.4 10.2a2.4 2.4 0 1 0 0 3.6M17 10.2a2.4 2.4 0 1 0 0 3.6"/>',
    'people': '<circle T_ cx="9" cy="8.6" r="3.2"/><path T_ d="M3.4 19.6a5.6 5.6 0 0 1 11.2 0z"/>'
              '<path d="M15.2 5.6a3.2 3.2 0 0 1 0 6.1M17.4 13.9a5.6 5.6 0 0 1 3.2 5.7"/>',
    'nametag': '<rect T_ x="2.8" y="6" width="18.4" height="12" rx="2.6"/><circle S_ cx="7.6" cy="11.2" r="1.7"/>'
               '<path d="M5.4 15.2a2.4 2.4 0 0 1 4.4 0M12.4 10.2h5.6M12.4 13.8h3.8"/>',
    'pinmsg': '<path T_ d="M4 5.6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-7l-4 3.6v-3.6H6a2 2 0 0 1-2-2z"/>'
              '<path d="M8 8.4h8M8 11.6h5"/>',
    'share': '<circle T_ cx="17.2" cy="5.8" r="2.6"/><circle T_ cx="6.8" cy="12" r="2.6"/><circle T_ cx="17.2" cy="18.2" r="2.6"/>'
             '<path d="M9.1 10.7l5.8-3.5M9.1 13.3l5.8 3.5"/>',
    'star': '<path T_ d="M12 3.4l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.8l-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z"/>',
    'ticker': '<rect T_ x="2.8" y="7" width="18.4" height="10" rx="2.6"/><path d="M6 12h6.5"/>'
              '<path S_ d="M14.6 9.6v4.8l3.6-2.4z"/>',
    'counter': '<rect T_ x="3.5" y="4.5" width="17" height="15" rx="2.6"/><path d="M9.6 7.8l-1.2 8.4M15.6 7.8l-1.2 8.4M6.6 10.4h11M6 13.6h11"/>',
    'bars': '<rect T_ x="3.6" y="11" width="3.4" height="9" rx="1.2"/><rect T_ x="8.6" y="5" width="3.4" height="15" rx="1.2"/>'
            '<rect T_ x="13.6" y="8.5" width="3.4" height="11.5" rx="1.2"/><rect T_ x="18.6" y="13" width="2.4" height="7" rx="1"/>',
    'avatar': '<circle T_ cx="12" cy="12" r="8.6"/><circle S_ cx="9.2" cy="10.6" r="1.2"/><circle S_ cx="14.8" cy="10.6" r="1.2"/>'
              '<path d="M8.6 14.4a4 4 0 0 0 6.8 0"/>',
    'replay': '<path d="M5 12a7 7 0 1 0 2.1-5"/><path d="M6.6 3.6v3.8h3.8"/><path S_ d="M10.6 9.4v5.2l4.2-2.6z"/>',
    'clipplay': '<path T_ d="M4 9.5h16v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/>'
                '<path d="M4 9.5l.6-3.2a1.6 1.6 0 0 1 1.9-1.3l12.6 2.4M9 5.6l-1 3.9M14 6.6l-1 2.9"/>'
                '<path S_ d="M10.4 12.4v5.2l4.2-2.6z"/>',
    'snap': '<path d="M4 8.5V5.5a1.5 1.5 0 0 1 1.5-1.5h3M15.5 4h3A1.5 1.5 0 0 1 20 5.5v3M20 15.5v3a1.5 1.5 0 0 1-1.5 1.5h-3'
            'M8.5 20h-3A1.5 1.5 0 0 1 4 18.5v-3"/><circle T_ cx="12" cy="12" r="3.8"/>',
    'crown': '<path T_ d="M3.6 8.2l4.3 3.7L12 5.2l4.1 6.7 4.3-3.7-1.9 10H5.5z"/><path d="M5.5 20.6h13"/>',
    'dice': '<rect T_ x="3.6" y="3.6" width="16.8" height="16.8" rx="3.2"/><circle S_ cx="8.4" cy="8.4" r="1.3"/>'
            '<circle S_ cx="12" cy="12" r="1.3"/><circle S_ cx="15.6" cy="15.6" r="1.3"/>',
    'wheel': '<circle T_ cx="12" cy="12" r="8.6"/><path d="M12 3.4v17.2M3.4 12h17.2M5.9 5.9l12.2 12.2M18.1 5.9L5.9 18.1"/>'
             '<circle S_ cx="12" cy="12" r="1.7"/>',
    'fish': '<path T_ d="M6.4 12c2.4-3.8 5.4-5.4 8.4-5.4 3 0 5.2 2 6.6 5.4-1.4 3.4-3.6 5.4-6.6 5.4-3 0-6-1.6-8.4-5.4z"/>'
            '<path T_ d="M6.4 12L2.8 8.7v6.6z"/><circle S_ cx="16.6" cy="10.9" r="1.1"/>',
    'trophy': '<path T_ d="M7.2 3.8h9.6v5.4a4.8 4.8 0 0 1-9.6 0z"/><path d="M7.2 5.6H4.4v1.4a3.2 3.2 0 0 0 3.1 3.2'
              'M16.8 5.6h2.8v1.4a3.2 3.2 0 0 1-3.1 3.2M12 14v3.6M8.4 20.4h7.2M9.6 17.6h4.8"/>',
    'grid': '<rect T_ x="3.6" y="3.6" width="16.8" height="16.8" rx="2.6"/><path d="M9.2 3.6v16.8M14.8 3.6v16.8'
            'M3.6 9.2h16.8M3.6 14.8h16.8"/><circle S_ cx="12" cy="12" r="1.2"/>',
    'swords': '<path d="M4.4 4.4l10.8 10.8M19.6 4.4L8.8 15.2M4.4 4.4h3l8.6 8.6M19.6 4.4h-3L8 13M13.8 18.4l4.6-4.6'
              'M10.2 18.4l-4.6-4.6M16.6 16.6l3 3M7.4 16.6l-3 3"/>',
    'ribbon': '<circle T_ cx="12" cy="9.2" r="5.6"/><path d="M8.8 13.8L7.4 20.6l4.6-2.4 4.6 2.4-1.4-6.8"/>',
    'quiz': '<path T_ d="M4 5.6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-7l-4 3.6v-3.6H6a2 2 0 0 1-2-2z"/>'
            '<path d="M10 8.2a2.1 2.1 0 1 1 2.9 1.9c-.6.3-.9.8-.9 1.4v.3"/><circle S_ cx="12" cy="13.9" r=".9"/>',
    'checklist': '<path d="M4 6.6l1.6 1.6 3-3.1M4 12.6l1.6 1.6 3-3.1M4 18.6l1.6 1.6 3-3.1M11.6 7h8.4M11.6 13h8.4'
                 'M11.6 19h8.4"/>',
    'plugleaf': '<path T_ d="M19.5 4.5C10 4.5 4.5 9 4.5 15.6c0 1.3.3 2.6.8 3.9 7.8.1 14.2-4.6 14.2-15z"/><path d="M5.3 19.5L13 11.8"/>',
}
LEAF_PATHS.update(PLUGIN_PATHS)
PATHS.update(LEAF_PATHS)

# Each icon's own tile colour.
KIND = {"menu": "slate", "search": "slate", "gear": "slate", "record": "amber", "live": "green", "clip": "violet",
        "shot": "blue", "vcam": "teal", "sound": "orange", "mute": "slate", "mic": "green", "add": "green",
        "edit": "yellow", "bloom": "green", "sprig": "green", "leaf": "green", "garden": "green", "dest": "blue",
        "chat": "violet", "hotkey": "slate", "palette": "violet", "mixer": "orange", "monitor": "blue",
        "plug": "teal", "home": "green", "filters": "violet", "funnel": "violet", "bug": "rose", "bulb": "yellow", "shapes": "blue", "eye": "teal", "fade": "blue",
        "health": "green", "lock": "amber", "unlock": "slate", "walkers": "lime", "folder": "amber", "trash": "slate", "pin": "orange",
        "grip": "slate", "reply": "blue", "hide": "slate", "copy": "slate", "clock": "amber", "ban": "rose", "block": "rose",
        "wrench": "violet", "info": "blue", "out": "slate", "in": "slate", "power": "slate", "undo": "slate",
        "redo": "slate", "refresh": "slate", "flag": "rose",
        "pause": "amber", "play": "green",
        "type": "blue", "picture": "blue", "window": "blue", "gamepad": "violet", "phone": "teal",
        "phonescreen": "green", "capturecard": "violet", "slides": "blue", "globe": "teal", "appsound": "orange",
        "note": "orange", "film": "orange", "layers": "amber",
        "cup": "amber", "adbreak": "rose", "hourglass": "yellow", "stopwatch": "teal", "calendar": "violet",
        "album": "magenta", "disc": "cocoa", "skull": "slate", "target": "green", "drop": "blue", "captions": "teal",
        "people": "rose", "nametag": "yellow", "pinmsg": "orange", "share": "violet", "star": "amber",
        "ticker": "blue", "counter": "lime", "bars": "orange", "avatar": "teal",
        "replay": "magenta", "clipplay": "magenta", "snap": "cocoa", "plugleaf": "green", "link": "teal",
        "crown": "amber", "dice": "violet", "wheel": "magenta", "fish": "blue", "trophy": "amber", "grid": "lime",
        "glide": "blue", "slide": "blue", "bounce": "blue", "panzoom": "blue", "swords": "rose", "ribbon": "orange", "checklist": "teal", "smile": "teal", "quiz": "blue"}

# The app's icon names drawn from the pack (icons.icon / icons.tile_icon). Names not here keep their own drawing.
APP_NAMES = {"menu": "menu", "search": "search", "gear": "gear", "record": "record", "broadcast": "live",
             "clip": "clip", "shutter": "shot", "camera": "vcam", "speaker": "sound", "speaker-off": "mute",
             "mic": "mic", "pencil": "edit", "bloom": "bloom", "leaf": "leaf", "tree": "garden",
             "chat": "chat", "keyboard": "hotkey", "monitor": "monitor", "plug": "plug", "eye": "eye",
             "lock": "lock", "folder": "folder", "trash": "trash", "reply": "reply", "eye-off": "hide",
             "copy": "copy", "clock": "clock", "ban": "ban", "block": "block", "grip": "grip",
             "filters": "funnel", "bug": "bug", "bulb": "bulb", "info": "info", "thirds": "thirds"}


# (Petal 12-26) drawings whose line look is a filled shape: in outline mode a single stroke at the same weight, not a
# double outline of the shape
OUTLINE_PATHS = {"type": '<path T_ d="M5.5 7.6V5h13v2.6M12 5v14M9.2 19h5.6"/>'}


# (user 12-29, the cleaner chat) a line's menu, and a follow
# (Petal ACCOUNT-SPEC 12-30) the optional account: a person, and Sign Out's door
# (Petal 01-02) Pip's tour: a ring with a slim diamond needle tilted to the upper right, Search's line weight
PATHS["compass"] = ('<circle T_ cx="12" cy="12" r="8.2" stroke-width="2.2"/>'
                    '<path T_ d="M15.9 8.1L13.1 13.1L8.1 15.9L10.9 10.9Z" stroke-width="1.8"/>')
PATHS["person"] = '<circle T_ cx="12" cy="8" r="4"/><path T_ d="M4.5 20c0-4.2 3.3-6.5 7.5-6.5s7.5 2.3 7.5 6.5z"/>'
PATHS["signout"] = ('<path T_ d="M13.5 4H6a1.5 1.5 0 0 0-1.5 1.5v13A1.5 1.5 0 0 0 6 20h7.5"/>'
                    '<path d="M10.5 12h9.5M16.5 8.5L20 12l-3.5 3.5"/>')
KIND.update(person="teal", signout="slate", shield="teal")  # shield: Security (Petal)
# (Petal, row 38) Larger Preview: two arrows out to the corners
PATHS["expand"] = ('<path T_ d="M14 4h6v6"/><path T_ d="M20 4l-6.5 6.5"/>'
                   '<path T_ d="M10 20H4v-6"/><path T_ d="M4 20l6.5-6.5"/>')
KIND["expand"] = "slate"
# (Petal 12-31) Alerts: a bell, not a bulb (Lights keep theirs)
PATHS["bell"] = ('<path T_ d="M12 3.8a5.6 5.6 0 0 0-5.6 5.6c0 4.4-1.9 5.6-1.9 7.1h15c0-1.5-1.9-2.7-1.9-7.1A5.6 5.6 0 0 0 12 3.8z"/>'
                 '<path d="M10 19.6a2.2 2.2 0 0 0 4 0"/>')
KIND.update(bell="amber")
PATHS["dots"] = "".join(f'<circle S_ cx="{x}" cy="12" r="1.1"/>' for x in (5.5, 12, 18.5))
PATHS["heart"] = '<path T_ d="M12 20S3.5 15 3.5 9.2A4.7 4.7 0 0 1 12 6.6a4.7 4.7 0 0 1 8.5 2.6C20.5 15 12 20 12 20z"/>'


def svg(name: str, mode: str, colour: str = "#ffffff", edge: str = "#000000", bold: bool = False) -> bytes:
    """The SVG of pack icon `name`: mode "line" in `colour`, "outline" (the line drawing with no tinted or solid
    body: menu rows, user 12-26), or "tile" (white body, `edge` lines)."""
    body = OUTLINE_PATHS.get(name, PATHS[name]) if mode == "outline" else PATHS[name]
    if mode == "tile":
        stroke, width = edge, ("2.0" if bold else "1.7")  # bold: the leaf tiles' darker, firmer outline
        t = f'fill="#ffffff" stroke="{edge}" stroke-width="{"1.7" if bold else "1.3"}"'
        s = f'fill="{edge}" stroke="none"'
    elif mode == "outline":  # (Petal 12-26) one weight: every part is a plain stroke
        stroke, width = colour, "1.6"
        t = f'fill="none" stroke="{colour}"'
        s = f'fill="none" stroke="{colour}" stroke-width="1.4"'
    else:
        stroke, width = colour, "1.8"
        t = f'fill="{colour}" fill-opacity="0.2" stroke="{colour}"'
        s = f'fill="{colour}" stroke="none"'
    import re

    def part(match: re.Match) -> str:  # a part's own stroke width (the search ring's) wins over the body's
        tag = match.group(0)
        style = t
        if "stroke-width" in tag:
            style = re.sub(r' stroke-width="[^"]*"', "", style)
        return tag.replace("T_", style)
    body = re.sub(r"<[^>]*T_[^>]*>", part, body).replace("S_", s)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g fill="none" stroke="{stroke}" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{body}</g></svg>').encode()
