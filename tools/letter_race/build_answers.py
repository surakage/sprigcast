"""Makes store/assets/letter_race/answers.txt.gz: the right answers for each built-in Letter Race category.

    python tools/letter_race/build_answers.py <folder holding WordNet 3.0's corpora/wordnet>

Twenty-one categories come from WordNet 3.0 (every kind of, and named example of, the things listed in ROOTS); nine
that no database can judge are written by hand in hand_lists.py. One line a category: its name, a tab, its answers
apart by "|", as the game compares them: lower case, only letters, digits and single spaces, no "the", "a" or "an".
"""

from __future__ import annotations

import gzip
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "src" / "sprigcast" / "store" / "assets" / "letter_race" / "answers.txt.gz"
sys.path.insert(0, str(HERE))

ROOTS = {
    "An animal": ["animal.n.01"],
    "A food": ["food.n.01", "food.n.02"],
    "A fruit or vegetable": ["edible_fruit.n.01", "vegetable.n.01", "fruit.n.01"],
    "A city": ["city.n.01"],
    "A country": ["country.n.02"],
    "A job": ["professional.n.01", "worker.n.01", "occupation.n.01", "health_professional.n.01", "skilled_worker.n.01"],
    "A sport or game": ["sport.n.01", "game.n.01", "game.n.03"],
    "A color": ["chromatic_color.n.01", "achromatic_color.n.01"],
    "A drink": ["beverage.n.01"],
    "Something that flies": ["bird.n.01", "aircraft.n.01", "bat.n.01", "kite.n.03", "bee.n.01", "fly.n.01", "butterfly.n.01",
                             "moth.n.01", "dragonfly.n.01", "wasp.n.01", "mosquito.n.01", "beetle.n.01"],
    "A musical instrument": ["musical_instrument.n.01"],
    "Something you wear": ["clothing.n.01", "garment.n.01", "footwear.n.02", "headdress.n.01", "jewelry.n.01"],
    "A plant or flower": ["plant.n.02"],
    "A dessert": ["dessert.n.01", "sweet.n.03", "cake.n.03"],
    "A vehicle": ["vehicle.n.01", "craft.n.02"],
    "A board or card game": ["board_game.n.01", "card_game.n.01"],
    "Something in a kitchen": ["kitchen_utensil.n.01", "kitchen_appliance.n.01", "cooking_utensil.n.01", "tableware.n.01",
                               "cutlery.n.02", "food.n.02"],
    "Something in a garden": ["garden_tool.n.01", "flower.n.01", "vegetable.n.01", "herb.n.01", "shrub.n.01", "tree.n.01",
                              "garden.n.01"],
    "Something in a bedroom": ["bedroom_furniture.n.01", "bedclothes.n.01", "bed.n.01", "nightwear.n.01"],
    "A school subject": ["discipline.n.01"],
    "A hobby": ["pastime.n.01", "sport.n.01", "craft.n.01", "handicraft.n.01", "game.n.01"],
}
EXTRA = {  # everyday answers WordNet files elsewhere
    "A color": "aqua beige black blue bronze brown burgundy charcoal coral cream crimson cyan emerald fuchsia gold gray green grey indigo "
               "ivory jade khaki lavender lilac lime magenta maroon mauve mint navy olive orange peach pink plum purple red rose ruby "
               "salmon scarlet silver tan teal turquoise violet white yellow amber apricot azure cerulean chartreuse cobalt copper "
               "ebony hazel jet lemon mahogany mustard ochre onyx orchid pearl periwinkle rust saffron sapphire sepia sienna "
               "tangerine taupe topaz umber vermilion",
    "A board or card game": "backgammon battleship bingo blackjack bridge canasta catan checkers chess clue cluedo codenames cribbage "
                            "dominoes draughts euchre go hearts jenga mahjong mancala monopoly old_maid operation othello pandemic "
                            "parcheesi patience pictionary poker reversi risk rummy scrabble snap solitaire sorry spades taboo "
                            "ticket_to_ride trivial_pursuit trouble uno war whist yahtzee gin_rummy go_fish crazy_eights connect_four "
                            "snakes_and_ladders chutes_and_ladders guess_who mouse_trap candy_land ludo carcassonne dixit "
                            "exploding_kittens apples_to_apples baccarat pinochle tarot",
    "Something in a bedroom": "alarm_clock bed bedding blanket blinds bookshelf bunk_bed carpet closet clock clothes comforter cot crib "
                              "curtains cushion desk drawer drawers dresser duvet fan hanger hangers headboard lamp linen mattress "
                              "mirror nightstand pajamas pillow pillowcase quilt rug sheet sheets slippers teddy_bear tv wardrobe "
                              "window armchair books chair chest futon hamper laundry_basket nightlight ottoman phone_charger "
                              "radiator robe throw vanity",
    "A school subject": "algebra art biology calculus chemistry civics computing dance drama economics english french geography geometry "
                        "german gym health history latin literature math mathematics maths music physics pe psychology reading "
                        "science sociology spanish spelling statistics technology trigonometry writing woodwork home_economics "
                        "social_studies physical_education",
    "A sport or game": "archery badminton baseball basketball bowling boxing cricket curling cycling darts diving fencing football golf "
                       "gymnastics handball hockey judo karate lacrosse netball pickleball polo rowing rugby running sailing skating "
                       "skiing snooker soccer softball squash surfing swimming tennis volleyball wrestling tag hide_and_seek hopscotch "
                       "dodgeball kickball",
    "Something in a kitchen": "apron blender bowl bowls cabinet colander counter cup cups cupboard dishwasher dish dishes fork forks freezer "
                              "fridge glass glasses grater kettle knife knives ladle microwave mixer mug mugs napkin oven pan pans plate "
                              "plates pot pots refrigerator sink spatula spoon spoons stove table teapot toaster tongs towel whisk "
                              "wok jar jars timer tray bin",
    "Something in a garden": "bee bees bench bird birds birdbath butterfly bush compost fence flowers fountain gate gnome grass greenhouse "
                             "hedge hose ivy ladybug lawn lawnmower leaves mulch path patio pond pot pots rake roses seeds shed shovel "
                             "soil spade sprinkler swing trellis trowel vegetables watering_can weeds wheelbarrow worm worms",
    "A hobby": "baking birdwatching camping chess collecting cooking crafting crochet cycling dancing drawing fishing gaming gardening "
               "hiking knitting painting photography pottery reading running sewing singing skating sketching swimming travelling "
               "traveling woodworking writing yoga",
}


