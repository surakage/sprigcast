# Critter Catch art

`src/sprigcast/store/assets/critters/` holds a picture of each of the 151 Village Critters (and its Glimmer colours),
drawn from THSV StreamBridge's `critters.js` (SVG art with CSS colours and animations, which Qt's SVG renderer can't
draw: no CSS variables, no clip paths). `village.json` is StreamBridge's `VILLAGE` list plus each critter's base catch
rate: `[number, name, rarity, type, stage, Field Journal entry, rate]`.

To draw them again (a new critter, new colours):

    node tools/critter_art/shots.js path/to/critters.js /tmp/critters 256

then save each PNG as WebP at quality 80 (QImage.save(path, "webp", 80)) under the assets folder as `name.webp` and
`name-glimmer.webp`. 256 px is sharp for the card's 300-unit picture at 1080p; all 302 come to about 1.9 MB.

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
