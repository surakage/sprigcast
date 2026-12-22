"""What each critter's real animal has on the ends of its legs. Every critter that comes from an animal is in here;
the rest (stars, pots, ghosts, plants) keep simple rounded or pointed ends. Nobody gets human hands or shoes.

paw4: dog, cat, fox, rabbit: four toes, walks on them (a hock behind).   paw5: hedgehog, raccoon, stoat, mouse, otter:
five toes, flat foot.   bear: flat foot, five long claws.   sloth: three long hooks.   mole: a wide digging paw.
hoof: deer, sheep, goat: split in two.   pad2: llama: two soft toes with nails.   nails: tortoise, hippo: a stump with
nails.   web: frog, duck, beaver (behind).   pads: gecko: round toe tips.   lizard: long thin toes.   monkey: macaque.
"""
TOES = {  # kind: critters
    "paw4": "cinderpup bellowhound kelpup kelphound dusklet gloamcat nocturnyx steamtabby yarnling keykit pumpkit dandelet "
            "puffpaw galefluff crumbun loafhare hearthare foghare",
    "paw5": "pilfurr sneakit trinketking burrbit burrguard boulderhog bramblet thornferret cloverbit fortunouse pebblotter "
            "raftotter thimbleshrew",
    "bear": "forgemaw pinecub conifurr tickcub hourbear",
    "sloth": "moplet mosslow grandbough",
    "mole": "geodig amethole cavernking",
    "hoof": "drizzlet stormpuff tempestram oakenhart anvilope cragkid summitgoat",
    "pad2": "umbrellama",
    "nails": "cobbletort bridgetort castletort napapotamus",
    "beaver": "weirwarden",
    "web": "lumipad lanterntoad",
    "fin": "bubblefin",
    "pads": "gemko prismander",
    "lizard": "salsalamander scovillisk chilipip rillnewt",
    "monkey": "steamacaque",
    "bat": "dozebat",
}
KIND = {name: kind for kind, names in TOES.items() for name in names.split()}
# what has hands to swap that aren't an animal's
HAND = {"starmite": "point", "wishburst": "point", "saplimb": "twig", "terracolossus": "block"}
HOCK = {"paw4", "hoof", "pad2"}  # walk on their toes: the hind leg bends back above the foot
