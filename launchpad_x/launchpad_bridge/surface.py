"""Ce que le Launchpad doit afficher, et ce qu'il affiche déjà.

HA modifie l'affichage voulu depuis un thread, la liaison MIDI vient chercher
les octets à envoyer depuis un autre. Aucune image n'est mise en file : si le
Launchpad est lent, `next_output` compare simplement l'affichage voulu le plus
récent à ce qui a été envoyé, et les images intermédiaires n'existent plus.
"""

import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

from . import protocol
from .coords import ALL_LEDS, GRID_CORNERS, LED_COUNT, is_valid, to_device, to_midi, to_position
from .protocol import Color

BLACK: Color = (0, 0, 0)
WHITE: Color = (255, 255, 255)
CORNER_COLORS: list[Color] = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 200, 0)]
MIDI_INDEXES = [to_midi(x, y) for x, y in ALL_LEDS]


@dataclass(frozen=True)
class Led:
    """Une LED telle que HA la voit : couleur pleine et luminosité séparées."""

    on: bool = False
    color: Color = WHITE
    brightness: int = 255

    @property
    def output(self) -> Color:
        """Couleur à afficher, de 0 à 255."""
        if not self.on:
            return BLACK
        r, g, b = (round(c * self.brightness / 255) for c in self.color)
        return r, g, b

    def with_output(self, color: Color) -> "Led":
        """Même LED, affichant exactement `color`."""
        if color == self.output:
            return self
        peak = max(color)
        if peak == 0:
            # La couleur est gardée pour un rallumage depuis HA, mais pas la
            # luminosité : après un fondu au noir, elle serait presque nulle.
            return Led(False, self.color, 255)
        r, g, b = (round(c * 255 / peak) for c in color)
        return Led(True, (r, g, b), peak)


