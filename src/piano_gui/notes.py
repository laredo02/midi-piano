"""Which keys are down: parse `aseqdump` output and track note state.

Pure Python (no GTK) so it can be tested on its own.
"""
import re

NAMES = ("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")
BLACK = frozenset((1, 3, 6, 8, 10))     # pitch classes of the black keys
SUSTAIN = 64                            # damper pedal controller

_NOTE = re.compile(r"Note (on|off)\s+(\d+), note (\d+)(?:, velocity (\w+))?")
_CC = re.compile(r"Control change\s+(\d+), controller (\d+), value (\w+)")
_RESET = re.compile(r"\b(Reset|Stop)\b")


def note_name(note):
    """MIDI note number -> name with octave; middle C (60) is C4."""
    return f"{NAMES[note % 12]}{note // 12 - 1}"


def is_black(note):
    return note % 12 in BLACK


def _num(text):
    try:
        return int(text, 0)
    except (TypeError, ValueError):
        return 0


def parse_aseqdump_line(line):
    """Turn one line of `aseqdump` output into an event tuple, or None.

    ("on", channel, note, velocity)   velocity 0 already turned into "off"
    ("off", channel, note)
    ("cc", channel, controller, value)
    ("reset",)                        system reset / stop: forget everything
    """
    m = _NOTE.search(line)
    if m:
        ch, note = int(m.group(2)), int(m.group(3))
        vel = _num(m.group(4)) if m.group(4) else 0
        if m.group(1) == "on" and vel > 0:
            return ("on", ch, note, vel)
        return ("off", ch, note)
    m = _CC.search(line)
    if m:
        return ("cc", int(m.group(1)), int(m.group(2)), _num(m.group(3)))
    if _RESET.search(line) and line.lstrip()[:1].isdigit():
        return ("reset",)
    return None


class KeyState:
    """Keys held down and keys still ringing because of the sustain pedal."""

    def __init__(self):
        self.held = {}          # (channel, note) -> velocity
        self.sustained = set()  # (channel, note) released while the pedal was down
        self.pedal = set()      # channels with the pedal down

    def apply(self, ev):
        """Update from a parsed event. Returns True if the picture changed."""
        kind = ev[0]
        if kind == "on":
            _, ch, note, vel = ev
            self.sustained.discard((ch, note))
            self.held[(ch, note)] = vel
            return True
        if kind == "off":
            _, ch, note = ev
            if self.held.pop((ch, note), None) is None:
                return False
            if ch in self.pedal:
                self.sustained.add((ch, note))
            return True
        if kind == "cc":
            _, ch, ctrl, val = ev
            if ctrl == SUSTAIN:
                if val >= 64:
                    if ch in self.pedal:
                        return False
                    self.pedal.add(ch)
                else:
                    if ch not in self.pedal:
                        return False
                    self.pedal.discard(ch)
                    self.sustained = {k for k in self.sustained if k[0] != ch}
                return True
            if ctrl in (120, 123):          # all sound off / all notes off
                self.held = {k: v for k, v in self.held.items() if k[0] != ch}
                self.sustained = {k for k in self.sustained if k[0] != ch}
                return True
            return False
        if kind == "reset":
            self.clear()
            return True
        return False

    def clear(self):
        self.held.clear()
        self.sustained.clear()
        self.pedal.clear()

    def notes(self):
        """{note: velocity} of keys down, merged over channels."""
        out = {}
        for (_, note), vel in self.held.items():
            out[note] = max(vel, out.get(note, 0))
        return out

    def ringing(self):
        """Notes sounding only because of the pedal."""
        down = {n for _, n in self.held}
        return {n for _, n in self.sustained if n not in down}

    @property
    def pedal_down(self):
        return bool(self.pedal)


# ---- playing from the computer keyboard
#
# Hardware keycodes (evdev + 8), so the keys sit in the same place whatever
# the layout: the home row A S D F G H J K L Ñ ' plays the white keys and
# the row above (W E · T Y U · O P · ]) the black keys between them, like
# on a piano. The labels drawn on the keys come from the active layout.
COMPUTER_KEYS = {
    38: 0, 39: 2, 40: 4, 41: 5, 42: 7, 43: 9, 44: 11,        # A S D F G H J
    45: 12, 46: 14, 47: 16, 48: 17,                          # K L Ñ '
    25: 1, 26: 3, 28: 6, 29: 8, 30: 10,                      # W E T Y U
    32: 13, 33: 15, 35: 18,                                  # O P ]
}
OCTAVE_KEYS = {10 + i: i + 1 for i in range(7)}             # 1..7 pick the octave
OCTAVE_DOWN, OCTAVE_UP = 52, 53                              # Z, X
PEDAL_KEY = 65                                               # Space
MIN_OCTAVE, MAX_OCTAVE = 1, 7
DEFAULT_OCTAVE = 4                                           # A plays middle C


def computer_key_note(keycode, octave):
    """MIDI note for a computer key, or None. A plays C of `octave`."""
    offset = COMPUTER_KEYS.get(keycode)
    if offset is None:
        return None
    note = 12 * (octave + 1) + offset
    return note if 0 <= note <= 127 else None
