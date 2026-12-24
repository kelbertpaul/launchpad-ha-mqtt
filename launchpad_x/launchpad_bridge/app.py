"""Assemble la liaison MIDI et le pont MQTT, puis attend l'ordre d'arrêt."""

import json
import logging
import os
import signal
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .bridge import Bridge
from .config import ConfigError, MqttSettings, MqttUnavailable, Settings, load_mqtt, load_settings
from .discovery import VERSION
from .link import Link
from .midi import MidiBackend
from .surface import Surface

_LOGGER = logging.getLogger(__name__)

STATE_PERIOD = 1.0  # secondes entre deux publications de l'état des LED
SAVE_PERIOD = 60.0
MQTT_RETRY = 5.0


class StateFile:
    """Garde les couleurs d'un démarrage à l'autre, par exemple lors d'une mise
    à jour de l'app. Écrit seulement ce qui a changé, pour ménager la carte SD."""

    def __init__(self, path: Path, surface: Surface) -> None:
        self._path = path
        self._surface = surface
        self._saved: dict | None = None

    def load(self) -> None:
        try:
            state = json.loads(self._path.read_text())
            self._surface.load(state)
            self._saved = state
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as err:
            _LOGGER.warning("Couleurs précédentes illisibles, je repars de zéro (%s)", err)

    def save(self) -> None:
        state = self._surface.dump()
        if state == self._saved:
            return
        temporary = self._path.with_suffix(".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(state))
            temporary.replace(self._path)
            self._saved = state
        except OSError as err:
            _LOGGER.warning("Impossible d'enregistrer les couleurs : %s", err)


def run(
    settings: Settings,
    backend: MidiBackend,
    get_mqtt: Callable[[], MqttSettings],
    stop: threading.Event,
) -> None:
    surface = Surface(settings.aftertouch, settings.rotation)
    state_file = StateFile(settings.data_dir / "state.json", surface)
    state_file.load()
    bridge = Bridge(settings, surface)
    link = Link(backend, surface, bridge.on_event, bridge.on_connection)

    # Le MIDI démarre sans attendre le broker : la détection du Launchpad et les
    # appuis apparaissent dans le journal même si MQTT est en panne.
    link.start()
    next_mqtt = next_save = 0.0
    problem = None
    try:
        while True:
            now = time.monotonic()
            if not bridge.started and now >= next_mqtt:
                next_mqtt = now + MQTT_RETRY
                try:
                    bridge.start(get_mqtt())
                except MqttUnavailable as err:
                    if str(err) != problem:
                        _LOGGER.warning("MQTT indisponible : %s Je réessaie.", err)
                        problem = str(err)
            if now >= next_save:
                next_save = now + SAVE_PERIOD
                state_file.save()
            bridge.publish_leds()
            if stop.wait(STATE_PERIOD):
                break
    finally:
        _LOGGER.info("Arrêt")
        link.stop()
        bridge.stop()
        state_file.save()


def main(backend: MidiBackend | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    try:
        settings = load_settings()
        logging.getLogger().setLevel(settings.log_level.upper())
        _LOGGER.info("Pont Launchpad X %s", VERSION)
        if backend is None:
            from .alsa import AlsaBackend

            backend = AlsaBackend(settings.midi_port)
        run(settings, backend, lambda: load_mqtt(os.environ), stop)
    except ConfigError as err:
        _LOGGER.error("Configuration invalide : %s", err)
        return 1
    return 0
