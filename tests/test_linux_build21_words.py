"""Lichen, Ubuntu build 21: Stream Doctor named Ubuntu's own desktop as an app to close, Optimize showed the
processor as "x86_64", and the Update window showed Windows' install steps."""

import sys

import pytest

from sprigcast.app import busy_pc, lowend


@pytest.mark.parametrize("name", ["gnome-shell", "Xwayland", "plasmashell", "kwin_wayland", "pipewire", "WindowServer",
                                  "dwm.exe", "explorer"])
def test_the_desktop_is_never_an_app_to_close(name):
    assert busy_pc.system_part(name)
    text = busy_pc.busy_message([name], 97.0, None)
    assert name not in text and "Closing them" not in text


def test_other_apps_are_still_named():
    assert "obs" in busy_pc.busy_message(["gnome-shell", "obs"], 97.0, None)


def test_the_processor_is_read_from_cpuinfo():
    intel = "processor\t: 0\nvendor_id\t: GenuineIntel\nmodel\t\t: 158\nmodel name\t: Intel(R) Core(TM) i7-8700  CPU @ 3.20GHz\n"
    assert lowend.linux_cpu_name(intel) == "Intel(R) Core(TM) i7-8700 CPU @ 3.20GHz"
    arm = "processor\t: 0\nBogoMIPS\t: 108.00\nModel\t\t: Raspberry Pi 5 Model B Rev 1.0\n"
    assert lowend.linux_cpu_name(arm) == "Raspberry Pi 5 Model B Rev 1.0"
    assert lowend.linux_cpu_name("") == ""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only")
def test_the_cpu_name_on_linux_is_not_the_machine_type():
    assert lowend.cpu_name() not in ("x86_64", "aarch64")


def test_the_update_window_leaves_out_install_steps():
    from sprigcast.app.updates import without_install_steps

    notes = ("# SprigCast tester guide\n\nThanks.\n\n## 1. Download and install\n\n1. Run SprigCast-Setup.exe.\n"
             "2. Windows protected your PC.\n\n## 2. First setup\n\nAnswer the questions.\n")
    out = without_install_steps(notes)
    assert "Setup.exe" not in out and "Windows protected" not in out
    assert "Thanks." in out and "## 2. First setup" in out and "Answer the questions." in out
    assert without_install_steps("## What's new\n\n- Faster.\n") == "## What's new\n\n- Faster.\n"


def test_the_update_window_leaves_out_lines_only_about_another_system():
    """(Lichen, build 22 on Ubuntu) "To uninstall, use Windows Settings → Apps" still showed."""
    from sprigcast.app.updates import without_install_steps

    notes = ("## 7. If something goes really wrong\n\n"
             "- If SprigCast closes unexpectedly, it offers **safe mode** on the next start.\n"
             "- To uninstall, use **Windows Settings → Apps**. Your stream keys and sign-ins are always removed. Tick "
             "**Also\n  delete my SprigCast data** to remove your settings too.\n\n"
             "Your stream keys stay in your system's own key store (Windows Credential Manager, the Mac Keychain or "
             "the Linux key store).\n\nThank you for helping!\n")
    linux = without_install_steps(notes, "linux")
    assert "Windows Settings" not in linux and "delete my SprigCast data" not in linux
    assert "safe mode" in linux and "Thank you" in linux and "Mac Keychain" in linux  # a line for every system stays
    assert "Windows Settings" in without_install_steps(notes, "windows")
    assert "Windows Settings" not in without_install_steps(notes, "mac")
