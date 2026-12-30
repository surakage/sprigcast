"""SprigCast's Version 1 icons for the Stream Deck keys (the "SprigCast" key style).

The app's icons are Petal's V1 icon pack (src/sprigcast/app/icon_pack.py, approved 2026-12-02): each a 24 x 24
drawing in two tones, lines plus a body ("T_") and small solid parts ("S_"). The ones the keys use are copied
here so the plugin builds on its own; the keys with no app icon (Path, Media, timers...) are drawn the same way.
"""

PACK = {
    'bloom': '<g T_><circle cx="12.00" cy="7.00" r="3.5"/><circle cx="16.76" cy="10.45" r="3.5"/><circle cx="14.94" cy="16.05" r="3.5"/><circle cx="9.06" cy="16.05" r="3.5"/><circle cx="7.24" cy="10.45" r="3.5"/></g><circle S_ cx="12" cy="12" r="2"/>',
    'eye': '<path T_ d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    'hide': '<path T_ d="M3.5 12s3.5-6 8.5-6 8.5 6 8.5 6-3.5 6-8.5 6-8.5-6-8.5-6z"/><path d="M4 4l16 16"/>',
    'garden': '<path T_ d="M6 14h12l-1.4 6.2a1 1 0 0 1-1 .8H8.4a1 1 0 0 1-1-.8z"/><path d="M12 14V8"/><path T_ d="M12 9c1.4-2.8 3.5-4 6-4.2-.7 2.6-3.1 4-6 4.2zM12 10.5c-1.3-2.2-3.2-3.3-5.5-3.3.8 2.2 2.9 3.3 5.5 3.3z"/>',
    'fade': '<rect T_ x="3" y="5" width="11" height="11" rx="2"/><rect x="10" y="8" width="11" height="11" rx="2"/>',
    'sprig': '<path d="M12 21c0-5-1-9 0-13.5"/><path T_ d="M12 12.5c2-4 5-6 8.5-6.5-1 3.5-4.5 6-8.5 6.5z"/><path T_ d="M11.7 16c-2-3.5-4.8-5-8.2-5 1.2 3.2 4.4 5 8.2 5z"/>',
    'sound': '<path T_ d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4.2 4.2 0 0 1 0 6M18.2 6.5a8 8 0 0 1 0 11"/>',
    'mute': '<path T_ d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>',
    'mixer': '<path d="M6 4v16M12 4v16M18 4v16"/><rect T_ x="3.8" y="12" width="4.4" height="3.6" rx="1.2"/><rect T_ x="9.8" y="6.5" width="4.4" height="3.6" rx="1.2"/><rect T_ x="15.8" y="14" width="4.4" height="3.6" rx="1.2"/>',
    'live': '<circle S_ cx="12" cy="12" r="2.6"/><path d="M8 8.2a5.4 5.4 0 0 0 0 7.6M16 8.2a5.4 5.4 0 0 1 0 7.6M5.2 5.4a9.4 9.4 0 0 0 0 13.2M18.8 5.4a9.4 9.4 0 0 1 0 13.2"/>',
    'dest': '<path T_ d="M3.5 11.2L20.5 4 15 20.5l-3.6-7z"/><path d="M11.4 13.5L20.5 4"/>',
    'record': '<circle T_ cx="12" cy="12" r="8.5"/><circle S_ cx="12" cy="12" r="3.8"/>',
    'clip': '<path T_ d="M4 9.5h16v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M4 9.5l.6-3.2a1.6 1.6 0 0 1 1.9-1.3l12.6 2.4M9 5.6l-1 3.9M14 6.6l-1 2.9"/>',
    'vcam': '<rect T_ x="3" y="6.5" width="12.5" height="11" rx="2.6"/><path T_ d="M15.5 10.5l5.5-3v9l-5.5-3z"/>',
    'shot': '<path T_ d="M3.5 8.5a2 2 0 0 1 2-2h2.2l1.5-2.2h5.6l1.5 2.2h2.2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><circle cx="12" cy="12.8" r="3.6"/>',
    'filters': '<circle T_ cx="9" cy="9.5" r="5"/><circle T_ cx="15" cy="9.5" r="5"/><circle T_ cx="12" cy="14.5" r="5"/>',
    'clock': '<circle T_ cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/>',
    'monitor': '<rect T_ x="3" y="4.5" width="18" height="12" rx="2.2"/><path d="M12 16.5v3.5M8 20h8"/>',
    'health': '<path T_ d="M12 20s-8-4.6-8-10.4A4.4 4.4 0 0 1 12 7a4.4 4.4 0 0 1 8 2.6C20 15.4 12 20 12 20z"/><path d="M5.5 12.5h3l1.5-2.5 2 4.5 1.5-2h3"/>',
    'refresh': '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.8 4.2v4.6h-4.6"/>',
    'mic': '<rect T_ x="9" y="3" width="6" height="11.5" rx="3"/><path d="M5.8 11.5a6.2 6.2 0 0 0 12.4 0M12 17.8v3"/>',
}

