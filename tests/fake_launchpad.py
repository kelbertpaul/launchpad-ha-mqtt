"""Un faux Launchpad X, qui comprend les messages reçus et garde ce que le vrai
afficherait. Il se débranche, se rebranche, et peut être lent."""

import threading
import time

from launchpad_bridge.coords import is_pad, to_midi
from launchpad_bridge.midi import LaunchpadNotFound, MidiBackend, MidiError, MidiPort

HEADER = bytes([0xF0, 0x00, 0x20, 0x29, 0x02, 0x0C])


class FakeLaunchpad(MidiBackend):
    def __init__(self, plugged: bool = True, bytes_per_second: float = 0) -> None:
        self.plugged = plugged
        self.bytes_per_second = bytes_per_second  # 0 : sans limite
        self.opened = 0
        self.changed = threading.Condition()
        self._port: FakePort | None = None
        self.power_on()

    def power_on(self) -> None:
        """État à la mise sous tension : tout ce qui était affiché est perdu."""
        self.leds: dict[int, tuple[int, int, int]] = {}
        self.programmer = False
        self.awake = True
        self.brightness = 90
        self.aftertouch = (0, 1)
        self.text: tuple[bool, int, tuple[int, int, int], str] | None = None
        self.messages: list[bytes] = []  # SysEx reçus, sans en-tête ni fin
        self._partial = b""

    # --- Ce que fait l'utilisateur ---

    def unplug(self) -> None:
        with self.changed:
            self.plugged = False
            self.changed.notify_all()

    def plug(self) -> None:
        with self.changed:
            self.power_on()
            self.plugged = True

    def press(self, x: int, y: int, velocity: int = 100) -> None:
        if is_pad(x, y):
            self.send(bytes([0x90, to_midi(x, y), velocity]))
        else:
            self.send(bytes([0xB0, to_midi(x, y), 127]))

    def release(self, x: int, y: int) -> None:
        self.send(bytes([0x90 if is_pad(x, y) else 0xB0, to_midi(x, y), 0]))

    def send(self, data: bytes) -> None:
        with self.changed:
            assert self._port is not None, "le pont n'a pas ouvert le port"
            self._port.incoming += data
            self.changed.notify_all()

    # --- Ce qu'on voit ---

    def led(self, x: int, y: int) -> tuple[int, int, int]:
        return self.leds.get(to_midi(x, y), (0, 0, 0))

    def lit(self) -> dict[int, tuple[int, int, int]]:
        return {index: color for index, color in self.leds.items() if any(color)}

    def wait_until(self, condition, timeout: float = 3.0) -> None:
        with self.changed:
            assert self.changed.wait_for(condition, timeout), "le Launchpad n'a pas l'état attendu"

    # --- MidiBackend ---

    def open(self) -> MidiPort:
        with self.changed:
            if not self.plugged:
                raise LaunchpadNotFound("Launchpad X introuvable (faux Launchpad débranché)")
            self.opened += 1
            self._port = FakePort(self)
            self.changed.notify_all()
            return self._port

    def receive(self, data: bytes) -> None:
        self._partial += data
        while (end := self._partial.find(0xF7)) >= 0:
            message, self._partial = self._partial[: end + 1], self._partial[end + 1 :]
            assert message.startswith(HEADER), f"message illisible : {message.hex(' ')}"
            assert all(byte < 0x80 for byte in message[1:-1]), "octet de plus de 7 bits"
            self._apply(message[len(HEADER) : -1])
        self.changed.notify_all()

    def _apply(self, body: bytes) -> None:
        self.messages.append(body)
        command, data = body[0], body[1:]
        if not data and command in (0x08, 0x0B):  # demande du réglage actuel
            values = [self.brightness] if command == 0x08 else self.aftertouch
            self._port.incoming += HEADER + bytes([command, *values, 0xF7])
        elif command == 0x0E:
            self.programmer = data == b"\x01"
        elif command == 0x08:
            (self.brightness,) = data
        elif command == 0x09:
            self.awake = data == b"\x01"
        elif command == 0x0B:
            self.aftertouch = (data[0], data[1])
        elif command == 0x03:
            assert self.programmer, "LED envoyées hors du mode programmeur"
            assert len(data) % 5 == 0 and len(data) <= 81 * 5
            for i in range(0, len(data), 5):
                kind, index, r, g, b = data[i : i + 5]
                assert kind == 3
                self.leds[index] = (r, g, b)
        elif command == 0x07:
            self.text = None
            if data:
                assert data[2] == 1
                self.text = (data[0] == 1, data[1], tuple(data[3:6]), data[6:].decode("ascii"))
        else:
            raise AssertionError(f"commande inconnue : {body.hex(' ')}")


class FakePort(MidiPort):
    name = "faux Launchpad"

    def __init__(self, device: FakeLaunchpad) -> None:
        self._device = device
        self._changed = device.changed
        self.incoming = b""
        self._woken = False
        self._busy_until = 0.0

    def _alive(self) -> bool:
        return self._device.plugged and self._device._port is self

    def wait(self, timeout: float, want_write: bool) -> tuple[bool, bool]:
        deadline = time.monotonic() + timeout
        with self._changed:
            while True:
                if not self._alive():
                    raise MidiError("faux Launchpad débranché")
                now = time.monotonic()
                writable = want_write and now >= self._busy_until
                if self.incoming or writable or self._woken or now >= deadline:
                    self._woken = False
                    return bool(self.incoming), writable
                until = min(deadline, self._busy_until) if want_write else deadline
                self._changed.wait(max(0.0005, until - now))

    def read(self) -> bytes:
        with self._changed:
            data, self.incoming = self.incoming, b""
            return data

    def write(self, data: bytes) -> int:
        with self._changed:
            if not self._alive():
                raise MidiError("faux Launchpad débranché")
            if self._device.bytes_per_second:
                data = data[:48]  # comme l'USB : par petits paquets
                self._busy_until = time.monotonic() + len(data) / self._device.bytes_per_second
            self._device.receive(data)
            return len(data)

    def wake(self) -> None:
        with self._changed:
            self._woken = True
            self._changed.notify_all()

    def close(self) -> None:
        with self._changed:
            if self._device._port is self:
                self._device._port = None
