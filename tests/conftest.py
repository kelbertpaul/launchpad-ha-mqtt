import json
import os
import queue
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt
import pytest
from fake_launchpad import FakeLaunchpad
from launchpad_bridge import app
from launchpad_bridge.config import MqttSettings, Settings


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Broker:
    """Un vrai Mosquitto, sur un port libre de cette machine."""

    def __init__(self, executable: str, folder: Path) -> None:
        self._executable = executable
        self.port = _free_port()
        self._config = folder / "mosquitto.conf"
        self._config.write_text(f"listener {self.port} 127.0.0.1\nallow_anonymous true\n")
        self._process: subprocess.Popen | None = None

    def start(self) -> None:
        self._process = subprocess.Popen(
            [self._executable, "-c", self._config],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", self.port)) == 0:
                    return
            time.sleep(0.05)
        raise RuntimeError("Mosquitto ne démarre pas")

    def stop(self) -> None:
        self._process.terminate()
        self._process.wait(5)


@pytest.fixture
def broker(tmp_path):
    executable = os.environ.get("MOSQUITTO") or shutil.which(
        "mosquitto", path=f"{os.environ['PATH']}:/usr/sbin:/usr/local/sbin"
    )
    if executable is None:
        if os.environ.get("CI"):
            pytest.fail("Mosquitto doit être installé sur la CI")
        pytest.skip("Mosquitto n'est pas installé")
    broker = Broker(executable, tmp_path)
    broker.start()
    yield broker
    broker.stop()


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
