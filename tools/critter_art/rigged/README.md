# Rigged critters (rebuild started 2026-12-24)

One critter is sculpted once, given bones, and posed by turning them; Blender (bpy) renders each picture with fur and
studio light. Pilfurr the raccoon is the template.

- `model.py`, `sculpt.py`, `base.py`: the sculpt and the skeleton. `stage.py`, `studio.py`: lights, fur, the render.
- `raccoon.py`: Pilfurr. Copy it for another critter.
- `film.py <out> [moves]`: Chat Walkers' 13 moves (194 pictures). With `POSES=stage_poses.json PX=220`: Critter Catch's.
- `fish.py <out>` then `fish_flip.py <out> <critter>`: Pond Cast's angler set.
- `heads.py <frames> <critter>` then `pack_rigged.py <frames> <critter>`: the film and `models.json` entry the app reads,
  with the Glimmer colour pairs from `<critter>-glimmer.json`.
- `stone.py`, `stone_film.py`: Pebblit, Cairnling and Standstone (rigid stones on floating pebble feet, a rig of their own).
  `bubble.py`, `bubble_film.py`: Bubblit, Bubblefin and Cloudbreach. The bubble is not sculpted: `bubble_over()` draws it
  over each finished picture. Bubblit and Cloudbreach are always in the air, and lie on the floor when knocked out or
  asleep. `own_film.py` is the shared film engine for these small rigs (Critter Catch moves and the standing loop too),
  `gen_heads.py <film module> <frames> <kind>` writes the heads and poses files for packing, `gen_fish.py` renders their
  fishing sets, and `cove_shiny.py <frames root> <out.png> <family>` writes the Glimmer pairs and a check picture.
- `crab.py`, `crab_film.py`: Dewclaw, Shellskip and Beaconclaw (4, 6 and 8 stiff legs, two claws, a home on the back; they
  scuttle sideways and pinch), on `own_film.py`. `tort.py`, `tort_film.py` (Cobbletort, Bridgetort, Castletort: a rigid
  shell on the hips, pose key `tuck`) and `sheep.py`, `sheep_film.py` (the cloud sheep) are modules for the four-legged
  rig of `quad.py`, run with `QUAD=tort` or `QUAD=sheep`; `quadm_fish.py` renders their fishing sets.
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
- `hog.py` + `hog_film.py` (Burrbit, Burrguard, Boulderhog) and `paper.py` + `paper_film.py` (Origamouse, Origaminx, Foldrake):
  families on the four-legged rig (`QUAD=hog|paper`). Burrbit curls up and rolls to run, Burrguard swings its tail club,
  Foldrake walks on its legs and flies only when it runs. `quad_family_heads.py` (`FILM=hog_film|paper_film`) and
  `quad_family_fish.py` (`FSCALE` for long ears) are the packer's file and the fishing set for them.
- `clay.py` (Claypip, Kilnling, Terracolossus; `CRITTER=clay CLAY=<name>`) and `mask.py` (Masquelet, Totemask, Ancestree;
  `CRITTER=mask MASK=<name>`): upright families on the raccoon's rig, with `upright_moves.py` (stomping run, slam, drift,
  dash, head butt), `upright_film.py` (a `family_film.py` with `HOVER` in pixels for the two floating spirits, `HOPS`
  for tall ones, and a floor snap so floaters lie on the ground when knocked out or asleep), `upright_fish.py`,
  `upright_heads.py`. `floorcheck.py` tests that floor rule on rendered pictures; `rescale.py` resizes a set about its
  foot point; `batch_shiny.py` writes these twelve critters' Glimmer pairs.
- `rose.py`, `rose_film.py`, `rose_fish.py`: Inchrose, Cocoonrose and Monarose, three small rigs of their own that keep one rosebud
  face (a caterpillar laid along a curve that inches along, a cocoon with a stem and a leaf, a butterfly that walks on its feet and
  flies in the run). Moves are channel dicts (`chans()`); `STAGE=1 PX=165` gives Critter Catch's moves and the standing loop.
  `shroom.py` (`CRITTER=shroom SHROOM=mushmop|capstool|myceliath`): the mushrooms on the raccoon's rig, each stage with its own build
  and a cap-bash attack, rendered with `film_l.py` (`film.py` plus a `MOVES` hook) and `fish.py` (`UNIT`, `ATZ` for the tall ones).
  To pack: `lheads.py <frames> <kind>` (rose family; also copies ko-06 over ko-07..13) or `heads_l.py <frames> <name>` (mushrooms),
  `lshiny.py <frames root> <check.png> [names]` (Glimmer pairs, with the lit shades of each colour so nothing goes blotchy),
  `pack_rigged.py`, then `stagejson.py <stage frames> <name> [px]` and `stage_pack.py`.
