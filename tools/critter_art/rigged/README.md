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
  In `brick_film.py`, `seal_film.py` and `quad_film.py`: `played()` lays idle, jump, wave and sleep out the way the games play
  them; `stand_move()` is the 72-picture standing loop and `own_move()` Critter Catch's spawn, call, alarm, flail, burst
  and look drawn on the rig (the look ends as the mirror of the run's first picture). Run with
  `POSES=stage_poses.json PX=220 <film>.py <kind> <out> idle,spawn,call,alarm,flail,burst,look,run,stand`.
- `quad.py`, `quad_film.py`, `quad_fish.py`, `quad_heads.py`: a four-legged rig (paws planted by reach, a jaw that opens) for
  Kelpup and Kelphound (trot, gallop, bite; a howl for the call; `quad_heads.py <frames> <kind>` then pack as above); `misthare.py` + `misthare_film.py` put Mistling and Foghare on it (`QUAD=misthare`: hop, hind-leg kick).
- `frog.py`, `tadpole.py`, `gstage.py`, `frogfilm.py`, `tadfilm.py`, `frogfish.py`: Glowpole (a tadpole: body, tail, leg buds),
  Lumipad and Lanterntoad (one frog rig: hands and hind legs reach targets, a throat lantern that swells and glows, a
  tongue). `frogfilm.py <kind> <out>` / `tadfilm.py <out>`: the 13 moves; with `STAGE=1 PX=220`: Critter Catch's, laid
  out as the game plays them. To pack: copy the ko-06 picture over ko-07..13, `frog_clean.py <frames> <kind>`,
  `frog_heads.py <frames> <kind> [stage <tall>]`, `frog_shiny.py` (the family's Glimmer pairs), `frog_pack.py <frames> <kind>`.
- `otter.py` (Pebblotter, Raftotter, Weirwarden; `OTTER=<name>`) and `hare.py` (Crumbun, Loafhare, Hearthare; `HARE=<name>`): families on the
  raccoon's rig. `family_film.py`, `family_fish.py`, `family_heads.py` are `film.py`, `fish.py`, `heads.py` taking the critter file from
  `CRITTER=<module>` (its NAME, TALL, TAIL_RUN and its own MOVES, such as the hare's hop and hind-leg kick).
  `family_stills.py <frames root> <names> --write`: the Field Journal pictures, plain and Glimmer.
- `snail.py` (Lichenail, Terrashell, Greenhaven; `SNAIL=<name>`), `ferret.py` (Bramblet, Thornferret, Hedgewyrm; `FERRET=<name>`), `flower.py`
  (Budling, Petalskirt, Florabelle; `FLOWER=<name>`) and `bee.py` (Pollipuff, Hummbud, Hiveheart; `BEE=<name>`): four more families on the
  raccoon's rig. `film_s.py`, `fish_s.py`, `heads_s.py` are the family tools plus hooks a critter file may define: `MOVES` and
  `STAGE_MOVES` (its own moves by name, each returning a pose and its lift, lean and facing), `stand`, and `after` (a last touch on
  every picture, such as wings that beat). The snail has no limbs (its shell rides one bone, its feelers the ear bones) and fishes with the rod
  in its mouth (`snail_fish.py`). Critters with legs and wings (the bees, Hedgewyrm, Florabelle) walk, and fly only in the run.
  `grow.py`: `grow(model, dz, z0, z1, wide)` lengthens or broadens a built model (bones, arms and paint follow), which is how each
  stage of these families gets its own build. Delete `<name>.npz` after changing a sculpt.
- `ko_dust.py`: dust ending for preview clips only (the game makes its own). `record_game.py <out.mp4>`: the real
  plugin drawing two Pilfurrs, plain and Glimmer, walking, running and duelling.

Needs Python 3.13 with `bpy==5.3.1`, `scikit-image`, `scipy`, `numpy`, `pillow`; packing needs ffmpeg with SVT-AV1.
