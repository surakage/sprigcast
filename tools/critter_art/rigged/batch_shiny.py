"""batch_shiny.py <out dir>: writes <critter>-glimmer.json for Sequoia's four families: pairs of (plain colour,
glimmer colour) for the app's recolouring. One scheme per family. Eye, nose and mouth colours map to themselves."""
import json, sys
KEEP = ["#17100f", "#070405", "#ffffff", "#7b2f3c", "#f08a96", "#f2a0ae"]
FAM = {
    # blue coats and quills with icy tips, golden boulders with pink moss
    ("burrbit", "burrguard", "boulderhog"): [("#a8693e", "#8fa9d6"), ("#7c4a2a", "#6a7fae"), ("#6b4126", "#5a6b87"), ("#8f5a30", "#7a90b6"), ("#5f3920", "#505f78"), ("#b27a44", "#98b2e0"),
                                              ("#ffe9c6", "#fff8ee"), ("#f3ddb2", "#e6f4ff"), ("#a9a5a6", "#f0cf6a"), ("#77737a", "#c09a3a"), ("#c9c5c2", "#ffe9a0"), ("#79b24c", "#f0a8c8"),
                                              ("#5c9a3c", "#d97fa8"), ("#3a2220", "#3a2220"), ("#6a3a2a", "#4a5578"), ("#96684c", "#7f97c4"), ("#6c4732", "#5d6f98"), ("#80664f", "#7480a8"), ("#5c4636", "#535d80"), ("#6f8f3a", "#d98aa8"), ("#fff6e2", "#fff6e2")],
    # sky-blue paper with pink pages and a gold seal
    ("origamouse", "origaminx", "foldrake"): [("#f7efde", "#dceaff"), ("#e4d6bc", "#b9cdf2"), ("#c8b592", "#93aede"), ("#7d6f60", "#5a6a94"), ("#f0c890", "#ffd9e6"), ("#d9a868", "#f5a8c4"),
                                              ("#d9404f", "#e8b020"), ("#8ea2cc", "#b48fd8"), ("#4a3f3a", "#4a3f3a"), ("#f7b6c2", "#f7b6c2"), ("#c2475a", "#c2475a"), ("#ff8fa9", "#ff8fa9")],
    # jade-green glaze, rose paint, blue fire in the cracks
    ("claypip", "kilnling", "terracolossus"): [("#e58a62", "#8fd0b8"), ("#eda06a", "#9cdcc4"), ("#d97a4e", "#7fc2aa"), ("#b85f3c", "#5fa890"), ("#c46c40", "#6ab49a"), ("#a34f2e", "#55987f"),
                                               ("#4a2214", "#1f4a44"), ("#ffd257", "#fff0c0"), ("#3aa7c9", "#e06a8a"), ("#ffd36a", "#a8f0ff"), ("#ff8a3a", "#4ac8f0"), ("#ff8f86", "#ff8f86"),
                                               ("#5b1f2b", "#5b1f2b"), ("#2a150b", "#2a150b"), ("#f6b98a", "#c4f0e0")],
    # bone-white masks on violet spirits; a birch with cherry blossom
    ("masquelet", "totemask", "ancestree"): [("#dd9456", "#f2f0f5"), ("#a8642f", "#b9b4c6"), ("#c6efe3", "#e6ccff"), ("#8ad2c0", "#b48af0"), ("#e0475a", "#3ab0c8"), ("#ffc93a", "#ffc93a"),
                                             ("#8fb5dd", "#f08ab0"), ("#8a5a36", "#c9c4d2"), ("#63402a", "#8e889c"), ("#84cf5c", "#f6a8c8"), ("#43923a", "#d9709c"), ("#0c4a48", "#3a1a5a"),
                                             ("#2fb5a8", "#a070e0"), ("#2a1a14", "#2a1a14"), ("#e8694e", "#3ab0c8"), ("#3a5f9a", "#c0507a")],
}
for names, pairs in FAM.items():
    for n in names:
        json.dump([list(p) for p in pairs] + [[k, k] for k in KEEP if k not in dict(pairs)], open(f"{sys.argv[1]}/{n}-glimmer.json", "w"))
