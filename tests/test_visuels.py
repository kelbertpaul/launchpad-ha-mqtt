"""Les visuels, joués à travers le vrai pont vers un faux Launchpad."""

import json
import os
import shutil
import signal
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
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

    def _start(**extra) -> subprocess.Popen:
        env = os.environ | {
            "MQTT_HOST": "127.0.0.1",
            "MQTT_PORT": str(broker.port),
            "DATA_DIR": str(tmp_path / "visuels"),
            **extra,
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
    assert config["options"][0] == "Aucun" and len(config["options"]) > 19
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


def test_background(visuels, ha, device):
    def level():  # le fond de la jauge : [.015, .035, .09] dans le fichier
        return max((b for r, g, b in device.leds.values() if r < g < b < 100), default=0)

    topic = "launchpad_x/visual"
    visuels()
    ha.wait(f"{topic}/background/state", "70")
    ha.send(f"{topic}/vividness/set", "0")
    ha.send(SET, "Heure et jauge")
    device.wait_until(lambda: 25 <= level() <= 35)
    ha.send(f"{topic}/background/set", "100")
    device.wait_until(lambda: 40 <= level() <= 60)
    ha.send(f"{topic}/background/set", "0")  # tout à 0 : la couleur d'origine
    device.wait_until(lambda: level() == 11)
    unlit = [color for color in device.leds.values() if not any(color)]
    assert unlit  # le noir reste éteint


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


@pytest.fixture
def ha_api():
    """L'API de Home Assistant, réduite à la lecture des états."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            entity = self.path.removeprefix("/api/states").strip("/")
            code, body = 200, list(server.states.values())
            if self.headers["Authorization"] != "Bearer jeton":
                code, body = 401, {}
            elif entity:
                code, body = (200, server.states[entity]) if entity in server.states else (404, {})
            self.send_response(code)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.states = {}

    def put(entity, state, **attributes):
        value = {"entity_id": entity, "state": state, "attributes": attributes}
        server.states[entity] = value

    server.put = put
    server.env = {"HA_URL": f"http://127.0.0.1:{server.server_port}/", "HA_TOKEN": "jeton"}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def show_weather(ha, device):
    ha.send(SET, "Aucun")
    device.wait_until(lambda: not device.lit())
    ha.send(SET, "Météo")
    device.wait_until(lambda: len(device.lit()) >= 5)


def wait_thermometer(device, count: int) -> None:
    """Le visuel garde l'ancienne météo le temps de recevoir la nouvelle."""
    expected = [y > 8 - count for y in range(1, 9)]  # rempli depuis le bas
    device.wait_until(lambda: [any(device.led(8, y)) for y in range(1, 9)] == expected)


def test_real_weather(visuels, ha, device, ha_api):
    ha_api.put("light.bureau", "on")
    ha_api.put("weather.panne", "unavailable")
    ha_api.put("weather.maison", "sunny", temperature=21.3, temperature_unit="°C")
    ha_api.put("sun.sun", "above_horizon")
    visuels(**ha_api.env)
    show_weather(ha, device)
    wait_thermometer(device, 6)
    red, green, blue = device.led(3, 4)  # au centre du soleil
    assert red == 127 and green > blue

    ha_api.put("weather.maison", "snowy", temperature=30.2, temperature_unit="°F")  # -1 °C
    show_weather(ha, device)
    wait_thermometer(device, 1)
    assert min(device.led(3, 2)) > 60 and not any(device.led(0, 1))  # un nuage clair

    ha_api.put("weather.maison", "un temps à venir")  # sans température
    show_weather(ha, device)
    wait_thermometer(device, 0)
    assert device.led(3, 1) == device.led(3, 8) != (0, 0, 0)  # « ? »


@pytest.mark.parametrize("problem", ["token", "entity", "server"])
def test_unknown_weather_shows_a_question_mark(visuels, ha, device, ha_api, problem):
    env = dict(ha_api.env)
    if problem == "token":
        env["HA_TOKEN"] = "faux"
    elif problem == "server":
        env["HA_URL"] = "http://127.0.0.1:9"
    visuels(**env)
    show_weather(ha, device)
    wait_thermometer(device, 0)
    assert device.led(3, 1) == device.led(3, 8) != (0, 0, 0)
    if problem == "entity":  # réessayé tout de suite au choix suivant
        ha_api.put("weather.maison", "cloudy", temperature=12, temperature_unit="°C")
        show_weather(ha, device)
        wait_thermometer(device, 4)
