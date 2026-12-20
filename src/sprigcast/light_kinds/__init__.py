"""The light brands Tools > Lights can control, each on the home network with no account (key_lights.py uses them).

Each brand module has KIND, LABEL, WARM_K / COOL_K, SETUP (one line on what to do first), find(seconds) ->
(lights ready to use, bridges or panels that need one button press), read(light) and write(light, state). Hue and
Nanoleaf also have pair(found).

Left out on purpose (user 2026-12-20: "not a hassle to set up"): brands that need an account's cloud key first
(Tuya / Smart Life, newer TP-Link Kasa and Tapo), and lights on USB rather than Wi-Fi (Logitech Litra).
"""

from __future__ import annotations

from sprigcast.light_kinds import elgato, govee, hue, lifx, nanoleaf, wiz, yeelight

KINDS = {m.KIND: m for m in (elgato, hue, lifx, govee, nanoleaf, wiz, yeelight)}


def kind_of(light) -> object:
    return KINDS.get(getattr(light, "kind", "elgato"), elgato)
