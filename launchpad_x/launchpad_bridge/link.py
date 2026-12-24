"""Liaison avec le Launchpad : un seul thread ouvre le port, lit, écrit et
rouvre le port quand le Launchpad revient."""

import logging
import threading
import time
from collections import deque
from collections.abc import Callable

from .midi import LaunchpadNotFound, MidiBackend, MidiError, MidiPort
from .protocol import Decoder, Event, Unknown, is_setting
from .surface import Surface

_LOGGER = logging.getLogger(__name__)

RETRY_DELAY = 2.0  # secondes entre deux recherches du Launchpad
TICK = 0.25  # attente maximale, qui borne aussi la fin de l'allumage des coins
GOODBYE_TIMEOUT = 2.0


class Link:
    def __init__(
        self,
        backend: MidiBackend,
        surface: Surface,
        on_event: Callable[[Event], None],
        on_connection: Callable[[bool], None],
        flash_corners: float = 1.5,
        retry_delay: float = RETRY_DELAY,
    ) -> None:
        self._backend = backend
        self._surface = surface
        self._on_event = on_event
        self._on_connection = on_connection
        self._flash_corners = flash_corners
        self._retry_delay = retry_delay
        self._port: MidiPort | None = None
        self._settings: dict[int, bytes] = {}  # réglages d'origine, par commande
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="midi", daemon=True)
        surface.on_change = self._wake

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Éteint tout, repasse en mode Live et libère le port."""
        self._stopping.set()
        self._wake()
        if self._thread.is_alive():
            self._thread.join(GOODBYE_TIMEOUT + 2)

    def _wake(self) -> None:
        port = self._port
        if port is not None:
            port.wake()

    def _run(self) -> None:
        problem, seen = "", 0
        while not self._stopping.is_set():
            try:
                port = self._backend.open()
            except LaunchpadNotFound as err:
                # Écrit une seule fois, et seulement si le problème dure : au
                # branchement, HA met un instant à autoriser l'accès au port.
                seen = seen + 1 if str(err) == problem else 1
                problem = str(err)
                if seen == 2:
                    _LOGGER.warning("%s", problem)
                self._stopping.wait(self._retry_delay)
                continue
            except Exception:
                _LOGGER.exception("Erreur inattendue à l'ouverture du port MIDI")
                self._stopping.wait(self._retry_delay)
                continue

            problem, seen = "", 0
            _LOGGER.info("Launchpad X trouvé sur %s", port.name)
            if self._flash_corners:
                _LOGGER.info("Les coins de la grille s'allument : rouge, vert, bleu, jaune")
            self._surface.connected(self._flash_corners)
            self._flash_corners = 0  # au démarrage seulement, pas à chaque rebranchement
            self._port = port
            self._on_connection(True)
            try:
                self._session(port)
            except MidiError as err:
                _LOGGER.warning("Launchpad X débranché (%s). J'attends son retour.", err)
            except Exception:
                _LOGGER.exception("Erreur inattendue, je rouvre le port MIDI")
            finally:
                self._port = None
                self._surface.disconnected()
                port.close()
                self._on_connection(False)
            self._stopping.wait(self._retry_delay)

    def _session(self, port: MidiPort) -> None:
        decoder = Decoder()
        pending = memoryview(b"")
        while not self._stopping.is_set():
            # L'affichage suivant n'est calculé qu'une fois le précédent parti :
            # un Launchpad lent saute des images au lieu de prendre du retard.
            if not pending:
                pending = memoryview(self._surface.next_output())
            readable, writable = port.wait(TICK, bool(pending))
            if readable:
                for event in decoder.feed(port.read()):
                    if isinstance(event, Unknown) and is_setting(event.raw):
                        # Seule la première réponse compte : après un
                        # rebranchement, ce pourrait être nos propres réglages.
                        self._settings.setdefault(event.raw[6], event.raw)
                    else:
                        self._on_event(event)
            if writable and pending:
                pending = pending[port.write(bytes(pending)) :]
        self._say_goodbye(port, pending)

    def _say_goodbye(self, port: MidiPort, pending: memoryview) -> None:
        # Le message en cours doit se terminer, sinon le suivant serait illisible.
        queue = deque([pending, memoryview(self._surface.goodbye(self._settings.values()))])
        deadline = time.monotonic() + GOODBYE_TIMEOUT
        while queue and time.monotonic() < deadline:
            if not queue[0]:
                queue.popleft()
                continue
            readable, writable = port.wait(TICK, True)
            if readable:
                port.read()
            if writable:
                queue[0] = queue[0][port.write(bytes(queue[0])) :]
        if queue:
            _LOGGER.warning("Le Launchpad n'a pas accepté l'ordre d'extinction")
        else:
            _LOGGER.info("Launchpad éteint et repassé en mode Live")
