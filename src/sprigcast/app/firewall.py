"""Windows Firewall and phones (user "All", 2026-12-10, phone link): see whether phones on the home network can reach
SprigCast, and let them in with one click.

The usual trouble: the first time SprigCast listened, Windows asked "Allow access?" and the box was closed or
Cancel was pressed. Windows then keeps an inbound *Block* rule for SprigCast's program, and a block beats every
allow, so the phone's page and the companion app never connect, with nothing said. The other: Windows treats this
network as Public, where apps get no inbound connections unless allowed there too.

`look` asks Windows (PowerShell's NetSecurity module, read-only, a second or two, so on a worker). `allow` runs one
elevated PowerShell (Windows asks first): it removes the inbound Block rules for SprigCast's program only, then adds
one Allow rule for its program on the Private and Domain networks (TCP: the phone page and the Control API; UDP 5353:
the PC answering phones that look for it by name). Nothing else on the PC changes. Not on a Mac or Linux.

The firewall itself counts too (user 2026-12-22: "my firewall is completely off and still" it said Windows Firewall
kept phones out): with it off for this network, or set to let inbound in by default, rules don't keep anyone out, so
nothing is said. Then a phone that can't connect has another reason (a different Wi-Fi, a guest network, a VPN).
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
from dataclasses import dataclass

log = logging.getLogger(__name__)

RULE_NAME = "SprigCast (phones on your home network)"
BLOCK, ALLOW = 4, 2  # NetSecurity's Action numbers (ConvertTo-Json writes enums as numbers in Windows PowerShell)
INBOUND = 1
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class Verdict:
    blocked: bool = False  # an inbound Block rule names SprigCast's program
    public: bool = False  # the network this PC is on is Public: phones are kept out unless allowed there
    allowed: bool = False  # an Allow rule for SprigCast's program covers this network
    known: bool = True  # Windows answered (False: nothing is said)
    off: bool = False  # the firewall is off for this network: no rule keeps anyone out
    open: bool = False  # it lets inbound in unless a rule says no (DefaultInboundAction Allow)

    @property
    def trouble(self) -> bool:
        """Phones are kept out: a Block covers this network, or no Allow does (Windows' default for inbound)."""
        return self.known and not self.off and (self.blocked or not (self.allowed or self.open))


def _quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def look_script(program: str) -> str:
    return (
        "$ErrorActionPreference='SilentlyContinue';"
        f"$r=@(Get-NetFirewallApplicationFilter -Program {_quote(program)} | Get-NetFirewallRule |"
        " Where-Object { $_.Enabled -eq 1 -or $_.Enabled -eq 'True' } |"
        " Select-Object DisplayName,Action,Direction,Profile);"
        "$p=@(Get-NetConnectionProfile | Select-Object NetworkCategory);"
        "$w=@(Get-NetFirewallProfile -PolicyStore ActiveStore | Select-Object Name,Enabled,DefaultInboundAction);"
        "ConvertTo-Json -Compress -Depth 3 @{rules=$r;profiles=$p;walls=$w}")


def parse(text: str) -> Verdict:
    """What look_script printed -> Verdict. Enums arrive as numbers or names, depending on the PowerShell."""
    try:
        data = json.loads(text or "")
    except ValueError:
        return Verdict(known=False)
    if not isinstance(data, dict):
        return Verdict(known=False)
    rules = data.get("rules") or []
    rules = rules if isinstance(rules, list) else [rules]
    profiles = data.get("profiles") or []
    profiles = profiles if isinstance(profiles, list) else [profiles]

    def num(value, names: dict) -> int:
        return names.get(str(value), value) if not isinstance(value, int) else value

    # NetworkCategory: 0 Public, 1 Private, 2 DomainAuthenticated -> the rule Profile bit it falls under
    here = {num(p.get("NetworkCategory"), {"Public": 0, "Private": 1, "DomainAuthenticated": 2}) for p in profiles}
    bits = {0: 4, 1: 2, 2: 1}
    here_bits = {bits[c] for c in here if c in bits} or {4}  # unknown: judge as Public (the strictest)
    verdict = Verdict(public=0 in here)
    # the firewall's own state for these networks (ActiveStore: what's in force, Group Policy included); left out by
    # an older look or a Windows that didn't say: judged by the rules alone, as before
    walls = data.get("walls") or []
    walls = walls if isinstance(walls, list) else [walls]
    names = {"Domain": 1, "Private": 2, "Public": 4}
    state = {names.get(str(w.get("Name"))): w for w in walls if isinstance(w, dict) and str(w.get("Name")) in names}
    if here_bits <= state.keys():
        def is_off(w) -> bool:  # GpoBoolean: False 0, True 1 (NotConfigured 2 is on)
            return num(w.get("Enabled"), {"False": 0, "True": 1, "NotConfigured": 2}) == 0
        verdict.off = all(is_off(state[b]) for b in here_bits)
        verdict.open = all(num(state[b].get("DefaultInboundAction"), {"Allow": ALLOW, "Block": BLOCK,
                                                                         "NotConfigured": 0}) == ALLOW
                           for b in here_bits)
    for rule in rules:
        action = num(rule.get("Action"), {"Block": BLOCK, "Allow": ALLOW})
        direction = num(rule.get("Direction"), {"Inbound": INBOUND, "Outbound": 2})
        if direction != INBOUND:
            continue
        profile = num(rule.get("Profile"), {"Any": 0, "Domain": 1, "Private": 2, "Public": 4})
        if not isinstance(profile, int):  # "Private, Public" from a newer PowerShell
            names = {"Domain": 1, "Private": 2, "Public": 4}
            profile = sum(names.get(part.strip(), 0) for part in str(profile).split(","))
        applies = profile == 0 or any(profile & bit for bit in here_bits)
        if action == BLOCK and applies:  # (Windows keeps a Block for the networks you didn't tick)
            verdict.blocked = True
        elif action == ALLOW and applies:
            verdict.allowed = True
    return verdict


def look(program: str | None = None) -> Verdict | None:
    """Ask Windows (on a worker: a second or two). None off Windows or when PowerShell can't tell."""
    if sys.platform != "win32":
        return None
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                               look_script(program or sys.executable)],
                              capture_output=True, timeout=20, creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        log.info("firewall: couldn't ask Windows: %s", exc)
        return None
    verdict = parse(done.stdout.decode("utf-8", errors="replace").strip())
    log.info("firewall: SprigCast %s; network %s%s", "blocked for phones" if verdict.blocked else "not blocked",
             "Public" if verdict.public else "Private or Domain",
             "; firewall off" if verdict.off else "; lets inbound in" if verdict.open else "")
    return verdict


