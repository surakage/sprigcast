---
title: Moving from OBS
group: Help
order: 12
summary: Bring your scenes from OBS, Streamlabs or Meld, and find your way around.
keywords: obs, streamlabs, meld, import, switch
---

## Import your scenes

**Gardens → Import…** takes scene collections from OBS, Streamlabs and Meld. **Import from OBS** and **Import from Streamlabs** list the ones already on this PC.

- Scenes become blooms. Nested scenes and groups become sprigs.
- A vertical canvas (OBS 31 / Aitum Vertical, Streamlabs dual output) comes along too.
- Positions, crops, volumes, filters and stingers carry over, and your mic and desktop sound aren't doubled.
- A short list says what to check afterwards.

![The import summary after bringing in an OBS scene collection](placeholder)

## The words

| OBS | SprigCast |
| --- | --- |
| scene | bloom |
| nested scene or group | sprig |
| scene collection | garden |
| profile | path |
| stream service | place |
| remux | Repot (File → Repot as MP4) |

## What's different

- **No Studio mode.** Clicking a bloom puts it on air. Edit on the [Build screen](https://sprigcast.slothbloom.com/guide/build-screen) instead: it never touches what's on air.
- **Both shapes at once.** Every bloom can have a horizontal and a vertical version.
- **Sound belongs to the show**, not to a scene. See [Sound](https://sprigcast.slothbloom.com/guide/sound).

## Your stream tools

Tools that talk to OBS can talk to SprigCast through **Compatibility mode** (Settings → Connections), which speaks obs-websocket 5. For everything SprigCast can do, use its own [control API](https://sprigcast.slothbloom.com/api).
