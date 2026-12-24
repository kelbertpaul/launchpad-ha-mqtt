"""Affichage et liaison MIDI, avec le faux Launchpad et sans MQTT."""

import time

import pytest
from fake_launchpad import FakeLaunchpad
from launchpad_bridge.coords import ALL_LEDS, to_midi
from launchpad_bridge.link import Link
from launchpad_bridge.protocol import Press
from launchpad_bridge.surface import BLACK, WHITE, Led, Surface

RED, GREEN = (255, 0, 0), (0, 255, 0)
RED7, GREEN7 = (127, 0, 0), (0, 127, 0)


@pytest.fixture
def start():
    links = []

    def _start(device, surface=None, flash=0.0):
        surface = surface or Surface()
        events, connections = [], []
        link = Link(device, surface, events.append, connections.append, flash, retry_delay=0.05)
        link.events, link.connections = events, connections
        links.append(link)
        link.start()
        return surface, link

    yield _start
    for link in links:
        link.stop()


def led_messages(device):
    return [m for m in device.messages if m[0] == 0x03]


def test_startup_sequence(start):
    device = FakeLaunchpad()
    start(device)
    device.wait_until(lambda: len(device.leds) == 81)
    # Lecture des réglages d'abord, puis mode programmeur avant tout le reste.
    assert device.messages[:3] == [b"\x08", b"\x0b", b"\x0e\x01"]
    assert device.aftertouch == (2, 0)
    assert device.awake and device.brightness == 127
    assert not device.lit()


def test_corners_flash_then_colors_come_back(start):
    device, surface = FakeLaunchpad(), Surface()
    surface.set_leds([(0, 1, GREEN), (3, 3, GREEN)])
    start(device, surface, flash=0.2)
    device.wait_until(lambda: len(device.lit()) == 5)
    assert device.led(0, 1) == RED7
    assert len({device.led(*xy) for xy in [(0, 1), (7, 1), (0, 8), (7, 8)]}) == 4
    device.wait_until(lambda: len(device.lit()) == 2)
    assert device.led(0, 1) == GREEN7


def test_only_changed_leds_are_sent(start):
    device = FakeLaunchpad()
    surface, _ = start(device)
    device.wait_until(lambda: len(device.leds) == 81)
    device.messages.clear()
    surface.set_leds([(0, 1, RED)])
    device.wait_until(lambda: device.led(0, 1) == RED7)
    surface.set_leds([(0, 1, RED), (1, 1, GREEN)])
    device.wait_until(lambda: device.led(1, 1) == GREEN7)
    assert led_messages(device) == [
        bytes([3, 3, to_midi(0, 1), *RED7]),
        bytes([3, 3, to_midi(1, 1), *GREEN7]),
    ]


def test_power_off_keeps_colors_even_when_a_pad_is_touched(start):
    device = FakeLaunchpad()
    surface, link = start(device)
    surface.set_leds([(2, 2, RED)])
    device.wait_until(lambda: device.led(2, 2) == RED7)
    surface.set_power(False)
    device.wait_until(lambda: not device.lit())
    # La veille (09 00) se terminerait au premier appui : elle n'est pas utilisée.
    assert b"\x09\x00" not in device.messages
    surface.set_leds([(3, 3, GREEN)])
    device.press(2, 2)
    device.wait_until(lambda: link.events == [Press(2, 2, 100)])
    assert not device.lit()
    surface.set_power(True, 128)
    device.wait_until(lambda: len(device.lit()) == 2 and device.brightness == 64)
    assert device.led(2, 2) == RED7 and device.led(3, 3) == GREEN7


def test_replug_restores_everything(start):
    device = FakeLaunchpad()
    surface, link = start(device)
    surface.set_power(True, 100)
    surface.set_leds([(4, 4, RED)])
    surface.show_text("Bonjour", RED, 7, loop=True)
    device.wait_until(lambda: device.led(4, 4) == RED7 and device.text)

    device.unplug()
    device.wait_until(lambda: link.connections == [True, False])
    surface.set_leds([(5, 5, GREEN)])  # reçu pendant l'absence
    assert not surface.show_text("perdu", RED, 7, loop=False)
    surface.show_text("Encore", RED, 7, loop=True)
    time.sleep(0.2)
    device.plug()

    device.wait_until(lambda: len(device.leds) == 81)
    assert device.programmer and device.opened == 2
    assert device.led(4, 4) == RED7 and device.led(5, 5) == GREEN7
    assert device.brightness == round(99 * 127 / 254)
    assert device.text[3] == "Encore"
    assert link.connections == [True, False, True]
    device.press(0, 0)
    device.wait_until(lambda: Press(0, 0, 127) in link.events)


def test_absent_at_startup_then_plugged(start, caplog):
    device = FakeLaunchpad(plugged=False)
    surface, _ = start(device)
    surface.set_leds([(0, 1, RED)])
    time.sleep(0.3)
    assert sum("introuvable" in r.message for r in caplog.records) == 1  # pas de répétition
    device.plug()
    device.wait_until(lambda: device.led(0, 1) == RED7)


