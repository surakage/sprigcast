"""Settings > Hotkeys: the Effects card holds only effects with a key, and each plugin has a card (HOTKEYS2-SPEC)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QKeySequence  # noqa: E402

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig  # noqa: E402

SPIN = "plugin:roll:play/cam"
CURTAIN = "plugin:hide:blackout:play/cam"


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def effects(qapp):
    from sprigcast import effects, plugin_hooks

    before = list(plugin_hooks._HOTKEYS)
    assert not effects.load_all()
    yield
    plugin_hooks._HOTKEYS[:] = before


def garden(**hotkeys):
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    col.sources = [SourceConfig(id="cam", name="Facecam", kind="camera"), SourceConfig(id="game", name="Game", kind="game_capture"),
                   SourceConfig(id="put", name="Corner", kind="scene", settings={"scene": "corner"})]
    col.scenes = [Scene(id="play", name="Live Gameplay", canvas="horizontal",
                        items=[SceneItem(source="cam"), SceneItem(source="game"), SceneItem(source="put")]),
                  Scene(id="chat", name="Just Chatting", canvas="horizontal", items=[SceneItem(source="cam")]),
                  Scene(id="corner", name="Corner", canvas="horizontal", kind="part", items=[SceneItem(source="game")])]
    col.hotkeys = dict(hotkeys)
    return col


def page(col):
    from sprigcast.app.hotkeys_dialog import HotkeysPage

    return HotkeysPage(col)


def lines(made):
    return [(r.label.text(), r.sub.text()) for r in made.cards["Effects"].rows if not r.isHidden()]


def test_only_effects_with_a_key_are_listed_and_keys_are_kept(effects):
    col = garden(**{SPIN: "Ctrl+1", "plugin:freeze:sprig:corner": "Ctrl+2"})
    made = page(col)
    assert lines(made) == [("Corner", "Freeze · Every Bloom"), ("Facecam", "Spin · Live Gameplay")]
    assert made.cards["Effects"].say.text() == "2 Keys" and made.count.text() == "2 Keys Set"
    assert made.result_hotkeys() == col.hotkeys and made.problem() is None
    made.show_kind("plugins")
    assert made.cards["Effects"].isHidden()
    made.show_kind("blooms")
    assert not made.cards["Effects"].isHidden()


def test_every_effect_action_is_understood(effects):
    from sprigcast import plugin_hooks
    from sprigcast.app import effect_keys

    col = garden()
    actions = plugin_hooks.hotkey_actions(col)
    found, others = effect_keys.read(col, actions)
    assert {e.action for e in found} >= {SPIN, CURTAIN, "plugin:hang:item:chat/cam:sideways", "plugin:roll:corner"}
    mine = {a for a, _ in actions if effect_keys.split(a)}
    assert {e.action for e in found} == mine and not {a for a, _ in others} & mine
    offered = effect_keys.by_sprig(found)
    assert list(offered["Corner"]) == ["Every Bloom"] and "blackout" not in offered["Corner"]["Every Bloom"]
    assert list(offered["Facecam"]) == ["Live Gameplay", "Just Chatting"]
    assert list(offered["Game"]) == ["Live Gameplay", "Inside Corner"]
    assert sum(len(w) for wheres in offered.values() for w in wheres.values()) == len(found)  # none lost


def test_a_search_finds_effects_without_a_key(effects):
    made = page(garden())
    assert lines(made) == [] and made.cards["Effects"].say.text() == "No Keys Yet"
    made.search.setText("facecam curtain")
    assert lines(made) == [("Facecam", "Curtain · Live Gameplay"), ("Facecam", "Curtain · Just Chatting")]
    made.edits[CURTAIN].setKeySequence(QKeySequence("Ctrl+3"))
    made.search.setText("")
    assert lines(made) == [("Facecam", "Curtain · Live Gameplay")]  # it has a key now, so it stays
    assert made.result_hotkeys() == {CURTAIN: "Ctrl+3"}
    row = next(r for r in made.cards["Effects"].rows if r.action == CURTAIN)
    row.edits[CURTAIN].clear()
    assert lines(made) and made.result_hotkeys() == {}
    made.saved()
    assert lines(made) == []
    made.set_effect(made.effects[SPIN], QKeySequence("Ctrl+4"))
    assert lines(made) == [("Facecam", "Spin · Live Gameplay")]
    next(r for r in made.cards["Effects"].rows if r.action == SPIN).trash.click()
    assert lines(made) == [] and made.result_hotkeys() == {}


def test_the_add_pop_up_offers_what_that_sprig_can_do_there(effects):
    from sprigcast.app.add_effect_key import AddEffectKey

    made = page(garden())
    pop = AddEffectKey(list(made.effects.values()), {SPIN: QKeySequence("Ctrl+9")})
    pop.sprig.setCurrentText("Corner")
    shown = [t.what for t in pop.tiles.values() if not t.isHidden()]
    assert pop.where.currentText() == "Every Bloom" and shown == ["spin", "freeze", "sideways", "upside_down"]
    assert not pop.ok.isEnabled()
    pop.box.setKeySequence(QKeySequence("Ctrl+5"))
    assert pop.ok.isEnabled()
    pop.sprig.setCurrentText("Facecam")
    assert pop.where.currentText() == "Live Gameplay" and pop.box.keySequence().toString() == "Ctrl+9"  # its own key
    pop.tiles["blackout"].click()
    assert not pop.ok.isEnabled()  # (Spin's key isn't Curtain's)
    pop.box.setKeySequence(QKeySequence("Ctrl+5"))
    effect, key = pop.answer()
    assert effect.action == CURTAIN and key.toString() == "Ctrl+5"


def test_each_plugin_has_a_card_without_its_name_on_the_lines(qapp, monkeypatch):
    from sprigcast import plugin_hooks

    def deaths(_col):
        return [("death:add", "Death Count: +1"), ("death:show", "Death Count: show")]

    def replays(_col):
        return [("replay:a", "Instant Replay: Cam"), ("replay-save:a", "Save This Replay: Cam")]

    deaths.plugin, replays.plugin = "death_count", "instant_replay"
    monkeypatch.setattr(plugin_hooks, "_HOTKEYS", [(replays, None), (deaths, None)])
    col = garden(**{"plugin:death:add": "F6"})
    made = page(col)
    made.show_kind("plugins")
    shown = [c for c in made.cards.values() if not c.isHidden()]
    assert [c.title() for c in shown] == ["Death Count", "Instant Replay"]
    assert [[r.label.text() for r in c.rows] for c in shown] == [["+1", "Show"], ["Play: Cam", "Save This Replay: Cam"]]
    assert made.result_hotkeys() == {"plugin:death:add": "F6"}
    made.search.setText("death show")
    assert [r.label.text() for r in made.rows if not r.isHidden()] == ["Show"]


def test_a_long_key_stays_clear_of_its_cross_and_the_effect_stays_on_one_line(qapp):
    """(Dew, build 15) "Ctrl + Alt + Shift + F8" was cut under its ×, and "Flip Sideways · Every Bloom" wrapped into
    the row below."""
    from PySide6.QtWidgets import QWidget, QVBoxLayout

    from sprigcast.app.effect_keys import Effect
    from sprigcast.app.hotkeys_dialog import EffectRow

    effect = Effect(action="plugin:flip:sideways/cam", what="sideways", name="My Very Long Camera Name", kind="video",
                    where="Every Bloom", order=(0,))
    row = EffectRow(effect, "Ctrl+Alt+Shift+F8")
    box = row.edits[effect.action]
    words = box.text()
    assert box.width() >= box.fontMetrics().horizontalAdvance(words) + 30 + 44  # centred, 22 px clear each side
    holder = QWidget()
    QVBoxLayout(holder).addWidget(row)
    holder.resize(330, 60)
    holder.show()
    qapp.processEvents()
    assert not row.sub.wordWrap()
    assert row.sub.text().endswith("…") or row.sub.fontMetrics().horizontalAdvance(row.sub.text()) <= row.sub.width()
    assert row.sub.toolTip() == effect.line
    holder.close()
