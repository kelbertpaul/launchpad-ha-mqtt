"""Lance le pont avec un faux Launchpad, dans un terminal.

    MQTT_HOST=localhost python tests/run_fake.py

Home Assistant voit un vrai appareil. Dans le terminal, « 0 1 » appuie sur le pad
x=0 y=1, « d » débranche, « r » rebranche, et Entrée seule redessine le Launchpad.
"""

import os
import sys
import threading
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS), str(TESTS.parent / "launchpad_x")]

from fake_launchpad import FakeLaunchpad  # noqa: E402
from launchpad_bridge import app  # noqa: E402


def draw(device: FakeLaunchpad) -> None:
    for y in range(9):
        cells = []
        for x in range(9):
            r, g, b = (value * 2 for value in device.led(x, y))
            cells.append(f"\x1b[48;2;{r};{g};{b}m · \x1b[0m")
        print("".join(cells))


def read_commands(device: FakeLaunchpad) -> None:
    for line in sys.stdin:
        match line.split():
            case ["d"]:
                device.unplug()
            case ["r"]:
                device.plug()
            case [x, y] if x.isdigit() and y.isdigit() and int(x) <= 8 and int(y) <= 8:
                if device.plugged:
                    device.press(int(x), int(y))
                    device.release(int(x), int(y))
            case _:
                draw(device)


if __name__ == "__main__":
    os.environ.setdefault("DATA_DIR", str(TESTS.parent / "data"))
    fake = FakeLaunchpad()
    threading.Thread(target=read_commands, args=(fake,), daemon=True).start()
    sys.exit(app.main(fake))
