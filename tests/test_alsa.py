"""Ce qui se vérifie sans carte son : choix du port et messages d'aide."""

import errno
import os

import pytest
from launchpad_bridge.alsa import AlsaBackend, PortInfo, choose_port, explain_open_error
from launchpad_bridge.midi import LaunchpadNotFound


def ports(card, card_name, *names):
    return [PortInfo(card, 0, i, card_name, name) for i, name in enumerate(names)]


KEYBOARD = ports(0, "Keystation 49", "Keystation 49 MIDI 1")


def test_named_ports():
    # L'ordre ne compte pas quand les noms sont là.
    lpx = ports(1, "Launchpad X", "Launchpad X LPX MIDI In", "Launchpad X LPX DAW In")
    assert choose_port(KEYBOARD + lpx).address == "hw:1,0,0"
    lpx = ports(2, "Launchpad X", "LPX DAW", "LPX MIDI")
    assert choose_port(KEYBOARD + lpx).address == "hw:2,0,1"


def test_generic_names_use_the_second_port():
    lpx = ports(1, "Launchpad X", "Launchpad X MIDI 1", "Launchpad X MIDI 2")
    assert choose_port(lpx).address == "hw:1,0,1"
    assert choose_port(ports(1, "Launchpad X", "", "")).address == "hw:1,0,1"
    assert choose_port(ports(1, "Launchpad X", "Launchpad X")).address == "hw:1,0,0"


def test_other_devices_are_ignored():
    assert choose_port([]) is None
    assert choose_port(KEYBOARD) is None
    assert choose_port(ports(1, "Launchpad Mini MK3", "LPMiniMK3 DAW", "LPMiniMK3 MIDI")) is None


def test_open_errors_say_what_to_do():
    def explain(number):
        return explain_open_error("hw:1,0,1", OSError(number, os.strerror(number)))

    assert "autre programme" in explain(errno.EBUSY)
    assert "redémarrez l'app" in explain(errno.EPERM)
    assert "rebranchez" in explain(errno.EIO)


@pytest.fixture
def backend(tmp_path):
    (tmp_path / "dev").mkdir()
    (tmp_path / "sys").mkdir()
    try:
        backend = AlsaBackend(dev_snd=tmp_path / "dev", sys_sound=tmp_path / "sys")
    except OSError:
        if os.environ.get("CI"):
            pytest.fail("libasound2 doit être installée sur la CI")
        pytest.skip("alsa-lib n'est pas installée")
    # Ces tests ne doivent pas dépendre de ce qui est branché sur cette machine.
    backend.list_ports = lambda: KEYBOARD
    return backend


def test_absent_launchpad(backend):
    with pytest.raises(LaunchpadNotFound, match="câble USB") as err:
        backend.open()
    assert "Keystation 49" in str(err.value)


def test_launchpad_seen_by_linux_but_not_by_the_app(backend, tmp_path):
    usb = tmp_path / "usb"
    (usb / "interface").mkdir(parents=True)
    (usb / "product").write_text("Launchpad X\n")
    card = tmp_path / "sys/card3"
    card.mkdir()
    (card / "device").symlink_to(usb / "interface")
    with pytest.raises(LaunchpadNotFound, match="/dev/snd/controlC3 n'existe pas"):
        backend.open()
    for node in ("controlC3", "midiC3D0"):
        (tmp_path / "dev" / node).touch()
    with pytest.raises(LaunchpadNotFound, match="pas le droit d'ouvrir"):
        backend.open()


def test_real_alsa_lib_refuses_a_missing_port():
    try:
        backend = AlsaBackend(address="hw:31,0,1")
    except OSError:
        pytest.skip("alsa-lib n'est pas installée")
    assert isinstance(backend.list_ports(), list)
    with pytest.raises(LaunchpadNotFound, match="hw:31,0,1"):
        backend.open()
