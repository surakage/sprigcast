# Seeds

A Seed is a small script that tends your stream for you: switch blooms on a timer, count down into a text, change a
text when you go live. Open **Tools → Brand Kit → Seeds**.

- **+ Plant** adds one: Bloom Rotator, Countdown, Live Sign, a new empty Seed, or a file someone gave you.
- Each Seed has a switch. **Growing** means it runs, **Resting** means it is off, **Wilted** means a mistake stopped
  it; the reason and the line are under its name.
- Pick a Seed to see its settings. They are saved as you change them, and a running Seed follows them at once.
- **Reload** reads the files again after you edited one. **Notes** shows what your Seeds did.

Seeds run in a small helper beside SprigCast, which only runs while a Seed is switched on. A Seed that breaks or
gets stuck is stopped by itself; your picture and your stream carry on.

Only plant Seeds you trust: a Seed is a program and can do what programs on your PC can do.

## Write your own

A Seed is one Python file in the Seeds folder (**Open Folder**). You don't need to install Python. Its first line
names it: the part before the colon is its name, the rest says what it does.

```python
"""Bloom Rotator: switches between blooms on a timer."""
import seed

seed.blooms("blooms", "Blooms")
seed.number("every", "Every", 30, low=2, high=3600, unit="seconds")

at = 0


@seed.every("every")
def turn():
    global at
    names = seed.get("blooms")
    if len(names) < 2:
        return
    at = (at + 1) % len(names)
    seed.do("bloom.show", bloom=names[at])
    seed.note("Switched to", names[at])
```

### Settings

Declare them at the top; the Seeds window draws them. Read one with `seed.get("key")`.

| Call | Shows |
| --- | --- |
| `seed.number(key, label, default, low=, high=, unit=)` | A number |
| `seed.text(key, label, default)` | A line of text |
| `seed.toggle(key, label, default)` | A switch |
| `seed.choice(key, label, options, default)` | A list to pick from |
| `seed.bloom(key, label)` | One of your blooms |
| `seed.blooms(key, label)` | Several blooms, in the order picked |
| `seed.leaf(key, label, kind="text")` | One of your leaves (any kind without `kind`) |

### When things happen

| Hook | Runs |
| --- | --- |
| `@seed.every(seconds)` | Again and again. Give a number, or the key of a number setting |
| `seed.after(seconds, function)` | Once, later |
| `@seed.on("stream.changed")` | On that event, with its details. `@seed.on("bloom")` hears every bloom event |
| `@seed.changed` | When its settings were changed in the window |
| `@seed.stop` | When it is switched off |

The events are the SprigCast API's (see [control-api.md](control-api.md)).

### Doing things

`seed.do("bloom.show", bloom="Gameplay")` runs any SprigCast API action and gives back its answer. If SprigCast says
no (no such bloom, not allowed now), it raises `seed.Error` with the reason:

```python
try:
    seed.do("bloom.show", bloom=seed.get("bloom"))
except seed.Error as why:
    seed.note("Couldn't switch:", why)
```

`seed.note("words")` and `print("words")` add a line to Notes.

### Good to know

- A function should finish quickly. One that is busy for over 10 seconds is taken for stuck and its Seed wilts.
- Seeds share 400 MB of memory. Past that, the Seed that keeps the most wilts and the others start again.
  Use `@seed.every` and `seed.after` instead of `time.sleep` in a loop.
- Timers run no faster than ten times a second.
- A Seed can use Python's standard library and what SprigCast ships with. Other packages from pip aren't there.
- Files whose name starts with `_` are skipped.
