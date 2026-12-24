import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Broker:
    """Un vrai Mosquitto, sur un port libre de cette machine."""

    def __init__(self, executable: str, folder: Path) -> None:
        self._executable = executable
        self.port = _free_port()
        self._config = folder / "mosquitto.conf"
        self._config.write_text(f"listener {self.port} 127.0.0.1\nallow_anonymous true\n")
        self._process: subprocess.Popen | None = None

    def start(self) -> None:
        self._process = subprocess.Popen(
            [self._executable, "-c", self._config],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", self.port)) == 0:
                    return
            time.sleep(0.05)
        raise RuntimeError("Mosquitto ne démarre pas")

    def stop(self) -> None:
        self._process.terminate()
        self._process.wait(5)


@pytest.fixture
def broker(tmp_path):
    executable = os.environ.get("MOSQUITTO") or shutil.which(
        "mosquitto", path=f"{os.environ['PATH']}:/usr/sbin:/usr/local/sbin"
    )
    if executable is None:
        if os.environ.get("CI"):
            pytest.fail("Mosquitto doit être installé sur la CI")
        pytest.skip("Mosquitto n'est pas installé")
    broker = Broker(executable, tmp_path)
    broker.start()
    yield broker
    broker.stop()