def test_unplugged_in_the_middle_of_a_message(start):
    device = FakeLaunchpad(bytes_per_second=2000)
    surface, _ = start(device)
    device.wait_until(lambda: bool(device._partial))
    device.unplug()
    device.bytes_per_second = 0
    device.plug()
    surface.set_leds([(1, 1, RED)])
    device.wait_until(lambda: device.led(1, 1) == RED7)


def frame(n):
    return [((n * 7 + i) % 256, n % 256, i) for i in range(81)]


def seven_bits(color):
    return tuple(round(c * 127 / 255) for c in color)


def shows(device, colors):
    return all(device.led(*xy) == seven_bits(c) for xy, c in zip(ALL_LEDS, colors, strict=True))


def test_slow_launchpad_skips_frames_without_lagging(start):
    # Ce Launchpad affiche 19 images par seconde, on lui en envoie 100.
    device = FakeLaunchpad(bytes_per_second=8000)
    surface, link = start(device)
    device.wait_until(lambda: len(device.leds) == 81)
    device.messages.clear()
    for n in range(50):
        surface.set_frame(frame(n))
        time.sleep(0.01)
    device.press(0, 1)
    sent = time.monotonic()
    device.wait_until(lambda: link.events)
    assert time.monotonic() - sent < 0.05  # les appuis passent pendant ce temps
    device.wait_until(lambda: shows(device, frame(49)))
    # Au pire : la fin du message en cours, puis la dernière image.
    assert time.monotonic() - sent < 0.25
    assert len(led_messages(device)) < 25  # la moitié au moins a été sautée


def test_fast_launchpad_shows_every_frame_at_25_fps(start):
    device = FakeLaunchpad()
    surface, _ = start(device)
    device.wait_until(lambda: len(device.leds) == 81)
    for n in range(25):
        start_time = time.monotonic()
        surface.set_frame(frame(n))
        device.wait_until(lambda n=n: shows(device, frame(n)), timeout=0.04)
        time.sleep(max(0, 0.04 - (time.monotonic() - start_time)))


def test_stop_turns_off_and_goes_back_to_live_mode(start):
    device = FakeLaunchpad(bytes_per_second=20000)
    surface, link = start(device)
    surface.set_frame([RED] * 81)
    device.wait_until(lambda: len(device.lit()) > 0)
    surface.set_frame([GREEN] * 81)  # l'arrêt tombe au milieu d'une image
    link.stop()
    assert not device.lit() and not device.programmer
    assert device.messages[-1] == b"\x0e\x00"
    assert surface.snapshot()[0].output == GREEN  # couleurs gardées pour la suite


def test_stop_restores_the_settings_found_at_startup(start):
    device = FakeLaunchpad()
    surface, link = start(device)
    device.wait_until(lambda: device.brightness == 127 and device.aftertouch == (2, 0))
    device.press(0, 1)
    device.wait_until(lambda: link.events == [Press(0, 1, 100)])  # réponses non transmises
    # Un Launchpad qui aurait retenu nos réglages après un rebranchement.
    device.unplug()
    device.wait_until(lambda: link.connections == [True, False])
    device.plug()
    device.brightness, device.aftertouch = 127, (2, 0)
    device.wait_until(lambda: device.opened == 2 and len(device.leds) == 81)
    link.stop()
    assert device.brightness == 90 and device.aftertouch == (0, 1)
    assert device.messages[-1] == b"\x0e\x00"


def test_stop_while_unplugged_is_quick(start):
    _, link = start(FakeLaunchpad(plugged=False))
    before = time.monotonic()
    link.stop()
    assert time.monotonic() - before < 0.5


@pytest.mark.parametrize("color", [(255, 0, 0), (40, 0, 0), (1, 2, 3), (200, 199, 17), (0, 0, 1)])
def test_raw_colors_are_displayed_exactly(color):
    assert Led().with_output(color).output == color


def test_led_dimmed_to_black_comes_back_at_full_brightness():
    led = Led().with_output((255, 0, 0)).with_output((2, 0, 0)).with_output(BLACK)
    assert led == Led(False, (255, 0, 0), 255)


def test_state_survives_a_restart():
    surface, copy = Surface(), Surface()
    surface.turn_on((0, 0, 255))
    surface.set_leds([(1, 2, (10, 20, 30))])
    surface.set_power(False, 80)
    copy.load(surface.dump())
    assert copy.snapshot() == surface.snapshot()
    assert (copy.on, copy.brightness, copy.fill) == (False, 80, (0, 0, 255))
    old = surface.dump()
    del old["fill"]  # état enregistré par la version 0.1.0
    copy.load(old)
    assert copy.snapshot() == surface.snapshot() and copy.fill == WHITE
    for broken in ({}, {"on": True, "brightness": 9, "leds": []}, {"leds": [[1, 2]]}):
        with pytest.raises((ValueError, KeyError, TypeError)):
            copy.load(broken)
