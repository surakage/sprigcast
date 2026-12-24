"""What the Fish Dex says about Pond Cast's real creatures (no Qt): species name, where it lives, what it eats, and one
thing worth knowing. Kept short enough for a card on stream and a chat line.

User 2026-12-24: "real world details of the fish along with the size, star rating".

A row: name | species | where it lives | what it eats | worth knowing. The names match pond_fish.REAL; the species
names were checked against iNaturalist's list (tools/fish_art/check_facts.py). Lengths and weights in the game come from
pond_fish (each fish's own range), not from here.
"""

from __future__ import annotations

FACTS_TEXT = """
Bluegill|Lepomis macrochirus|Ponds and slow streams of North America|Insects, snails and small fish|Males fan out round nests in the shallows and guard the eggs
Pumpkinseed|Lepomis gibbosus|Weedy ponds and lakes of eastern North America|Snails, insects and worms|Its throat teeth crush snail shells
Yellow Perch|Perca flavescens|Lakes and ponds of northern North America|Insects, crayfish and small fish|Swims in schools of fish about its own size
Golden Shiner|Notemigonus crysoleucas|Weedy ponds of eastern North America|Plankton, insects and algae|One of the most used bait fish in North America
Fathead Minnow|Pimephales promelas|Ponds and muddy streams of North America|Algae, insects and bits of plants|The male guards eggs stuck under a log or stone
Creek Chub|Semotilus atromaculatus|Small streams of eastern North America|Insects, crayfish and small fish|The male carries stones in his mouth to build a nest ridge
Common Carp|Cyprinus carpio|Lakes and slow rivers, first of Europe and Asia|Plants, insects, worms and snails|Farmed for food for well over a thousand years
Goldfish|Carassius auratus|Ponds worldwide, first bred in China|Plants, insects and small crustaceans|Bred from a plain wild carp about a thousand years ago
Black Crappie|Pomoxis nigromaculatus|Clear, weedy lakes of North America|Small fish, insects and plankton|Feeds most at dawn and dusk
White Crappie|Pomoxis annularis|Lakes and slow rivers of North America|Small fish and insects|Handles muddier water than the black crappie
Rock Bass|Ambloplites rupestris|Rocky streams and lakes of eastern North America|Crayfish, insects and small fish|Known by its red eyes
Green Sunfish|Lepomis cyanellus|Ponds and creeks of central North America|Insects, crayfish and small fish|Has a bigger mouth than most sunfish
Brown Bullhead|Ameiurus nebulosus|Muddy ponds and slow streams of eastern North America|Insects, snails, plants and small fish|Finds food at night with its whiskers
Yellow Bullhead|Ameiurus natalis|Weedy ponds and streams of eastern North America|Insects, snails, crayfish and plants|Its chin whiskers are pale, not dark
Roach|Rutilus rutilus|Lakes and slow rivers of Europe|Insects, snails and plants|One of the most caught fish in European coarse fishing
Rudd|Scardinius erythrophthalmus|Weedy lakes and ponds of Europe|Plants and insects at the surface|Its mouth turns up, for feeding at the top
Tench|Tinca tinca|Still, weedy waters of Europe|Snails, worms and insect larvae|Its thick slime gave it the old name doctor fish
Common Bream|Abramis brama|Lakes and slow rivers of Europe|Worms, snails and insect larvae from the mud|Feeds head down in shoals, clouding the water
Gizzard Shad|Dorosoma cepedianum|Lakes and big rivers of North America|Plankton and algae strained from the water|Grinds its food in a gizzard, as a bird does
Mosquitofish|Gambusia affinis|Warm ponds and ditches, first of the southern United States|Mosquito larvae and other insects|Bears live young instead of laying eggs
Largemouth Bass|Micropterus salmoides|Weedy lakes and ponds of North America|Fish, frogs and crayfish|The most sought game fish in the United States
Smallmouth Bass|Micropterus dolomieu|Clear, rocky lakes and rivers of North America|Crayfish, fish and insects|Known for leaping when hooked
Rainbow Trout|Oncorhynchus mykiss|Cold streams and lakes, first of western North America|Insects, fish eggs and small fish|Ones that go to sea and back are called steelhead
Brown Trout|Salmo trutta|Cold rivers and lakes, first of Europe|Insects, crustaceans and fish|Big ones hunt mostly at night
Brook Trout|Salvelinus fontinalis|Cold, clean streams of eastern North America|Insects, worms and small fish|A char, not a true trout
Channel Catfish|Ictalurus punctatus|Rivers and lakes of North America|Fish, insects, crayfish and plants|Tastes the water with its whole skin
Northern Pike|Esox lucius|Weedy lakes and rivers round the north of the world|Fish, frogs and ducklings|Waits still in the weeds, then strikes in a burst
Walleye|Sander vitreus|Lakes and rivers of northern North America|Fish, mostly yellow perch|Its eyes shine and see well in dim water
Chain Pickerel|Esox niger|Weedy ponds and streams of eastern North America|Fish, frogs and crayfish|Named for the chain pattern on its sides
Lake Whitefish|Coregonus clupeaformis|Cold, deep lakes of northern North America|Snails, insect larvae and small clams|Long the main catch of the Great Lakes fishery
Koi|Cyprinus rubrofuscus|Garden ponds, first bred in Japan|Plants, insects and pond food|Bred for colour from Amur carp in the 1800s
White Bass|Morone chrysops|Lakes and big rivers of central North America|Small fish, mostly shad|Schools chase bait fish to the surface
Freshwater Drum|Aplodinotus grunniens|Rivers and lakes of North America|Snails, mussels and crayfish|Males drum with their swim bladder
Grass Carp|Ctenopharyngodon idella|Rivers and ponds, first of eastern Asia|Water plants|Can eat more than its own weight in plants in a day
Zander|Sander lucioperca|Lakes and slow rivers of Europe and western Asia|Small fish|A close cousin of the walleye
Barbel|Barbus barbus|Fast, gravelly rivers of Europe|Insect larvae, snails and small fish|Feels for food on the bottom with four whiskers
Ide|Leuciscus idus|Rivers and lakes of northern Europe and Asia|Insects, snails and small fish|The golden form is kept in ponds as the orfe
Tilapia|Oreochromis niloticus|Warm lakes and rivers, first of Africa|Algae and water plants|The mother carries her eggs and young in her mouth
Arctic Char|Salvelinus alpinus|Cold lakes and coasts of the far north|Insects, crustaceans and small fish|Lives farther north than any other freshwater fish
Lake Trout|Salvelinus namaycush|Cold, deep lakes of northern North America|Fish, mostly ciscoes and whitefish|Can live more than forty years
Grayling|Thymallus thymallus|Cold, clean rivers of Europe|Insects and their larvae|Known by its tall, sail-like back fin
Muskellunge|Esox masquinongy|Clear lakes and big rivers of North America|Fish, and now and then ducklings and muskrats|Called the fish of ten thousand casts
Flathead Catfish|Pylodictis olivaris|Big, slow rivers of central North America|Live fish|Hides under logs by day and hunts at night
Blue Catfish|Ictalurus furcatus|Big rivers of the central United States|Fish, mussels and crayfish|The largest catfish of North America
Longnose Gar|Lepisosteus osseus|Slow rivers and lakes of eastern North America|Small fish|Can gulp air when the water is poor
Bowfin|Amia calva|Swamps and weedy lakes of eastern North America|Fish, crayfish and frogs|The last living member of a family from the age of dinosaurs
Burbot|Lota lota|Cold, deep lakes and rivers round the north|Fish and crayfish|The only cod relative that lives its whole life in fresh water
Sauger|Sander canadensis|Big, muddy rivers of central North America|Small fish and insect larvae|Told from a walleye by the spots on its back fin
Chinook Salmon|Oncorhynchus tshawytscha|North Pacific, and the rivers it returns to|Fish and squid at sea|The largest Pacific salmon, also called king salmon
Coho Salmon|Oncorhynchus kisutch|North Pacific, and the streams it returns to|Fish and squid at sea|Turns deep red before it spawns
Cutthroat Trout|Oncorhynchus clarkii|Cold streams and lakes of western North America|Insects and small fish|Named for the red slash under its jaw
Golden Trout|Oncorhynchus aguabonita|High mountain streams of California|Insects and tiny crustaceans|California's state freshwater fish
Tiger Muskie|Esox masquinongy x lucius|Lakes where it is stocked in North America|Fish|A cross of muskellunge and northern pike that can't breed
Peacock Bass|Cichla ocellaris|Warm rivers and lakes of South America|Fish|A cichlid, not a bass, with an eye spot on its tail
Mahseer|Tor putitora|Fast Himalayan rivers of South Asia|Fish, insects, snails and fruit|Its scales can be as big as a hand
Alligator Gar|Atractosteus spatula|Slow rivers and bayous of the southern United States|Fish, crabs and water birds|Has two rows of teeth in its upper jaw
Lake Sturgeon|Acipenser fulvescens|Big lakes and rivers of North America|Insect larvae, snails and crayfish from the bottom|Can live more than a hundred years
Paddlefish|Polyodon spathula|Big rivers of the Mississippi basin|Plankton strained from the water|Its long paddle senses the tiny animals it eats
Wels Catfish|Silurus glanis|Big rivers and lakes of Europe|Fish, frogs and water birds|The largest freshwater fish of Europe
Taimen|Hucho taimen|Cold rivers of Mongolia and Siberia|Fish, and now and then small mammals|The largest member of the salmon family
Red Swamp Crayfish|Procambarus clarkii|Swamps and ditches, first of the southern United States|Plants, snails, insects and dead things|The crayfish of Louisiana cooking
Signal Crayfish|Pacifastacus leniusculus|Streams and lakes, first of western North America|Plants, insects, snails and small fish|Named for the pale patch at the joint of each claw
Ghost Shrimp|Palaemonetes paludosus|Weedy ponds and streams of the southeastern United States|Algae and tiny animals|So clear that its insides show
Freshwater Crab|Potamon fluviatile|Streams and lakes of southern Europe|Snails, insects, frogs and plants|Digs burrows in the bank and can walk over land
Freshwater Mussel|Unionidae|River and lake beds worldwide|Tiny food filtered from the water|Its young ride for a while on the gills of fish
Apple Snail|Pomacea|Warm ponds and marshes, first of South America|Water plants|Has both a gill and a lung, and lays pink eggs above the water
River Stingray|Potamotrygon motoro|Sandy rivers of South America|Snails, crustaceans and small fish|A ray that lives its whole life in fresh water
Bull Shark|Carcharhinus leucas|Warm coasts, and far up rivers|Fish, rays and other sharks|Can live in fresh water as well as salt
Atlantic Mackerel|Scomber scombrus|Open North Atlantic waters|Plankton and small fish|Must keep swimming to breathe
Black Sea Bass|Centropristis striata|Rocky bottoms off the eastern United States|Crabs, shrimp and small fish|Most begin life as females and later turn male
Red Snapper|Lutjanus campechanus|Reefs of the Gulf of Mexico and western Atlantic|Fish, shrimp and crabs|Can live more than fifty years
Blue Crab|Callinectes sapidus|Bays and estuaries of the western Atlantic|Clams, fish, plants and other crabs|Its back legs are paddles for swimming
Shore Crab|Carcinus maenas|Rocky and muddy shores, first of Europe|Clams, snails and worms|Has spread to coasts all round the world
Hermit Crab|Pagurus bernhardus|Shores and sea beds of the northeast Atlantic|Scraps, algae and tiny animals|Moves to a bigger empty shell as it grows
Pink Shrimp|Farfantepenaeus duorarum|Sandy sea beds from the Carolinas to the Gulf of Mexico|Worms, algae and scraps|Buries itself in the sand by day
American Lobster|Homarus americanus|Cold, rocky coasts of the northwest Atlantic|Crabs, clams, sea stars and fish|One claw crushes and the other cuts
Spiny Lobster|Panulirus argus|Reefs of the Caribbean and Florida|Snails, clams and crabs|Has no big claws, and marches in single file
Mantis Shrimp|Odontodactylus scyllarus|Coral reefs of the Indian and Pacific Oceans|Snails, crabs and clams|Its club strikes fast enough to break shells
Red King Crab|Paralithodes camtschaticus|Cold North Pacific and Bering Sea|Clams, worms and sea stars|Its legs can span more than a metre
Hard Clam|Mercenaria mercenaria|Sandy bays of the eastern North American coast|Plankton filtered from the water|Also called the quahog
Eastern Oyster|Crassostrea virginica|Bays and estuaries of the eastern North American coast|Plankton filtered from the water|One oyster can filter over a hundred litres a day
Bay Scallop|Argopecten irradians|Seagrass beds of the eastern North American coast|Plankton filtered from the water|Swims by clapping its shell, and has rows of blue eyes
Blue Mussel|Mytilus edulis|Rocky shores of the North Atlantic|Plankton filtered from the water|Holds on with threads it spins itself
Sand Dollar|Echinarachnius parma|Sandy sea beds of the northern oceans|Tiny bits of food among the sand|A flat sea urchin covered in fine spines
Sea Star|Asterias rubens|Rocky shores of the northeast Atlantic|Mussels and clams|Can grow back a lost arm
Queen Conch|Aliger gigas|Seagrass beds of the Caribbean|Algae and bits of dead seagrass|Hops along on a clawed foot
Chambered Nautilus|Nautilus pompilius|Deep reef slopes of the western Pacific|Shrimp, crabs and scraps|Its kind has changed little in hundreds of millions of years
Southern Stingray|Hypanus americanus|Sandy shallows of the western Atlantic and Caribbean|Clams, worms, shrimp and small fish|Uncovers food by flapping and blowing at the sand
Spotted Eagle Ray|Aetobatus narinari|Warm coasts of the Atlantic|Clams, snails and crabs|Sometimes leaps clear of the water
Manta Ray|Mobula birostris|Warm open oceans worldwide|Plankton|The largest ray, with the biggest brain of any fish
Leopard Shark|Triakis semifasciata|Bays and kelp beds of the Pacific coast of North America|Crabs, clams, worms and fish eggs|Harmless to people
Blacktip Shark|Carcharhinus limbatus|Warm coasts worldwide|Schooling fish|Spins in the air when it leaps through a school
Scalloped Hammerhead|Sphyrna lewini|Warm coasts and seamounts worldwide|Fish, squid and rays|Gathers by day in schools of hundreds
Great White Shark|Carcharodon carcharias|Cool coasts of every ocean|Seals, sea lions and fish|Keeps its body warmer than the water round it
Whale Shark|Rhincodon typus|Warm open oceans worldwide|Plankton and small fish|The largest fish alive, and gentle
Longfin Squid|Doryteuthis pealeii|Coastal waters of the northwest Atlantic|Small fish and shrimp|Changes colour in an instant
Cuttlefish|Sepia officinalis|Coasts of the eastern Atlantic and Mediterranean|Crabs, shrimp and fish|Can match the colour and pattern of what is behind it
Common Octopus|Octopus vulgaris|Rocky coasts of warm and mild seas|Crabs, clams and snails|Has three hearts and blue blood
Blue-ringed Octopus|Hapalochlaena lunulata|Tide pools and reefs of the western Pacific|Small crabs and shrimp|Its rings flash blue as a warning: its bite is venomous
Giant Pacific Octopus|Enteroctopus dofleini|Cold coasts of the North Pacific|Crabs, clams and fish|The largest octopus
Giant Squid|Architeuthis dux|Deep oceans worldwide|Deep-sea fish and other squid|Its eyes are among the largest of any animal
"""


def facts() -> dict[str, dict[str, str]]:
    """name -> {"species", "lives", "eats", "note"}."""
    out = {}
    for line in FACTS_TEXT.strip().splitlines():
        name, species, lives, eats, note = (part.strip() for part in line.split("|"))
        out[name] = {"species": species, "lives": lives, "eats": eats, "note": note}
    return out


FACTS = facts()
