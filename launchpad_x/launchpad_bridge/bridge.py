"""Côté MQTT : commandes reçues de HA, événements et états publiés."""

import json
import logging
import os
import ssl
import threading
import time
from dataclasses import replace

import paho.mqtt.client as mqtt

from . import discovery
from .config import MqttSettings, Settings
from .coords import ALL_LEDS, is_pad, to_device, to_position
from .protocol import Color, Event, Press, Pressure, Release, Unknown, to_ascii
from .surface import WHITE, Led, Surface, parse_color, parse_led

_LOGGER = logging.getLogger(__name__)

DEFAULT_TEXT_SPEED = 7  # pads par seconde, comme l'exemple du manuel Novation
REPEAT_DELAY = 10.0  # secondes avant de réécrire le même avertissement


class Bridge:
    def __init__(self, settings: Settings, surface: Surface) -> None:
        self._settings = settings
        self._prefix = settings.topic_prefix
        self._surface = surface
        # Coordonnées gravées sur le Launchpad -> coordonnées vues par l'utilisateur.
        self._seen = {to_device(x, y, settings.rotation): (x, y) for x, y in ALL_LEDS}
        self._client: mqtt.Client | None = None
        self._online = False
        self._connected = False  # le Launchpad est-il branché ?
        self._publish_lock = threading.Lock()
        self._published: list[str | None] = [None] * len(ALL_LEDS)
        self._published_main: str | None = None
        self._last_warning = ("", 0.0)
        self._handlers = {
            f"{self._prefix}/light/set": self._on_main_light,
            f"{self._prefix}/led/set": self._on_leds,
            f"{self._prefix}/frame/set": self._on_frame,
            f"{self._prefix}/clear": self._on_clear,
            f"{self._prefix}/text/set": self._on_text,
        }
        for x, y in ALL_LEDS:
            self._handlers[f"{self._prefix}/led/{x}_{y}/set"] = lambda payload, x=x, y=y: (
                self._on_led_light(x, y, payload)
            )

    # --- Connexion au broker ---

    @property
    def started(self) -> bool:
        return self._client is not None

    def start(self, config: MqttSettings) -> None:
        """Se connecte en arrière-plan, et se reconnecte seul ensuite."""
        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"launchpad-x-{os.urandom(4).hex()}",
            protocol=mqtt.MQTTv311,
        )
        if config.username:
            client.username_pw_set(config.username, config.password)
        if config.tls:
            verify = ssl.CERT_NONE if config.tls_insecure else ssl.CERT_REQUIRED
            client.tls_set(ca_certs=config.ca_file, cert_reqs=verify)
            client.tls_insecure_set(config.tls_insecure)
        client.will_set(f"{self._prefix}/status", "offline", qos=1, retain=True)
        client.reconnect_delay_set(1, 30)
        client.on_connect = self._on_connect
        client.on_connect_fail = lambda *_: self._warn(
            f"Broker MQTT injoignable ({config.host}:{config.port}), je réessaie"
        )
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        self._client = client
        client.connect_async(config.host, config.port, keepalive=30)
        client.loop_start()

    def stop(self) -> None:
        if self._client is None:
            return
        if self._online:
            self._publish("connected", "OFF", retain=True)
            info = self._client.publish(f"{self._prefix}/status", "offline", qos=1, retain=True)
            try:
                info.wait_for_publish(1)
            except (RuntimeError, ValueError):
                pass
        self._online = False
        self._client.disconnect()
        self._client.loop_stop()

    def _on_connect(self, client, _userdata, _flags, reason, _properties) -> None:
        if reason.is_failure:
            self._warn(f"Le broker MQTT refuse la connexion : {reason}")
            return
        _LOGGER.info("Connecté au broker MQTT, préfixe %s", self._prefix)
        commands = ("light/set", "led/set", "led/+/set", "frame/set", "clear", "text/set")
        client.subscribe([(f"{self._prefix}/{command}", 0) for command in commands])
        messages = discovery.build(self._prefix, self._settings.discovery_prefix)
        for topic, payload in messages.items():
            client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=1, retain=True)
        self._online = True
        # Le broker a pu perdre ses messages retenus : tout est republié.
        self._publish("connected", "ON" if self._connected else "OFF", retain=True)
        with self._publish_lock:
            self._published = [None] * len(ALL_LEDS)
            self._published_main = None
        self.publish_leds()
        client.publish(f"{self._prefix}/status", "online", qos=1, retain=True)

    def _on_disconnect(self, _client, _userdata, _flags, reason, _properties) -> None:
        was_online, self._online = self._online, False
        if was_online:
            _LOGGER.warning("Déconnecté du broker MQTT (%s), je me reconnecte", reason)

    def _publish(self, topic: str, payload: str, retain: bool = False) -> None:
        # Hors ligne, rien n'est mis en attente : un appui délivré plusieurs
        # minutes après serait pire que perdu, et les états sont republiés.
        if self._client is not None and self._online:
            self._client.publish(f"{self._prefix}/{topic}", payload, retain=retain)

    def _warn(self, message: str) -> None:
        previous, when = self._last_warning
        now = time.monotonic()
        if message != previous or now - when > REPEAT_DELAY:
            _LOGGER.warning("%s", message)
            self._last_warning = (message, now)

    # --- Du Launchpad vers HA (appelé par le thread MIDI) ---

    def on_connection(self, connected: bool) -> None:
        self._connected = connected
        self._publish("connected", "ON" if connected else "OFF", retain=True)

    def on_event(self, event: Event) -> None:
        if not isinstance(event, Unknown):
            x, y = self._seen[event.x, event.y]
            event = replace(event, x=x, y=y)
        match event:
            case Press(x, y, velocity):
                kind = "pad" if is_pad(x, y) else "bouton"
                _LOGGER.info("Appui : %s x=%d y=%d, vélocité %d", kind, x, y, velocity)
                self._publish(f"input/{x}_{y}", "press")
                self._publish_event("press", x, y, velocity)
            case Release(x, y):
                _LOGGER.debug("Relâché : x=%d y=%d", x, y)
                self._publish(f"input/{x}_{y}", "release")
                self._publish_event("release", x, y, 0)
            case Pressure(x, y, value):
                self._publish("pressure", json.dumps({"x": x, "y": y, "value": value}))
            case Unknown(raw):
                _LOGGER.debug("Message MIDI inconnu : %s", raw.hex(" "))

    def _publish_event(self, kind: str, x: int, y: int, velocity: int) -> None:
        payload = {"event_type": kind, "x": x, "y": y, "velocity": velocity}
        self._publish("event", json.dumps(payload))

    # --- États ---

    def publish_leds(self) -> None:
        """Publie les lumières qui ont changé. Appelée une fois par seconde environ :
        un flot d'images ne devient pas un flot d'états."""
        if not self._online:
            return
        with self._publish_lock:
            self._publish_main_light()
            for position, led in enumerate(self._surface.snapshot()):
                self._publish_led(position, led)

    def _publish_led(self, position: int, led: Led) -> None:
        payload = _light_state(led.on, led.color, led.brightness)
        if payload != self._published[position]:
            x, y = ALL_LEDS[position]
            self._publish(f"led/{x}_{y}/state", payload, retain=True)
            self._published[position] = payload

    def _publish_main_light(self) -> None:
        # Éteinte aussi quand toutes les LED sont noires : l'allumer éclaire alors
        # la grille, au lieu de ne rien changer.
        payload = _light_state(self._surface.lit, self._surface.fill, self._surface.brightness)
        if payload != self._published_main:
            self._publish("light/state", payload, retain=True)
            self._published_main = payload

    # --- De HA vers le Launchpad (appelé par le thread MQTT) ---

    def _on_message(self, _client, _userdata, message: mqtt.MQTTMessage) -> None:
        handler = self._handlers.get(message.topic)
        if handler is None:
            return
        if message.retain:
            # Rejouée à chaque reconnexion, elle écraserait des ordres plus récents.
            self._warn(f"Commande retenue ignorée sur {message.topic} : publiez sans « retain »")
            return
        try:
            handler(message.payload)
        except ValueError as err:
            self._warn(f"Commande refusée sur {message.topic} : {err}")
        except Exception:
            _LOGGER.exception("Erreur inattendue sur %s", message.topic)

    def _on_leds(self, payload: bytes) -> None:
        data = _parse_json(payload)
        self._surface.set_leds([parse_led(v) for v in (data if isinstance(data, list) else [data])])

    def _on_frame(self, payload: bytes) -> None:
        data = _parse_json(payload)
        if not isinstance(data, list):
            raise ValueError("une image est une liste de 81 couleurs [r, v, b]")
        self._surface.set_frame([parse_color(value) for value in data])

    def _on_clear(self, _payload: bytes) -> None:
        self._surface.clear()

    def _on_text(self, payload: bytes) -> None:
        raw = payload.decode(errors="replace").strip()
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            data = {"text": raw}  # un simple texte est accepté aussi
        text = data.get("text", "")
        if not isinstance(text, str):
            raise ValueError("« text » doit être un texte")
        if not text:
            self._surface.stop_text()
            return
        if not to_ascii(text).strip():
            raise ValueError("aucun caractère affichable dans ce texte")
        speed = data.get("speed", DEFAULT_TEXT_SPEED)
        if type(speed) is not int or not -64 <= speed <= 63 or speed == 0:
            raise ValueError("« speed » doit être un entier de 1 à 63, ou négatif jusqu'à -64")
        color = parse_color(data.get("color", list(WHITE)))
        if not self._surface.show_text(text, color, speed, bool(data.get("loop", False))):
            _LOGGER.info("Texte non affiché : le Launchpad est éteint ou débranché")

    def _on_main_light(self, payload: bytes) -> None:
        on, color, brightness = _parse_light(payload)
        if on is False:
            self._surface.set_power(False, brightness)
        else:
            self._surface.turn_on(color, brightness)
        with self._publish_lock:
            self._published_main = None  # HA attend une réponse, même sans changement
            self._publish_main_light()

    def _on_led_light(self, x: int, y: int, payload: bytes) -> None:
        on, color, brightness = _parse_light(payload)
        self._surface.set_led_light(x, y, on is not False, color, brightness)
        # Publié tout de suite pour que l'interface de HA réagisse sans délai.
        position = to_position(x, y)
        with self._publish_lock:
            self._publish_led(position, self._surface.snapshot()[position])


