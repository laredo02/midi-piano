"""A second window that draws an 88-key keyboard and lights up what you play.

Notes come from an `aseqdump` process that is wired to the same MIDI ports
as FluidSynth (see midi.mirror_into_monitor), so the window shows exactly
what the synth hears.
"""
import shutil
import subprocess
import threading

import gi

gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Adw, Gdk, GLib, Graphene, Gsk, Gtk, Pango  # noqa: E402

from .notes import (  # noqa: E402
    COMPUTER_KEYS, DEFAULT_OCTAVE, MAX_OCTAVE, MIN_OCTAVE, OCTAVE_DOWN, OCTAVE_KEYS,
    OCTAVE_UP, PEDAL_KEY, KeyState, computer_key_note, is_black, note_name,
    parse_aseqdump_line)

LOWEST, HIGHEST = 21, 108          # A0 .. C8, a full piano
FALLBACK_ACCENT = "#3584e4"
PLAY_CHANNEL = 15                  # synth channel for mouse / computer-key notes
LOCAL = "local"                    # their "channel" in KeyState, apart from MIDI
KEY_VELOCITY = 100


class NoteMonitor:
    """Run `aseqdump` and pass parsed note events to on_event in the GTK thread."""

    def __init__(self, on_event):
        self.on_event = on_event
        self.proc = None

    def start(self):
        cmd = ["aseqdump"]
        if shutil.which("stdbuf"):           # one line per event, no buffering delay
            cmd = ["stdbuf", "-oL"] + cmd
        try:
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL, text=True, bufsize=1, errors="replace")
        except OSError:
            self.proc = None
            return False
        threading.Thread(target=self._reader, daemon=True).start()
        return True

    @property
    def pid(self):
        return self.proc.pid if self.running else None

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def _reader(self):
        for line in self.proc.stdout:
            ev = parse_aseqdump_line(line)
            if ev:
                GLib.idle_add(self.on_event, ev)
        GLib.idle_add(self.on_event, ("stopped",))

    def stop(self):
        if self.running:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def _rgba(r, g, b, a=1.0):
    c = Gdk.RGBA()
    c.red, c.green, c.blue, c.alpha = r, g, b, a
    return c


def _accent():
    sm = Adw.StyleManager.get_default()
    if hasattr(sm, "get_accent_color_rgba"):     # libadwaita 1.6+
        return sm.get_accent_color_rgba()
    rgba = Gdk.RGBA()
    rgba.parse(FALLBACK_ACCENT)
    return rgba


# Keep a reference to each Graphene struct: the value returned by .init() is
# a second wrapper, and the original is freed as soon as it goes out of scope.
def _graphene(cls, *args):
    obj = cls()
    obj.init(*args)
    return obj


def _rect(x, y, w, h):
    return _graphene(Graphene.Rect, x, y, w, h)


def _key_shape(x, y, w, h, r):
    """Rectangle with rounded bottom corners."""
    square, round_ = _graphene(Graphene.Size, 0, 0), _graphene(Graphene.Size, r, r)
    return _graphene(Gsk.RoundedRect, _rect(x, y, w, h), square, square, round_, round_)


def _keyboard_device():
    seat = Gdk.Display.get_default().get_default_seat()
    return seat.get_keyboard() if seat else None


def _active_layout():
    kbd = _keyboard_device()
    if kbd is not None and hasattr(kbd, "get_active_layout_index"):   # GTK 4.18+
        return max(0, kbd.get_active_layout_index())
    return 0


def _key_labels():
    """{keycode: character it types on the active layout}, e.g. 47 -> 'Ñ'."""
    labels = {}
    display = Gdk.Display.get_default()
    group = _active_layout()
    for code in COMPUTER_KEYS:
        try:
            ok, keys, keyvals = display.map_keycode(code)
        except (TypeError, AttributeError):
            ok = False
        if not ok:
            continue
        # On GNOME/Wayland the keymap only holds the active layout (group 0),
        # so fall back to group 0 when the active index isn't there.
        chars = {key.group: chr(Gdk.keyval_to_unicode(kv) or 0)
                 for key, kv in zip(keys, keyvals) if key.level == 0}
        ch = chars.get(group, chars.get(0, ""))
        if ch.isprintable() and ch.strip():
            labels[code] = ch.upper()
    return labels


WHITE = (0.98, 0.98, 0.97)
BLACK = (0.13, 0.13, 0.14)


