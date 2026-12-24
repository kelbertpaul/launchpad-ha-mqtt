"""Les visuels, joués à travers le vrai pont vers un faux Launchpad."""

import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

FOLDER = Path(__file__).parents[1] / "launchpad_x_visuels"
STATE, SET = "launchpad_x/visual/state", "launchpad_x/visual/set"


@pytest.fixture
def visuels(broker, bridge, ha, tmp_path):
    if not (FOLDER / "node_modules").exists() or shutil.which("node") is None:
        if os.environ.get("CI"):
            pytest.fail("Node et les dépendances des visuels doivent être installés sur la CI")
        pytest.skip("Node ou les dépendances des visuels ne sont pas installés")
    processes = []

    def _start() -> subprocess.Popen:
        env = os.environ | {
            "MQTT_HOST": "127.0.0.1",
            "MQTT_PORT": str(broker.port),
            "DATA_DIR": str(tmp_path / "visuels"),
        }
        processes.append(subprocess.Popen(["node", str(FOLDER / "app.mjs")], env=env))
        ha.wait("launchpad_x/visual/status", "online")
        return processes[-1]

    yield _start
    for process in processes:
        if process.poll() is None:
            process.kill()
            process.wait()


def moving(device) -> bool:
    before = dict(device.leds)
    time.sleep(0.4)
    return device.leds != before


def all_leds(device, color):
    return lambda: set(device.leds.values()) == {color}


def test_every_visual_can_be_chosen(visuels, ha, device):
    visuels()
    config = json.loads(ha.wait("homeassistant/select/launchpad_x/visual/config"))
    assert config["device"]["identifiers"] == ["launchpad_x"]
    assert config["options"][0] == "Aucun" and len(config["options"]) == 20
    ha.wait(STATE, "Aucun")
    for name in config["options"][1:]:
        ha.send(SET, "Aucun")
        device.wait_until(lambda: not device.lit())
        ha.send(SET, name)
        ha.wait(STATE, name)
        device.wait_until(lambda: len(device.lit()) >= 5)
    ha.send(SET, "Visuel qui n'existe pas")
    time.sleep(0.2)
    assert ha.last[STATE] == name


def test_choosing_a_visual_turns_the_launchpad_on(visuels, ha, device):
    visuels()
    ha.send("launchpad_x/light/set", {"state": "OFF", "brightness": 100})
    ha.wait("launchpad_x/light/state", {"state": "OFF", "brightness": 100})
    ha.send(SET, "Océan")
    device.wait_until(lambda: len(device.lit()) > 20)
    ha.wait("launchpad_x/light/state", {"state": "ON", "brightness": 100})
    assert moving(device)
    ha.send("launchpad_x/light/set", {"state": "OFF"})  # éteindre masque, sans arrêter
    device.wait_until(lambda: not device.lit())
    time.sleep(0.3)
    assert not device.lit() and ha.last[STATE] == "Océan"


@pytest.mark.parametrize(
    ("topic", "payload", "color"),
    [
        ("light/set", {"state": "ON", "color": {"r": 0, "g": 0, "b": 255}}, (0, 0, 127)),
        ("clear", "", (0, 0, 0)),
        ("visual/set", "Aucun", (0, 0, 0)),
    ],
)
def test_what_stops_a_visual(visuels, ha, device, topic, payload, color):
    visuels()
    ha.send(SET, "Lampe à lave")
    device.wait_until(lambda: len(device.lit()) == 81)
    ha.send("launchpad_x/light/set", {"state": "ON", "brightness": 200})  # sans couleur : continue
    assert moving(device) and ha.last[STATE] == "Lampe à lave"
    ha.send(f"launchpad_x/{topic}", payload)
    ha.wait(STATE, "Aucun")
    device.wait_until(all_leds(device, color))
    assert not moving(device)


def test_a_still_visual_sends_nothing_then_comes_back(visuels, ha, device):
    visuels()
    ha.send(SET, "Heure complète")
    device.wait_until(lambda: len(device.lit()) > 10)
    time.sleep(0.5)  # une douzaine d'images identiques, ou deux si la minute change
    assert 1 <= ha.count("launchpad_x/frame/set") <= 2
    device.unplug()
    ha.wait("launchpad_x/connected", "OFF")
    device.plug()
    ha.wait("launchpad_x/connected", "ON")
    device.wait_until(lambda: len(device.lit()) > 10)


def test_vividness(visuels, ha, device):
    def orange():  # les heures : [1, .38, .02] dans le fichier
        return {color[1] for color in device.leds.values() if color[0] == 127}

    topic = "launchpad_x/visual/vividness"
    process = visuels()
    ha.wait(f"{topic}/state", "60")
    ha.send(SET, "Heure complète")
    device.wait_until(lambda: orange() == {24})
    ha.send(f"{topic}/set", "0")  # couleurs d'origine, même sur une image fixe
    device.wait_until(lambda: orange() == {48})
    ha.send(f"{topic}/set", "100")
    device.wait_until(lambda: orange() == {15})
    for invalid in ("101", "-1", "beaucoup", ""):
        ha.send(f"{topic}/set", invalid)
    ha.send(f"{topic}/set", "35")
    ha.wait(f"{topic}/state", "35")
    values = [payload for t, payload in ha.messages if t == f"{topic}/state"]
    assert values == ["60", "0", "100", "35"]
    process.send_signal(signal.SIGTERM)
    assert process.wait(5) == 0
    visuels()
    device.wait_until(lambda: orange() and 24 < min(orange()) < 48)


def test_restart_resumes_the_visual(visuels, ha, device):
    process = visuels()
    ha.send(SET, "Chat")
    device.wait_until(lambda: len(device.lit()) == 52)
    process.send_signal(signal.SIGTERM)
    assert process.wait(5) == 0
    ha.wait("launchpad_x/visual/status", "offline")
    device.wait_until(lambda: not device.lit())
    ha.send(SET, "Cœur", retain=True)  # retenue : à ignorer
    visuels()
    ha.wait(STATE, "Chat")
    device.wait_until(lambda: len(device.lit()) == 52)
