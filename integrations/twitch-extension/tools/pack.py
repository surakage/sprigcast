"""Packs the SprigCast extension's front end for Twitch: the pages, and every Village Critter at 96 px, as a still
picture and as a small moving one (looking about, a blink) that's only loaded when it's pointed at, and Acorn Toss's
throwables.

    python integrations/twitch-extension/tools/pack.py        ->  integrations/twitch-extension/dist/sprigcast-extension.zip

Upload the zip on dev.twitch.tv (Files → Upload Version Assets). The zip holds only what the extension uses. Run it with SprigCast's
own Python: the moving pictures come from Critter Catch's films (sprigcast.critter_stage).
"""

import io
import json
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent.parent
ROOT = HERE.parent.parent
CRITTERS = ROOT / "src" / "sprigcast" / "store" / "assets" / "critters"
SIDE = 96
# the film's idle pictures (critter_rig: 0 standing, 8-23 a look about, 24 a blink) and how long each stays, ms; the
# page breathes for it (style.css)
ALIVE = ((0, 900), (24, 140), (0, 700), (9, 160), (12, 500), (15, 160), (19, 500), (22, 160))
ALIVE_SIDE = 80


def alive(name: str, glimmer: bool) -> bytes:
    """A critter looking about and blinking, as an animated WebP; nothing when it has no film."""
    sys.path.insert(0, str(ROOT / "src"))
    from sprigcast import critter_models, critter_rig, critter_stage

    known = critter_stage.info(name)
    if known is None:
        return b""
    film = critter_models._read(critter_stage.folder() / f"{name}.webm", 0, dict(known["actions"])["idle"], *known["size"])
    film = film[[i for i, _ms in ALIVE]]
    if glimmer:
        film = critter_models.recoloured(film, critter_rig._palette(critter_rig.rig(name)))
    seen = film[..., 3].max(axis=0) > 6
    rows, cols = np.flatnonzero(seen.any(axis=1)), np.flatnonzero(seen.any(axis=0))
    film = film[:, rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1, [2, 1, 0, 3]]
    frames = []
    for picture in film:
        image = Image.fromarray(picture).convert("RGBa")
        image.thumbnail((ALIVE_SIDE, ALIVE_SIDE), Image.Resampling.LANCZOS)
        frames.append(image.convert("RGBA"))
    data = io.BytesIO()
    frames[0].save(data, "WEBP", save_all=True, append_images=frames[1:], duration=[ms for _i, ms in ALIVE], loop=0,
                   quality=50, method=6, minimize_size=True)
    return data.getvalue()


def pictures(critter: str) -> list[tuple[str, bytes]]:
    """A critter's files: standing and alive, in both its colours."""
    files = []
    for suffix in ("", "-glimmer"):
        source = CRITTERS / f"{critter}{suffix}.webp"
        if not source.exists():
            continue
        with Image.open(source) as image:
            image = image.convert("RGBA")
            box = image.getbbox()
            if box:
                image = image.crop(box)
            image.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS)
            data = io.BytesIO()
            image.save(data, "WEBP", quality=85, method=6)
        files.append((source.name, data.getvalue()))
        moving = alive(critter, bool(suffix))
        if moving:
            files.append((f"{critter}{suffix}-alive.webp", moving))
    return files


def baskets() -> list[tuple[str, bytes]]:
    """Every Basket kind as a still picture ("jar.png"), from Critter Catch's Basket films: the Basket sitting shut."""
    sys.path.insert(0, str(ROOT / "src"))
    from sprigcast import critter_models, critter_stage

    files = []
    for film in sorted(critter_stage.folder().glob("basket-*.webm")):
        known = critter_stage.info(film.stem)
        if known is None:
            continue
        first = 0
        for action, count in known["actions"]:
            if action == "sit":
                break
            first += count
        else:
            first = 0
        picture = critter_models._read(film, first, 1, *known["size"])[0][..., [2, 1, 0, 3]]
        seen = picture[..., 3] > 6
        rows, cols = np.flatnonzero(seen.any(axis=1)), np.flatnonzero(seen.any(axis=0))
        image = Image.fromarray(picture[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]).convert("RGBa")
        image.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS)
        data = io.BytesIO()
        image.convert("RGBA").save(data, "PNG", optimize=True)
        files.append((f"{film.stem.removeprefix('basket-')}.png", data.getvalue()))
    return files


