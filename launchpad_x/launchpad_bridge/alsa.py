"""Accès au Launchpad par l'API rawmidi d'ALSA (alsa-lib, appelée par ctypes).

Seuls /dev/snd/controlC* et /dev/snd/midiC*D* sont ouverts, jamais
/dev/snd/seq. /proc/asound, masqué par Docker, n'est pas utilisé.
"""

import ctypes
import errno
import logging
import os
import re
import select
from ctypes import POINTER, byref, c_char_p, c_int, c_size_t, c_ssize_t, c_uint, c_void_p
from dataclasses import dataclass
from pathlib import Path

from .midi import LaunchpadNotFound, MidiBackend, MidiError, MidiPort

_LOGGER = logging.getLogger(__name__)

STREAM_OUTPUT = 0
STREAM_INPUT = 1
OPEN_NONBLOCK = 2  # SND_RAWMIDI_NONBLOCK
READ_SIZE = 1024
# Tampon d'envoi du noyau, à peine plus grand qu'une image complète (413 octets).
# Avec la taille par défaut, une dizaine d'images y prendraient du retard.
OUTPUT_BUFFER = 512

_LAUNCHPAD_X = re.compile(r"\b(launchpad x|lpx)\b", re.IGNORECASE)

_FUNCTIONS = {
    "snd_strerror": (c_char_p, [c_int]),
    "snd_card_next": (c_int, [POINTER(c_int)]),
    "snd_ctl_open": (c_int, [POINTER(c_void_p), c_char_p, c_int]),
    "snd_ctl_close": (c_int, [c_void_p]),
    "snd_ctl_card_info_malloc": (c_int, [POINTER(c_void_p)]),
    "snd_ctl_card_info_free": (None, [c_void_p]),
    "snd_ctl_card_info": (c_int, [c_void_p, c_void_p]),
    "snd_ctl_card_info_get_name": (c_char_p, [c_void_p]),
    "snd_ctl_rawmidi_next_device": (c_int, [c_void_p, POINTER(c_int)]),
    "snd_ctl_rawmidi_info": (c_int, [c_void_p, c_void_p]),
    "snd_rawmidi_info_malloc": (c_int, [POINTER(c_void_p)]),
    "snd_rawmidi_info_free": (None, [c_void_p]),
    "snd_rawmidi_info_set_device": (None, [c_void_p, c_uint]),
    "snd_rawmidi_info_set_subdevice": (None, [c_void_p, c_uint]),
    "snd_rawmidi_info_set_stream": (None, [c_void_p, c_int]),
    "snd_rawmidi_info_get_subdevices_count": (c_uint, [c_void_p]),
    "snd_rawmidi_info_get_subdevice_name": (c_char_p, [c_void_p]),
    "snd_rawmidi_open": (c_int, [POINTER(c_void_p), POINTER(c_void_p), c_char_p, c_int]),
    "snd_rawmidi_close": (c_int, [c_void_p]),
    "snd_rawmidi_drain": (c_int, [c_void_p]),
    "snd_rawmidi_read": (c_ssize_t, [c_void_p, c_void_p, c_size_t]),
    "snd_rawmidi_write": (c_ssize_t, [c_void_p, c_char_p, c_size_t]),
    "snd_rawmidi_params_malloc": (c_int, [POINTER(c_void_p)]),
    "snd_rawmidi_params_free": (None, [c_void_p]),
    "snd_rawmidi_params_current": (c_int, [c_void_p, c_void_p]),
    "snd_rawmidi_params_set_buffer_size": (c_int, [c_void_p, c_void_p, c_size_t]),
    "snd_rawmidi_params": (c_int, [c_void_p, c_void_p]),
    "snd_rawmidi_poll_descriptors_count": (c_int, [c_void_p]),
}


class _PollFd(ctypes.Structure):
    _fields_ = [("fd", c_int), ("events", ctypes.c_short), ("revents", ctypes.c_short)]


# Remplace le gestionnaire d'erreurs d'alsa-lib, qui écrirait dans le journal à
# chaque recherche infructueuse. Nos propres messages sont plus utiles.
_ERROR_HANDLER = ctypes.CFUNCTYPE(None, c_char_p, c_int, c_char_p, c_int, c_char_p)
_silent = _ERROR_HANDLER(lambda *_: None)


def _load() -> ctypes.CDLL:
    lib = ctypes.CDLL("libasound.so.2")
    for name, (restype, argtypes) in _FUNCTIONS.items():
        function = getattr(lib, name)
        function.restype, function.argtypes = restype, argtypes
    lib.snd_rawmidi_poll_descriptors.argtypes = [c_void_p, POINTER(_PollFd), c_uint]
    lib.snd_rawmidi_poll_descriptors.restype = c_int
    lib.snd_lib_error_set_handler.argtypes = [_ERROR_HANDLER]
    lib.snd_lib_error_set_handler(_silent)
    return lib


