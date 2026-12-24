# Picture Peek: where the art comes from

Everything here may ship in the open-source app. A new picture goes in this file, and one that needs a credit also in
`src/sprigcast/store/assets/picture_peek/CREDITS.txt` and `docs/help/picture-credits.md`.

## The picture frame look

`peek_scene.py` builds the plank wall, the picture frame, the chalkboard, the title sign and the wooden tiles in
Blender (`pip install bpy`, Cycles) and writes `back.png` and `tiles.png`; `pack_assets.py` turns them into
`frame.webp` and `tiles.webp`. Textures, all CC0 from Poly Haven (https://polyhaven.com), fetched with `get_tex.py`:
`dark_wooden_planks` (wall), `american_walnut_veneer` (frames), `oak_veneer_01` (tiles and title sign),
`velour_velvet` (the backing's weave).

## Photo packs

`pack_assets.py` shrinks each pack to fit 720x474 for the app and writes its list (`animals.json`, `plants.json`,
`people.json`: file and answers). Never pick a portrait by the face: go by the catalogue's title.


Photos from iNaturalist (read 2026-12-24) of observations other people there have confirmed (research grade), whose
takers gave them as CC0 (no rights reserved) or CC BY 4.0 (free to use, also commercially, with the taker credited).
No NC, ND or share-alike pictures. Cut to 912x600 and saved as WebP. `inat.py <list.tsv> <folder>` finds candidates
(LICENCES=cc0,cc-by; EXTRA='&term_id=12&term_value_id=14' for plants in fruit, 13 in flower); `build_pack.py` builds
the pack from the ones picked by eye.

## Wild Animals (156 pictures, folder animals/)

| Picture | Answers | Species | Observation | Photo | Taker | Licence |
|---|---|---|---|---|---|---|
| red-fox | Red Fox (fox) | Vulpes vulpes | https://www.inaturalist.org/observations/327531235 | 593398391 | terrybb | cc0 |
| raccoon | Raccoon | Procyon lotor | https://www.inaturalist.org/observations/14764500 | 22029254 | bradyreed | cc0 |
| moose | Moose | Alces alces | https://www.inaturalist.org/observations/336096285 | 610693466 | tcager | cc0 |
| bald-eagle | Bald Eagle (eagle) | Haliaeetus leucocephalus | https://www.inaturalist.org/observations/138673200 | 237064888 | andywilson | cc0 |
| giraffe | Giraffe | Giraffa camelopardalis | https://www.inaturalist.org/observations/180639916 | 314694627 | svetlanarussia | cc0 |
| zebra | Zebra | Equus quagga | https://www.inaturalist.org/observations/58970711 | 94184711 | jeanpaulboerekamps | cc0 |
| lion | Lion | Panthera leo | https://www.inaturalist.org/observations/188210160 | 329339495 | cuihenggang | cc0 |
| elephant | Elephant | Loxodonta africana | https://www.inaturalist.org/observations/9007458 | 12142906 | simontonge | cc0 |
| cheetah | Cheetah | Acinonyx jubatus | https://www.inaturalist.org/observations/295043279 | 531115249 | ceeec | cc0 |
| leopard | Leopard | Panthera pardus | https://www.inaturalist.org/observations/108292969 | 182303394 | tcager | cc0 |
| koala | Koala | Phascolarctos cinereus | https://www.inaturalist.org/observations/190585782 | 334142508 | myrmecophil | cc0 |
| kangaroo | Kangaroo | Osphranter rufus | https://www.inaturalist.org/observations/20286737 | 31317919 | yawwhite | cc0 |
| ostrich | Ostrich | Struthio camelus | https://www.inaturalist.org/observations/61012743 | 97591380 | baldcoot | cc0 |
| flamingo | Flamingo | Phoenicopterus ruber | https://www.inaturalist.org/observations/110565632 | 186536361 | stevestevens | cc0 |
| peacock | Peacock (peafowl) | Pavo cristatus | https://www.inaturalist.org/observations/51322771 | 81532360 | beesbirdsbugs | cc0 |
| mallard | Mallard (duck) | Anas platyrhynchos | https://www.inaturalist.org/observations/77299726 | 126405965 | sab3600 | cc0 |
| swan | Swan | Cygnus olor | https://www.inaturalist.org/observations/148207393 | 255176126 | deejay | cc0 |
| barn-owl | Barn Owl (owl) | Tyto alba | https://www.inaturalist.org/observations/204358716 | 361207239 | tcager | cc0 |
| snowy-owl | Snowy Owl (owl) | Bubo scandiacus | https://www.inaturalist.org/observations/408760063 | 751438134 | anujghimire | cc0 |
| blue-jay | Blue Jay | Cyanocitta cristata | https://www.inaturalist.org/observations/159550857 | 275667341 | andywilson | cc0 |
| cardinal | Cardinal | Cardinalis cardinalis | https://www.inaturalist.org/observations/256022747 | 458931669 | kcthetc1 | cc0 |
| hummingbird | Hummingbird | Archilochus colubris | https://www.inaturalist.org/observations/48115943 | 76330558 | davidfbird | cc0 |
| toucan | Toucan | Ramphastos sulfuratus | https://www.inaturalist.org/observations/337829425 | 614219889 | blensing | cc0 |
| puffin | Puffin | Fratercula arctica | https://www.inaturalist.org/observations/229159353 | 406629742 | imperialwoodpecker26 | cc0 |
| penguin | Penguin | Aptenodytes patagonicus | https://www.inaturalist.org/observations/161303276 | 278800780 | hhulsberg | cc0 |
| pelican | Pelican | Pelecanus occidentalis | https://www.inaturalist.org/observations/415781923 | 765653736 | ben142 | cc0 |
| ladybug | Ladybug (ladybird) | Coccinella septempunctata | https://www.inaturalist.org/observations/326352483 | 591044918 | ruebezahl | cc0 |
| alligator | Alligator | Alligator mississippiensis | https://www.inaturalist.org/observations/166169637 | 287729504 | conhawn | cc0 |
| sea-turtle | Sea Turtle (turtle) | Chelonia mydas | https://www.inaturalist.org/observations/145198160 | 249372463 | stekkelpak | cc0 |
| tree-frog | Tree Frog (frog) | Agalychnis callidryas | https://www.inaturalist.org/observations/220818418 | 390989400 | kbkash2 | cc0 |
| brown-bear | Brown Bear (bear) (grizzly) | Ursus arctos | https://www.inaturalist.org/observations/228535861 | 405714763 | tcager | cc0 |
| polar-bear | Polar Bear (bear) | Ursus maritimus | https://www.inaturalist.org/observations/179552115 | 312611076 | stevestevens | cc0 |
| wolf | Wolf | Canis lupus | https://www.inaturalist.org/observations/5165451 | 6367395 | hannawacker | cc0 |
| coyote | Coyote | Canis latrans | https://www.inaturalist.org/observations/134128250 | 228578274 | radrat | cc0 |
| deer | Deer | Odocoileus virginianus | https://www.inaturalist.org/observations/8330132 | 11066858 | andywilson | cc0 |
| squirrel | Squirrel | Sciurus carolinensis | https://www.inaturalist.org/observations/32233844 | 50537045 | steve_mcwilliam | cc0 |
| chipmunk | Chipmunk | Tamias striatus | https://www.inaturalist.org/observations/216978815 | 383789730 | kemper | cc0 |
| hedgehog | Hedgehog | Erinaceus europaeus | https://www.inaturalist.org/observations/113670638 | 192032067 | jacog | cc0 |
| porcupine | Porcupine | Erethizon dorsatum | https://www.inaturalist.org/observations/90598415 | 149751485 | jeffcherry | cc0 |
| beaver | Beaver | Castor canadensis | https://www.inaturalist.org/observations/21293468 | 32925399 | cathy26 | cc0 |
| sea-otter | Sea Otter (otter) | Enhydra lutris | https://www.inaturalist.org/observations/245514925 | 438127810 | aparrot1 | cc0 |
| walrus | Walrus | Odobenus rosmarus | https://www.inaturalist.org/observations/279753045 | 502380739 | stevestevens | cc0 |
| seal | Seal | Phoca vitulina | https://www.inaturalist.org/observations/232570682 | 413201473 | flatwaterchris | cc0 |
| humpback-whale | Humpback Whale (whale) | Megaptera novaeangliae | https://www.inaturalist.org/observations/394340231 | 722924299 | serpentarius | cc0 |
| dolphin | Dolphin | Tursiops truncatus | https://www.inaturalist.org/observations/155425521 | 268666852 | stevestevens | cc0 |
| orca | Orca (killer whale) | Orcinus orca | https://www.inaturalist.org/observations/163442610 | 282690764 | stevestevens | cc0 |
| capybara | Capybara | Hydrochoerus hydrochaeris | https://www.inaturalist.org/observations/62064855 | 99393918 | hhulsberg | cc0 |
| sloth | Sloth | Bradypus variegatus | https://www.inaturalist.org/observations/291595883 | 524650541 | stephbrulot | cc0 |
| camel | Camel | Camelus dromedarius | https://www.inaturalist.org/observations/65803331 | 105974064 | terolinjama | cc0 |
| warthog | Warthog | Phacochoerus africanus | https://www.inaturalist.org/observations/216711983 | 383297218 | szhang | cc0 |
| rhinoceros | Rhinoceros (rhino) | Ceratotherium simum | https://www.inaturalist.org/observations/66830650 | 107826728 | jeanpaulboerekamps | cc0 |
| lemur | Lemur | Lemur catta | https://www.inaturalist.org/observations/378031539 | 691299722 | jujuwild | cc0 |
| armadillo | Armadillo | Dasypus novemcinctus | https://www.inaturalist.org/observations/388886399 | 712295426 | alex43916 | cc0 |
| skunk | Skunk | Mephitis mephitis | https://www.inaturalist.org/observations/31994029 | 50133857 | schoenitz | cc0 |
| opossum | Opossum (possum) | Didelphis virginiana | https://www.inaturalist.org/observations/2007070 | 2443002 | artemis224 | cc0 |
| starfish | Starfish (sea star) | Asterias rubens | https://www.inaturalist.org/observations/259759086 | 466363324 | kwakey | cc0 |
| snail | Snail | Cornu aspersum | https://www.inaturalist.org/observations/356774094 | 650645737 | morganemerien | cc0 |
| dragonfly | Dragonfly | Anax junius | https://www.inaturalist.org/observations/93939212 | 155762126 | rawcomposition | cc0 |
| rabbit | Rabbit (bunny) | Sylvilagus floridanus | https://www.inaturalist.org/observations/391307506 | 716998746 | ben142 | cc0 |
| bullfrog | Bullfrog (frog) | Lithobates catesbeianus | https://www.inaturalist.org/observations/105058408 | 176182589 | beewonder | cc0 |
| great-blue-heron | Great Blue Heron (heron) | Ardea herodias | https://www.inaturalist.org/observations/397946760 | 729941218 | ben142 | cc0 |
| iguana | Iguana | Iguana iguana | https://www.inaturalist.org/observations/144392416 | 247807468 | stekkelpak | cc0 |
| gorilla | Gorilla | Gorilla beringei | https://www.inaturalist.org/observations/227271289 | 403156154 | marsyd | cc0 |
| orangutan | Orangutan | Pongo pygmaeus | https://www.inaturalist.org/observations/220629141 | 390616684 | jujuwild | cc0 |
| hyena | Hyena | Crocuta crocuta | https://www.inaturalist.org/observations/219712140 | 388923421 | andrewdeacon | cc0 |
| wildebeest | Wildebeest (gnu) | Connochaetes taurinus | https://www.inaturalist.org/observations/137680602 | 235184587 | n_armstrong | cc0 |
| crocodile | Crocodile | Crocodylus niloticus | https://www.inaturalist.org/observations/218112638 | 385925817 | andrawaag | cc0 |
| komodo-dragon | Komodo Dragon | Varanus komodoensis | https://www.inaturalist.org/observations/259851971 | 466545981 | henryahh | cc0 |
| rattlesnake | Rattlesnake (snake) | Crotalus atrox | https://www.inaturalist.org/observations/46344808 | 73505767 | aspidoscelis | cc0 |
| gecko | Gecko | Gekko gecko | https://www.inaturalist.org/observations/412604664 | 759247145 | evman5 | cc0 |
| tortoise | Tortoise | Gopherus agassizii | https://www.inaturalist.org/observations/12142470 | 17425099 | maspangler | cc0 |
| jellyfish | Jellyfish | Aurelia aurita | https://www.inaturalist.org/observations/175805271 | 305555419 | andrawaag | cc0 |
| clownfish | Clownfish | Amphiprion ocellaris | https://www.inaturalist.org/observations/381910764 | 698862945 | flatwaterchris | cc0 |
| flying-fox | Flying Fox (bat) | Pteropus poliocephalus | https://www.inaturalist.org/observations/175335774 | 304705158 | silverbird | cc0 |
| river-otter | River Otter (otter) | Lontra canadensis | https://www.inaturalist.org/observations/68785217 | 111464596 | hasfitz5 | cc0 |
| badger | Badger | Meles meles | https://www.inaturalist.org/observations/165738146 | 286930263 | millyrudling | cc0 |
| reindeer | Reindeer (caribou) | Rangifer tarandus | https://www.inaturalist.org/observations/95739470 | 158976746 | norrland | cc0 |
| elk | Elk | Cervus canadensis | https://www.inaturalist.org/observations/409065868 | 752055466 | adamdh | cc0 |
| mountain-goat | Mountain Goat (goat) | Oreamnos americanus | https://www.inaturalist.org/observations/196798592 | 346446152 | jamesadney | cc0 |
| bighorn-sheep | Bighorn Sheep (sheep) (ram) | Ovis canadensis | https://www.inaturalist.org/observations/82350254 | 135147514 | gabriela_zaldumbide | cc0 |
| wild-boar | Wild Boar (boar) (pig) | Sus scrofa | https://www.inaturalist.org/observations/66449991 | 107124015 | hhulsberg | cc0 |
| kookaburra | Kookaburra | Dacelo novaeguineae | https://www.inaturalist.org/observations/255481076 | 457839676 | bbdown | cc0 |
| macaw | Macaw (parrot) | Ara macao | https://www.inaturalist.org/observations/111278976 | 187836778 | benkeen | cc0 |
| crow | Crow | Corvus brachyrhynchos | https://www.inaturalist.org/observations/72146984 | 117581830 | funvill | cc0 |
| robin | Robin | Turdus migratorius | https://www.inaturalist.org/observations/108121587 | 181981477 | wildreturn | cc0 |
| woodpecker | Woodpecker | Dryocopus pileatus | https://www.inaturalist.org/observations/421430902 | 777054483 | ben142 | cc0 |
| canada-goose | Canada Goose (goose) | Branta canadensis | https://www.inaturalist.org/observations/345326263 | 629305306 | sardinemachine | cc0 |
| seagull | Seagull (gull) | Larus argentatus | https://www.inaturalist.org/observations/193819600 | 340533485 | dmitry_semigradsky | cc0 |
| vulture | Vulture | Cathartes aura | https://www.inaturalist.org/observations/60592373 | 96897308 | cloaca_enthusiast | cc0 |
| roadrunner | Roadrunner | Geococcyx californianus | https://www.inaturalist.org/observations/103804119 | 173823589 | funvill | cc0 |
| kingfisher | Kingfisher | Alcedo atthis | https://www.inaturalist.org/observations/3614281 | 4172736 | wouterkoch | cc0 |
| stork | Stork | Ciconia ciconia | https://www.inaturalist.org/observations/212293007 | 375167618 | tcager | cc0 |
| crane | Crane | Antigone canadensis | https://www.inaturalist.org/observations/60898381 | 97401013 | glennberry | cc0 |
| osprey | Osprey | Pandion haliaetus | https://www.inaturalist.org/observations/60463387 | 96683942 | glennberry | cc0 |
| hawk | Hawk | Buteo jamaicensis | https://www.inaturalist.org/observations/183309803 | 319785046 | lyneisfilm | cc0 |
| bumblebee | Bumblebee (bee) | Bombus impatiens | https://www.inaturalist.org/observations/4187643 | 4988967 | glmory | cc0 |
| luna-moth | Luna Moth (moth) | Actias luna | https://www.inaturalist.org/observations/307508593 | 554671917 | sgalick | cc0 |
| garden-spider | Garden Spider (spider) | Argiope aurantia | https://www.inaturalist.org/observations/16859182 | 25460654 | kemper | cc0 |
| swallowtail-butterfly | Swallowtail Butterfly (butterfly) | Papilio glaucus | https://www.inaturalist.org/observations/7000565 | 9022045 | hannawacker | cc0 |
| monarch-butterfly | Monarch Butterfly (butterfly) (monarch) | Danaus plexippus | https://www.inaturalist.org/observations/373637968 | 682853315 | ben142 | cc0 |
| salamander | Salamander | Salamandra salamandra | https://www.inaturalist.org/observations/271825146 | 488983835 | harukano | cc0 |
| toad | Toad | Anaxyrus americanus | https://www.inaturalist.org/observations/59685869 | 95383959 | aiwendil | cc0 |
| box-turtle | Box Turtle (turtle) | Terrapene carolina | https://www.inaturalist.org/observations/16541971 | 24906810 | sgalick | cc0 |
| snapping-turtle | Snapping Turtle (turtle) | Chelydra serpentina | https://www.inaturalist.org/observations/289970700 | 521574861 | kevinbarnes | cc0 |
| garter-snake | Garter Snake (snake) | Thamnophis sirtalis | https://www.inaturalist.org/observations/167623071 | 290396451 | mpgooley | cc0 |
| wombat | Wombat | Vombatus ursinus | https://www.inaturalist.org/observations/326811907 | 591962312 | erikschiff | cc0 |
| wallaby | Wallaby | Notamacropus rufogriseus | https://www.inaturalist.org/observations/187887292 | 328680753 | wouterkoch | cc0 |
| echidna | Echidna | Tachyglossus aculeatus | https://www.inaturalist.org/observations/71056944 | 115626196 | regexj | cc0 |
| tapir | Tapir | Tapirus terrestris | https://www.inaturalist.org/observations/69177737 | 112194296 | igotflowerpower | cc0 |
| anteater | Anteater | Myrmecophaga tridactyla | https://www.inaturalist.org/observations/149797595 | 258179544 | ninawenoli | cc0 |
| jaguar | Jaguar | Panthera onca | https://www.inaturalist.org/observations/305651966 | 551119323 | henrya | cc0 |
| bobcat | Bobcat | Lynx rufus | https://www.inaturalist.org/observations/260416832 | 467664326 | kgarrett | cc0 |
| baboon | Baboon | Papio anubis | https://www.inaturalist.org/observations/338437379 | 615540572 | anna22 | cc0 |
| snow-monkey | Snow Monkey (macaque) (monkey) | Macaca fuscata | https://www.inaturalist.org/observations/263933187 | 474238594 | max_tibby | cc0 |
| howler-monkey | Howler Monkey (monkey) | Alouatta palliata | https://www.inaturalist.org/observations/189133674 | 331232208 | aparrot1 | cc0 |
| gazelle | Gazelle | Eudorcas thomsonii | https://www.inaturalist.org/observations/188460600 | 329854690 | cuihenggang | cc0 |
| impala | Impala | Aepyceros melampus | https://www.inaturalist.org/observations/68223114 | 110411403 | jeanpaulboerekamps | cc0 |
| manatee | Manatee | Trichechus manatus | https://www.inaturalist.org/observations/127725965 | 179742688 | nonbinary-naturalist | cc0 |
| sea-lion | Sea Lion | Zalophus californianus | https://www.inaturalist.org/observations/147788929 | 254369331 | pobrito | cc0 |
| elephant-seal | Elephant Seal (seal) | Mirounga angustirostris | https://www.inaturalist.org/observations/259203763 | 465237984 | blensing | cc0 |
| chameleon | Chameleon | Chamaeleo chamaeleon | https://www.inaturalist.org/observations/350927111 | 640342166 | cuaderno_de_fauna | cc0 |
| emu | Emu | Dromaius novaehollandiae | https://www.inaturalist.org/observations/114568495 | 193459799 | bethlea_bell | cc0 |
| grasshopper | Grasshopper | Romalea microptera | https://www.inaturalist.org/observations/51145025 | 81243645 | dbugs | cc0 |
| scorpion | Scorpion | Hadrurus arizonensis | https://www.inaturalist.org/observations/211168498 | 373382642 | jimasmus | cc0 |
| tarantula | Tarantula (spider) | Aphonopelma hentzi | https://www.inaturalist.org/observations/28112981 | 43801861 | pynklynx | cc0 |
| prairie-dog | Prairie Dog | Cynomys ludovicianus | https://www.inaturalist.org/observations/205591826 | 363543878 | chris_and_pamela_pipes | cc0 |
| groundhog | Groundhog (woodchuck) | Marmota monax | https://www.inaturalist.org/observations/420959395 | 776048243 | mimiemove | cc0 |
| pronghorn | Pronghorn (antelope) | Antilocapra americana | https://www.inaturalist.org/observations/89574101 | 147933023 | craigmartin | cc0 |
| black-bear | Black Bear (bear) | Ursus americanus | https://www.inaturalist.org/observations/9036909 | 12192928 | reuvenm | cc0 |
| tiger | Tiger | Panthera tigris | https://www.inaturalist.org/observations/130812220 | 222405547 | Morten Ross | cc-by |
| red-panda | Red Panda | Ailurus fulgens | https://www.inaturalist.org/observations/253912608 | 454703941 | scott_young | cc0 |
| cockatoo | Cockatoo | Cacatua galerita | https://www.inaturalist.org/observations/283066029 | 508608907 | Austen Armstrong | cc-by |
| turkey | Turkey | Meleagris gallopavo | https://www.inaturalist.org/observations/342492052 | 623708324 | Brooke J. | cc-by |
| cougar | Cougar (puma) (mountain lion) | Puma concolor | https://www.inaturalist.org/observations/94681545 | 157091812 | Jeff Bartlett | cc-by |
| arctic-fox | Arctic Fox (fox) | Vulpes lagopus | https://www.inaturalist.org/observations/117580015 | 198568610 | Michael Bakker Paiva | cc-by |
| honey-bee | Honey Bee (bee) | Apis mellifera | https://www.inaturalist.org/observations/42785968 | 67970909 | Albertus Horn | cc-by |
| praying-mantis | Praying Mantis (mantis) | Mantis religiosa | https://www.inaturalist.org/observations/31066078 | 48582732 | Roman | cc-by |
| meerkat | Meerkat | Suricata suricatta | https://www.inaturalist.org/observations/8251850 | 10943972 | Peter Archdale | cc-by |
| platypus | Platypus | Ornithorhynchus anatinus | https://www.inaturalist.org/observations/200269174 | 353305648 | Donald Davesne | cc-by |
| hippopotamus | Hippopotamus (hippo) | Hippopotamus amphibius | https://www.inaturalist.org/observations/149728796 | 258049259 | Tommy Andriollo | cc-by |
| chimpanzee | Chimpanzee (chimp) | Pan troglodytes | https://www.inaturalist.org/observations/127958395 | 217300479 | Wairambar Rainforest | cc-by |
| seahorse | Seahorse | Hippocampus kuda | https://www.inaturalist.org/observations/258050052 | 462928576 | Robin White | cc-by |
| otter | Otter | Lutra lutra | https://www.inaturalist.org/observations/226887382 | 474812609 | Diego González Dopico | cc-by |
| red-squirrel | Red Squirrel (squirrel) | Sciurus vulgaris | https://www.inaturalist.org/observations/391139660 | 716667492 | Donsky | cc-by |
| mandarin-duck | Mandarin Duck (duck) | Aix galericulata | https://www.inaturalist.org/observations/204451732 | 361382505 | Diego González Dopico | cc-by |
| atlas-moth | Atlas Moth (moth) | Attacus atlas | https://www.inaturalist.org/observations/340436541 | 619526075 | Kai Squires | cc-by |
| stag-beetle | Stag Beetle (beetle) | Lucanus cervus | https://www.inaturalist.org/observations/30687363 | 47954195 | Carminda Santos | cc-by |
| firefly | Firefly (lightning bug) | Photinus pyralis | https://www.inaturalist.org/observations/3635623 | 4202184 | Katja Schulz | cc-by |
| llama | Llama | Lama glama | https://www.inaturalist.org/observations/41401986 | 65675104 | Frank Dietze | cc-by |
| yak | Yak | Bos grunniens | https://www.inaturalist.org/observations/183819547 | 320754534 | Subir B. Shakya | cc-by |
| musk-ox | Musk Ox | Ovibos moschatus | https://www.inaturalist.org/observations/256033565 | 458951626 | Dan Vickers | cc-by |
| quokka | Quokka | Setonix brachyurus | https://www.inaturalist.org/observations/11552687 | 16496002 | Philipp Pavelka | cc-by |
| tasmanian-devil | Tasmanian Devil | Sarcophilus harrisii | https://www.inaturalist.org/observations/363039009 | 662658737 | Ramit Singal | cc-by |
| secretary-bird | Secretary Bird | Sagittarius serpentarius | https://www.inaturalist.org/observations/285308541 | 512826102 | Tristan Jobin | cc-by |
| shoebill | Shoebill | Balaeniceps rex | https://www.inaturalist.org/observations/145236156 | 249448448 | benjchristensen | cc-by |
| hoopoe | Hoopoe | Upupa epops | https://www.inaturalist.org/observations/299928082 | 540368634 | Dmitry Ivanov | cc-by |

## Plants, Fruit and Mushrooms (81 pictures, folder plants/)

| Picture | Answers | Species | Observation | Photo | Taker | Licence |
|---|---|---|---|---|---|---|
| dandelion | Dandelion | Taraxacum officinale | https://www.inaturalist.org/observations/174285725 | 302763824 | ianrwhyte | cc0 |
| daisy | Daisy | Bellis perennis | https://www.inaturalist.org/observations/162036259 | 280132660 | danieldas | cc0 |
| poppy | Poppy | Papaver rhoeas | https://www.inaturalist.org/observations/119277849 | 201595661 | oecophylla | cc0 |
| water-lily | Water Lily (lily) | Nymphaea odorata | https://www.inaturalist.org/observations/380873295 | 696844951 | ben142 | cc0 |
| lotus | Lotus | Nelumbo nucifera | https://www.inaturalist.org/observations/22396455 | 34688550 | naturelibrarian | cc0 |
| daffodil | Daffodil | Narcissus pseudonarcissus | https://www.inaturalist.org/observations/195063010 | 343060457 | thierrya | cc0 |
| clover | Clover | Trifolium repens | https://www.inaturalist.org/observations/252440508 | 451897239 | stekkelpak | cc0 |
| venus-flytrap | Venus Flytrap (flytrap) | Dionaea muscipula | https://www.inaturalist.org/observations/82638046 | 135651482 | stevestevens | cc0 |
| holly | Holly | Ilex aquifolium | https://www.inaturalist.org/observations/97178872 | 161561208 | steve_mcwilliam | cc0 |
| blackberry | Blackberry | Rubus armeniacus | https://www.inaturalist.org/observations/1826477 | 2216416 | twsummer | cc0 |
| pineapple | Pineapple | Ananas comosus | https://www.inaturalist.org/observations/64639281 | 103948059 | ruthgo | cc0 |
| banana | Banana | Musa acuminata | https://www.inaturalist.org/observations/298747552 | 538159522 | normherr | cc0 |
| bird-of-paradise | Bird of Paradise | Strelitzia reginae | https://www.inaturalist.org/observations/323527628 | 585450145 | froggy_the_boggy_biologist | cc0 |
| mushroom | Mushroom (fly agaric) (toadstool) | Amanita muscaria | https://www.inaturalist.org/observations/140211956 | 239975854 | rescuelady | cc0 |
| morel | Morel (mushroom) | Morchella americana | https://www.inaturalist.org/observations/284041140 | 510426429 | cgmayers | cc0 |
| chanterelle | Chanterelle (mushroom) | Cantharellus cibarius | https://www.inaturalist.org/observations/91586454 | 151520104 | pilmar | cc0 |
| tulip | Tulip | Tulipa gesneriana | https://www.inaturalist.org/observations/357211760 | 651484746 | ellyne | cc0 |
| rose | Rose | Rosa rugosa | https://www.inaturalist.org/observations/175356889 | 304743885 | igor322 | cc0 |
| bluebell | Bluebell | Hyacinthoides non-scripta | https://www.inaturalist.org/observations/113448595 | 191668167 | andrawaag | cc0 |
| thistle | Thistle | Cirsium vulgare | https://www.inaturalist.org/observations/147822667 | 254433754 | diego1996 | cc0 |
| cattail | Cattail (bulrush) | Typha latifolia | https://www.inaturalist.org/observations/397319584 | 728718470 | jacmoy123 | cc0 |
| prickly-pear | Prickly Pear (cactus) | Opuntia ficus-indica | https://www.inaturalist.org/observations/261461072 | 469728818 | stekkelpak | cc0 |
| joshua-tree | Joshua Tree | Yucca brevifolia | https://www.inaturalist.org/observations/37146738 | 58839780 | scottedmunds | cc0 |
| pomegranate | Pomegranate | Punica granatum | https://www.inaturalist.org/observations/142967563 | 245176542 | conhawn | cc0 |
| bamboo | Bamboo | Phyllostachys edulis | https://www.inaturalist.org/observations/15331217 | 22961431 | siznax | cc0 |
| iris | Iris | Iris pseudacorus | https://www.inaturalist.org/observations/162671412 | 281259769 | alexis_loiseau | cc0 |
| morning-glory | Morning Glory | Ipomoea purpurea | https://www.inaturalist.org/observations/47564551 | 75440949 | robinlanark | cc0 |
| passion-flower | Passion Flower | Passiflora incarnata | https://www.inaturalist.org/observations/6586155 | 8358004 | artemis224 | cc0 |
| puffball | Puffball (mushroom) | Calvatia gigantea | https://www.inaturalist.org/observations/137324538 | 234426223 | steve_mcwilliam | cc0 |
| strawberry | Strawberry | Fragaria vesca | https://www.inaturalist.org/observations/116168839 | 196061155 | liubov_ilminska | cc0 |
| snowdrop | Snowdrop | Galanthus nivalis | https://www.inaturalist.org/observations/200149873 | 353072061 | askalotl | cc0 |
| pine-cone | Pine Cone (pine) | Pinus strobus | https://www.inaturalist.org/observations/212565911 | 375641978 | erikschiff | cc0 |
| sunflower | Sunflower | Helianthus annuus | https://www.inaturalist.org/observations/93677655 | 155296308 | Jay Pruett | cc-by |
| lavender | Lavender | Lavandula angustifolia | https://www.inaturalist.org/observations/121062747 | 204827336 | Andrey Polstianoi | cc-by |
| foxglove | Foxglove | Digitalis purpurea | https://www.inaturalist.org/observations/196293293 | 345544254 | Galyna Mykytynets | cc-by |
| cherry-blossom | Cherry Blossom (sakura) | Prunus serrulata | https://www.inaturalist.org/observations/207339838 | 366717203 | W Rao | cc-by |
| magnolia | Magnolia | Magnolia grandiflora | https://www.inaturalist.org/observations/145681843 | 250285504 | Bob | cc-by |
| lily | Lily | Lilium lancifolium | https://www.inaturalist.org/observations/557260 | 710432 | aarongunnar | cc-by |
| marigold | Marigold | Tagetes erecta | https://www.inaturalist.org/observations/43155125 | 68470964 | Albertus Horn | cc-by |
| bleeding-heart | Bleeding Heart | Lamprocapnos spectabilis | https://www.inaturalist.org/observations/161084694 | 278404992 | Eleftherios Katsillis | cc-by |
| forget-me-not | Forget-Me-Not | Myosotis sylvatica | https://www.inaturalist.org/observations/113354788 | 191529848 | richyfourtytwo | cc-by |
| buttercup | Buttercup | Ranunculus acris | https://www.inaturalist.org/observations/56762532 | 90475779 | Patrick Hacker | cc-by |
| lupine | Lupine (lupin) | Lupinus polyphyllus | https://www.inaturalist.org/observations/82479175 | 135372433 | Bruce Cook | cc0 |
| cornflower | Cornflower | Centaurea cyanus | https://www.inaturalist.org/observations/255694717 | 458279792 | Ruebezahl | cc0 |
| zinnia | Zinnia | Zinnia elegans | https://www.inaturalist.org/observations/145390048 | 249715219 | Ricard Busquets Reverte | cc-by |
| dahlia | Dahlia | Dahlia pinnata | https://www.inaturalist.org/observations/38219837 | 60711076 | Shaun Swanepoel | cc-by |
| wisteria | Wisteria | Wisteria sinensis | https://www.inaturalist.org/observations/40825943 | 64721640 | Jeffrey Harris | cc-by |
| peony | Peony | Paeonia lactiflora | https://www.inaturalist.org/observations/145667896 | 250259358 | Bob | cc-by |
| primrose | Primrose | Primula vulgaris | https://www.inaturalist.org/observations/266272218 | 478399282 | Kieran Roy Powell | cc-by |
| violet | Violet | Viola odorata | https://www.inaturalist.org/observations/71210358 | 115899053 | Patrick Hacker | cc-by |
| jasmine | Jasmine | Jasminum officinale | https://www.inaturalist.org/observations/309521251 | 558543259 | olmagon | cc-by |
| heather | Heather | Calluna vulgaris | https://www.inaturalist.org/observations/197419264 | 347704574 | Sylvain Montagner | cc-by |
| lilac | Lilac | Syringa vulgaris | https://www.inaturalist.org/observations/216203303 | 382335028 | Juraj Ahel | cc-by |
| poinsettia | Poinsettia | Euphorbia pulcherrima | https://www.inaturalist.org/observations/38709706 | 61564695 | John Brew | cc-by |
| saguaro | Saguaro (cactus) | Carnegiea gigantea | https://www.inaturalist.org/observations/22157636 | 34304159 | John Brew | cc-by |
| corn | Corn (maize) | Zea mays | https://www.inaturalist.org/observations/36434139 | 57590544 | Diogo Luiz | cc-by |
| cherry | Cherry (cherries) | Prunus avium | https://www.inaturalist.org/observations/120964786 | 204647799 | olrett | cc-by |
| raspberry | Raspberry | Rubus idaeus | https://www.inaturalist.org/observations/333627848 | 605683531 | Jamie O'Neill | cc-by |
| blueberry | Blueberry | Vaccinium corymbosum | https://www.inaturalist.org/observations/14164679 | 20998503 | John Baur | cc-by |
| watermelon | Watermelon | Citrullus lanatus | https://www.inaturalist.org/observations/138463892 | 236663777 | Diogo Luiz | cc-by |
| papaya | Papaya | Carica papaya | https://www.inaturalist.org/observations/253901235 | 454682019 | Luis G Restrepo | cc-by |
| mango | Mango | Mangifera indica | https://www.inaturalist.org/observations/363350710 | 663253506 | Catherine Holland | cc-by |
| avocado | Avocado | Persea americana | https://www.inaturalist.org/observations/106426808 | 178779834 | Maria Janeiro | cc-by |
| cacao | Cacao (cocoa) | Theobroma cacao | https://www.inaturalist.org/observations/193385292 | 339713047 | Emily Abrego | cc-by |
| coffee | Coffee | Coffea arabica | https://www.inaturalist.org/observations/228491532 | 405465951 | Paula Romano | cc0 |
| chili-pepper | Chili Pepper (pepper) (chili) | Capsicum annuum | https://www.inaturalist.org/observations/325474352 | 589300280 | Joey Santore | cc-by |
| coconut | Coconut | Cocos nucifera | https://www.inaturalist.org/observations/126037933 | 213810877 | Pål A. Olsvik | cc-by |
| peach | Peach | Prunus persica | https://www.inaturalist.org/observations/5415059 | 6657017 | Bruce Calvert | cc-by |
| pear | Pear | Pyrus communis | https://www.inaturalist.org/observations/7855026 | 10345646 | Aaron Liston | cc-by |
| plum | Plum | Prunus domestica | https://www.inaturalist.org/observations/65283850 | 105047037 | Kai Löhr | cc-by |
| acorn | Acorn (oak) | Quercus robur | https://www.inaturalist.org/observations/63727662 | 102323232 | Liam Steele | cc-by |
| chestnut | Chestnut (conker) | Aesculus hippocastanum | https://www.inaturalist.org/observations/57310051 | 91400899 | Stephen James McWilliam | cc0 |
| rose-hip | Rose Hip (rose) | Rosa canina | https://www.inaturalist.org/observations/181957546 | 317158796 | pete_gateley | cc0 |
| wheat | Wheat | Triticum aestivum | https://www.inaturalist.org/observations/69871858 | 113479543 | Patrick Hacker | cc-by |
| cotton | Cotton | Gossypium hirsutum | https://www.inaturalist.org/observations/159780954 | 276080423 | nasua | cc-by |
| jackfruit | Jackfruit | Artocarpus heterophyllus | https://www.inaturalist.org/observations/196495116 | 345961479 | Marco Mussita | cc-by |
| starfruit | Starfruit (carambola) | Averrhoa carambola | https://www.inaturalist.org/observations/355149812 | 647793046 | Philippe Hornus | cc-by |
| persimmon | Persimmon | Diospyros kaki | https://www.inaturalist.org/observations/16992317 | 25692449 | Marco Mussita | cc-by |
| elderberry | Elderberry | Sambucus nigra | https://www.inaturalist.org/observations/139096197 | 237841899 | pete_gateley | cc0 |
| grapes | Grapes (grape) | Vitis vinifera | https://www.inaturalist.org/observations/85602448 | 140866581 | Patrick Hacker | cc-by |
| pea | Pea (peas) | Pisum sativum | https://www.inaturalist.org/observations/300791845 | 541981678 | Patrick Hacker | cc-by |

## Famous People (folder people/)

110 portraits from the Library of Congress, each marked "No known restrictions on publication". Picked by the catalogue title.

| File | Answer | Catalogue title | Date | Maker | Page |
|---|---|---|---|---|---|
| abraham-lincoln.webp | Abraham Lincoln (lincoln) | Portrait of Abraham Lincoln | 1906-01-01 |  | https://www.loc.gov/item/2018697380/ |
| albert-einstein.webp | Albert Einstein (einstein) | Albert Einstein, 1879-1955 | 1947-01-01 | Turner, Orren Jack | https://www.loc.gov/item/2004671908/ |
| albrecht-durer.webp | Albrecht Durer (durer) | [Albrecht Dürer] | 1825-01-01 | Corner, John, active 18th century-19th century, Dürer, Albrecht, 1471-1528 | https://www.loc.gov/item/2015650875/ |
| alexander-graham-bell.webp | Alexander Graham Bell (bell) | Alexander Graham Bell, half-length portrait | 1871 |  | https://www.loc.gov/item/berlp0152/ |
| alexander-hamilton.webp | Alexander Hamilton (hamilton) | [Alexander Hamilton, head-and-shoulders portrait] | 1904-01-01 | Brumidi, Constantino, 1805-1880, Detroit Publishing Co., Detroit Publishing Co. | https://www.loc.gov/item/2016817258/ |
| alfred-tennyson.webp | Alfred Tennyson (tennyson) (lord tennyson) | [Alfred Lord Tennyson, bust portrait, facing right] | 1905 |  | https://www.loc.gov/item/00649698/ |
| amelia-earhart.webp | Amelia Earhart (earhart) | Amelia Earhart | 1928-01-01 |  | https://www.loc.gov/item/2004671909/ |
| andrew-jackson.webp | Andrew Jackson (jackson) | Andrew Jackson | 1896-01-01 |  | https://www.loc.gov/item/99404956/ |
| annie-oakley.webp | Annie Oakley | Annie Oakley - famous rifle shot and holder of the Police Gazette championship medal | 1899-01-01 | Fox, R. K. (Richard Kyle), 1846- | https://www.loc.gov/item/2009631997/ |
| arthur-conan-doyle.webp | Arthur Conan Doyle (conan doyle) (doyle) | Doyle, Arthur Conan, Sir, portrait photograph | 1914-01-01 | Genthe, Arnold, 1869-1942 | https://www.loc.gov/item/2018707709/ |
| bach.webp | Bach (johann sebastian bach) | Johann Sebastian Bach, 1685-1750 | [no date r |  | https://www.loc.gov/item/2004671945/ |
| beethoven.webp | Beethoven (ludwig van beethoven) | Ludwig van Beethoven | [no date r |  | https://www.loc.gov/item/2004671942/ |
| benjamin-disraeli.webp | Benjamin Disraeli (disraeli) | [Benjamin Disraeli, three-quarter length, seated, facing right] | 1900-01-01 |  | https://www.loc.gov/item/96505289/ |
| benjamin-franklin.webp | Benjamin Franklin (franklin) | Benjamin Franklin | 1782-01-01 | Pélicier, J., active 1780-1790 | https://www.loc.gov/item/2003675421/ |
| booker-t-washington.webp | Booker T. Washington | [Booker T. Washington, half-length portrait, seated] | 1895-01-01 | Johnston, Frances Benjamin, 1864-1952 | https://www.loc.gov/item/2010645746/ |
| buffalo-bill.webp | Buffalo Bill | [Buffalo Bill Cody, full-length portrait, seated, facing left, holding rifle] | 1903-01-01 |  | https://www.loc.gov/item/94512281/ |
| calamity-jane.webp | Calamity Jane | Calamity Jane, Gen. Crook's scout | 1895-01-01 | Locke, H. R. | https://www.loc.gov/item/2016649829/ |
| captain-cook.webp | Captain Cook (james cook) (cook) | Captain James Cook, F.R.S. | 1777-01-01 |  | https://www.loc.gov/item/2002699852/ |
| carl-sandburg.webp | Carl Sandburg (sandburg) | [Carl Sandburg, head-and-shoulders portrait, facing left] | 1955 |  | https://www.loc.gov/item/95517271/ |
| charles-darwin.webp | Charles Darwin (darwin) | [Portrait of Charles Darwin] | 1870 | Cameron, Julia Margaret, 1815-1879 | https://www.loc.gov/item/2004674431/ |
| charles-dickens.webp | Charles Dickens (dickens) | Charles Dickens | 1867-01-01 | J. Gurney & Son | https://www.loc.gov/item/2018645020/ |
| charles-lindbergh.webp | Charles Lindbergh (lindbergh) | [Charles A. Lindbergh, head-and-shoulders portrait, facing slightly right] | 1927 |  | https://www.loc.gov/item/93510124/ |
| chopin.webp | Chopin (frederic chopin) | [Frédérick Chopin, head-and-shoulders portrait, facing right] | 1907-01-01 |  | https://www.loc.gov/item/91789144/ |
| christopher-columbus.webp | Christopher Columbus (columbus) | [Christopher Columbus] | 1908-01-01 | Detroit Publishing Co., Detroit Publishing Co. | https://www.loc.gov/item/2016817895/ |
| clara-barton.webp | Clara Barton (barton) | [Clara Barton, head-and-shoulders portrait, facing front] | 1904-01-01 |  | https://www.loc.gov/item/2005693027/ |
| davy-crockett.webp | Davy Crockett (crockett) | Colonel Crockett | 1839 | Stuart, C. | https://www.loc.gov/item/93511184/ |
| douglas-fairbanks.webp | Douglas Fairbanks (fairbanks) | FAIRBANKS, DOUGLAS | 1905-01-01 | Harris & Ewing | https://www.loc.gov/item/2016857681/ |
| dwight-d-eisenhower.webp | Dwight D. Eisenhower (eisenhower) (ike) | [Dwight D. Eisenhower, head-and-shoulders portrait, facing front] | 1950-01-01 |  | https://www.loc.gov/item/2014648294/ |
| edgar-allan-poe.webp | Edgar Allan Poe (poe) | Edgar Allan Poe | 1904-01-01 |  | https://www.loc.gov/item/2004672796/ |
| edna-st-vincent-millay.webp | Edna St. Vincent Millay (millay) | Portrait photograph of Edna St. Vincent Millay | 1914-01-01 | Genthe, Arnold, 1869-1942 | https://www.loc.gov/item/2018704273/ |
| emiliano-zapata.webp | Emiliano Zapata (zapata) | [Emiliano Zapata, three-quarter length portrait, facing front, seated at table between two | 1900-01-01 |  | https://www.loc.gov/item/89713927/ |
| emily-dickinson.webp | Emily Dickinson (dickinson) | [Emily Dickinson, head-and-shoulders portrait, facing right] | 1894-01-01 |  | https://www.loc.gov/item/96518224/ |
| enrico-caruso.webp | Enrico Caruso (caruso) | [Enrico Caruso, 1873-1921, half-length portrait, facing right, in costume] | 1908-01-01 |  | https://www.loc.gov/item/2005680258/ |
| ernest-hemingway.webp | Ernest Hemingway (hemingway) | [Ernest Hemingway seated at typewriter] | 1939-01-01 | Arnold, Lloyd R. | https://www.loc.gov/item/2002736785/ |
| florence-nightingale.webp | Florence Nightingale (nightingale) | Florence Nightingale | 1860-01-01 |  | https://www.loc.gov/item/2004672058/ |
| frank-lloyd-wright.webp | Frank Lloyd Wright | Frank Lloyd Wright | 1926-01-01 |  | https://www.loc.gov/item/2004672762/ |
| franklin-d-roosevelt.webp | Franklin D. Roosevelt (fdr) (roosevelt) | [Franklin D. Roosevelt, three-quarter length portrait, seated, facing left] | 1931-01-01 | Brown, Margaret DeM. | https://www.loc.gov/item/91480307/ |
| franz-liszt.webp | Franz Liszt (liszt) | Franz Liszt | 1880 |  | https://www.loc.gov/item/2004680099/ |
| frederick-douglass.webp | Frederick Douglass (douglass) | [Frederick Douglass] | 1884 | Conly, C. F., Warren, G. K. (George Kendall), 1834-1884 | https://www.loc.gov/item/2018651422/ |
| galileo.webp | Galileo (galileo galilei) | Galileo | 1853-01-01 | Hart, Robert, active 1833-1869, Suttermans, Justus, 1597-1681, Ramsay, Allan, 17 | https://www.loc.gov/item/2014645305/ |
| george-gershwin.webp | George Gershwin (gershwin) | [George Gershwin, 1898-1937, half-length portrait, standing, facing left] | [no date r |  | https://www.loc.gov/item/2005678096/ |
| george-washington.webp | George Washington (washington) | George Washington, Carroll portrait | 1900-01-01 | Stuart, Gilbert, 1755-1828, Detroit Publishing Co., Detroit Publishing Co. | https://www.loc.gov/item/2016816333/ |
| geronimo.webp | Geronimo | Geronimo | 1904-01-01 | Gerhard Sisters | https://www.loc.gov/item/2011647021/ |
| giuseppe-garibaldi.webp | Giuseppe Garibaldi (garibaldi) | Garribaldi [i.e., Garibaldi] taken in Naples, Italy | 1861-01-01 |  | https://www.loc.gov/item/2005681251/ |
| giuseppe-verdi.webp | Giuseppe Verdi (verdi) | Guiseppe Verdi | 1885-01-01 | Velten, H. | https://www.loc.gov/item/2002710412/ |
| golda-meir.webp | Golda Meir (meir) | Golda Meir | 1973-01-01 |  | https://www.loc.gov/item/2004672752/ |
| greta-garbo.webp | Greta Garbo (garbo) | Portrait photograph of Greta Garbo | 1925-01-01 | Genthe, Arnold, 1869-1942 | https://www.loc.gov/item/2018704284/ |
| harriet-tubman.webp | Harriet Tubman (tubman) | [Portrait of Harriet Tubman] | 1895-01-01 | Lindsley, Harvey B., 1842-1921 | https://www.loc.gov/item/2018645051/ |
| harry-houdini.webp | Harry Houdini (houdini) | [Harry Houdini, half-length portrait, facing front] | 1906-01-01 |  | https://www.loc.gov/item/96518797/ |
| harry-s-truman.webp | Harry S. Truman (truman) | [Harry Truman, half-length portrait, facing front] | 1945-01-01 |  | https://www.loc.gov/item/96523444/ |
| helen-keller.webp | Helen Keller (keller) | [Helen Keller, head-and-shoulders portrait, facing right] | 1904-01-01 |  | https://www.loc.gov/item/94515457/ |
| henry-ford.webp | Henry Ford (ford) | [Henry Ford, head-and-shoulders portrait, facing slightly left] | 1919 | Hartsook, Fred, 1876-1930 | https://www.loc.gov/item/94506959/ |
| henry-wadsworth-longfellow.webp | Henry Wadsworth Longfellow (longfellow) | Longfellow | 1882-01-01 | Mensing & Stecher, Brayer, Geo. H. (George H.) | https://www.loc.gov/item/2003671787/ |
| isaac-newton.webp | Isaac Newton (newton) | Sir Isaac Newton | 1760-01-01 | McArdell, James, approximately 1729-1765 | https://www.loc.gov/item/2004672059/ |
| james-madison.webp | James Madison (madison) | James Madison | 1830-01-01 | Duval, Peter S., 1804 or 1805-1886, Newsam, Albert, 1809-1864 | https://www.loc.gov/item/2003655322/ |
| jesse-james.webp | Jesse James | Jesse James | 1882 |  | https://www.loc.gov/item/2004672083/ |
| jesse-owens.webp | Jesse Owens (owens) | Jesse Owens | 1936-01-01 |  | https://www.loc.gov/item/2004672056/ |
| john-adams.webp | John Adams (adams) | John Adams | 1870-01-01 |  | https://www.loc.gov/item/2002719747/ |
| john-f-kennedy.webp | John F. Kennedy (jfk) (kennedy) | [John F. Kennedy, head-and-shoulders portrait, facing right] | 1960-01-01 |  | https://www.loc.gov/item/2014648295/ |
| john-philip-sousa.webp | John Philip Sousa (sousa) | Bandmaster Sousa | 1890-01-01 |  | https://www.loc.gov/item/2005676155/ |
| karl-marx.webp | Karl Marx (marx) | Karl Marx | [no date r |  | https://www.loc.gov/item/2004672075/ |
| langston-hughes.webp | Langston Hughes (hughes) | [Langston Hughes, half-length portrait, facing left] | 1942-01-01 |  | https://www.loc.gov/item/2005687122/ |
| leo-tolstoy.webp | Leo Tolstoy (tolstoy) | Leo Tolstoy 1897 | 1897-01-01 |  | https://www.loc.gov/item/2014645312/ |
| leonard-bernstein.webp | Leonard Bernstein (bernstein) | [Leonard Bernstein, half-length portrait, facing right, seated at piano, making annotation | 1955 |  | https://www.loc.gov/item/2001695796/ |
| leonardo-da-vinci.webp | Leonardo da Vinci (da vinci) (leonardo) | Leonardo da Vinci pitt. scul. e archi. Fiorentino | 1760-01-01 | Colombini, Cosomo, -1812 | https://www.loc.gov/item/94509797/ |
| louis-armstrong.webp | Louis Armstrong (armstrong) (satchmo) | [Louis Armstrong, head-and-shoulders portrait, facing front] | 1953 | Hiller, Herman | https://www.loc.gov/item/97518323/ |
| louis-pasteur.webp | Louis Pasteur (pasteur) | Louis Pasteur | [no date r |  | https://www.loc.gov/item/2004672055/ |
| lyndon-b-johnson.webp | Lyndon B. Johnson (lbj) (johnson) | [Lyndon B. Johnson, head-and-shoulders portrait, facing left] | 1964-01-01 |  | https://www.loc.gov/item/96522661/ |
| marie-antoinette.webp | Marie Antoinette | Marie Antoinette | 1790-01-01 |  | https://www.loc.gov/item/2012647533/ |
| marie-curie.webp | Marie Curie (curie) | [Marie Skłodowska Curie, half-length portrait, seated, facing right] | 1890-01-01 |  | https://www.loc.gov/item/96512741/ |
| mark-twain.webp | Mark Twain (twain) | [Portrait of Samuel Clemens, "Mark Twain"] | 1906-01-01 |  | https://www.loc.gov/item/2018654579/ |
| martin-luther-king-jr.webp | Martin Luther King Jr. (mlk) (martin luther king) | [Dr. Martin Luther King, Jr., half-length portrait, facing front] | 1964 | DeMarsico, Dick | https://www.loc.gov/item/00651714/ |
| martin-luther.webp | Martin Luther | [Martin Luther, half-length portrait, facing right] | 1917-01-01 | Cranach, Lucas, 1472-1553 | https://www.loc.gov/item/92521960/ |
| mary-pickford.webp | Mary Pickford (pickford) | Pickford, Mary, portrait photograph | 1921-01-01 | Genthe, Arnold, 1869-1942 | https://www.loc.gov/item/2018713171/ |
| michelangelo.webp | Michelangelo | [Michelangelo Buonarroti, 1475-1564, bust portrait, facing right] | 1911-01-01 |  | https://www.loc.gov/item/2005691010/ |
| mozart.webp | Mozart (wolfgang amadeus mozart) | W.A. Mozart | 1915-01-01 | Detroit Publishing Co. | https://www.loc.gov/item/2016816928/ |
| nikola-tesla.webp | Nikola Tesla (tesla) | Tesla, Nikola, 1856-1943 | 1906-01-01 |  | https://www.loc.gov/item/2004672772/ |
| oscar-wilde.webp | Oscar Wilde (wilde) | Oscar Wilde | 1882-01-01 |  | https://www.loc.gov/item/2004672260/ |
| otto-von-bismarck.webp | Otto von Bismarck (bismarck) | [Portrait of a Otto von Bismarck] | 1893-01-01 |  | https://www.loc.gov/item/2018697064/ |
| peter-the-great.webp | Peter the Great | [Peter I, The Great, Emperor of Russia, 1672-1725, bust portrait] | 1879 |  | https://www.loc.gov/item/2005687495/ |
| pocahontas.webp | Pocahontas | Portrait of Pocahontas, from painting by Wm. Sheppard | 1900-01-01 | Detroit Publishing Co., Detroit Publishing Co. | https://www.loc.gov/item/2016817276/ |
| queen-liliuokalani.webp | Queen Liliuokalani (liliuokalani) | [Liliuokalani, Queen of Hawaii, head and shoulders portrait] | 1917-01-01 |  | https://www.loc.gov/item/2016651074/ |
| queen-victoria.webp | Queen Victoria (victoria) | Queen Victoria | 1880-01-01 |  | https://www.loc.gov/item/2018697296/ |
| ralph-waldo-emerson.webp | Ralph Waldo Emerson (emerson) | [Ralph Waldo Emerson, head-and-shoulders portrait, facing right] | 1884-01-01 |  | https://www.loc.gov/item/96510824/ |
| rembrandt.webp | Rembrandt | [Rembrandt, half-length self-portrait] | 1902-01-01 | Rembrandt Harmenszoon van Rijn, 1606-1669, Detroit Publishing Co., Detroit Publi | https://www.loc.gov/item/2016796951/ |
| richard-nixon.webp | Richard Nixon (nixon) | [Richard M. Nixon, head-and-shoulders portrait, facing front] | 1969-01-01 |  | https://www.loc.gov/item/96522669/ |
| robert-burns.webp | Robert Burns (burns) | [Portrait of Robert Burns, Ayr, Scotland] | 1890-01-01 |  | https://www.loc.gov/item/2001703585/ |
| robert-e-lee.webp | Robert E. Lee (lee) | Gen. Robert E. Lee | 1867-01-01 | McRae, John C. | https://www.loc.gov/item/91732262/ |
| robert-frost.webp | Robert Frost (frost) | [Robert Frost, bust portrait, facing front] | 1961 | Albertin, Walter | https://www.loc.gov/item/98506641/ |
| ronald-reagan.webp | Ronald Reagan (reagan) | [Ronald Reagan, head-and-shoulders portrait, facing front] | 1981-01-01 |  | https://www.loc.gov/item/96522678/ |
| rudolph-valentino.webp | Rudolph Valentino (valentino) | [Rudolph Valentino, head and shoulders portrait] | 1920-01-01 |  | https://www.loc.gov/item/2017648517/ |
| rudyard-kipling.webp | Rudyard Kipling (kipling) | [Rudyard Kipling, head-and-shoulders portrait, facing front] | 1891-01-01 | Elliott & Fry | https://www.loc.gov/item/97518138/ |
| sarah-bernhardt.webp | Sarah Bernhardt (bernhardt) | Sarah Bernhardt | 1880 | Sarony, Napoleon, 1821-1896 | https://www.loc.gov/item/2024635395/ |
| sigmund-freud.webp | Sigmund Freud (freud) | [Sigmund Freud, bust portrait, facing front] | 1909-01-01 |  | https://www.loc.gov/item/2010651703/ |
| simon-bolivar.webp | Simon Bolivar (bolivar) | Simon Bolivar | 1819-01-01 | Bate, M. N., active 1812-1821, P. & D. Colnaghi & Co. | https://www.loc.gov/item/2017646671/ |
| sitting-bull.webp | Sitting Bull | Sitting Bull | 1884-01-01 |  | https://www.loc.gov/item/94500412/ |
| sojourner-truth.webp | Sojourner Truth | Sojourner Truth | 1864-01-01 |  | https://www.loc.gov/item/98501256/ |
| sun-yat-sen.webp | Sun Yat-sen | Yat-Sen Sun 1866-1925 | [no date r |  | https://www.loc.gov/item/2004672775/ |
| susan-b-anthony.webp | Susan B. Anthony | [Susan B. (Susan Brownell) Anthony, 1820-1906] | 1900 | Johnston, Frances Benjamin, 1864-1952 | https://www.loc.gov/item/2001704086/ |
| theodore-roosevelt.webp | Theodore Roosevelt (roosevelt) (teddy roosevelt) | Roosevelt, Theodore, portrait photograph | 1916-01-01 | Genthe, Arnold, 1869-1942 | https://www.loc.gov/item/2018709670/ |
| thomas-edison.webp | Thomas Edison (edison) | [Thomas A. Edison, head-and-shoulders portrait] | 1900-01-01 | Detroit Publishing Co. | https://www.loc.gov/item/2016816557/ |
| thomas-jefferson.webp | Thomas Jefferson (jefferson) | [Thomas Jefferson, half-length portrait] | 1900-01-01 | Sully, Thomas, 1783-1872, Detroit Publishing Co. | https://www.loc.gov/item/2016817257/ |
| ulysses-s-grant.webp | Ulysses S. Grant (grant) | [Major General Ulysses S. Grant] | 1866-01-01 |  | https://www.loc.gov/item/90712173/ |
| victor-hugo.webp | Victor Hugo (hugo) | Victor Hugo | 1885-01-01 |  | https://www.loc.gov/item/2018697109/ |
| walt-whitman.webp | Walt Whitman (whitman) | [Walt Whitman, head-and-shoulders portrait] | 1863-01-01 | Gardner, Alexander, 1821-1882 | https://www.loc.gov/item/2004675303/ |
| william-butler-yeats.webp | William Butler Yeats (yeats) | Yeats, William Butler, Mr., portrait photograph | 1914-01-01 | Genthe, Arnold, 1869-1942 | https://www.loc.gov/item/2018707578/ |
| william-shakespeare.webp | William Shakespeare (shakespeare) | William Shakespeare, 1564-1616 | 1907-01-01 |  | https://www.loc.gov/item/2003653783/ |
| winston-churchill.webp | Winston Churchill (churchill) | The Rt. Hon. Sir Winston Churchill, K.G., O.M., C.H. | 1906-01-01 |  | https://www.loc.gov/item/2018697058/ |
| woodrow-wilson.webp | Woodrow Wilson (wilson) | Wilson, Woodrow, President, portrait photograph | 1916-01-01 | Genthe, Arnold, 1869-1942 | https://www.loc.gov/item/2018709637/ |
| woody-guthrie.webp | Woody Guthrie (guthrie) | [Woody Guthrie, half-length portrait, facing slightly left, holding guitar] | 1943 | Aumuller, Al | https://www.loc.gov/item/95503348/ |

`people.py <list.tsv> <folder>` finds candidates at the Library of Congress (only records marked "No known restrictions on publication"), `build_people.py` builds the pack from the ones picked, and `tidy_people.py <pack> <names...>` cuts a mount or a printed name off the named scans.
