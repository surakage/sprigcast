---
title: Lights
group: Using SprigCast
order: 6
summary: Turn Wi-Fi lights (Elgato, Philips Hue, LIFX, Govee, Nanoleaf, WiZ, Yeelight) on and off and set their brightness, temperature and color from SprigCast, by bloom, going live, stream end, hotkey, Stream Deck, the phone's Deck, or your viewers' chat and rewards.
keywords: lights, key light, elgato, control center, hue, philips, lifx, govee, nanoleaf, wiz, yeelight, brightness, temperature, warm, cool, lamp, light strip, color, rgb, viewers, chat command, !light, reward, channel points, stream deck, deck
opens: tool:lights
---

**Tools → Brand Kit → Lights** controls your Wi-Fi lights the way Elgato's Control Center does, and no light's own app needs to be open. Everything stays on your home network, with no account.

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
- **Color** (only on lights that show colors, such as LIFX, Hue color bulbs, Govee, Nanoleaf, WiZ, Yeelight color bulbs and the Elgato Light Strip): white first, then the common colors, and **+** for any color. Elgato Key Lights are white only.
- **⋯** renames or removes it.

## Change them by themselves

- **A bloom**: right-click it, then **Lights**. **Use Lights As They Are Now** keeps how every light is set right now, and puts them back that way each time that bloom goes on air. **Turn Lights On** turns them all on, at the temperature and brightness each had last. **Turn Lights Off** turns them all off. **Leave Lights Alone** does nothing. Setting a rule on the bloom that is on air now changes the lights at once. **Tools → Lights → Rules** has the same choices for every bloom in the open garden, and marks the ones with a rule with a ●.
- With a horizontal and a vertical canvas, each bloom uses its rule when it goes on air. When both change together, the horizontal one's rule is used.
- **Going Live** and **Stream Ends**: the same four choices, in Tools → Brand Kit → Lights.
- **Hotkeys**: Settings → Hotkeys has a **Lights** group: on, off, on / off, brighter, dimmer, warmer, cooler for each light, and for all lights at once.
- **Stream Deck**: the **Light** key turns a light (or all of them) on or off, brighter, dimmer, warmer, cooler, or to a color, and lights up while the light is on.
- **The phone's Deck**: **+**, then **Lights**: the same jobs as the Stream Deck key.
- **Apps** can use the Control API's `lights.set`, `lights.color` and `lights.list`.

## Let your viewers change them

The **Viewers** page in Tools → Brand Kit → Lights (off until you turn on **Let Viewers Change Them**):

- **Chat Command**: viewers type `!light purple`, `!light #ff8800` or `!light warm`, on the places you pick. **Who** can use it, and **Waits** for everyone and for each viewer. Moderators don't wait.
- **Rewards**: make a reward that asks viewers for text in **Tools → Chat → Rewards**, then pick it here (Twitch, Kick). A word that isn't a color gets the viewer's points back.
- **Lights**: pick which lights viewers can change. None picked means all of them.
- **Go Back After**: puts the lights back as they were after that many seconds. What you, a hotkey or a rule change meanwhile stays. **0** leaves them.
- **Only While Live**: on by default.

Viewers can type a color's name (red, hot pink, teal, gold…), a `#hex` color, `random`, or a white: `warm`, `white`, `cool`, `daylight`, or a kelvin like `4000K`. Colors go only to lights that show colors; whites go to every light. Brightness always stays yours, so no one can make a light dark.

## If a light doesn't answer

A light that misses a call is asked again up to 3 times. If your router gave it a new address, SprigCast looks for it by itself (at most every 10 minutes); **Find Lights** does it right away. A Hue Bridge or Nanoleaf at a new address needs **Find Lights**. A light that was off at the wall gets its next change once it's back.

## Light

Until you add a light, nothing about lights shows outside this window and nothing runs. After that, SprigCast only talks to a light when you change it or a rule, hotkey or app does.