def plain(text: str) -> str:
    """As the game compares answers (stream_games.plain): it reads the packed words as they are, without cleaning
    them again, so they must be packed that way."""
    words = re.sub(r"[^a-z0-9 ]+", " ", text.lower().replace("_", " ").replace("&", " and ")).split()
    return " ".join(w for w in words if w not in ("the", "a", "an"))


def from_wordnet(roots: list[str]) -> set[str]:
    from nltk.corpus import wordnet as wn

    seen, todo, words = set(), [wn.synset(r) for r in roots], set()
    while todo:
        s = todo.pop()
        if s not in seen:
            seen.add(s)
            todo += s.hyponyms() + s.instance_hyponyms()
    for s in seen:
        for name in s.lemma_names():
            word = plain(name)
            if 2 <= len(word) <= 40 and len(word.split()) <= 4:
                words.add(word)
    return words


def main(folder: str) -> None:
    import nltk

    import hand_lists

    nltk.data.path.insert(0, folder)
    lines = []
    for category, roots in ROOTS.items():
        words = from_wordnet(roots) | {plain(w) for w in EXTRA.get(category, "").split()}
        lines.append(f"{category}\t{'|'.join(sorted(words - {''}))}")
    for category, text in hand_lists.HAND.items():
        lines.append(f"{category}\t{'|'.join(sorted({plain(w) for w in hand_lists.words(text)}))}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with gzip.GzipFile(OUT, "wb", 9, mtime=0) as f:
        f.write("\n".join(lines).encode())
    print(f"{OUT.name}: {len(lines)} categories, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1])