- `fawn.py`, `pup.py` (kinds on the four-legged `quad.py` rig, built like `goat.py`): the acorn deer Seedlet, Saplimb, Oakenhart and
  the dandelion pups Dandelet, Puffpaw, Galefluff, each stage with its own build. `fawn_film.py` / `pup_film.py <kind> <out> [moves]`
  run `quad_film.py` through `lq_film.py` (antler butt for the deer; Galefluff floats on its tail and lies on the floor asleep and
  knocked out); `POSES=stage_poses.json PX=165` with `...,stand` gives Critter Catch. `QUAD=fawn|pup lq_fish.py <kind> <out>` is the
  fishing set. Pack with `lheads.py`, `lshiny.py`, `pack_rigged.py` as above.
- `camellia/` (critters 100 to 113; run with this folder and its parent on `PYTHONPATH`): `ckit.py` = shared parts on the
  raccoon's rig; `cat.py` (Kettlekit, Steamtabby), `mouse.py` (Cloverbit, Fortunouse), `bear.py` (Pinecub, Conifurr),
  `tulip.py` (Tulipuff hops; Tuliploft floats under its tulip, on the floor when knocked out or asleep), `jam.py` (Jamling,
  Jamboree) take `CRITTER=<module> KIND=<name>` with `cfilm.py <out> [moves]` (`film.py` plus the module's FRAME / TWEAK
  hooks) and `cfish.py`. `beetle.py` + `beetle_film.py` (Fernbeetle, Frondrhino: a six-legged rig of their own) and
  `cricket.py` (Sparket, Bonfiricket; `BUG=cricket`) run as `CRITTER=beetle_film BUG=<module> KIND=<name> cfilm.py`;
  `bug_fish.py` is their angler set (rod in a front foot). `cship.sh <module> <kind> <frames> [bug]`: tidy, head points
  (`cheads.py`), Glimmer pairs (`cshiny.py`) and `pack_rigged.py`. `clook.py`, `csheet.py`, `bsheet.py`, `cclip.py`: look
  sheets, contact sheets and preview clips.
- `ko_dust.py`: dust ending for preview clips only (the game makes its own). `record_game.py <out.mp4>`: the real
  plugin drawing two Pilfurrs, plain and Glimmer, walking, running and duelling.

Needs Python 3.13 with `bpy==5.3.1`, `scikit-image`, `scipy`, `numpy`, `pillow`; packing needs ffmpeg with SVT-AV1.
- `tquad.py`, `tquad_film.py`, `tquad_fish.py`: the four-legged critters of Field Journal 136 to 151 on the quad rig
  (`QUAD=tquad`): Umbrellama, Napapotamus, Thimbleshrew, Pumpkit, Anvilope, Yarnling, Keykit, Wispurr. One `KINDS` row
  each (proportions, ear, tail and foot style, coat, props) and its own attack (head butt, paw swat or bite).
  `tbird.py`, `tbird_film.py`, `tbird_fish.py`: Letterwing, Wayfinch and Pyrelark on the owl rig (`owl.py`, `owlfilm.py`);
  they walk on their feet and the run is flight. `tmonk.py`: Steamacaque on the raccoon rig (`CRITTER=tmonk film.py`).
  `tweed.py`, `tweed_film.py`: Grumbleweed, a ball of twigs that rolls. `tfilm.py`: a small `Film` class for a rig of its
  own (give it `move()`, `stand_move()`, `own_move()`), used by `tfloat.py` + `tfloat_film.py` (Auroray and Lunatide:
  always in the air, on the floor to sleep and when knocked out) and `tsnake.py` + `tsnake_film.py` (Sylvaroot: coiled at
  rest, stretched out to slither). `theads.py <frames> <kind> <film module> [stage]` writes what the packer needs for
  all of these; pack with `POSES=<frames>/<kind>-poses.json`. They expect the newest `quad.py` / `quad_film.py` and the
  owl files beside them.
- `meme_stage.py`, `meme_scenes.py`, `meme_props.py`, `meme_places.py`: Critter Memes' six critter templates. Rigged critters
  (Pilfurr, Moplet, Crumbun) are posed, given a meme face (mouth and brows laid over their paint) and stood among modelled
  props and backgrounds in one scene. `meme_scenes.py <back|no|yes|yell|buttons|boat|mind> <out.png>` (SIDE=640 SMP=14),
  stack `no` over `yes` as `critter-noyes.png`, name the others `critter-<scene>.png`, then
  `python tools/meme_templates.py --own <folder>` makes them small and lists them first.
