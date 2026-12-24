"""Le pont complet : faux Launchpad d'un côté, vrai Mosquitto de l'autre."""

import json
import queue
import threading
import time

import paho.mqtt.client as mqtt
import pytest
from fake_launchpad import FakeLaunchpad
from launchpad_bridge import app
from launchpad_bridge.config import MqttSettings, MqttUnavailable, Settings


class HomeAssistant:
    """Client MQTT qui note tout ce qui passe, comme le ferait HA."""

    def __init__(self, port: int) -> None:
        self.last: dict[str, str] = {}
        self.messages: list[tuple[str, str]] = []
        self._changed = threading.Condition()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = lambda client, *_: client.subscribe("#")
        self.client.on_message = self._on_message
        self.client.connect("127.0.0.1", port)
        self.client.loop_start()

    def _on_message(self, _client, _userdata, message) -> None:
        with self._changed:
            payload = message.payload.decode()
            self.last[message.topic] = payload
            self.messages.append((message.topic, payload))
            self._changed.notify_all()

    def wait(self, topic: str, expected: object = None, timeout: float = 5) -> object:
        """Attend une valeur sur un topic. Un dictionnaire peut être partiel."""

        def matches() -> bool:
            if topic not in self.last:
                return False
            if isinstance(expected, dict):
                return expected.items() <= json.loads(self.last[topic]).items()
            return expected is None or self.last[topic] == expected

        with self._changed:
            assert self._changed.wait_for(matches, timeout), (
                f"{topic} : {self.last.get(topic)!r} au lieu de {expected!r}"
            )
            return self.last[topic]

    def send(self, topic: str, payload: object = "", retain: bool = False) -> None:
        if not isinstance(payload, str):
            payload = json.dumps(payload)
        self.client.publish(topic, payload, retain=retain).wait_for_publish(5)

    def count(self, prefix: str) -> int:
        return sum(topic.startswith(prefix) for topic, _ in list(self.messages))


class Running:
    def __init__(self, device, settings, get_mqtt) -> None:
        self.stop_event = threading.Event()
        self.errors: queue.Queue = queue.Queue()
        self._thread = threading.Thread(
            target=self._run, args=(settings, device, get_mqtt), daemon=True
        )
        self._thread.start()

    def _run(self, *args) -> None:
        try:
            app.run(*args, self.stop_event)
        except Exception as err:
            self.errors.put(err)

    def stop(self) -> None:
        self.stop_event.set()
        self._thread.join(8)
        assert not self._thread.is_alive()
        assert self.errors.empty(), self.errors.get()


@pytest.fixture
def device():
    return FakeLaunchpad()


@pytest.fixture
def ha(broker):
    ha = HomeAssistant(broker.port)
    yield ha
    ha.client.disconnect()
    ha.client.loop_stop()


@pytest.fixture
def start(broker, device, tmp_path):
    running = []

    def _start(get_mqtt=lambda: MqttSettings("127.0.0.1", broker.port), **options):
        running.append(Running(device, Settings(data_dir=tmp_path, **options), get_mqtt))
        return running[-1]

    yield _start
    for bridge in running:
        bridge.stop()


@pytest.fixture
def bridge(start, ha, device):
    """Le pont, connecté, une fois l'allumage des coins terminé."""
    bridge = start()
    ha.wait("launchpad_x/status", "online")
    device.wait_until(lambda: len(device.lit()) == 4)
    device.wait_until(lambda: not device.lit())
    return bridge


def test_discovery(bridge, ha):
    configs = {t: json.loads(p) for t, p in ha.last.items() if t.startswith("homeassistant/")}
    kinds = [topic.split("/")[1] for topic in configs]
    assert {k: kinds.count(k) for k in set(kinds)} == {
        "light": 82,
        "device_automation": 80,
        "event": 1,
        "binary_sensor": 1,
    }
    assert {tuple(c["device"]["identifiers"]) for c in configs.values()} == {("launchpad_x",)}
    unique_ids = [c["unique_id"] for c in configs.values() if "unique_id" in c]
    assert len(unique_ids) == len(set(unique_ids)) == 84
    leds = [c for t, c in configs.items() if "/led_" in t]
    assert len(leds) == 81 and all(c["enabled_by_default"] is False for c in leds)
    trigger = configs["homeassistant/device_automation/launchpad_x/press_0_1/config"]
    assert trigger["topic"] == "launchpad_x/input/0_1" and trigger["payload"] == "press"
    assert trigger["subtype"] == "Pad x0 y1"
    assert ha.last["launchpad_x/connected"] == "ON"


