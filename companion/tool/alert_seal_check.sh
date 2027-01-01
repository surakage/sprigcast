#!/bin/sh
# Opens notes sealed by the PC (src/sprigcast/control/anywhere.py seal_alert) with the phone's AlertSeal.java, and
# checks a changed byte is refused. Run from the repository's top folder: sh companion/tool/alert_seal_check.sh
set -e
out=$(mktemp -d)
src=companion/android/app/src/main/java/com/slothbloom/sprigcast_companion/AlertSeal.java
cat > "$out/Check.java" <<'JAVA'
import com.slothbloom.sprigcast_companion.AlertSeal;
public class Check {
  public static void main(String[] a) {
    byte[] key = AlertSeal.key(AlertSeal.bytes(a[0]));
    String opened = AlertSeal.open(a[1], key);
    if (opened == null || !opened.equals(a[2])) throw new AssertionError("not opened: " + opened);
    char c = a[1].charAt(20);
    if (AlertSeal.open(a[1].substring(0, 20) + (c == 'A' ? 'B' : 'A') + a[1].substring(21), key) != null)
      throw new AssertionError("a changed note opened");
    if (AlertSeal.open(a[1], AlertSeal.key(new byte[32])) != null) throw new AssertionError("another key opened it");
  }
}
JAVA
javac -d "$out" "$src" "$out/Check.java"
for d in '{}' '{"name":"Twitch","places":["YouTube","Kick"]}' '{"what":"request","name":"Ana","text":"una canción muy larga por favor, gracias, una canción muy larga por favor, gracias, una canción muy larga"}'; do
  PYTHONPATH=src python3 - "$d" > "$out/case" <<'PY'
import base64, json, os, sys
from sprigcast.control.anywhere import seal_alert
s = os.urandom(32)
print(base64.urlsafe_b64encode(s).decode().rstrip("="))
print(seal_alert(s, "needs", json.loads(sys.argv[1]), 1767000000))
print(json.dumps({"k": "needs", "d": json.loads(sys.argv[1]), "at": 1767000000}, separators=(",", ":")))
PY
  java -cp "$out" Check "$(sed -n 1p "$out/case")" "$(sed -n 2p "$out/case")" "$(sed -n 3p "$out/case")"
done
rm -rf "$out"
echo "alert seal: PC notes open on the phone"
