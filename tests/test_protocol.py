from launchpad_bridge import protocol
from launchpad_bridge.protocol import Decoder, Press, Pressure, Release, Unknown


def test_sent_messages():
    def body(message):
        assert message[:6].hex() == "f0002029020c" and message[-1] == 0xF7
        return message[6:-1].hex(" ")

    assert body(protocol.PROGRAMMER_MODE) == "0e 01"
    assert body(protocol.LIVE_MODE) == "0e 00"
    assert body(protocol.AFTERTOUCH_OFF) == "0b 02 00"
    assert body(protocol.STOP_TEXT) == "07"
    assert body(protocol.leds([(81, (127, 0, 1)), (99, (0, 2, 3))])) == (
        "03 03 51 7f 00 01 03 63 00 02 03"
    )
    assert body(protocol.scroll_text("Hi", (255, 0, 128), 7, True)) == "07 01 07 01 7f 00 40 48 69"
    assert body(protocol.scroll_text("a", (0, 0, 0), -1, False)) == "07 00 7f 01 00 00 00 61"


def test_brightness_spans_the_whole_range():
    levels = [protocol.brightness(value)[7] for value in range(1, 256)]
    assert levels[0] == 0 and levels[-1] == 127
    assert levels == sorted(levels)


def test_colors_fit_in_seven_bits():
    assert [protocol.to_7bit(v) for v in (0, 128, 255, 300, -5)] == [0, 64, 127, 127, 0]


def test_text_is_reduced_to_ascii():
    assert protocol.to_ascii("Été à l’œuvre… 20 € 🎉\n") == "Ete a l'oeuvre... 20 EUR "


def test_presses_and_releases():
    decoder = Decoder()
    assert decoder.feed(bytes([0x90, 81, 64])) == [Press(0, 1, 64)]
    assert decoder.feed(bytes([0x90, 81, 0])) == [Release(0, 1)]
    assert decoder.feed(bytes([0x80, 81, 64])) == [Release(0, 1)]
    assert decoder.feed(bytes([0xB0, 91, 127])) == [Press(0, 0, 127)]
    assert decoder.feed(bytes([0xB0, 19, 0])) == [Release(8, 8)]
    assert decoder.feed(bytes([0xA0, 18, 33])) == [Pressure(7, 8, 33)]


def test_stream_cut_anywhere():
    data = bytes([0x90, 11, 10, 0xB0, 89, 127, 0x90, 11, 0])
    whole = Decoder().feed(data)
    assert whole == [Press(0, 8, 10), Press(8, 1, 127), Release(0, 8)]
    for cut in range(len(data)):
        decoder = Decoder()
        assert decoder.feed(data[:cut]) + decoder.feed(data[cut:]) == whole


def test_running_status_and_realtime_bytes():
    data = bytes([0x90, 11, 0xF8, 10, 12, 20, 0xFE])
    assert Decoder().feed(data) == [Press(0, 8, 10), Press(1, 8, 20)]


def test_unknown_messages_are_reported_and_skipped():
    decoder = Decoder()
    sysex = bytes([0xF0, 0x7E, 0, 6, 2, 0xF7])
    assert decoder.feed(sysex + bytes([0x90, 11, 1])) == [Unknown(sysex), Press(0, 8, 1)]
    assert decoder.feed(bytes([0xB0, 99, 127])) == [Unknown(bytes([0xB0, 99, 127]))]  # logo
    assert decoder.feed(bytes([0x90, 10, 127])) == [Unknown(bytes([0x90, 10, 127]))]
    assert decoder.feed(bytes([0xC0, 5])) == [Unknown(bytes([0xC0, 5]))]
    assert Decoder().feed(bytes([5, 6])) == []  # données sans message


def test_interrupted_sysex_does_not_hide_the_next_message():
    assert Decoder().feed(bytes([0xF0, 1, 2, 0x90, 11, 9])) == [Press(0, 8, 9)]