def throwables() -> list[tuple[str, bytes]]:
    """Acorn Toss's throwables as the extension shows them (drawn by the plugin itself), and one picture for the
    streamer's own throwables and pictures (custom.png), which stay on their computer."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT / "src"))
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen

    from sprigcast.store import acorn_toss

    _app = QGuiApplication.instance() or QGuiApplication([])

    def png(image: QImage) -> bytes:
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        return bytes(data)

    files = [(f"{item}.png", png(acorn_toss.drawn_art("item", item, SIDE) or acorn_toss.paint_item(item, SIDE)))
             for item, *_rest in acorn_toss.ITEMS]
    image = QImage(SIDE, SIDE, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#b9c6bf"), 5))
    p.setBrush(QColor("#26322c"))
    p.drawRoundedRect(QRectF(12, 18, 72, 60), 12, 12)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#f2c14e"))
    p.drawEllipse(QRectF(54, 28, 16, 16))
    p.setBrush(QColor("#4fd88f"))
    p.drawPolygon([QRectF(20, 70, 0, 0).topLeft(), QRectF(42, 42, 0, 0).topLeft(), QRectF(60, 70, 0, 0).topLeft()])
    p.end()
    files.append(("custom.png", png(image)))
    from sprigcast import acorn_specials

    stills = ROOT / "src" / "sprigcast" / "store" / "assets" / "critters"
    for sid, *_rest in acorn_specials.SPECIALS:  # a special's picture: its star critter (a cloud for Stink Cloud)
        star = acorn_specials.STAR.get(sid) or ("cinderpup" if sid == "stampede" else "")
        if star:
            icon = QImage(str(stills / f"{star}.webp"))
        elif sid in acorn_specials.acorn_pranks.GROUP:  # a scare or a meme: its own painted picture
            icon = acorn_specials.acorn_pranks.icon(sid)
        elif sid in acorn_specials.acorn_weather.GROUP:  # a screen show: a little sky with the show in it
            icon = acorn_specials.acorn_weather.icon(sid)
        elif sid in acorn_specials.acorn_trouble.GROUP:  # a sound prank, screen trouble or sticky mess: its own tile
            icon = acorn_specials.acorn_trouble.icon(sid)
        else:
            icon = acorn_specials._puff(0)
        icon = icon.scaled(SIDE, SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        files.append((f"{sid}.png", png(icon)))
    return files


def fish() -> tuple[bytes, bytes, list[tuple[str, bytes]]]:
    """Pond Cast's Dex for the You tab: fish.json ([number, name, type, rarity, real 1/0, usual cm] in number order),
    fish-facts.json ({number: [species, lives, eats, note]} for the real fish, read only when one is opened) and each
    fish's picture at 96 px (fish/<number>.webp, loaded only when its row is on screen)."""
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage

    if str(ROOT / "src") not in sys.path:
        sys.path.insert(0, str(ROOT / "src"))
    from sprigcast import pond_game

    art = ROOT / "src" / "sprigcast" / "store" / "assets" / "pond_cast" / "fish"
    rows, facts, files = [], {}, []
    for number, kind, name, kind_type, rarity, real in pond_game.dex_list():
        rows.append([number, name, kind_type, rarity, real, round(pond_game.usual_cm(kind))])
        known = pond_game.facts_of(kind)
        if known:
            facts[number] = [known.get(k, "") for k in ("species", "lives", "eats", "note")]
        image = QImage(str(art / f"{kind}.webp"))
        if image.isNull():
            continue  # the panel shows the fish's number in its place
        image = image.scaled(96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "WEBP", 80)
        files.append((f"{number}.webp", bytes(buffer.data())))
    dump = lambda data: json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()  # noqa: E731
    return dump(rows), dump(facts), files