def test_press_and_release(bridge, ha, device):
    device.press(0, 1, 87)
    ha.wait("launchpad_x/input/0_1", "press")
    ha.wait("launchpad_x/event", {"event_type": "press", "x": 0, "y": 1, "velocity": 87})
    device.release(0, 1)
    ha.wait("launchpad_x/input/0_1", "release")
    ha.wait("launchpad_x/event", {"event_type": "release", "x": 0, "y": 1, "velocity": 0})
    device.press(8, 8)
    ha.wait("launchpad_x/event", {"event_type": "press", "x": 8, "y": 8, "velocity": 127})


def test_led_set(bridge, ha, device):
    ha.send("launchpad_x/led/set", {"x": 0, "y": 1, "color": [255, 0, 0]})
    device.wait_until(lambda: device.led(0, 1) == (127, 0, 0))
    ha.send(
        "launchpad_x/led/set",
        [{"x": 0, "y": 1, "color": [0, 0, 255]}, {"x": 8, "y": 0, "color": [0, 255, 0]}],
    )
    device.wait_until(lambda: device.led(0, 1) == (0, 0, 127) and device.led(8, 0) == (0, 127, 0))
    state = {"state": "ON", "color": {"r": 0, "g": 0, "b": 255}, "brightness": 255}
    ha.wait("launchpad_x/led/0_1/state", state)


def test_led_light(bridge, ha, device):
    topic = "launchpad_x/led/2_3"
    ha.send(f"{topic}/set", {"state": "ON", "color": {"r": 0, "g": 255, "b": 0}, "brightness": 128})
    device.wait_until(lambda: device.led(2, 3) == (0, 64, 0))
    ha.wait(f"{topic}/state", {"state": "ON", "brightness": 128}, timeout=0.5)  # sans attendre
    ha.send(f"{topic}/set", {"state": "OFF"})
    device.wait_until(lambda: device.led(2, 3) == (0, 0, 0))
    ha.send(f"{topic}/set", {"state": "ON"})  # retrouve couleur et luminosité
    device.wait_until(lambda: device.led(2, 3) == (0, 64, 0))
    # La dernière commande l'emporte, d'où qu'elle vienne.
    ha.send("launchpad_x/led/set", {"x": 2, "y": 3, "color": [255, 0, 0]})
    device.wait_until(lambda: device.led(2, 3) == (127, 0, 0))
    ha.wait(f"{topic}/state", {"state": "ON", "color": {"r": 255, "g": 0, "b": 0}})


def test_frame_and_clear(bridge, ha, device):
    colors = [[0, 0, 0] for _ in range(81)]
    colors[0], colors[9], colors[80] = [255, 0, 0], [0, 255, 0], [0, 0, 255]
    ha.send("launchpad_x/frame/set", colors)
    device.wait_until(lambda: len(device.lit()) == 3)
    assert device.leds[91] == (127, 0, 0)
    assert device.leds[81] == (0, 127, 0)
    assert device.leds[19] == (0, 0, 127)
    ha.send("launchpad_x/clear")
    device.wait_until(lambda: not device.lit())


def test_main_light(bridge, ha, device):
    ha.send("launchpad_x/led/set", {"x": 1, "y": 1, "color": [255, 255, 255]})
    device.wait_until(lambda: len(device.lit()) == 1)
    ha.send("launchpad_x/light/set", {"state": "OFF"})
    device.wait_until(lambda: not device.lit())
    ha.wait("launchpad_x/light/state", {"state": "OFF"})
    ha.send("launchpad_x/light/set", {"state": "ON", "brightness": 1})
    device.wait_until(lambda: len(device.lit()) == 1 and device.brightness == 0)
    ha.wait("launchpad_x/light/state", {"state": "ON", "brightness": 1})


