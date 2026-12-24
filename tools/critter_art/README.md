# Critter Catch art

`src/sprigcast/store/assets/critters/` holds a picture of each of the 151 Village Critters (and its Glimmer colours),
256 px, standing: what chat, alerts, plugin previews and the Twitch extension show. They're the first picture of each
critter's Critter Catch film (below), written by `models/stage_pack.py`. `village.json` is StreamBridge's `VILLAGE` list
plus each critter's base catch rate: `[number, name, rarity, type, stage, Field Journal entry, rate]`.

## The critters that move (Chat Walkers)

`rigs.json.gz` in the same folder holds the same drawings in pieces (body, legs, arms, eyes, tails, wings), which
`src/sprigcast/critter_rig.py` poses and paints with Qt. To make it again (a new critter, new colours):

    node tools/critter_art/rig.js path/to/critters.js /tmp/critters.json
    python tools/critter_art/rig.py /tmp/critters.json src/sprigcast/store/assets/critters/rigs.json.gz

`rig.js` reads each drawing as the browser shows it (colours, Glimmer colours, places); `rig.py` sorts the pieces into
legs, arms and eyes. Look at a new critter's walk, wave and knock-out: when a piece is taken for the wrong thing, put it
right in the sets near the end of `rig.py`.
Their light (rounding, shine, shadows between pieces, eyes) is added by `src/sprigcast/critter_light.py` as they're painted.

## The 3D critters

`models/` in the assets folder holds each critter that has been modelled in 3D as one small AV1 film (all 194 pictures
of its 13 moves, colour on the left, cut-out on the right; about 110 KB each) and `models.json`, which says what's
where. `src/sprigcast/critter_models.py` reads them; a critter without a film is drawn from its rig as before. The
scripts are in `tools/critter_art/models/`:

    python tools/critter_art/models/poses.py                          # the drawn critters' poses -> poses.json
    pip install bpy==5.3.1                                            # Blender as a Python module (Python 3.13)
    python tools/critter_art/models/render.py pilfurr /tmp/pictures   # every picture of one critter, about 2 minutes
    python tools/critter_art/models/pack.py /tmp/pictures pilfurr     # -> pilfurr.webm + models.json (needs ffmpeg)

Each critter is a function (`critters.py`, `wood.py`, `water.py`, `bugs.py`, `beasts.py`, `sky.py`, `things.py`, `folk.py`) built
from the shapes in `parts.py` and `forms.py`; `moves.py` puts it into a pose. A critter only ever moves what it has:
one without arms waves with an ear, a wing, a leaf or its eye stalks. `models/anatomy.py`
says which real animal each critter is, and so what its paws, claws, hooves and legs are like. The paint is flat, like a hand-coloured cartoon
frame (`kit.cel`: the colour, one shadow tone, an ink line round every shape), with no shine except in the eyes. Asleep,
legs fold and heads sink; snails and tortoises draw into their shells (`Critter.tuck`).

## Critter Catch: the larger films and the Baskets

`stage/` in the assets folder holds each critter again, larger, in the moves a catch needs (idle, spawn, call, alarm,
flail, burst, look, run: 116 pictures, about 90 KB each), and the three Baskets (`basket-jar`, `basket-honey`,
`basket-moon`), with `stage.json` saying what's where. `src/sprigcast/critter_stage.py` reads them. To make them again:

    python tools/critter_art/models/stage_poses.py                                       # -> stage_poses.json
    PX=110 POSES=stage_poses.json python tools/critter_art/models/render.py pilfurr /tmp/stage   # in Blender's Python
    python tools/critter_art/models/basket.py honey /tmp/baskets                         # in Blender's Python
    python tools/critter_art/models/stage_pack.py /tmp/stage pilfurr                     # -> the film and both stills
    python tools/critter_art/models/stage_pack.py /tmp/baskets honey

`basket.py` weaves a real basket (staves, and bands that go over one and under the next), so when it bursts each strand
flies off on its own. Its mouth stays down and its feet at 0, as the critters' are. After new stills, pack the Twitch
extension again (`integrations/twitch-extension/tools/pack.py`) and upload it.

## Critter Memes: the critters' own meme templates

`models/meme_scenes.py` stages our critters in a meme idea (looking back, no and yes, yelling at a calm sloth, two
buttons, calm on a sinking boat, change my mind), with `meme_kit.py`'s actors and props. Then `meme_compose.py` paints
the backdrops and saves them, and `tools/meme_templates.py` lists them with the free paintings. Needs `poses.json` (above):

    SMP=10 python tools/critter_art/models/meme_scenes.py back /tmp/cuts/back.png                   # in Blender's Python
    T=0.25 SIDE=480 SMP=6 python tools/critter_art/models/meme_scenes.py boat /tmp/cuts/boat-03.png  # frame 3 of 12
    python tools/critter_art/models/meme_compose.py /tmp/cuts /tmp/scenes                            # needs Pillow
    python tools/meme_templates.py /tmp/downloads /tmp/list.json /tmp/scenes

They're our own idea of each joke, staged with our own critters: nothing is traced from the photo or drawing it's known from.
