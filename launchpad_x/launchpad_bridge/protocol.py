"""Messages MIDI du Launchpad X : ceux qu'on lui envoie, ceux qu'il envoie."""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from .coords import LOGO, from_midi

HEADER = bytes([0xF0, 0x00, 0x20, 0x29, 0x02, 0x0C])
END = 0xF7

Color = tuple[int, int, int]


def sysex(*data: int) -> bytes:
    return HEADER + bytes(data) + bytes([END])


PROGRAMMER_MODE = sysex(0x0E, 0x01)
LIVE_MODE = sysex(0x0E, 0x00)
LEDS_AWAKE = sysex(0x09, 0x01)
STOP_TEXT = sysex(0x07)
AFTERTOUCH_OFF = sysex(0x0B, 0x02, 0x00)
AFTERTOUCH_POLY = sysex(0x0B, 0x00, 0x00)

# Réglages du Launchpad que le pont modifie : luminosité et aftertouch. Envoyée
# sans valeur, la commande demande le réglage actuel. La réponse a la forme de la
# commande : il suffit de la renvoyer telle quelle pour remettre le réglage.
_SETTINGS = (0x08, 0x0B)
READ_SETTINGS = b"".join(sysex(command) for command in _SETTINGS)


def is_setting(message: bytes) -> bool:
    return message.startswith(HEADER) and len(message) > 8 and message[6] in _SETTINGS


def to_7bit(value: int) -> int:
    """Convertit une composante de couleur de 0-255 (HA) vers 0-127 (MIDI)."""
    return round(max(0, min(255, value)) * 127 / 255)


def brightness(value: int) -> bytes:
    """Luminosité générale, de 1 à 255 côté HA.

    Sur le Launchpad, 0 est le niveau le plus bas, pas l'extinction.
    """
    value = max(1, min(255, value))
    return sysex(0x08, round((value - 1) * 127 / 254))


def leds(changes: Iterable[tuple[int, Color]]) -> bytes:
    """Colore des LED. `changes` : couples (index MIDI, couleur de 0 à 127)."""
    data = [0x03]
    for index, (r, g, b) in changes:
        data += [0x03, index, r, g, b]
    return sysex(*data)


def to_ascii(text: str) -> str:
    """Le Launchpad n'affiche que l'ASCII : « Été » devient « Ete »."""
    text = text.replace("œ", "oe").replace("Œ", "OE").replace("æ", "ae").replace("Æ", "AE")
    text = text.replace("’", "'").replace("…", "...").replace("€", "EUR")
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if " " <= c <= "~")


def scroll_text(text: str, color: Color, speed: int, loop: bool) -> bytes:
    """Texte défilant. `speed` : pads par seconde, négatif pour l'autre sens."""
    r, g, b = (to_7bit(c) for c in color)
    speed = max(-64, min(63, speed)) & 0x7F
    return sysex(0x07, int(loop), speed, 0x01, r, g, b, *to_ascii(text).encode("ascii"))


@dataclass(frozen=True)
class Press:
    x: int
    y: int
    velocity: int


@dataclass(frozen=True)
class Release:
    x: int
    y: int


@dataclass(frozen=True)
class Pressure:
    """Aftertouch : pression sur un pad déjà enfoncé."""

    x: int
    y: int
    value: int


@dataclass(frozen=True)
class Unknown:
    raw: bytes


Event = Press | Release | Pressure | Unknown

# Nombre d'octets de données de chaque type de message, selon son premier octet.
_DATA_LENGTH = {0x80: 2, 0x90: 2, 0xA0: 2, 0xB0: 2, 0xC0: 1, 0xD0: 1, 0xE0: 2}
_SYSTEM_LENGTH = {0xF1: 1, 0xF2: 2, 0xF3: 1}
_MAX_SYSEX = 1024


class Decoder:
    """Transforme le flux d'octets reçu en événements.

    Le flux est découpé n'importe où par le pilote : un message peut arriver en
    plusieurs morceaux, et plusieurs messages d'un coup.
    """

    def __init__(self) -> None:
        self._status = 0
        self._data = bytearray()
        self._sysex: bytearray | None = None

    def feed(self, chunk: bytes) -> list[Event]:
        events = []
        for byte in chunk:
            event = self._feed_byte(byte)
            if event is not None:
                events.append(event)
        return events

    def _feed_byte(self, byte: int) -> Event | None:
        if byte >= 0xF8:  # messages temps réel, permis au milieu des autres
            return None

        if self._sysex is not None:
            if byte < 0x80 and len(self._sysex) < _MAX_SYSEX:
                self._sysex.append(byte)
                return None
            raw, self._sysex = bytes(self._sysex), None
            if byte == END:
                return Unknown(raw + bytes([END]))
            # SysEx interrompu : l'octet reçu est traité normalement ci-dessous.

        if byte == 0xF0:
            self._status = 0
            self._sysex = bytearray([byte])
            return None
        if byte >= 0x80:
            self._status = byte
            self._data.clear()
            if self._length() == 0:
                self._status = 0
            return None
        if not self._status:  # octet de données isolé
            return None

        self._data.append(byte)
        if len(self._data) < self._length():
            return None
        event = self._decode(self._status, bytes(self._data))
        self._data.clear()  # le même statut peut resservir (« running status »)
        if self._status >= 0xF0:
            self._status = 0
        return event

    def _length(self) -> int:
        if self._status >= 0xF0:
            return _SYSTEM_LENGTH.get(self._status, 0)
        return _DATA_LENGTH[self._status & 0xF0]

    @staticmethod
    def _decode(status: int, data: bytes) -> Event:
        unknown = Unknown(bytes([status]) + data)
        kind = status & 0xF0
        if kind not in (0x80, 0x90, 0xA0, 0xB0):
            return unknown
        xy = from_midi(data[0])
        if xy is None or xy == LOGO:
            return unknown
        if kind == 0xA0:
            return Pressure(*xy, data[1])
        # Les pads envoient des Note On, les boutons des Control Change. Dans les
        # deux cas, 0 veut dire relâché. Note Off est accepté aussi.
        if kind == 0x80 or data[1] == 0:
            return Release(*xy)
        return Press(*xy, data[1])