@dataclass(frozen=True)
class PortInfo:
    card: int
    device: int
    subdevice: int
    card_name: str
    name: str

    @property
    def address(self) -> str:
        return f"hw:{self.card},{self.device},{self.subdevice}"

    def __str__(self) -> str:
        return f"{self.address} (« {self.name or self.card_name} »)"


def choose_port(ports: list[PortInfo]) -> PortInfo | None:
    """Le port « LPX MIDI » du Launchpad X.

    Selon la version de Linux, les deux ports s'appellent « LPX DAW » et
    « LPX MIDI », ou « Launchpad X MIDI 1 » et « Launchpad X MIDI 2 ». Dans le
    second cas, c'est l'ordre qui compte : DAW d'abord, MIDI ensuite.
    """
    ours = [p for p in ports if _LAUNCHPAD_X.search(f"{p.card_name} {p.name}")]
    if not ours:
        return None
    named = [p for p in ours if "LPX MIDI" in p.name.upper()]
    if named:
        return named[0]
    same_device = [p for p in ours if (p.card, p.device) == (ours[0].card, ours[0].device)]
    return next((p for p in same_device if p.subdevice == 1), same_device[0])


class AlsaPort(MidiPort):
    def __init__(self, lib: ctypes.CDLL, address: str, name: str) -> None:
        self.name = name
        self._lib = lib
        self._failed = False
        self._input, self._output = c_void_p(), c_void_p()
        error = lib.snd_rawmidi_open(
            byref(self._input), byref(self._output), address.encode(), OPEN_NONBLOCK
        )
        if error < 0:
            raise OSError(-error, os.strerror(-error))
        self._shrink_output_buffer()
        self._wakeup = os.eventfd(0, os.EFD_NONBLOCK | os.EFD_CLOEXEC)
        self._input_fds = self._descriptors(self._input)
        self._output_fds = self._descriptors(self._output)
        self._buffer = ctypes.create_string_buffer(READ_SIZE)

    def _shrink_output_buffer(self) -> None:
        params = c_void_p()
        if self._lib.snd_rawmidi_params_malloc(byref(params)) < 0:
            return
        try:
            self._lib.snd_rawmidi_params_current(self._output, params)
            self._lib.snd_rawmidi_params_set_buffer_size(self._output, params, OUTPUT_BUFFER)
            error = self._lib.snd_rawmidi_params(self._output, params)
            if error < 0:
                _LOGGER.debug("Tampon d'envoi inchangé : %s", os.strerror(-error))
        finally:
            self._lib.snd_rawmidi_params_free(params)

    def _descriptors(self, handle: c_void_p) -> list[tuple[int, int]]:
        count = self._lib.snd_rawmidi_poll_descriptors_count(handle)
        fds = (_PollFd * count)()
        count = self._lib.snd_rawmidi_poll_descriptors(handle, fds, count)
        return [(fd.fd, fd.events & (select.POLLIN | select.POLLOUT)) for fd in fds[:count]]

    def wait(self, timeout: float, want_write: bool) -> tuple[bool, bool]:
        # L'entrée et la sortie partagent en général le même descripteur.
        wanted: dict[int, int] = {}
        for fd, events in self._input_fds + (self._output_fds if want_write else []):
            wanted[fd] = wanted.get(fd, 0) | events
        poll = select.poll()
        poll.register(self._wakeup, select.POLLIN)
        for fd, events in wanted.items():
            poll.register(fd, events)
        readable = writable = False
        for fd, events in poll.poll(timeout * 1000):
            if fd == self._wakeup:
                os.eventfd_read(fd)
                continue
            if events & (select.POLLERR | select.POLLHUP | select.POLLNVAL):
                self._fail("le port ne répond plus")
            readable |= bool(events & select.POLLIN)
            writable |= bool(events & select.POLLOUT)
        return readable, writable

    def read(self) -> bytes:
        count = self._check(self._lib.snd_rawmidi_read(self._input, self._buffer, READ_SIZE))
        return self._buffer.raw[:count]

    def write(self, data: bytes) -> int:
        return self._check(self._lib.snd_rawmidi_write(self._output, data, len(data)))

    def _check(self, result: int) -> int:
        if result == -errno.EAGAIN:
            return 0
        if result < 0:
            self._fail(os.strerror(-result))
        return result

    def _fail(self, reason: str) -> None:
        self._failed = True
        raise MidiError(reason)

    def wake(self) -> None:
        try:
            os.eventfd_write(self._wakeup, 1)
        except OSError:
            pass  # port fermé entre-temps

    def close(self) -> None:
        if not self._failed:
            self._lib.snd_rawmidi_drain(self._output)
        self._lib.snd_rawmidi_close(self._output)
        self._lib.snd_rawmidi_close(self._input)
        os.close(self._wakeup)