def voices() -> tuple[str, list[tuple[str, bytes]]]:
    """Viewer Voices for the Face & Voice page's Voices tab: voices.json ({id: [name, group, icon]} in the Voices
    window's order) and each icon (voices/<icon>.webp, as the Voices window draws them). Prices and the one on now
    come live."""
    if str(ROOT / "src") not in sys.path:
        sys.path.insert(0, str(ROOT / "src"))
    from sprigcast import voice_viewers

    art = ROOT / "src" / "sprigcast" / "app" / "art" / "voices"
    names, files = {}, []
    for voice in voice_viewers.offered():
        names[voice.id] = [voice.name, voice.group, voice.icon]
        picture = art / f"{voice.icon}.webp"
        if picture.is_file() and all(name != picture.name for name, _ in files):
            buffer = io.BytesIO()  # 144 px in the app; 96 px is plenty on a shop card
            Image.open(picture).convert("RGBA").resize((96, 96), Image.LANCZOS).save(buffer, "WEBP", quality=82)
            files.append((picture.name, buffer.getvalue()))
    return json.dumps(names, separators=(",", ":")), files


def faces() -> tuple[bytes, list[tuple[str, bytes]]]:
    """Critter Faces for the Face & Voice page: faces.json ({id: [name, group]} in the gallery's order) and each
    filter's picture at 96 px (faces/<id>.webp): its prop, its fruit, or its critter or paint stand-in. The prices
    and the one on now come live."""
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage

    if str(ROOT / "src") not in sys.path:
        sys.path.insert(0, str(ROOT / "src"))
    from sprigcast.store import critter_faces

    from PySide6.QtGui import QGuiApplication

    _app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 (critter_faces.tile paints)
    art = ROOT / "src" / "sprigcast" / "store" / "assets" / "critter_faces"
    names, files = {}, []
    # (Marigold) the critters, Heart Freckles and the Reactions only read on a face: critter_faces' own gallery picture
    # (its made-up person wearing the filter, ears and all); the rest are their prop, fruit or paint on their own
    worn = {"love", *(key for group, pairs in critter_faces.GALLERY if group in ("Critters", "Reactions") for key, _ in pairs)}

    def webp(image) -> bytes:
        image = image.scaled(96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "WEBP", 82)
        return bytes(buffer.data())

    for group, pairs in critter_faces.GALLERY:
        for key, label in pairs:
            names[key] = [label, group]
            if key in worn:
                try:
                    image = critter_faces.tile(key)
                except Exception:  # noqa: BLE001 (falls back to the files below)
                    image = QImage()
                if not image.isNull():
                    files.append((f"{key}.webp", webp(image)))
                    continue
            for name in (f"prop-{key}.webp", f"fruit-{key}+00+00.webp", f"stand-in-{key}.webp", f"stand-in-on-{key}.webp",
                         f"paint-{key}.webp"):
                image = QImage(str(art / name))
                if image.isNull():
                    continue
                files.append((f"{key}.webp", webp(image)))
                break  # none: the page shows a plain face icon
    return json.dumps(names, separators=(",", ":"), ensure_ascii=False).encode(), files


def journal(rows: list) -> bytes:
    """The Field Journal's pages for the Dex (journal.json, read the first time a critter is opened): each critter's
    entry, types, what it is strong against and weak to, facts, base stats and the moves it learns, with the types
    and moves they name. Strengths are worked out here by SprigCast's own critter_types, so the page never differs."""
    sys.path.insert(0, str(ROOT / "src"))
    from sprigcast import critter_types as ct  # noqa: PLC0415 (only pack.py needs it, after the path is set)

    read = lambda name: json.loads((CRITTERS / name).read_text("utf-8"))  # noqa: E731
    battle, facts = read("battle.json")["critters"], read("facts.json")
    used, critters = set(), {}
    for row in rows:
        num, kind = str(int(row[0])), str(row[3])
        fight, fact = battle.get(num) or {}, facts.get(num) or {}
        learns = [[int(level), str(name)] for level, name in fight.get("moves", ())]
        used.update(name for _level, name in learns)
        critters[num] = {"t": list(ct.types_of(kind)), "stage": str(row[4]), "entry": str(row[5]),
                         "strong": list(ct.strong_against(kind)), "weak": list(ct.weak_to(kind)),
                         "even": list(ct.neutral_to(kind)), "stats": [int(v) for v in fight.get("stats", ())],
                         "moves": learns,
                         "facts": [fact[k] for k in ("kind", "height_cm", "weight_kg", "home", "snack")] if fact else []}
    moves = {m["name"]: [m["type"], m["kind"], int(m.get("power") or 0), m["about"]]
             for m in read("moves.json")["moves"] if m["name"] in used}
    types = {name: [ct.COLORS[name], ct.ABOUT[name]] for name in ct.TYPES}
    why = {f"{kind}>{other}": text for (kind, other), text in ct.REASONS.items()}
    return json.dumps({"types": types, "why": why, "moves": moves, "critters": critters}, separators=(",", ":"),
                      ensure_ascii=False).encode()


