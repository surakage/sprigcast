# Rigged critters (rebuild started 2026-12-24)

One critter is sculpted once, given bones, and posed by turning them; Blender (bpy) renders each picture with fur and
studio light. Pilfurr the raccoon is the template.

- `model.py`, `sculpt.py`, `base.py`: the sculpt and the skeleton. `stage.py`, `studio.py`: lights, fur, the render.
- `raccoon.py`: Pilfurr. Copy it for another critter.
- `film.py <out> [moves]`: Chat Walkers' 13 moves (194 pictures). With `POSES=stage_poses.json PX=220`: Critter Catch's.
- `fish.py <out>` then `fish_flip.py <out> <critter>`: Pond Cast's angler set.
- `heads.py <frames> <critter>` then `pack_rigged.py <frames> <critter>`: the film and `models.json` entry the app reads,
  with the Glimmer colour pairs from `<critter>-glimmer.json`.
- `brick.py`, `brick_film.py`, `brick_fish.py`, `brick_heads.py`: Brickling and Chimnipede, with a rig of their own (a row of
  bricks). `brick_heads.py <frames> <kind>` writes what the packer needs; pack with `POSES=<frames>/<kind>-poses.json`.
- `seal.py`, `seal_film.py`, `seal_fish.py`, `seal_heads.py`: Frostlet and Glaciseal (belly scoot, flipper slap), packed the same way.
- `otter.py` (Pebblotter, Raftotter, Weirwarden; `OTTER=<name>`) and `hare.py` (Crumbun, Loafhare, Hearthare; `HARE=<name>`): families on the
  raccoon's rig. `family_film.py`, `family_fish.py`, `family_heads.py` are `film.py`, `fish.py`, `heads.py` taking the critter file from
  `CRITTER=<module>` (its NAME, TALL, TAIL_RUN and its own MOVES, such as the hare's hop and hind-leg kick).
  `family_stills.py <frames root> <names> --write`: the Field Journal pictures, plain and Glimmer.
- `ko_dust.py`: dust ending for preview clips only (the game makes its own). `record_game.py <out.mp4>`: the real
  plugin drawing two Pilfurrs, plain and Glimmer, walking, running and duelling.

Needs Python 3.13 with `bpy==5.3.1`, `scikit-image`, `scipy`, `numpy`, `pillow`; packing needs ffmpeg with SVT-AV1.
