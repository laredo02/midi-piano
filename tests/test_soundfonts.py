"""Tests for SoundFont header parsing and MIDI listing parsing.

Run with:  python3 -m unittest discover -s tests
"""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from piano_gui.midi import connected_keyboards, hardware_ports_to_connect  # noqa: E402
from piano_gui.soundfonts import (  # noqa: E402
    find_soundfonts, piano_presets, pretty_filename, read_soundfont)


def chunk(cid, data):
    pad = b"\0" if len(data) & 1 else b""
    return cid + struct.pack("<I", len(data)) + data + pad


def make_sf2(path, name, presets):
    """Write a minimal SoundFont: INFO/INAM, a dummy sdta, pdta/phdr."""
    info = b"INFO" + chunk(b"INAM", name.encode() + b"\0")
    sdta = b"sdta" + chunk(b"smpl", b"\0" * 64)
    phdr = b""
    for bank, prog, pname in presets + [(0, 0, "EOP")]:
        phdr += pname.encode().ljust(20, b"\0") + struct.pack("<HHHIII", prog, bank, 0, 0, 0, 0)
    pdta = b"pdta" + chunk(b"phdr", phdr)
    body = b"sfbk" + chunk(b"LIST", info) + chunk(b"LIST", sdta) + chunk(b"LIST", pdta)
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", len(body)) + body)


class SoundFontTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_pretty_filename(self):
        self.assertEqual(pretty_filename("/x/SalamanderGrandPiano-V3+20200602.sf2"),
                         "Salamander Grand Piano")
        self.assertEqual(pretty_filename("upright_piano_v2.sf3"), "upright piano")

    def test_read_presets_sorted(self):
        p = os.path.join(self.dir, "a.sf2")
        make_sf2(p, "My Font", [(0, 1, "Bright"), (0, 0, "Grand")])
        name, presets = read_soundfont(p)
        self.assertEqual(name, "My Font")
        self.assertEqual(presets, [(0, 0, "Grand"), (0, 1, "Bright")])

    def test_generic_names_fall_back_to_filename(self):
        p = os.path.join(self.dir, "SalamanderGrandPiano-V3.sf2")
        make_sf2(p, "Sound Bank", [(0, 0, "Instrument")])
        name, presets = read_soundfont(p)
        self.assertEqual(name, "Salamander Grand Piano")
        self.assertEqual(presets, [(0, 0, "Salamander Grand Piano")])

    def test_not_a_soundfont(self):
        p = os.path.join(self.dir, "bad.sf2")
        with open(p, "wb") as f:
            f.write(b"RIFF\0\0\0\0WAVE")
        with self.assertRaises(ValueError):
            read_soundfont(p)

    def test_gm_fonts_only_show_pianos(self):
        p = os.path.join(self.dir, "gm.sf2")
        make_sf2(p, "GM", [(0, i, f"P{i}") for i in range(128)])
        fonts = find_soundfonts([self.dir])
        self.assertTrue(fonts[0]["gm"])
        self.assertEqual([x[1] for x in piano_presets(fonts[0], False)], list(range(8)))
        self.assertEqual(len(piano_presets(fonts[0], True)), 128)

    def test_find_skips_broken_and_duplicates(self):
        make_sf2(os.path.join(self.dir, "a.sf2"), "A", [(0, 0, "Piano")])
        os.symlink(os.path.join(self.dir, "a.sf2"), os.path.join(self.dir, "link.sf2"))
        with open(os.path.join(self.dir, "broken.sf2"), "wb") as f:
            f.write(b"nope")
        self.assertEqual([f["name"] for f in find_soundfonts([self.dir])], ["A"])


ACONNECT = """\
client 0: 'System' [type=kernel]
    0 'Timer           '
client 14: 'Midi Through' [type=kernel]
    0 'Midi Through Port-0'
\tConnecting To: 128:0
client 32: 'USB Device' [type=kernel,card=4]
    0 'USB Device MIDI 1'
\tConnecting To: 128:0
client 40: 'Other Keys' [type=kernel,card=5]
    0 'Other Keys MIDI 1'
client 128: 'FLUID Synth (12151)' [type=user,pid=12151]
    0 'Synth input port (12151:0)'
\tConnected From: 0:1, 14:0, 32:0
"""


class MidiTests(unittest.TestCase):
    def test_connected_keyboards(self):
        self.assertEqual(connected_keyboards(12151, ACONNECT), ["USB Device"])

    def test_unconnected_hardware_ports(self):
        missing, ours = hardware_ports_to_connect(12151, ACONNECT)
        self.assertEqual((missing, ours), ([(40, 0)], 128))

    def test_synth_not_running(self):
        self.assertEqual(hardware_ports_to_connect(999, ACONNECT), ([], None))


if __name__ == "__main__":
    unittest.main()
