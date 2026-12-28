"""Sloth and critter facts for the Chat Bot: `!fact`, `!slothfact` and the `{fact}` / `{fact:sloth}` fill-in.

Our own short list, kept in the app: nothing is fetched. Each fact is one plain sentence a zoo sign would agree
with; nothing with a shaky number. A fact isn't said again until the rest of its list has had a turn (in memory).
"""

from __future__ import annotations

import random
import re
import threading

SLOTH = (
    "There are two kinds of sloth, two-toed and three-toed, and both have three toes on their back feet.",
    "Three-toed sloths have extra neck bones and can turn their heads about 270 degrees.",
    "Sloths climb down from their tree about once a week to go to the toilet.",
    "A sloth can take a week or more to digest a single meal.",
    "Sloths are good swimmers and move faster in water than they do on the ground.",
    "Algae grows in a sloth's fur and tints it green, which helps it hide among the leaves.",
    "Sloth fur is home to moths that live nowhere else.",
    "Wild sloths sleep about nine or ten hours a day, far less than people once thought.",
    "Some extinct ground sloths were as big as elephants.",
    "A sloth's grip locks closed while it rests, so hanging from a branch takes almost no effort.",
    "Two-toed sloths are mostly awake at night.",
    "A sloth's body temperature rises and falls with the weather more than most mammals'.",
    "Most sloths travel less than the length of a football field in a day.",
    "Sloths are relatives of anteaters and armadillos.",
    "A baby sloth clings to its mother for the first months of its life.",
    "The pygmy three-toed sloth lives on just one small island off the coast of Panama.",
    "A sloth's organs are anchored to its ribs, so hanging upside down doesn't squash its lungs.",
    "Sloths have far less muscle than other mammals their size, which is one way they save energy.",
    "Sloths eat mostly leaves and have a stomach with several chambers to break them down.",
    "Sloths live in the rainforests of Central and South America.",
)
CRITTER = (
    "Capybaras are the largest rodents in the world.",
    "Sea otters hold on to each other while they sleep so they don't drift apart.",
    "Sea otters have the thickest fur of any animal.",
    "An octopus has three hearts and blue blood.",
    "Wombat droppings are shaped like cubes.",
    "A group of flamingos is called a flamboyance.",
    "Hummingbirds can fly backwards.",
    "An axolotl can grow back a lost leg.",
    "Honeybees dance to tell each other where the flowers are.",
    "Crows can remember human faces.",
    "A koala's fingerprints look a lot like a person's.",
    "Red pandas are not close relatives of giant pandas.",
    "A baby hedgehog is called a hoglet.",
    "Sea otters keep a favorite rock in a pocket of loose skin under their arm.",
    "Wood frogs can freeze solid over winter and thaw out in spring.",
    "A happy rabbit jumps and twists in the air, and that jump is called a binky.",
    "Squirrels plant trees by forgetting where they buried their nuts.",
    "Bats are the only mammals that can truly fly.",
    "Tardigrades have survived trips into open space.",
    "Geckos cling to walls with millions of tiny hairs on their toes.",
    "An owl can't roll its eyes, so it turns its whole head instead.",
    "Giant relatives of dragonflies were flying long before the first dinosaurs.",
    "Fireflies are beetles.",
    "Pangolins are the only mammals covered in scales.",
    "Butterflies taste with their feet.",
    "A starfish has no brain.",
    "The platypus is a mammal that lays eggs.",
    "A newborn kangaroo is about the size of a jelly bean.",
    "Emperor penguin fathers keep the egg warm on top of their feet.",
    "Quokkas live in the south-west of Western Australia.",
)
LISTS = {"sloth": SLOTH, "critter": CRITTER}
_FILL = re.compile(r"\{fact(?::(sloth|critter))?\}", re.IGNORECASE)
_LOCK = threading.Lock()
_LEFT: dict[str, list[str]] = {}


def fact(kind: str = "", rng: random.Random | None = None) -> str:
    """A fact from `kind` ("sloth", "critter", or "" for either), none twice until its list ran out."""
    kind = kind if kind in LISTS else ""
    rng = rng or random
    with _LOCK:
        left = _LEFT.get(kind)
        if not left:
            left = _LEFT[kind] = list(LISTS[kind] if kind else SLOTH + CRITTER)
            rng.shuffle(left)
        return left.pop()


def fill(template: str) -> str:
    """`{fact}`, `{fact:sloth}` and `{fact:critter}` in a reply or timed message."""
    if "{fact" not in template.lower():
        return template
    return _FILL.sub(lambda m: fact((m.group(1) or "").lower()), template)
