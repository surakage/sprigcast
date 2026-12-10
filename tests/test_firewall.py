"""app/firewall.py: whether Windows Firewall keeps phones out, read from PowerShell's answer, and the fix."""
import json

from sprigcast.app import firewall


def _said(rules, *categories):
    return json.dumps({"rules": rules, "profiles": [{"NetworkCategory": c} for c in categories]})


def test_a_cancelled_allow_box_leaves_a_block_that_keeps_phones_out():
    v = firewall.parse(_said([{"DisplayName": "python.exe", "Action": 4, "Direction": 1, "Profile": 0},
                              {"DisplayName": "python.exe", "Action": 2, "Direction": 1, "Profile": 0}], 1))
    assert v.blocked and not v.public and v.trouble  # a block beats every allow
    assert firewall.parse(_said([], 1)).trouble  # no rule at all: Windows keeps inbound out


def test_a_block_only_on_public_networks_doesnt_matter_at_home():
    rules = [{"DisplayName": "SprigCast", "Action": 2, "Direction": 1, "Profile": 2},
             {"DisplayName": "SprigCast", "Action": 4, "Direction": 1, "Profile": 4}]
    assert not firewall.parse(_said(rules, 1)).trouble  # Private network: allowed there
    assert firewall.parse(_said(rules, 0)).trouble  # the same PC on a Public network


def test_names_instead_of_numbers_and_one_rule_alone():
    one = {"DisplayName": "x", "Action": "Block", "Direction": "Inbound", "Profile": "Private, Public"}
    text = json.dumps({"rules": one, "profiles": {"NetworkCategory": "Private"}})
    assert firewall.parse(text).blocked
    assert not firewall.parse("").trouble and not firewall.parse("not json").known  # no answer: nothing said


def test_a_public_network_needs_an_allow_that_covers_public():
    ours = [{"DisplayName": firewall.RULE_NAME, "Action": 2, "Direction": 1, "Profile": 3}]  # Domain + Private
    assert not firewall.parse(_said(ours, 1)).trouble
    v = firewall.parse(_said(ours, 0))
    assert v.public and v.trouble


def test_the_fix_touches_only_sprigcasts_program_and_ports():
    script = firewall.allow_script("C:\\Program Files\\SprigCast\\python\\pythonw.exe", [8443, 4455, 8443])
    assert "-Program 'C:\\Program Files\\SprigCast\\python\\pythonw.exe'" in script
    assert "-LocalPort 4455,8443" in script and "-Protocol UDP -LocalPort 5353" in script
    assert "-Profile Private,Domain" in script and "Public" not in script
    assert "O''Brien" in firewall.allow_script("C:\\Users\\O'Brien\\SprigCast.exe", [1])  # quoted safely


def test_not_on_a_mac_or_linux(monkeypatch):
    monkeypatch.setattr(firewall.sys, "platform", "linux")
    assert firewall.look() is None and firewall.allow([1]) is False
