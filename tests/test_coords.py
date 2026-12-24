import pytest
from launchpad_bridge import coords


def test_known_indexes():
    # Valeurs du schéma « Programmer mode layout » du manuel Novation, page 10.
    assert coords.to_midi(0, 0) == 91
    assert coords.to_midi(7, 0) == 98
    assert coords.to_midi(8, 0) == 99
    assert coords.to_midi(0, 1) == 81
    assert coords.to_midi(8, 1) == 89
    assert coords.to_midi(0, 8) == 11
    assert coords.to_midi(7, 8) == 18
    assert coords.to_midi(8, 8) == 19


def test_round_trip_covers_every_led_once():
    indexes = [coords.to_midi(x, y) for x, y in coords.ALL_LEDS]
    assert len(set(indexes)) == 81
    assert [coords.from_midi(i) for i in indexes] == coords.ALL_LEDS


@pytest.mark.parametrize("index", [0, 9, 10, 20, 90, 100, 127])
def test_unknown_indexes(index):
    assert coords.from_midi(index) is None


@pytest.mark.parametrize("xy", [(-1, 0), (9, 0), (0, 9)])
def test_out_of_range(xy):
    with pytest.raises(ValueError):
        coords.to_midi(*xy)


def test_frame_order_is_row_by_row_from_top_left():
    assert coords.ALL_LEDS[:2] == [(0, 0), (1, 0)]
    assert coords.ALL_LEDS[9] == (0, 1)
    assert all(coords.to_position(x, y) == i for i, (x, y) in enumerate(coords.ALL_LEDS))


def test_pads_buttons_and_logo():
    assert len(coords.ALL_INPUTS) == 80
    assert sum(coords.is_pad(*xy) for xy in coords.ALL_INPUTS) == 64
    assert coords.LOGO not in coords.ALL_INPUTS
    assert coords.label(0, 1) == "Pad x0 y1"
    assert coords.label(8, 1) == "Bouton x8 y1"
    assert len({coords.label(x, y) for x, y in coords.ALL_LEDS}) == 81


@pytest.mark.parametrize("rotation", coords.ROTATIONS)
def test_rotation_matches_the_real_geometry(rotation):
    """Tourne vraiment chaque touche autour du centre des pads, et regarde où elle tombe."""
    devices = [coords.to_device(x, y, rotation) for x, y in coords.ALL_LEDS]
    assert sorted(devices) == sorted(coords.ALL_LEDS)
    assert coords.to_device(*coords.LOGO, rotation) == coords.LOGO
    for x, y in coords.ALL_INPUTS:
        device_x, device_y = coords.to_device(x, y, rotation)
        dx, dy = device_x - 3.5, device_y - 4.5
        for _ in range(rotation // 90):
            dx, dy = -dy, dx  # un quart de tour horaire, y vers le bas
        seen_x, seen_y = dx + 3.5, dy + 4.5
        if coords.is_pad(x, y):
            assert (seen_x, seen_y) == (x, y)
        elif y == 0:  # rangée horizontale : au-dessus ou au-dessous de sa colonne
            assert seen_x == x and seen_y == (0 if rotation in (0, 270) else 9)
        else:  # colonne verticale : à droite ou à gauche de sa rangée
            assert seen_y == y and seen_x == (8 if rotation in (0, 90) else -1)