class KeyboardView(Gtk.Widget):
    """Draws the keys with GTK's snapshot API (no cairo bindings needed).

    Mouse: press a key to play it, drag across keys for a glissando. Hitting
    a key further down (towards you) plays it louder.
    """

    def __init__(self, on_mouse_note):
        super().__init__(hexpand=True, vexpand=True)
        self.down = {}          # note -> velocity
        self.ringing = set()    # notes held by the pedal
        self.hints = {}         # note -> computer key label
        self.whites = [n for n in range(LOWEST, HIGHEST + 1) if not is_black(n)]
        self.white_index = {n: i for i, n in enumerate(self.whites)}
        self.font = Pango.FontDescription.from_string("Sans")
        Adw.StyleManager.get_default().connect("notify", lambda *_: self.queue_draw())

        self.on_mouse_note = on_mouse_note   # (note, velocity) or (None, 0) to stop
        self.mouse_note = None
        self.drag_start = (0, 0)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._drag_begin)
        drag.connect("drag-update", self._drag_update)
        drag.connect("drag-end", self._drag_end)
        self.add_controller(drag)

    def show_notes(self, down, ringing):
        self.down, self.ringing = down, ringing
        self.queue_draw()

    def show_hints(self, hints):
        self.hints = hints
        self.queue_draw()

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return 360, 1100, -1, -1
        return 80, 170, -1, -1

    # ---- geometry
    def _geometry(self):
        ww = self.get_width() / len(self.whites)
        wh = self.get_height()
        return ww, wh, ww * 0.6, wh * 0.62

    def _black_x(self, note, ww, bw):
        return (self.white_index[note - 1] + 1) * ww - bw / 2

    def note_at(self, x, y):
        """(note, velocity) under a point, or (None, 0)."""
        ww, wh, bw, bh = self._geometry()
        if not (0 <= y < wh) or ww <= 0:
            return None, 0
        if y < bh:
            for note in range(LOWEST, HIGHEST + 1):
                if is_black(note):
                    bx = self._black_x(note, ww, bw)
                    if bx <= x < bx + bw:
                        return note, self._velocity(y, bh)
        i = int(x // ww)
        if 0 <= i < len(self.whites):
            return self.whites[i], self._velocity(y, wh)
        return None, 0

    @staticmethod
    def _velocity(y, length):
        return max(1, min(127, int(45 + 82 * y / length)))

    # ---- mouse
    def _mouse(self, x, y):
        note, vel = self.note_at(x, y)
        if note != self.mouse_note:
            self.mouse_note = note
            self.on_mouse_note(note, vel)

    def _drag_begin(self, gesture, x, y):
        self.drag_start = (x, y)
        self.mouse_note = None
        self._mouse(x, y)

    def _drag_update(self, gesture, dx, dy):
        self._mouse(self.drag_start[0] + dx, self.drag_start[1] + dy)

    def _drag_end(self, gesture, dx, dy):
        self.mouse_note = None
        self.on_mouse_note(None, 0)

    # ---- drawing
    def _colour(self, base, note, accent):
        """A key's own colour, or blended towards the accent if it's sounding."""
        if note in self.down:
            strength = 0.55 + 0.45 * self.down[note] / 127
        elif note in self.ringing:
            strength = 0.3
        else:
            return _rgba(*base)
        return _rgba(*(base[i] + (c - base[i]) * strength
                       for i, c in enumerate((accent.red, accent.green, accent.blue))))

    def _key(self, snap, shape, colour, border=None):
        snap.push_rounded_clip(shape)
        snap.append_color(colour, shape.bounds)
        snap.pop()
        if border:
            snap.append_border(shape, [1, 1, 1, 1], [border] * 4)

    def do_snapshot(self, snap):
        ww, wh, bw, bh = self._geometry()
        accent = _accent()
        edge = _rgba(0, 0, 0, 0.35)

        for i, note in enumerate(self.whites):
            x = i * ww
            self._key(snap, _key_shape(x, 0, ww, wh, ww * 0.12),
                      self._colour(WHITE, note, accent), edge)
            lit = note in self.down or note in self.ringing
            bottom = wh - ww * 0.25
            if note % 12 == 0 and ww >= 13:          # label every C
                self._text(snap, note_name(note), x, ww, bottom,
                           _rgba(0, 0, 0, 0.75 if lit else 0.4), 0.42)
            if note in self.hints and ww >= 11:      # computer key, one row up
                hint_bottom = bottom - min(ww * 0.42, 13) * 1.3 - ww * 0.15
                self._text(snap, self.hints[note], x, ww, hint_bottom,
                           _rgba(accent.red * 0.6, accent.green * 0.6, accent.blue * 0.6, 0.9),
                           0.5, bold=True)

        # Black keys sit on the line between two white keys.
        for note in range(LOWEST, HIGHEST + 1):
            if is_black(note):
                x = self._black_x(note, ww, bw)
                self._key(snap, _key_shape(x, 0, bw, bh, bw * 0.15),
                          self._colour(BLACK, note, accent))
                if note in self.hints and ww >= 11:
                    self._text(snap, self.hints[note], x, bw, bh - bw * 0.3,
                               _rgba(1, 1, 1, 0.8), 0.75, bold=True)

        # Felt strip along the top
        snap.append_color(_rgba(0.55, 0.12, 0.12),
                          _rect(0, 0, self.get_width(), max(2, wh * 0.03)))

    def _text(self, snap, text, x, width, bottom, colour, scale, bold=False):
        """Centre text over [x, x+width], its box ending at bottom."""
        self.font.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.NORMAL)
        self.font.set_absolute_size(min(width * scale, 13) * Pango.SCALE)
        layout = self.create_pango_layout(text)
        layout.set_font_description(self.font)
        tw, th = layout.get_pixel_size()
        snap.save()
        snap.translate(_graphene(Graphene.Point, x + (width - tw) / 2, bottom - th))
        snap.append_layout(layout, colour)
        snap.restore()