def pack(out: Path) -> Path:
    if str(HERE / "tools") not in sys.path:
        sys.path.insert(0, str(HERE / "tools"))
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = json.loads((CRITTERS / "village.json").read_text("utf-8"))
    village = [{"num": int(r[0]), "name": str(r[1]), "rarity": str(r[2])} for r in rows]
    # The critter pictures first: their helpers are forked, and a fork after the throwables' sound and picture
    # parts have started their own threads can hang for good.
    with ProcessPoolExecutor() as pool:
        critters = list(pool.map(pictures, [critter["name"].lower() for critter in village]))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ("panel.html", "component.html", "mobile.html", "video_overlay.html", "config.html", "app.js", "config.js", "style.css"):
            z.write(HERE / "frontend" / name, name)
        z.writestr("village.json", json.dumps(village, separators=(",", ":")))
        if (CRITTERS / "battle.json").exists():  # the Field Journal's pages and the seven type badges
            z.writestr("journal.json", journal(rows))
            for badge in sorted((CRITTERS / "types").glob("*.svg")):
                z.write(badge, f"types/{badge.name}")
        fish_rows, fish_facts, fish_pictures = fish()
        z.writestr("fish.json", fish_rows)
        z.writestr("fish-facts.json", fish_facts)
        for name, data in fish_pictures:
            z.writestr(f"fish/{name}", data)
        voice_names, voice_pictures = voices()
        z.writestr("voices.json", voice_names)
        for name, data in voice_pictures:
            z.writestr(f"voices/{name}", data)
        face_names, face_pictures = faces()
        z.writestr("faces.json", face_names)
        for name, data in face_pictures:
            z.writestr(f"faces/{name}", data)
        import pond_tiles  # (beside this file) the Pond Cast page's pictures: the cast, each bait, each pond change

        for name, data in pond_tiles.tiles(ROOT):
            z.writestr(f"pond/{name}", data)
        from sprigcast import pond_game  # the bait shop's names and what each bait does (the prices come live)

        z.writestr("bait.json", json.dumps({bait: [row[0], pond_game.BAIT_SAYS.get(bait, "")] for bait, row in pond_game.BAIT.items()},
                                           separators=(",", ":"), ensure_ascii=False))
        for name, data in throwables():
            z.writestr(f"throws/{name}", data)
        for name, data in baskets():  # the Basket shop's pictures
            z.writestr(f"baskets/{name}", data)
        templates = ROOT / "src" / "sprigcast" / "store" / "assets" / "critter_memes" / "templates"
        for row in json.loads((templates / "templates.json").read_text("utf-8")).get("templates") or []:
            z.write(templates / row["file"], f"templates/{row['id']}.webp")  # Critter Memes' free templates (CC0)
            if row.get("moves"):  # a film clip, only loaded once it's picked
                z.write(templates / row["moves"], f"templates/{row['id']}-alive.webp")
        for font in ("Nunito-Regular.ttf", "Nunito-SemiBold.ttf", "Nunito-Bold.ttf", "Nunito-ExtraBold.ttf", "Nunito-Black.ttf",
                     "Nunito-OFL.txt"):  # SprigCast's font, in the weights style.css uses
            z.write(ROOT / "src" / "sprigcast" / "data" / "fonts" / font, f"fonts/{font}")
        for files in critters:
            for name, data in files:
                z.writestr(f"critters/{name}", data)
    return out


if __name__ == "__main__":
    done = pack(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "dist" / "sprigcast-extension.zip")
    print(f"{done} ({done.stat().st_size // 1024} KB)")