def test_main_light_fills_the_grid(bridge, ha, device):
    def all_leds(color):
        return lambda: len(device.leds) == 81 and set(device.leds.values()) == {color}

    white, blue = {"r": 255, "g": 255, "b": 255}, {"r": 0, "g": 0, "b": 255}
    ha.wait("launchpad_x/light/state", {"state": "OFF", "color": white})  # tout est noir
    ha.send("launchpad_x/light/set", {"state": "ON"})
    device.wait_until(all_leds((127, 127, 127)))
    ha.wait("launchpad_x/light/state", {"state": "ON", "color": white}, timeout=0.5)

    ha.send("launchpad_x/light/set", {"state": "ON", "color": blue, "brightness": 128})
    device.wait_until(all_leds((0, 0, 127)))
    device.wait_until(lambda: device.brightness == 64)  # la luminosité reste générale
    ha.wait("launchpad_x/light/state", {"state": "ON", "color": blue, "brightness": 128})
    ha.wait("launchpad_x/led/3_3/state", {"state": "ON", "color": blue, "brightness": 255})

    # Une fois tout effacé, la lumière est éteinte, et retrouve sa dernière couleur.
    ha.send("launchpad_x/clear")
    ha.wait("launchpad_x/light/state", {"state": "OFF"})
    ha.send("launchpad_x/light/set", {"state": "ON"})
    device.wait_until(all_leds((0, 0, 127)))


def test_main_light_shows_colors_received_while_off(bridge, ha, device):
    ha.send("launchpad_x/light/set", {"state": "OFF"})
    ha.send("launchpad_x/led/set", {"x": 4, "y": 4, "color": [0, 255, 0]})
    ha.wait("launchpad_x/led/4_4/state", {"state": "ON"})
    assert not device.lit() and json.loads(ha.last["launchpad_x/light/state"])["state"] == "OFF"
    ha.send("launchpad_x/light/set", {"state": "ON"})
    device.wait_until(lambda: device.led(4, 4) == (0, 127, 0))
    assert len(device.lit()) == 1


def test_main_light_does_not_cover_a_looping_text(bridge, ha, device):
    ha.send("launchpad_x/text/set", {"text": "Noël", "loop": True})
    ha.wait("launchpad_x/light/state", {"state": "ON"})
    ha.send("launchpad_x/light/set", {"state": "OFF"})
    device.wait_until(lambda: device.text is None)
    ha.send("launchpad_x/light/set", {"state": "ON"})
    device.wait_until(lambda: device.text is not None)
    assert not device.lit()


def test_text(bridge, ha, device):
    ha.send(
        "launchpad_x/text/set",
        {"text": "Été", "color": [255, 0, 0], "speed": 12, "loop": True},
    )
    device.wait_until(lambda: device.text == (True, 12, (127, 0, 0), "Ete"))
    ha.send("launchpad_x/text/set", "Bonjour")
    device.wait_until(lambda: device.text == (False, 7, (127, 127, 127), "Bonjour"))
    ha.send("launchpad_x/text/set", {"text": ""})
    device.wait_until(lambda: device.text is None)


def test_frame_burst(bridge, ha, device):
    """100 images à 50 par seconde, vers un Launchpad qui n'en suit que 10."""
    device.bytes_per_second = 4000
    states = ha.count("launchpad_x/led/")
    device.messages.clear()
    started = time.monotonic()
    for n in range(100):
        ha.send("launchpad_x/frame/set", [[n * 2, 255 - i, n] for i in range(81)])
        time.sleep(max(0, started + (n + 1) * 0.02 - time.monotonic()))
    last = time.monotonic()
    device.wait_until(lambda: device.led(0, 0) == (99, 127, 49))
    device.wait_until(lambda: device.led(8, 8) == (99, 87, 49))
    assert time.monotonic() - last < 0.5  # aucun retard accumulé
    assert len(device.messages) < 40  # des images ont bien été sautées
    ha.wait("launchpad_x/led/8_8/state", {"state": "ON"})
    time.sleep(1.2)
    # 100 images de 81 LED feraient 8100 états : il en passe un jeu par seconde.
    assert ha.count("launchpad_x/led/") - states <= 81 * 5


