---
title: Lights
group: Using SprigCast
order: 6
summary: Turn Elgato Key Lights on and off and set their brightness and temperature from SprigCast, by bloom, going live, stream end or hotkey.
keywords: lights, key light, elgato, control center, brightness, temperature, warm, cool, lamp, light strip
opens: tool:lights
---

**Tools → Lights** controls your Elgato Key Lights the way Elgato's Control Center does, and Control Center doesn't need to be open.

## Add your lights

- **Find Lights** looks on your Wi-Fi for Elgato Key Lights (Key Light, Air, Mini, MK.2).
- Or type a light's address and press **Add**. Control Center shows it in the light's settings.

Your computer and the lights must be on the same network.

## Each light

- The switch turns it on or off.
- **Temperature**: cooler to the left, warmer to the right (2900 K to 7000 K).
- **Brightness**: 3% to 100%.
- **⋯** renames or removes it.

## Change them by themselves

- **A bloom**: right-click it, then **Lights**. **Use Lights As They Are Now** keeps how every light is set right now, and puts them back that way each time that bloom goes on air. **Turn Lights Off** turns them all off. **Leave Lights Alone** does nothing.
- **Going Live** and **Stream Ends**: the same three choices, in Tools → Lights.
- **Hotkeys**: Tools → Hotkeys has a **Lights** group: on, off, on / off, brighter, dimmer, warmer, cooler for each light, and for all lights at once.
- **Apps** like Stream Deck can use the Control API's `lights.set` and `lights.list`.

## Light

Until you add a light, nothing about lights shows outside this window and nothing runs. After that, SprigCast only talks to a light when you change it or a rule, hotkey or app does.
