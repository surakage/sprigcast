---
title: Lights
group: Using SprigCast
order: 6
summary: Turn Wi-Fi lights (Elgato, Philips Hue, LIFX, Govee, Nanoleaf, WiZ, Yeelight) on and off and set their brightness and temperature from SprigCast, by bloom, going live, stream end or hotkey.
keywords: lights, key light, elgato, control center, hue, philips, lifx, govee, nanoleaf, wiz, yeelight, brightness, temperature, warm, cool, lamp, light strip
opens: tool:lights
---

**Tools → Lights** controls your Wi-Fi lights the way Elgato's Control Center does, and no light's own app needs to be open. Everything stays on your home network, with no account.

## Add your lights

**Find Lights** looks on your Wi-Fi for all of these at once:

| Brand | What to do first |
| --- | --- |
| Elgato (Key Light, Air, Mini, MK.2, Ring Light) | Nothing: set up in Control Center once |
| LIFX | Nothing: set up in the LIFX app once |
| WiZ | Nothing: set up in the WiZ app once |
| Philips Hue | Press the round button on top of the Hue Bridge, then **Pair** |
| Nanoleaf | Hold its power button 5 to 7 seconds until it flashes, then **Pair** |
| Govee | In the Govee Home app: the light's settings, turn on **LAN Control** |
| Yeelight | In the Yeelight app: the light's settings, turn on **LAN Control** |

You can also type an Elgato, WiZ or Yeelight light's address and press **Add**.

Your computer and the lights must be on the same network. Lights that need an online account first (Tuya / Smart Life, newer TP-Link Kasa and Tapo) and USB lights (Logitech Litra) aren't in the list.

## Each light

- The switch turns it on or off.
- **Temperature**: cooler to the left, warmer to the right, across what that light can do.
- **Brightness**: up to 100%.
- **⋯** renames or removes it.

## Change them by themselves

- **A bloom**: right-click it, then **Lights**. **Use Lights As They Are Now** keeps how every light is set right now, and puts them back that way each time that bloom goes on air. **Turn Lights Off** turns them all off. **Leave Lights Alone** does nothing.
- **Going Live** and **Stream Ends**: the same three choices, in Tools → Lights.
- **Hotkeys**: Tools → Hotkeys has a **Lights** group: on, off, on / off, brighter, dimmer, warmer, cooler for each light, and for all lights at once.
- **Apps** like Stream Deck can use the Control API's `lights.set` and `lights.list`.

## Light

Until you add a light, nothing about lights shows outside this window and nothing runs. After that, SprigCast only talks to a light when you change it or a rule, hotkey or app does.
