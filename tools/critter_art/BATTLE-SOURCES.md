# Where the critter battle fields come from

`battle_scenes.py` renders `src/sprigcast/store/assets/battle_fields/<season>-<time>.webp` in Blender with Pond Cast's
scene kit (`tools/fish_art/pond_scenes.py`). Every model, ground picture and sky in them is from
[Poly Haven](https://polyhaven.com), all CC0 (read 2026-12-26):

- Models: fir_sapling_medium, tree_small_02, island_tree_02, grass_medium_01, grass_medium_02, fern_02, flower_gazania,
  flower_empodium, flower_ursinia, periwinkle_plant, dandelion_01, rock_moss_set_01, namaqualand_boulder_02,
  namaqualand_boulder_05.
- Ground: leafy_grass, brown_mud_leaves_01, river_small_rocks, snow_02.
- Skies: kloofendal_48d_partly_cloudy_puresky, kloofendal_overcast_puresky, qwantani_sunset_puresky.

To make them again: fetch those from Poly Haven into one folder the way `pond_scenes.py` reads them (models as
`<name>/<name>.gltf`, ground as `tex/<name>_d.jpg`, skies as `<name>.hdr`), run
`python battle_scenes.py <that folder> <out>` with Blender's bpy, then `python pack_fields.py <out>`.
