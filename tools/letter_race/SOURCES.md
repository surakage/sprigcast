# Where Letter Race's pictures and answers come from

## Pictures

The board, the 26 letter medallions and the two answer slips are rendered with Blender by `render.py` in the finish
the streamer approved on 2026-12-24 (real light and materials, no outlines), then packed by `pack.py`.

| Used for | Asset | Author | Licence | Page |
|---|---|---|---|---|
| The board's rim | Black Walnut Veneer 01 (2k diff, nor_gl, rough) | Jenelle van Heerden | CC0 | https://polyhaven.com/a/black_walnut_veneer_01 |

The letters are set in Nunito Black, the app's own font. Everything else (felt, gold, paper) is a Blender material.

## Answers

`build_answers.py` makes `answers.txt.gz`. 21 categories come from WordNet 3.0 (Princeton University, free to use and
ship with its notice, kept as NOTICE.txt beside the lists; https://wordnet.princeton.edu/), with everyday answers added
in `EXTRA`. 9 categories no database can judge are written by hand in `hand_lists.py`.
