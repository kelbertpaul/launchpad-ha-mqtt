"""Entités et déclencheurs annoncés à HA par la découverte MQTT."""

import os
import re

from .coords import ALL_INPUTS, ALL_LEDS, is_pad, label

VERSION = os.environ.get("APP_VERSION", "dev")
URL = "https://github.com/kelbertpaul/launchpad-ha-mqtt"


def build(prefix: str, discovery_prefix: str) -> dict[str, dict]:
    """Messages de découverte : {topic: contenu}."""
    node = re.sub(r"[^A-Za-z0-9_-]", "_", prefix)
    device = {
        "identifiers": [node],
        "name": "Launchpad X",
        "manufacturer": "Novation",
        "model": "Launchpad X",
    }
    origin = {"name": "Launchpad X (app)", "sw_version": VERSION, "support_url": URL}
    messages = {}

    def add(component: str, object_id: str, payload: dict, entity: bool = True) -> None:
        payload = {**payload, "device": device, "origin": origin}
        if entity:
            payload["unique_id"] = f"{node}_{object_id}"
            payload["availability_topic"] = f"{prefix}/status"
        messages[f"{discovery_prefix}/{component}/{node}/{object_id}/config"] = payload

    add(
        "light",
        "main",
        {
            "name": None,  # l'entité porte le nom de l'appareil
            "schema": "json",
            "command_topic": f"{prefix}/light/set",
            "state_topic": f"{prefix}/light/state",
            "supported_color_modes": ["brightness"],
            "brightness": True,
            "icon": "mdi:grid",
        },
    )
    add(
        "event",
        "event",
        {
            "name": "Appui",
            "state_topic": f"{prefix}/event",
            "event_types": ["press", "release"],
            "device_class": "button",
        },
    )
    add(
        "binary_sensor",
        "connected",
        {
            "name": "Branché",
            "state_topic": f"{prefix}/connected",
            "device_class": "connectivity",
            "entity_category": "diagnostic",
        },
    )
    # Les pads d'abord, puis les boutons.
    for x, y in sorted(ALL_INPUTS, key=lambda xy: (not is_pad(*xy), xy[1], xy[0])):
        add(
            "device_automation",
            f"press_{x}_{y}",
            {
                "automation_type": "trigger",
                "topic": f"{prefix}/input/{x}_{y}",
                "payload": "press",
                "type": "button_short_press",
                "subtype": label(x, y),
            },
            entity=False,
        )
    for x, y in ALL_LEDS:
        add(
            "light",
            f"led_{x}_{y}",
            {
                "name": f"LED x{x} y{y}",
                "schema": "json",
                "command_topic": f"{prefix}/led/{x}_{y}/set",
                "state_topic": f"{prefix}/led/{x}_{y}/state",
                "supported_color_modes": ["rgb"],
                "brightness": True,
                "enabled_by_default": False,
            },
        )
    return messages
