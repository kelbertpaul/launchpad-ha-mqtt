"""Interface avec le matériel.

Le reste du programme ne connaît que ces deux classes. `alsa.py` les réalise
pour un vrai Launchpad, `fake.py` pour un faux.
"""

from abc import ABC, abstractmethod


class MidiError(Exception):
    """Le port ne répond plus : le Launchpad a sans doute été débranché."""


class LaunchpadNotFound(Exception):
    """Aucun Launchpad utilisable. Le message dit quoi vérifier."""


class MidiPort(ABC):
    """Un port ouvert, en lecture et en écriture. Aucune méthode ne bloque,
    sauf `wait`. Toutes lèvent MidiError si l'appareil a disparu."""

    name: str

    @abstractmethod
    def wait(self, timeout: float, want_write: bool) -> tuple[bool, bool]:
        """Attend au plus `timeout` secondes. Renvoie (lisible, inscriptible)."""

    @abstractmethod
    def read(self) -> bytes:
        """Octets reçus, ou b"" s'il n'y en a pas."""

    @abstractmethod
    def write(self, data: bytes) -> int:
        """Envoie le début de `data`. Renvoie le nombre d'octets acceptés."""

    @abstractmethod
    def wake(self) -> None:
        """Interrompt `wait`. Peut être appelée depuis un autre thread."""

    @abstractmethod
    def close(self) -> None:
        """Termine les envois en cours et libère le port. Ne lève rien."""


class MidiBackend(ABC):
    @abstractmethod
    def open(self) -> MidiPort:
        """Cherche le Launchpad et l'ouvre, ou lève LaunchpadNotFound."""
