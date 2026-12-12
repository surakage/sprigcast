"""One-off: the Punishments Looks list on Windows (headings missing on the user's PC, build 9)."""
import os, sys, time
import keyring; keyring.get_password = lambda *a: None
from PySide6.QtCore import QCoreApplication, QSettings, Qt
from PySide6.QtWidgets import QApplication
QCoreApplication.setOrganizationName("DiagLooks"); app = QApplication([])
QSettings().clear(); QSettings().setValue("general/theme", "slothbloom")
from sprigcast.app import theme; theme.apply_theme(app)
from sprigcast.store import punishments as mod
from sprigcast.app.settings_dialog import SettingsDialog
from types import SimpleNamespace as N
os.makedirs("diag", exist_ok=True)
cls = mod.PunishmentsSource
d = SettingsDialog(cls.label, dict(cls.defaults), dict(cls.defaults), None, cls=cls, collection=N(scenes=[], sources=[]))
d.show()
def pump(n):
    for _ in range(n): app.processEvents(); time.sleep(0.02)
pump(60)
[d._pick_tab(i) for i in range(d.tabs.count()) if d.tabs.tabText(i) == "Style"]
pump(30)
p = d.extras.picker
m = p.model()
print("platform", app.platformName(), "style", app.style().name())
for i in range(p.count()):
    it = m.item(i)
    print(i, repr(p.itemText(i)), int(it.flags().value) if hasattr(it.flags(), "value") else int(it.flags()))
p.showPopup(); pump(30)
v = p.view()
print("rows", [(i, v.visualRect(m.index(i, 0)).height(), v.isRowHidden(i)) for i in range(p.count())])
img = v.window().grab().toImage()
# a heading row: is anything drawn there? count light pixels per row band
for i in range(min(8, p.count())):
    r = v.visualRect(m.index(i, 0)); lit = 0
    for y in range(max(0, r.top()), min(img.height(), r.bottom())):
        for x in range(0, img.width(), 2):
            if img.pixelColor(x, y).lightness() > 120: lit += 1
    print("row", i, repr(p.itemText(i)), r.top(), r.height(), "lit", lit, flush=True)
print("view font", v.font().family(), "item font", m.item(0).font().family(), m.item(0).font().pixelSize(), flush=True)
print("fg", m.item(0).foreground().color().name(), flush=True)
d.grab().save("diag/dialog.png")
os._exit(0)