def _light_state(on: bool, color: Color, brightness: int) -> str:
    r, g, b = color
    state = {
        "state": "ON" if on else "OFF",
        "color_mode": "rgb",
        "color": {"r": r, "g": g, "b": b},
        "brightness": brightness,
    }
    return json.dumps(state)


def _parse_json(payload: bytes) -> object:
    try:
        return json.loads(payload)
    except ValueError as err:
        raise ValueError(f"JSON invalide ({err})") from err


def _parse_light(payload: bytes) -> tuple[bool | None, tuple | None, int | None]:
    """Commande d'une lumière HA au format JSON : (allumée, couleur, luminosité)."""
    data = _parse_json(payload)
    if not isinstance(data, dict) or data.get("state") not in ("ON", "OFF", None):
        raise ValueError('commande de lumière invalide (attendu : {"state":"ON"})')
    on = None if data.get("state") is None else data["state"] == "ON"
    color = data.get("color")
    if color is not None:
        if not isinstance(color, dict):
            raise ValueError(f"couleur invalide : {color!r}")
        color = parse_color([color.get("r"), color.get("g"), color.get("b")])
    brightness = data.get("brightness")
    if brightness is not None and (type(brightness) is not int or not 0 <= brightness <= 255):
        raise ValueError(f"luminosité invalide : {brightness!r}")
    if brightness == 0:
        return False, color, None
    return on, color, brightness
