#!/usr/bin/env python3
"""What Go Live's Fun sheet carries (user 2026-12-29: "a voice changer n a sound board for the go live side").

  python3 tool/fun_pack.py               writes assets/fun/voices.json from SprigCast's own voices (core/voices.py)
  python3 tool/fun_pack.py check         says if voices.json is out of date (also checked by test/fun_test.dart)
  python3 tool/fun_pack.py sounds DIR    makes assets/fun/sounds/ from the sound board's own sounds in DIR

voices.json: {"from": a mark of the voices below, "voices": [the PC's built-in voices the phone can run, as to_json() plus
"id"]}. The phone runs every block but robot, whisper, clean and de_ess (VoiceChain.kt RUNS); a voice with
one of those is left out until the phone can run it.
Sounds: our own (made from waves by the sound board's make_sounds.py, no recordings), 96 kbps AAC, levelled as made
(-16 LUFS); sounds.json lists id, name and mood in the order they show."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT.parent / 'src'
OUT = ROOT / 'assets/fun'
RUNS = {'low_cut', 'high_cut', 'band', 'tone', 'echo', 'chorus', 'flanger', 'phaser', 'vibrato', 'tremolo', 'drive',
        'crunch', 'buzz', 'shift', 'compress', 'limit', 'level'}

# The sound board's moods (sound-board README, user 2026-12-24 "funny, scary etc"), in the order they show.
SOUNDS = [
    ('air-horn', 'Air Horn', 'Funny'), ('sad-trombone', 'Sad Trombone', 'Funny'), ('ba-dum-tss', 'Ba Dum Tss', 'Funny'),
    ('boing', 'Boing', 'Funny'), ('slide-whistle', 'Slide Whistle', 'Funny'), ('crickets', 'Crickets', 'Funny'),
    ('bass-boom', 'Bass Boom', 'Funny'), ('pipe-clang', 'Pipe Clang', 'Funny'),
    ('drumroll-ta-da', 'Drumroll Ta-Da', 'Hype'), ('sparkle', 'Sparkle', 'Magic'),
    ('critter-squeak', 'Critter Squeak', 'Cute'), ('sloth-yawn', 'Sloth Yawn', 'Cute'),
    ('leaf-rustle', 'Leaf Rustle', 'Chill'), ('acorn-bonk', 'Acorn Bonk', 'Chill'),
    ('jump-scare', 'Jump Scare', 'Scary'), ('scream', 'Scream', 'Scary'), ('monster-roar', 'Monster Roar', 'Scary'),
    ('whisper', 'Whisper', 'Scary'), ('ghost-wail', 'Ghost Wail', 'Scary'), ('creaky-door', 'Creaky Door', 'Scary'),
    ('thunder', 'Thunder', 'Scary'), ('heartbeat', 'Heartbeat', 'Scary'),
    ('knock-left', 'Knock Left', 'Headphones'), ('knock-right', 'Knock Right', 'Headphones'),
    ('knock-around', 'Knock Around', 'Headphones'), ('footsteps', 'Footsteps', 'Headphones'),
    ('fly-buzz', 'Fly Buzz', 'Headphones'),
]


def mark(groups: list, voices: list) -> str:
    # a mark of the voices themselves, not of voices.py: other PC changes in that file leave the phone's copy current
    body = json.dumps({'groups': groups, 'voices': voices}, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(body.encode()).hexdigest()[:16]


def voices() -> dict:
    sys.path.insert(0, str(SRC))
    from sprigcast.core import voices as v

    out = [{'id': x.id, **x.to_json()} for x in v.BUILT_IN if all(b['block'] in RUNS for b in x.blocks)]
    groups = list(v.GROUPS)
    return {'from': mark(groups, out), 'groups': groups, 'voices': out}


def write_voices() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = voices()
    # the phone shows plain icons, not the PC's 3D pictures (user 12-29: "go back to regular icons")
    (OUT / 'voices.json').write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n')
    print(f"voices.json: {len(data['voices'])} voices")


def check() -> int:
    try:
        have = json.loads((OUT / 'voices.json').read_text())
    except (OSError, ValueError):
        have = {}
    if have.get('from') != voices()['from']:
        print('assets/fun/voices.json is out of date: run python3 tool/fun_pack.py')
        return 1
    return 0


def sounds(folder: Path) -> None:
    dest = OUT / 'sounds'
    dest.mkdir(parents=True, exist_ok=True)
    for sid, _, _ in SOUNDS:
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', str(folder / f'{sid}.mp3'), '-map_metadata', '-1',
                        '-ar', '48000', '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', str(dest / f'{sid}.m4a')],
                       check=True)
    rows = [{'id': sid, 'name': name, 'mood': mood} for sid, name, mood in SOUNDS]
    (OUT / 'sounds.json').write_text(json.dumps({'sounds': rows}, separators=(',', ':')) + '\n')
    print(f'{len(rows)} sounds')


if __name__ == '__main__':
    if sys.argv[1:2] == ['check']:
        sys.exit(check())
    if sys.argv[1:2] == ['sounds']:
        sounds(Path(sys.argv[2]))
    else:
        write_voices()
