"""Réglages : options de l'app, variables d'environnement, identifiants MQTT."""

import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .coords import ROTATIONS

SUPERVISOR_MQTT = "http://supervisor/services/mqtt"
LOG_LEVELS = ("debug", "info", "warning", "error")


class ConfigError(Exception):
    """Réglage invalide : inutile de réessayer."""


class MqttUnavailable(Exception):
    """Les identifiants du broker ne sont pas disponibles pour l'instant."""


@dataclass(frozen=True)
class Settings:
    topic_prefix: str = "launchpad_x"
    discovery_prefix: str = "homeassistant"
    rotation: int = 0  # degrés, dans le sens des aiguilles d'une montre
    aftertouch: bool = False
    midi_port: str = ""  # vide : recherche automatique
    log_level: str = "info"
    data_dir: Path = Path("/data")


@dataclass(frozen=True)
class MqttSettings:
    host: str
    port: int = 1883
    username: str | None = None
    password: str | None = field(default=None, repr=False)
    tls: bool = False
    tls_insecure: bool = False
    ca_file: str | None = None


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    """Une variable d'environnement l'emporte sur l'option du même nom."""
    data_dir = Path(env.get("DATA_DIR") or "/data")
    try:
        options = json.loads((data_dir / "options.json").read_text())
    except FileNotFoundError:
        options = {}
    except (OSError, ValueError) as err:
        raise ConfigError(f"options.json illisible : {err}") from err

    def text(name: str, default: str) -> str:
        return str(env.get(name.upper()) or options.get(name) or default).strip()

    aftertouch = env.get("AFTERTOUCH")
    rotation = text("rotation", "0")
    if rotation not in map(str, ROTATIONS):
        raise ConfigError(f"rotation doit être l'un de : {', '.join(map(str, ROTATIONS))}")
    settings = Settings(
        topic_prefix=text("topic_prefix", "launchpad_x").strip("/"),
        discovery_prefix=text("discovery_prefix", "homeassistant").strip("/"),
        rotation=int(rotation),
        aftertouch=_flag(aftertouch) if aftertouch else bool(options.get("aftertouch")),
        midi_port=text("midi_port", ""),
        log_level=text("log_level", "info").lower(),
        data_dir=data_dir,
    )
    for name in ("topic_prefix", "discovery_prefix"):
        if not re.fullmatch(r"[^+#\s]+", getattr(settings, name)):
            raise ConfigError(f"{name} ne doit contenir ni espace, ni +, ni #")
    if settings.log_level not in LOG_LEVELS:
        raise ConfigError(f"log_level doit être l'un de : {', '.join(LOG_LEVELS)}")
    return settings


def load_mqtt(env: Mapping[str, str] = os.environ, url: str = SUPERVISOR_MQTT) -> MqttSettings:
    """Identifiants du broker : variables MQTT_*, sinon le Supervisor."""
    if host := env.get("MQTT_HOST"):
        tls = _flag(env.get("MQTT_TLS", ""))
        try:
            port = int(env.get("MQTT_PORT") or (8883 if tls else 1883))
        except ValueError as err:
            raise ConfigError("MQTT_PORT doit être un nombre") from err
        return MqttSettings(
            host=host,
            port=port,
            username=env.get("MQTT_USERNAME") or None,
            password=env.get("MQTT_PASSWORD") or None,
            tls=tls,
            tls_insecure=_flag(env.get("MQTT_TLS_INSECURE", "")),
            ca_file=env.get("MQTT_CA_FILE") or None,
        )

    token = env.get("SUPERVISOR_TOKEN")
    if not token:
        raise ConfigError("aucun broker MQTT : sans le Supervisor, définissez MQTT_HOST")
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            answer = json.load(response)
        # Le Supervisor emballe ses réponses : {"result": "ok", "data": {...}}.
        data = answer.get("data", answer)
        tls = bool(data.get("ssl"))
        return MqttSettings(
            host=data["host"],
            port=int(data["port"]),
            username=data.get("username") or None,
            password=data.get("password") or None,
            tls=tls,
            # Le broker est joint par son nom interne, absent de son certificat.
            tls_insecure=tls,
        )
    except urllib.error.HTTPError as err:
        raise MqttUnavailable(
            f"le Supervisor ne fournit pas de broker MQTT (HTTP {err.code}). "
            "L'app Mosquitto broker est-elle installée et démarrée ?"
        ) from err
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        raise MqttUnavailable(f"réponse inattendue du Supervisor ({err!r})") from err


def _flag(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes", "on", "oui")
