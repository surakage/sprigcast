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


def test_firewall_off_says_nothing_user_2026_12_22():
    # "my firewall is completely off and still" it said Windows Firewall kept phones out
    def said(rules, category, walls):
        return json.dumps({"rules": rules, "profiles": [{"NetworkCategory": category}], "walls": walls})

    off = [{"Name": "Domain", "Enabled": 0}, {"Name": "Private", "Enabled": 0}, {"Name": "Public", "Enabled": 0}]
    v = firewall.parse(said([], 0, off))  # Public network, no rule at all, firewall off
    assert v.off and not v.trouble
    block = [{"DisplayName": "SprigCast", "Action": 4, "Direction": 1, "Profile": 0}]
    assert not firewall.parse(said(block, 1, off)).trouble  # off: even a Block keeps nobody out
    # off only for Private, on for Public: on a Public network it still counts
    some = [{"Name": "Private", "Enabled": "False"}, {"Name": "Public", "Enabled": "True"}]
    assert firewall.parse(said([], 0, some)).trouble and not firewall.parse(said([], 1, some)).trouble
    # on, but letting inbound in by default: only a Block keeps phones out
    open_ = [{"Name": "Private", "Enabled": 1, "DefaultInboundAction": 2}]
    assert not firewall.parse(said([], 1, open_)).trouble and firewall.parse(said(block, 1, open_)).trouble
    # on with the usual default (NotConfigured means Block): as before
    usual = [{"Name": "Private", "Enabled": 1, "DefaultInboundAction": 0}]
    assert firewall.parse(said([], 1, usual)).trouble
    assert "Get-NetFirewallProfile -PolicyStore ActiveStore" in firewall.look_script("x.exe")


def test_the_fix_touches_only_sprigcasts_program_and_ports():
    script = firewall.allow_script("C:\\Program Files\\SprigCast\\python\\pythonw.exe", [8443, 4455, 8443])
    assert "-Program 'C:\\Program Files\\SprigCast\\python\\pythonw.exe'" in script
    assert "-LocalPort 4455,8443" in script and "-Protocol UDP -LocalPort 5353" in script
    assert "-Profile Private,Domain" in script and "Public" not in script
    assert "O''Brien" in firewall.allow_script("C:\\Users\\O'Brien\\SprigCast.exe", [1])  # quoted safely


def test_not_on_a_mac_or_linux(monkeypatch):
    monkeypatch.setattr(firewall.sys, "platform", "linux")
    assert firewall.look() is None and firewall.allow([1]) is False