class KeyboardWindow(Adw.Window):
    """Separate, resizable window; hides instead of closing.

    Shows what the MIDI keyboard plays, and can be played itself with the
    mouse or the computer keyboard (see notes.COMPUTER_KEYS).
    """

    def __init__(self, app, engine, octave=DEFAULT_OCTAVE, on_octave=None):
        super().__init__(application=app, title="Keys")
        self.set_default_size(1200, 260)
        self.set_hide_on_close(True)
        self.engine = engine
        self.on_octave = on_octave
        self.state = KeyState()
        self.closing = False
        self.octave = max(MIN_OCTAVE, min(MAX_OCTAVE, octave))
        self.key_notes = {}      # keycode held -> note it started
        self.mouse_note = None
        self.space_pedal = False
        self.labels = _key_labels()

        self.heading = Adw.WindowTitle(title="Keys", subtitle="Play something")
        header = Adw.HeaderBar(title_widget=self.heading)
        self.pedal = Gtk.Label(label="Pedal", visible=False)
        self.pedal.add_css_class("accent")
        self.pedal.add_css_class("heading")
        header.pack_end(self.pedal)

        octave_box = Gtk.Box(css_classes=["linked"])
        down = Gtk.Button(icon_name="list-remove-symbolic", tooltip_text="Octave down (Z)")
        down.connect("clicked", lambda *_: self.set_octave(self.octave - 1))
        up = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Octave up (X)")
        up.connect("clicked", lambda *_: self.set_octave(self.octave + 1))
        self.octave_label = Gtk.Label(width_chars=9)
        for w in (down, self.octave_label, up):
            w.set_focusable(False)            # keep Space and letters for playing
            octave_box.append(w)
        octave_box.set_tooltip_text(
            "Play with the computer keyboard: the A S D F… row is the white keys, "
            "W E T Y U… the black ones. 1–7 or Z / X change octave, Space is the pedal.")
        header.pack_start(octave_box)

        self.view = KeyboardView(self._on_mouse_note)
        frame = Gtk.Box(margin_start=8, margin_end=8, margin_bottom=8)
        frame.append(self.view)

        tv = Adw.ToolbarView()
        tv.add_top_bar(header)
        tv.set_content(frame)
        self.set_content(tv)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key_pressed)
        keys.connect("key-released", self._key_released)
        self.add_controller(keys)
        # Letting go of the window (Alt-Tab…) mid-note would leave it stuck.
        self.connect("notify::is-active", lambda *_: self.is_active() or self._release_local())

        self._show_octave()
        kbd = _keyboard_device()
        if kbd is not None:
            for prop in ("active-layout-index", "layout-names"):
                if kbd.find_property(prop):
                    kbd.connect(f"notify::{prop}", self._on_layout_changed)
            kbd.connect("changed", self._on_layout_changed)

        self.monitor = NoteMonitor(self._on_event)
        if not self.monitor.start():
            self.heading.set_subtitle("Can't watch MIDI: aseqdump not found (alsa-utils)")

    @property
    def monitor_pid(self):
        return self.monitor.pid

    # ---- MIDI keyboard (what the synth hears)
    def _on_event(self, ev):
        if ev[0] == "stopped":
            self.state.held = {k: v for k, v in self.state.held.items() if k[0] == LOCAL}
            self._refresh()
            if not self.closing:
                self.heading.set_subtitle("Stopped watching MIDI (can't open the ALSA sequencer?)")
        elif self.state.apply(ev):
            self._refresh()
        return False

    # ---- playing from this window
    def _play(self, note, vel):
        self.engine.note_on(PLAY_CHANNEL, note, vel)
        self.state.apply(("on", LOCAL, note, vel))

    def _release(self, note):
        self.engine.note_off(PLAY_CHANNEL, note)
        # Same note held by both mouse and a key: keep it lit until both let go.
        if note != self.mouse_note and note not in self.key_notes.values():
            self.state.apply(("off", LOCAL, note))

    def _on_mouse_note(self, note, vel):
        old, self.mouse_note = self.mouse_note, note
        if old is not None:
            self._release(old)
        if note is not None:
            self._play(note, vel)
        self._refresh()

    def _key_pressed(self, ctl, keyval, keycode, mods):
        if mods & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK
                   | Gdk.ModifierType.SUPER_MASK):
            return False                      # leave shortcuts alone
        if keycode in self.key_notes:
            return True                       # auto-repeat
        if keycode == PEDAL_KEY:
            if not self.space_pedal:
                self.space_pedal = True
                self.engine.sustain(PLAY_CHANNEL, True)
                self.state.apply(("cc", LOCAL, 64, 127))
                self._refresh()
            return True
        if keycode in OCTAVE_KEYS:
            self.set_octave(OCTAVE_KEYS[keycode])
            return True
        if keycode in (OCTAVE_DOWN, OCTAVE_UP):
            self.set_octave(self.octave + (1 if keycode == OCTAVE_UP else -1))
            return True
        note = computer_key_note(keycode, self.octave)
        if note is None:
            return False
        self.key_notes[keycode] = note
        self._play(note, KEY_VELOCITY)
        self._refresh()
        return True

    def _key_released(self, ctl, keyval, keycode, mods):
        if keycode == PEDAL_KEY and self.space_pedal:
            self.space_pedal = False
            self.engine.sustain(PLAY_CHANNEL, False)
            self.state.apply(("cc", LOCAL, 64, 0))
            self._refresh()
            return
        note = self.key_notes.pop(keycode, None)
        if note is not None:
            self._release(note)
            self._refresh()

    def _release_local(self):
        """Stop every note played from this window."""
        notes = set(self.key_notes.values())
        if self.mouse_note is not None:
            notes.add(self.mouse_note)
        self.key_notes.clear()
        self.mouse_note = None
        self.view.mouse_note = None
        for note in notes:
            self._release(note)
        if self.space_pedal:
            self.space_pedal = False
            self.engine.sustain(PLAY_CHANNEL, False)
            self.state.apply(("cc", LOCAL, 64, 0))
        self._refresh()

    def set_octave(self, octave):
        octave = max(MIN_OCTAVE, min(MAX_OCTAVE, octave))
        if octave != self.octave:
            self.octave = octave
            self._show_octave()
            if self.on_octave:
                self.on_octave(octave)

    def _on_layout_changed(self, *_):
        self.labels = _key_labels()
        self._show_octave()

    def _show_octave(self):
        self.octave_label.set_label(f"A = C{self.octave}")
        hints = {}
        for code, label in self.labels.items():
            note = computer_key_note(code, self.octave)
            if note is not None:
                hints[note] = label
        self.view.show_hints(hints)

    # ---- display
    def _refresh(self):
        down = self.state.notes()
        self.view.show_notes(down, self.state.ringing())
        self.pedal.set_visible(self.state.pedal_down)
        if down:
            self.heading.set_subtitle("  ".join(note_name(n) for n in sorted(down)))
        elif self.monitor.running:
            self.heading.set_subtitle("Play something")

    def clear(self):
        """Forget every note (after the panic button)."""
        self.key_notes.clear()
        self.mouse_note = None
        self.view.mouse_note = None
        self.space_pedal = False
        self.state.clear()
        self._refresh()

    def shutdown(self):
        self.closing = True
        self._release_local()
        self.monitor.stop()
        self.destroy()
