"""(Maple, Mac build 21) Optimize's Graphics line said "Couldn't tell" on a Mac: the card lookup was Windows only."""
import sys

from sprigcast.app import doctor, lowend
from sprigcast.render import compositor


def test_a_mac_names_what_draws_and_its_other_chip(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(compositor, "RENDERER", "AMD Radeon Pro 555X OpenGL Engine")
    ioreg = ('+-o AMDRadeonX4000_AMDBaffinGraphicsAccelerator\n  "Device Utilization %" = 12\n'
             '+-o IntelAccelerator\n  "Device Utilization %" = 0\n')
    monkeypatch.setattr(doctor, "_mac_cards_from_engine", lambda: ioreg)
    assert lowend.gpu_names_shown() == ("AMD Radeon Pro 555X", "Intel graphics")


def test_linux_names_what_draws_but_not_the_cpu(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(compositor, "RENDERER", "Mesa Intel(R) UHD Graphics 630 (CFL GT2)")
    assert lowend.gpu_names_shown() == ("Intel(R) UHD Graphics 630 (CFL GT2)",)
    monkeypatch.setattr(compositor, "RENDERER", "llvmpipe (LLVM 15.0.7, 256 bits)")
    assert lowend.gpu_names_shown() == ()