class AlsaBackend(MidiBackend):
    def __init__(
        self,
        address: str = "",
        dev_snd: Path = Path("/dev/snd"),
        sys_sound: Path = Path("/sys/class/sound"),
    ) -> None:
        self._lib = _load()
        self._address = address
        self._dev_snd = dev_snd
        self._sys_sound = sys_sound
        self._last_ports: list[PortInfo] | None = None

    def open(self) -> MidiPort:
        if self._address:
            address = name = self._address
        else:
            ports = self.list_ports()
            if ports != self._last_ports:
                _LOGGER.debug("Ports MIDI visibles : %s", ", ".join(map(str, ports)) or "aucun")
                self._last_ports = ports
            port = choose_port(ports)
            if port is None:
                raise LaunchpadNotFound(self._explain_absence(ports))
            address, name = port.address, str(port)
        try:
            return AlsaPort(self._lib, address, name)
        except OSError as err:
            raise LaunchpadNotFound(explain_open_error(name, err)) from err

    def list_ports(self) -> list[PortInfo]:
        ports = []
        card = c_int(-1)
        while self._lib.snd_card_next(byref(card)) == 0 and card.value >= 0:
            control = c_void_p()
            if self._lib.snd_ctl_open(byref(control), f"hw:{card.value}".encode(), 0) < 0:
                continue
            try:
                ports += self._list_card(control, card.value)
            finally:
                self._lib.snd_ctl_close(control)
        return ports

    def _list_card(self, control: c_void_p, card: int) -> list[PortInfo]:
        lib = self._lib
        card_info, info = c_void_p(), c_void_p()
        lib.snd_ctl_card_info_malloc(byref(card_info))
        lib.snd_rawmidi_info_malloc(byref(info))
        ports = []
        try:
            card_name = ""
            if lib.snd_ctl_card_info(control, card_info) == 0:
                card_name = _text(lib.snd_ctl_card_info_get_name(card_info))
            device = c_int(-1)
            while (
                lib.snd_ctl_rawmidi_next_device(control, byref(device)) == 0 and device.value >= 0
            ):
                lib.snd_rawmidi_info_set_device(info, device.value)
                lib.snd_rawmidi_info_set_stream(info, STREAM_INPUT)
                lib.snd_rawmidi_info_set_subdevice(info, 0)
                if lib.snd_ctl_rawmidi_info(control, info) < 0:
                    continue
                for sub in range(lib.snd_rawmidi_info_get_subdevices_count(info)):
                    lib.snd_rawmidi_info_set_subdevice(info, sub)
                    if lib.snd_ctl_rawmidi_info(control, info) == 0:
                        name = _text(lib.snd_rawmidi_info_get_subdevice_name(info))
                        ports.append(PortInfo(card, device.value, sub, card_name, name))
        finally:
            lib.snd_ctl_card_info_free(card_info)
            lib.snd_rawmidi_info_free(info)
        return ports

    def _explain_absence(self, ports: list[PortInfo]) -> str:
        """Dit quoi vérifier, en comparant ce que voit Linux à ce que voit l'app."""
        for card in sorted(self._sys_sound.glob("card*")):
            if not _LAUNCHPAD_X.search(_read(card / "device/../product")):
                continue
            number = card.name.removeprefix("card")
            nodes = [f"controlC{number}", f"midiC{number}D0"]
            missing = [node for node in nodes if not (self._dev_snd / node).exists()]
            if missing:
                reason = f"/dev/snd/{missing[0]} n'existe pas dans l'app"
            else:
                reason = f"l'app n'a pas le droit d'ouvrir /dev/snd/{nodes[0]}"
            return (
                f"Launchpad X vu par le système (carte son {number}), mais inaccessible : "
                f"{reason}. Redémarrez l'app en laissant le Launchpad branché. "
                "Si le message revient, copiez ce journal dans un ticket."
            )
        names = sorted({port.card_name for port in ports})
        others = f" Autres appareils MIDI vus : {', '.join(names)}." if names else ""
        return (
            "Launchpad X introuvable. À vérifier : le câble USB transporte-t-il les données "
            "(certains ne font que charger) ? Le Launchpad s'allume-t-il ? Est-il branché "
            "directement sur le Raspberry Pi, ou sur un hub alimenté ? Apparaît-il dans "
            "Paramètres > Système > Matériel > Tout le matériel ?"
            f"{others} Je réessaie toutes les 2 secondes."
        )


def explain_open_error(name: str, err: OSError) -> str:
    message = f"Launchpad X trouvé sur {name}, mais impossible de l'ouvrir ({err.strerror})."
    if err.errno in (errno.EBUSY, errno.EAGAIN):
        return f"{message} Un autre programme utilise ce port : arrêtez-le."
    if err.errno in (errno.EPERM, errno.EACCES):
        return f"{message} L'accès est refusé : redémarrez l'app en laissant le Launchpad branché."
    return f"{message} Débranchez puis rebranchez le Launchpad."


def _text(value: bytes | None) -> str:
    return (value or b"").decode(errors="replace").strip()


def _read(path: Path) -> str:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""
