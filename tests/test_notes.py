"""Tests for the keyboard window's note tracking (no audio or GTK needed)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from piano_gui.midi import sources_to_mirror  # noqa: E402
from piano_gui.notes import (  # noqa: E402
    KeyState, computer_key_note, is_black, note_name, parse_aseqdump_line)

# Lines as printed by aseqdump 1.2.x (legacy client, raw view).
DUMP = """\
Waiting for data at port 129:0. Press Ctrl+C to end.
Source  Event                  Ch  Data
 32:0   Note on                 0, note 60, velocity 100
 32:0   Note on                 0, note 64, velocity 0
 32:0   Note off                0, note 62, velocity 64
 32:0   Control change          0, controller 64, value 127
 32:0   Pitch bend              0, value 12
 32:0   Reset
"""


class ParseTests(unittest.TestCase):
    def test_lines(self):
        events = [parse_aseqdump_line(line) for line in DUMP.splitlines()]
        self.assertEqual(events, [
            None, None,
            ("on", 0, 60, 100),
            ("off", 0, 64),          # note on with velocity 0 is a note off
            ("off", 0, 62),
            ("cc", 0, 64, 127),
            None,
            ("reset",),
        ])

    def test_note_names(self):
        self.assertEqual(note_name(60), "C4")
        self.assertEqual(note_name(21), "A0")
        self.assertEqual(note_name(108), "C8")
        self.assertEqual(note_name(61), "C♯4")
        self.assertTrue(is_black(61))
        self.assertFalse(is_black(64))


class KeyStateTests(unittest.TestCase):
    def test_press_and_release(self):
        s = KeyState()
        self.assertTrue(s.apply(("on", 0, 60, 90)))
        self.assertTrue(s.apply(("on", 0, 64, 40)))
        self.assertEqual(s.notes(), {60: 90, 64: 40})
        self.assertTrue(s.apply(("off", 0, 60)))
        self.assertEqual(s.notes(), {64: 40})
        self.assertFalse(s.apply(("off", 0, 60)))   # already up: nothing to redraw

    def test_sustain_pedal(self):
        s = KeyState()
        s.apply(("cc", 0, 64, 127))
        self.assertTrue(s.pedal_down)
        s.apply(("on", 0, 60, 90))
        s.apply(("off", 0, 60))
        self.assertEqual(s.notes(), {})
        self.assertEqual(s.ringing(), {60})
        s.apply(("on", 0, 60, 70))                  # struck again while ringing
        self.assertEqual(s.ringing(), set())
        s.apply(("off", 0, 60))
        s.apply(("cc", 0, 64, 0))
        self.assertFalse(s.pedal_down)
        self.assertEqual(s.ringing(), set())

    def test_all_notes_off_and_reset(self):
        s = KeyState()
        s.apply(("on", 0, 60, 90))
        s.apply(("on", 1, 72, 90))
        s.apply(("cc", 0, 123, 0))
        self.assertEqual(s.notes(), {72: 90})
        s.apply(("reset",))
        self.assertEqual(s.notes(), {})

    def test_same_note_on_two_channels(self):
        s = KeyState()
        s.apply(("on", 0, 60, 50))
        s.apply(("on", 1, 60, 100))
        self.assertEqual(s.notes(), {60: 100})
        s.apply(("off", 1, 60))
        self.assertEqual(s.notes(), {60: 50})


class ComputerKeyTests(unittest.TestCase):
    def test_home_row_is_white_keys(self):
        a, s, d, f, j, k, l, enye = 38, 39, 40, 41, 44, 45, 46, 47
        self.assertEqual([computer_key_note(c, 4) for c in (a, s, d, f, j, k, l, enye)],
                         [60, 62, 64, 65, 71, 72, 74, 76])
        self.assertTrue(all(not is_black(computer_key_note(c, 4))
                            for c in (a, s, d, f, j, k, l, enye)))

    def test_row_above_is_black_keys(self):
        w, e, t, y, u, o, p = 25, 26, 28, 29, 30, 32, 33
        notes = [computer_key_note(c, 4) for c in (w, e, t, y, u, o, p)]
        self.assertEqual(notes, [61, 63, 66, 68, 70, 73, 75])
        self.assertTrue(all(is_black(n) for n in notes))

    def test_octave_and_unmapped(self):
        self.assertEqual(computer_key_note(38, 1), 24)     # A in octave 1 = C1
        self.assertIsNone(computer_key_note(27, 4))        # R: no black key E-F
        self.assertIsNone(computer_key_note(31, 4))        # I: no black key B-C


ACONNECT = """\
client 0: 'System' [type=kernel]
    0 'Timer           '
client 14: 'Midi Through' [type=kernel]
    0 'Midi Through Port-0'
\tConnecting To: 128:0
client 32: 'USB Device' [type=kernel,card=4]
    0 'USB Device MIDI 1'
\tConnecting To: 128:0, 129:0
client 128: 'FLUID Synth (12151)' [type=user,pid=12151]
    0 'Synth input port (12151:0)'
\tConnected From: 0:1, 14:0, 32:0[real:0], 130:0
client 129: 'aseqdump' [type=user,pid=4242]
    0 'aseqdump'
\tConnected From: 32:0
client 130: 'VMPK Output' [type=user,pid=777]
    0 'out'
\tConnecting To: 128:0
"""


class MirrorTests(unittest.TestCase):
    def test_wires_what_the_synth_hears(self):
        self.assertEqual(sources_to_mirror(12151, 4242, ACONNECT),
                         ([(14, 0), (130, 0)], 129))

    def test_monitor_or_synth_missing(self):
        self.assertEqual(sources_to_mirror(12151, 1, ACONNECT), ([], None))
        self.assertEqual(sources_to_mirror(1, 4242, ACONNECT), ([], 129))


if __name__ == "__main__":
    unittest.main()