# Drawn for the keys in the same style (no app icon of their own).
KEYS_ONLY = {
    # Filter key: a magic wand with sparkles (user 2026-12-29: the three rings were unclear)
    'wand': '<path T_ d="M2.6 19.4L14.4 7.6l2 2L4.6 21.4a1.4 1.4 0 0 1-2 0 1.4 1.4 0 0 1 0-2z"/><path d="M12.4 9.6l2 2"/>'
            '<path S_ d="M18.5 0.8999999999999999L19.51 3.49L22.1 4.5L19.51 5.51L18.5 8.1L17.49 5.51L14.9 4.5L17.49 3.49z"/><path S_ d="M21.2 10.399999999999999L21.82 11.98L23.4 12.6L21.82 13.22L21.2 14.8L20.58 13.22L19.0 12.6L20.58 11.98z"/><path S_ d="M10.5 1.0L11.12 2.58L12.7 3.2L11.12 3.82L10.5 5.4L9.88 3.82L8.3 3.2L9.88 2.58z"/>',
    'bulb': '<path T_ d="M12 3.2a6.2 6.2 0 0 0-3.6 11.3c.7.5 1.1 1.3 1.1 2.1v.6h5v-.6c0-.8.4-1.6 1.1-2.1A6.2 6.2 0 0 0 12 3.2z"/>'
            '<path d="M9.8 20.3h4.4"/>',  # the app's own (icon_pack.py): Tools > Lights
 # new pack-style drawings for keys the app has no icon for (24 box, T_ body, S_ solid)
 'path': '<path d="M4 7h16M4 12h16M4 17h16"/><circle T_ cx="9" cy="7" r="2.3"/><circle T_ cx="15" cy="12" r="2.3"/><circle T_ cx="11" cy="17" r="2.3"/>',
 'play': '<rect T_ x="3" y="5" width="18" height="14" rx="3"/><path S_ d="M10 9l5 3-5 3z"/>',
 'pause': '<rect T_ x="3" y="5" width="18" height="14" rx="3"/><rect S_ x="9" y="9" width="2.2" height="6" rx=".6"/><rect S_ x="12.8" y="9" width="2.2" height="6" rx=".6"/>',
 'countdown': '<circle T_ cx="12" cy="13" r="7.5"/><path d="M9.5 3h5M12 3v2.5M12 13V9M18 6.5l1.5-1.5"/>',
 'timer-add': '<circle T_ cx="12" cy="13" r="7.5"/><path d="M9.5 3h5M12 3v2.5M12 10v6M9 13h6"/>',
 'timer-reset': '<circle T_ cx="12" cy="13" r="7.5"/><path d="M9.5 3h5M12 3v2.5"/><path d="M14.6 11.2a3 3 0 1 0 .3 2.6M15 9.6v1.9h-1.9"/>',
 'replay': '<rect T_ x="3" y="5" width="18" height="14" rx="3"/><path S_ d="M11.5 9l-4 3 4 3zM16.5 9l-4 3 4 3z"/>',
 'freeze': '<path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9M9.5 4.5L12 7l2.5-2.5M9.5 19.5L12 17l2.5 2.5"/>',
 'face': '<circle T_ cx="12" cy="13" r="7.5"/><circle S_ cx="9.5" cy="12" r="1.1"/><circle S_ cx="14.5" cy="12" r="1.1"/><path d="M9.5 15.5q2.5 2 5 0M12 5.5q-.5-2.5-3-3 0 2.5 3 3z"/>',
 'deaths': '<path T_ d="M7 20v-9a5 5 0 0 1 10 0v9z"/><path d="M12 9.5v5M10 11.5h4M4 20.5h16"/>',
 'chapter': '<path T_ d="M8 3.5h8v10l-4-2.8-4 2.8z"/><path d="M3.5 18h17M12 15.5v5"/>',
 'rec-pause': '<circle T_ cx="12" cy="12" r="8.5"/><rect S_ x="9" y="8.5" width="2.2" height="7" rx=".6"/><rect S_ x="12.8" y="8.5" width="2.2" height="7" rx=".6"/>',
 'prompter': '<rect T_ x="4" y="3" width="12" height="18" rx="2.5"/><path d="M7.5 8h5M7.5 11.5h5M7.5 15h3M20 17V7M17.8 9.2L20 7l2.2 2.2"/>',
 'run': '<path d="M7 4.5Q4.5 4.5 4.5 7v2.5Q4.5 12 3 12q1.5 0 1.5 2.5V17q0 2.5 2.5 2.5M17 4.5q2.5 0 2.5 2.5v2.5q0 2.5 1.5 2.5-1.5 0-1.5 2.5V17q0 2.5-2.5 2.5"/><path S_ d="M10 9l5 3-5 3z"/>',
 'clips': '<circle T_ cx="12" cy="12.5" r="7.5"/><path d="M12 8.5v4l2.8 1.8"/><path d="M3 6.5l2.2 2.3 2.4-2"/>',
 'move': '<rect T_ x="8" y="8" width="8" height="8" rx="2"/><path d="M2.5 12h4M4.5 10l-2 2 2 2M21.5 12h-4M19.5 10l2 2-2 2M12 3.5v2M12 18.5v2"/>',
 'vodsafe': '<path T_ d="M12 3l7.5 3v5.5c0 4.6-3.2 8-7.5 9.5-4.3-1.5-7.5-4.9-7.5-9.5V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
 'hang': '<rect T_ x="3.5" y="6" width="7" height="12" rx="1.8"/><path d="M12 3.5v17" stroke-dasharray="2 2"/><rect x="13.5" y="6" width="7" height="12" rx="1.8"/><path d="M6 3.5h12M15.8 1.8L18 3.5l-2.2 1.7"/>',
 'pixel': '<rect T_ x="3.5" y="3.5" width="17" height="17" rx="3"/><rect S_ x="6.5" y="6.5" width="4" height="4"/><rect S_ x="13.5" y="6.5" width="4" height="4"/><rect S_ x="10" y="10" width="4" height="4"/><rect S_ x="6.5" y="13.5" width="4" height="4"/><rect S_ x="13.5" y="13.5" width="4" height="4"/>',
 'break': '<path T_ d="M4.5 9h12v5.5a5 5 0 0 1-5 5h-2a5 5 0 0 1-5-5z"/><path d="M16.5 10.5h1.2a2.6 2.6 0 0 1 0 5.2h-1.4M8 3.5q-1 1.5 0 3M11.5 3.5q-1 1.5 0 3"/>',
 'end': '<path d="M6 21V3.5"/><path T_ d="M6 4h12l-2.5 4 2.5 4H6z"/>',
 'alerts': '<path T_ d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0M12 3v2"/>',
 'tts': '<path T_ d="M4 5.5h16a1.5 1.5 0 0 1 1.5 1.5v8.5a1.5 1.5 0 0 1-1.5 1.5h-9l-4.5 3.5V17H4a1.5 1.5 0 0 1-1.5-1.5V7A1.5 1.5 0 0 1 4 5.5z"/><path d="M7.5 10h9M7.5 13h6"/>',
 'hydrate': '<path T_ d="M12 3s6 6.6 6 11a6 6 0 0 1-12 0c0-4.4 6-11 6-11z"/><path d="M9 14.5a3 3 0 0 0 3 3"/>',
 'clipnext': '<rect T_ x="3" y="5" width="18" height="14" rx="3"/><path S_ d="M8.5 9l5 3-5 3z"/><path d="M15.5 9v6"/>',
 'nametag': '<path T_ d="M3.5 7.5A1.5 1.5 0 0 1 5 6h9.5l6 6-6 6H5a1.5 1.5 0 0 1-1.5-1.5z"/><path d="M7 10.5h5M7 13.5h3"/>',
 'goal': '<circle T_ cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="5"/><circle S_ cx="12" cy="12" r="1.8"/>',
 'reward': '<path T_ d="M4 9.5h16v3.5H4zM5.5 13h13v7.5h-13z"/><path d="M12 9.5v11M12 9.5Q9 3.5 6.5 6t5.5 3.5Q15 3.5 17.5 6T12 9.5"/>',
 'points': '<circle T_ cx="12" cy="12" r="8.5"/><path S_ d="M12 6.8l1.6 3.3 3.6.5-2.6 2.5.6 3.6-3.2-1.7-3.2 1.7.6-3.6-2.6-2.5 3.6-.5z"/>',
 'battles': '<path d="M4 4l9 9M4 4h3.5M4 4v3.5M20 4l-9 9M20 4h-3.5M20 4v3.5"/><path T_ d="M10.5 14.5l-3 3 1.5 1.5 3-3M13.5 14.5l3 3-1.5 1.5-3-3"/><path d="M5.5 19.5l2-2M18.5 19.5l-2-2"/>',
 'acorns': '<path T_ d="M6.5 11h11c0 5-2.5 8.5-5.5 9.5-3-1-5.5-4.5-5.5-9.5z"/><path T_ d="M5 11a7 5 0 0 1 14 0z"/><path d="M12 6V3.5"/>',
 'poll': '<rect T_ x="4" y="13" width="4" height="7" rx="1"/><rect T_ x="10" y="6" width="4" height="14" rx="1"/><rect T_ x="16" y="10" width="4" height="10" rx="1"/>',
 'prediction': '<circle T_ cx="12" cy="10.5" r="6.5"/><path d="M7 20h10M9 17.5l-1 2.5M15 17.5l1 2.5"/><path S_ d="M10 8.2a2.6 2.6 0 0 1 2.4-1.4"/>',
 'duck': '<rect T_ x="9" y="3" width="6" height="11.5" rx="3"/><path d="M5.8 11.5a6.2 6.2 0 0 0 12.4 0M12 17.8v3M2.5 6l2 2.2-2 2.2M21.5 6l-2 2.2 2 2.2"/>',
}

PATHS = {**PACK, **KEYS_ONLY}

# Tile colours (top, bottom, edge), as in the app's icon pack.
TILE = {'green': ('#6fe3a3', '#2fae6b', '#155c38'), 'blue': ('#8cc2ff', '#3d7fd6', '#1b3f73'), 'violet': ('#cfa6ff', '#8a55d6', '#46257a'), 'amber': ('#ffd27a', '#e09a2a', '#7a4a0c'), 'teal': ('#7fe6d9', '#2aa596', '#0f544c'), 'orange': ('#ffb27a', '#e8702e', '#7a330c'), 'slate': ('#c4d2ca', '#7f948a', '#36443d'), 'rose': ('#ff9ab8', '#e43a72', '#7a1238')}
