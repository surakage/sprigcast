# Critter Catch art

`src/sprigcast/store/assets/critters/` holds a picture of each of the 151 Village Critters (and its Glimmer colours),
drawn from THSV StreamBridge's `critters.js` (SVG art with CSS colours and animations, which Qt's SVG renderer can't
draw: no CSS variables, no clip paths). `village.json` is StreamBridge's `VILLAGE` list plus each critter's base catch
rate: `[number, name, rarity, type, stage, Field Journal entry, rate]`.

To draw them again (a new critter, new colours):

    node tools/critter_art/shots.js path/to/critters.js /tmp/critters 256

then save each PNG as WebP at quality 80 (QImage.save(path, "webp", 80)) under the assets folder as `name.webp` and
`name-glimmer.webp`. 256 px is sharp for the card's 300-unit picture at 1080p; all 302 come to about 1.9 MB.