@pytest.mark.parametrize(
    ("topic", "payload"),
    [
        ("led/set", "pas du json"),
        ("led/set", {"x": 9, "y": 0, "color": [1, 2, 3]}),
        ("led/set", {"x": 0, "y": 0, "color": [1, 2, 256]}),
        ("led/set", {"x": 0, "y": 0, "color": "rouge"}),
        ("led/set", [{"x": 0, "y": 0, "color": [255, 0, 0]}, {"x": True, "y": 0}]),
        ("led/set", 12),
        ("led/0_0/set", {"state": "ON", "brightness": 999}),
        ("led/0_0/set", {"state": "ON", "color": [1, 2, 3]}),
        ("frame/set", [[255, 0, 0]] * 80),
        ("frame/set", {}),
        ("light/set", [1]),
        ("text/set", {"text": "a", "speed": 0}),
        ("text/set", {"text": "🎉"}),
        ("text/set", {"text": 5}),
    ],
)
def test_invalid_commands_change_nothing(bridge, ha, device, caplog, topic, payload):
    ha.send(f"launchpad_x/{topic}", payload)
    ha.send("launchpad_x/led/set", {"x": 5, "y": 5, "color": [255, 0, 0]})
    device.wait_until(lambda: len(device.lit()) == 1)
    assert device.text is None
    assert any("Commande refusée" in r.message for r in caplog.records)


def test_retained_commands_are_ignored(start, ha, device):
    ha.send("launchpad_x/led/set", {"x": 1, "y": 1, "color": [255, 0, 0]}, retain=True)
    start()
    ha.wait("launchpad_x/status", "online")
    ha.send("launchpad_x/led/set", {"x": 5, "y": 5, "color": [255, 0, 0]})
    device.wait_until(lambda: device.led(5, 5) == (127, 0, 0) and len(device.lit()) == 1)


def test_unplug_and_replug(bridge, ha, device):
    ha.send("launchpad_x/led/set", {"x": 0, "y": 1, "color": [255, 0, 0]})
    device.wait_until(lambda: len(device.lit()) == 1)
    device.unplug()
    ha.wait("launchpad_x/connected", "OFF")
    assert ha.last["launchpad_x/status"] == "online"
    device.plug()
    ha.wait("launchpad_x/connected", "ON")
    device.wait_until(lambda: device.led(0, 1) == (127, 0, 0))
    device.press(0, 1)
    ha.wait("launchpad_x/input/0_1", "press")


def test_broker_restart(bridge, broker, device):
    broker.stop()
    device.press(0, 1)  # appui perdu : le délivrer plus tard serait pire
    time.sleep(0.3)
    broker.start()
    ha = HomeAssistant(broker.port)
    ha.wait("launchpad_x/status", "online", timeout=10)
    ha.wait("launchpad_x/connected", "ON")
    ha.wait("launchpad_x/led/8_8/state", {"state": "OFF"})
    assert "launchpad_x/input/0_1" not in ha.last
    ha.send("launchpad_x/led/set", {"x": 0, "y": 1, "color": [255, 0, 0]})
    device.wait_until(lambda: device.led(0, 1) == (127, 0, 0))
    ha.client.disconnect()
    ha.client.loop_stop()


def test_stop_and_restart_keep_colors(bridge, start, ha, device):
    ha.send("launchpad_x/led/set", {"x": 0, "y": 1, "color": [255, 0, 0]})
    device.wait_until(lambda: len(device.lit()) == 1)
    bridge.stop()
    assert not device.lit() and not device.programmer
    ha.wait("launchpad_x/status", "offline")
    ha.wait("launchpad_x/connected", "OFF")
    start()
    device.wait_until(lambda: list(device.lit().values()) == [(127, 0, 0)])


def test_other_prefixes_and_aftertouch(start, ha, device):
    start(topic_prefix="salon/pad", discovery_prefix="decouverte", aftertouch=True)
    ha.wait("salon/pad/status", "online")
    device.wait_until(lambda: device.aftertouch == (0, 0))
    assert "decouverte/event/salon_pad/event/config" in ha.last
    device.send(bytes([0xA0, 81, 50]))
    ha.wait("salon/pad/pressure", {"x": 0, "y": 1, "value": 50})


def test_launchpad_works_while_mqtt_is_unavailable(start, ha, broker, device, monkeypatch, caplog):
    monkeypatch.setattr(app, "MQTT_RETRY", 0.1)
    ready = threading.Event()

    def get_mqtt():
        if not ready.is_set():
            raise MqttUnavailable("Mosquitto est arrêté.")
        return MqttSettings("127.0.0.1", broker.port)

    caplog.set_level("INFO")
    start(get_mqtt)
    device.wait_until(lambda: len(device.lit()) == 4)
    device.press(0, 1)
    time.sleep(0.2)
    assert any("Appui : pad x=0 y=1" in r.message for r in caplog.records)
    ready.set()
    ha.wait("launchpad_x/status", "online")