class Surface:
    def __init__(self, aftertouch: bool = False, rotation: int = 0) -> None:
        self._lock = threading.Lock()
        self._aftertouch = aftertouch
        self._midi_indexes = [to_midi(*to_device(x, y, rotation)) for x, y in ALL_LEDS]
        self._leds = [Led()] * LED_COUNT
        self._fill = WHITE  # dernière couleur donnée à toutes les LED par `turn_on`
        self._on = True
        self._brightness = 255
        self._looping_text: bytes | None = None
        self._connected = False
        self._control: list[bytes] = []  # messages à envoyer avant les couleurs
        self._sent: list[Color | None] = [None] * LED_COUNT  # None : inconnu
        self._overlay: dict[int, Color] = {}
        self._overlay_end = 0.0
        self.on_change: Callable[[], None] = lambda: None

    # --- Commandes venues de HA ---

    def set_leds(self, colors: Iterable[tuple[int, int, Color]]) -> None:
        with self._lock:
            for x, y, color in colors:
                position = to_position(x, y)
                self._leds[position] = self._leds[position].with_output(color)
        self.on_change()

    def set_frame(self, colors: list[Color]) -> None:
        if len(colors) != LED_COUNT:
            raise ValueError(f"une image compte {LED_COUNT} couleurs, pas {len(colors)}")
        with self._lock:
            self._leds = [led.with_output(c) for led, c in zip(self._leds, colors, strict=True)]
        self.on_change()

    def set_led_light(
        self, x: int, y: int, on: bool, color: Color | None = None, brightness: int | None = None
    ) -> None:
        """Commande d'une lumière HA : ce qui n'est pas précisé ne change pas."""
        position = to_position(x, y)
        with self._lock:
            led = replace(self._leds[position], on=on)
            if color is not None:
                led = replace(led, color=color)
            if brightness is not None:
                led = replace(led, brightness=brightness)
            self._leds[position] = led
        self.on_change()

    def clear(self) -> None:
        self.stop_text()
        self.set_frame([BLACK] * LED_COUNT)

    def turn_on(self, color: Color | None = None, brightness: int | None = None) -> None:
        """Allume tout. Avec une couleur, toutes les LED la prennent. Sans couleur,
        celles des LED reviennent ; s'il n'y en a aucune, c'est la dernière donnée ici."""
        with self._lock:
            if color is not None and color != BLACK:
                self._fill = color
            elif color is None and not self._has_content():
                color = self._fill
            if color is not None:
                self._leds = [Led(color != BLACK, self._fill)] * LED_COUNT
        self.set_power(True, brightness)

    def set_power(self, on: bool, brightness: int | None = None) -> None:
        with self._lock:
            if on and not self._on and self._looping_text:
                self._send(self._looping_text)
            elif self._on and not on:
                self._send(protocol.STOP_TEXT)
            self._on = on
            if brightness is not None and brightness != self._brightness:
                self._brightness = brightness
                self._send(protocol.brightness(brightness))
        self.on_change()

    def show_text(self, text: str, color: Color, speed: int, loop: bool) -> bool:
        """Renvoie False si le texte ne peut pas s'afficher maintenant."""
        message = protocol.scroll_text(text, color, speed, loop)
        with self._lock:
            self._looping_text = message if loop else None
            visible = self._on and self._connected
            if visible:
                self._send(message)
        self.on_change()
        return visible

    def stop_text(self) -> None:
        with self._lock:
            self._looping_text = None
            self._send(protocol.STOP_TEXT)
        self.on_change()

    def _send(self, message: bytes) -> None:
        # Débranché, il n'y a rien à garder : `connected` renvoie tout.
        if self._connected:
            self._control.append(message)

    # --- État, pour HA et pour la sauvegarde ---

    @property
    def on(self) -> bool:
        return self._on

    @property
    def lit(self) -> bool:
        """Y a-t-il quelque chose à voir ?"""
        with self._lock:
            return self._on and self._has_content()

    def _has_content(self) -> bool:
        return self._looping_text is not None or any(led.output != BLACK for led in self._leds)

    @property
    def fill(self) -> Color:
        return self._fill

    @property
    def brightness(self) -> int:
        return self._brightness

    def snapshot(self) -> list[Led]:
        with self._lock:
            return list(self._leds)

    def dump(self) -> dict:
        with self._lock:
            return {
                "on": self._on,
                "brightness": self._brightness,
                "fill": list(self._fill),
                "leds": [[led.on, *led.color, led.brightness] for led in self._leds],
            }

    def load(self, state: dict) -> None:
        """Relit `dump`. Lève ValueError, TypeError ou KeyError si c'est abîmé."""
        leds = []
        for on, r, g, b, brightness in state["leds"]:
            if not all(type(v) is int and 0 <= v <= 255 for v in (r, g, b, brightness)):
                raise ValueError("couleur invalide")
            leds.append(Led(bool(on), (r, g, b), brightness))
        if len(leds) != LED_COUNT:
            raise ValueError("nombre de LED invalide")
        brightness = max(1, min(255, int(state["brightness"])))
        fill = parse_color(state.get("fill", WHITE))  # absent avant la version 0.2.0
        with self._lock:
            self._fill = fill
            self._leds, self._on, self._brightness = leds, bool(state["on"]), brightness

    # --- Côté MIDI ---

    def connected(self, flash_corners: float = 0) -> None:
        """Le Launchpad vient d'être branché : tout est à renvoyer."""
        with self._lock:
            self._connected = True
            self._control = [
                protocol.READ_SETTINGS,  # avant de les modifier
                protocol.PROGRAMMER_MODE,
                protocol.AFTERTOUCH_POLY if self._aftertouch else protocol.AFTERTOUCH_OFF,
                protocol.brightness(self._brightness),
                protocol.LEDS_AWAKE,
            ]
            if self._looping_text and self._on:
                self._control.append(self._looping_text)
            self._sent = [None] * LED_COUNT
            self._overlay = {}
            if flash_corners > 0:
                corners = (to_position(x, y) for x, y in GRID_CORNERS)
                self._overlay = dict(zip(corners, CORNER_COLORS, strict=True))
                self._overlay_end = time.monotonic() + flash_corners

    def disconnected(self) -> None:
        with self._lock:
            self._connected = False
            self._control = []

    def next_output(self) -> bytes:
        """Octets qui amènent le Launchpad à l'affichage voulu, b"" s'il y est."""
        with self._lock:
            output = b"".join(self._control)
            self._control = []
            target = self._target()
            changes = [
                (index, color)
                for index, color, sent in zip(self._midi_indexes, target, self._sent, strict=True)
                if color != sent
            ]
            if changes:
                output += protocol.leds(changes)
                self._sent = list(target)
            return output

    def _target(self) -> list[Color]:
        if self._overlay and time.monotonic() >= self._overlay_end:
            self._overlay = {}
        # Éteindre envoie du noir plutôt que le message de veille (09 00) : la
        # veille s'arrête dès qu'on touche un pad, alors que les pads doivent
        # rester utilisables lumière éteinte.
        colors = [led.output if self._on else BLACK for led in self._leds]
        for position, color in self._overlay.items():
            colors[position] = color
        return [tuple(protocol.to_7bit(c) for c in color) for color in colors]

    @staticmethod
    def goodbye(settings: Iterable[bytes] = ()) -> bytes:
        """Tout éteindre et rendre le Launchpad à son usage normal, avec les
        réglages qu'il avait."""
        return (
            protocol.STOP_TEXT
            + protocol.leds((index, BLACK) for index in MIDI_INDEXES)
            + b"".join(settings)
            + protocol.LIVE_MODE
        )


def parse_color(value: object) -> Color:
    if (
        isinstance(value, (list, tuple))
        and len(value) == 3
        and all(type(c) is int and 0 <= c <= 255 for c in value)
    ):
        return tuple(value)
    raise ValueError(f"couleur invalide : {value!r} (attendu : [r, v, b], de 0 à 255)")


def parse_led(value: object) -> tuple[int, int, Color]:
    if not isinstance(value, dict):
        raise ValueError(f'LED invalide : {value!r} (attendu : {{"x":0,"y":1,"color":[255,0,0]}})')
    x, y = value.get("x"), value.get("y")
    if type(x) is not int or type(y) is not int or not is_valid(x, y):
        raise ValueError(f"coordonnées invalides : x={x!r} y={y!r} (attendu : de 0 à 8)")
    return x, y, parse_color(value.get("color"))