def allow_script(program: str, ports) -> str:
    tcp = ",".join(str(int(p)) for p in sorted(set(ports)) if p)
    prog = _quote(program)
    return (
        "$ErrorActionPreference='SilentlyContinue';"
        f"Get-NetFirewallApplicationFilter -Program {prog} | Get-NetFirewallRule |"
        " Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Block' } | Remove-NetFirewallRule;"
        f"Get-NetFirewallRule -DisplayName {_quote(RULE_NAME)} | Remove-NetFirewallRule;"
        f"New-NetFirewallRule -DisplayName {_quote(RULE_NAME)} -Direction Inbound -Action Allow -Program {prog}"
        f" -Profile Private,Domain -Protocol TCP -LocalPort {tcp} | Out-Null;"
        f"New-NetFirewallRule -DisplayName {_quote(RULE_NAME)} -Direction Inbound -Action Allow -Program {prog}"
        " -Profile Private,Domain -Protocol UDP -LocalPort 5353 | Out-Null")


def allow(ports, program: str | None = None) -> bool:
    """Let phones in (Windows asks for administrator first). True if it started."""
    if sys.platform != "win32":
        return False
    import base64
    import ctypes

    script = allow_script(program or sys.executable, ports)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")  # no quoting trouble in the arguments
    shell = ctypes.windll.shell32  # type: ignore[attr-defined]
    started = shell.ShellExecuteW(None, "runas", "powershell.exe",
                                  f"-NoProfile -NonInteractive -WindowStyle Hidden -EncodedCommand {encoded}", None, 0)
    log.info("firewall: asked Windows to let phones in (%s)", "started" if started > 32 else "declined")
    return started > 32
