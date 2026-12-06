"""Main window."""
import json
import os
import signal

from gi.repository import Adw, Gio, GLib, Gtk

from .config import CONFIG, LOG, SF_DIRS, USER_SF_DIR
from .engine import Engine
from .keyboard import KeyboardWindow
from .notes import DEFAULT_OCTAVE
from .midi import (connect_new_keyboards, connected_keyboards, mirror_into_monitor,
                   other_fluidsynths)
from .soundfonts import find_soundfonts, human_size, piano_presets


class PianoWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Piano")
        self.set_default_size(460, 720)
        self.settings = self._load_settings()
        self.engine = Engine(self._on_engine_event)
        self.rows = {}           # (path, bank, prog) -> CheckButton
        self.font_groups = []
        self.radio_leader = None
        self.current = None
        self.fonts = []
        self.keyboard = None     # KeyboardWindow, created when first shown

        # Header
        header = Adw.HeaderBar()
        panic = Gtk.Button(icon_name="media-playback-stop-symbolic",
                           tooltip_text="Silence all notes")
        panic.connect("clicked", self._panic)
        header.pack_end(panic)
        self.kbd_toggle = Gtk.ToggleButton(icon_name="input-keyboard-symbolic",
                                           tooltip_text="Show the keys you play")
        self.kbd_toggle.connect("toggled", self._on_kbd_toggle)
        header.pack_start(self.kbd_toggle)

        # Banner for duplicate engines
        self.banner = Adw.Banner(
            title="Another piano engine is running — you'll hear every note twice",
            button_label="Stop it")
        self.banner.connect("button-clicked", self._kill_others)

        self.toasts = Adw.ToastOverlay()
        self.page = Adw.PreferencesPage()
        self.toasts.set_child(self.page)
        self.toasts.set_vexpand(True)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.banner)
        box.append(self.toasts)

        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(box)
        self.set_content(view)

        # Status group
        status = Adw.PreferencesGroup()
        self.kbd_row = Adw.ActionRow(title="Keyboard", subtitle="Looking…")
        self.kbd_icon = Gtk.Image(icon_name="input-keyboard-symbolic")
        self.kbd_row.add_prefix(self.kbd_icon)
        self.sound_row = Adw.ActionRow(title="Playing", subtitle="Starting…")
        self.sound_row.add_prefix(Gtk.Image(icon_name="audio-speakers-symbolic"))
        self.spinner = Gtk.Spinner()
        self.sound_row.add_suffix(self.spinner)
        status.add(self.kbd_row)
        status.add(self.sound_row)
        self.page.add(status)

        # Controls
        controls = Adw.PreferencesGroup(title="Sound")
        self.gain = self._slider_row(controls, "Volume", 0.0, 2.0,
                                     self.settings.get("gain", 0.8), self._on_gain)
        self.reverb = self._slider_row(controls, "Reverb", 0.0, 1.0,
                                       self.settings.get("reverb", 0.4), self._on_reverb)
        self.show_all = Adw.SwitchRow(
            title="Show all instruments",
            subtitle="Not just pianos from the General MIDI sets",
            active=self.settings.get("show_all", False))
        self.show_all.connect("notify::active", self._on_show_all)
        controls.add(self.show_all)
        self.page.add(controls)

        # Footer: where to get more sounds
        self.footer = Adw.PreferencesGroup(
            title="More sounds",
            description="Put .sf2 or .sf3 files in ~/SoundFonts, then rescan.")
        more = Adw.ActionRow(title="~/SoundFonts")
        more.add_prefix(Gtk.Image(icon_name="folder-music-symbolic"))
        open_btn = Gtk.Button(label="Open", valign=Gtk.Align.CENTER)
        open_btn.connect("clicked", self._open_folder)
        rescan = Gtk.Button(label="Rescan", valign=Gtk.Align.CENTER)
        rescan.connect("clicked", lambda *_: self._build_sound_list())
        more.add_suffix(open_btn)
        more.add_suffix(rescan)
        self.footer.add(more)

        self._build_sound_list()
        self.connect("close-request", self._on_close)

        self.engine.start()
        self.engine.set_gain(self.gain.get_value())
        self.engine.set_reverb(self.reverb.get_value())
        self._choose_initial()
        GLib.timeout_add(600, lambda: (self._poll_status(), False)[1])
        GLib.timeout_add_seconds(2, self._poll_status)
        if self.settings.get("show_keyboard", True):
            GLib.idle_add(lambda: (self.kbd_toggle.set_active(True), False)[1])

    # ---- helpers
    def _slider_row(self, group, title, lo, hi, val, cb):
        row = Adw.ActionRow(title=title)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 0.01)
        scale.set_value(val)
        scale.set_hexpand(True)
        scale.set_size_request(220, -1)
        scale.set_draw_value(False)
        scale.connect("value-changed", cb)
        row.add_suffix(scale)
        group.add(row)
        return scale

    def _load_settings(self):
        try:
            with open(CONFIG) as f:
                return json.load(f)
        except Exception:  # noqa: BLE001
            return {}

    def _save_settings(self):
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        data = {"gain": round(self.gain.get_value(), 2),
                "reverb": round(self.reverb.get_value(), 2),
                "show_all": self.show_all.get_active(),
                "show_keyboard": self.kbd_toggle.get_active(),
                "octave": (self.keyboard.octave if self.keyboard
                           else self.settings.get("octave", DEFAULT_OCTAVE))}
        if self.current:
            data["sound"] = list(self.current)
        with open(CONFIG, "w") as f:
            json.dump(data, f, indent=1)

    # ---- sound list
    def _build_sound_list(self):
        for g in self.font_groups:
            self.page.remove(g)
        if self.footer.get_parent() is not None:
            self.page.remove(self.footer)
        self.font_groups, self.rows, self.radio_leader = [], {}, None
        self.fonts = find_soundfonts(SF_DIRS, USER_SF_DIR)
        show_all = self.show_all.get_active()
        for font in self.fonts:
            presets = piano_presets(font, show_all)
            if not presets:
                continue
            group = Adw.PreferencesGroup(
                title=GLib.markup_escape_text(font["name"]),
                description=GLib.markup_escape_text(
                    f"{os.path.basename(font['path'])} · {human_size(font['size'])}"))
            for bank, prog, pname in presets:
                key = (font["path"], bank, prog)
                row = Adw.ActionRow(title=GLib.markup_escape_text(pname or f"Preset {prog}"))
                if font["gm"] and show_all:
                    row.set_subtitle(f"bank {bank} · program {prog}")
                check = Gtk.CheckButton()
                if self.radio_leader is None:
                    self.radio_leader = check
                else:
                    check.set_group(self.radio_leader)
                check.set_active(key == self.current)
                check.connect("toggled", self._on_pick, key, pname, font["name"])
                row.add_prefix(check)
                row.set_activatable_widget(check)
                group.add(row)
                self.rows[key] = check
            self.page.add(group)
            self.font_groups.append(group)
        self.page.add(self.footer)

    def _label(self, key):
        for font in self.fonts:
            if font["path"] == key[0]:
                for b, p, n in font["presets"]:
                    if (b, p) == (key[1], key[2]):
                        return n, font["name"]
        return None

    def _choose_initial(self):
        saved = self.settings.get("sound")
        key = tuple(saved) if saved else None
        if not key or self._label(key) is None:
            # Default: first preset of the first (largest dedicated) font.
            key = next(iter(self.rows), None)
        if key is None:
            self.sound_row.set_subtitle("No SoundFonts found in ~/SoundFonts")
            return
        if key in self.rows:
            self.rows[key].set_active(True)   # triggers _on_pick
        else:
            self._pick(key, *self._label(key))

    def _on_pick(self, check, key, pname, fname):
        if check.get_active() and key != self.current:
            self._pick(key, pname, fname)

    def _pick(self, key, pname, fname):
        self.current = key
        label = pname if pname == fname else f"{pname} — {fname}"
        self.engine.choose(key[0], key[1], key[2], label)
        self._save_settings()

    # ---- events
    def _on_engine_event(self, ev):
        t = ev["type"]
        if t == "loading":
            self.spinner.start()
            self.sound_row.set_subtitle(f"Loading {ev['label']}…")
        elif t == "ready":
            if ev["key"] == self.current:
                self.spinner.stop()
                self.sound_row.set_subtitle(ev["label"])
        elif t == "error":
            self.spinner.stop()
            self.sound_row.set_subtitle(ev["msg"])
            self.toasts.add_toast(Adw.Toast(title=ev["msg"]))
        elif t == "died":
            self.spinner.stop()
            self.sound_row.set_subtitle(
                f"Sound engine stopped (code {ev['code']}). See {LOG}")
        return False

    def _poll_status(self):
        connect_new_keyboards(self.engine.pid)
        if self.keyboard and self.keyboard.monitor_pid:
            mirror_into_monitor(self.engine.pid, self.keyboard.monitor_pid)
        kbds = connected_keyboards(self.engine.pid)
        if kbds is None:
            self.kbd_row.set_subtitle("Can't query MIDI (aconnect missing)")
        elif kbds:
            self.kbd_row.set_subtitle("Connected: " + ", ".join(kbds))
            self.kbd_icon.set_from_icon_name("emblem-ok-symbolic")
        else:
            self.kbd_row.set_subtitle("No keyboard detected — plug one in")
            self.kbd_icon.set_from_icon_name("input-keyboard-symbolic")
        self.banner.set_revealed(bool(other_fluidsynths(self.engine.pid)))
        return True

    def _kill_others(self, *_):
        for pid in other_fluidsynths(self.engine.pid):
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        GLib.timeout_add(500, lambda: (self._poll_status(), False)[1])

    def _panic(self, *_):
        self.engine.panic()
        if self.keyboard:
            self.keyboard.clear()

    # ---- keyboard window
    def _on_kbd_toggle(self, button):
        if button.get_active():
            if self.keyboard is None:
                self.keyboard = KeyboardWindow(
                    self.get_application(), self.engine,
                    octave=self.settings.get("octave", DEFAULT_OCTAVE),
                    on_octave=lambda _o: self._save_settings())
                self.keyboard.connect("close-request", self._on_kbd_close)
                # Wire it up now rather than at the next poll.
                GLib.timeout_add(300, lambda: (self._poll_status(), False)[1])
            self.keyboard.present()
        elif self.keyboard:
            self.keyboard.set_visible(False)
        self._save_settings()

    def _on_kbd_close(self, *_):
        self.kbd_toggle.set_active(False)
        return False             # the window hides itself (hide-on-close)

    def _on_gain(self, scale):
        self.engine.set_gain(scale.get_value())
        self._save_settings()

    def _on_reverb(self, scale):
        self.engine.set_reverb(scale.get_value())
        self._save_settings()

    def _on_show_all(self, *_):
        self._build_sound_list()
        self._save_settings()

    def _open_folder(self, *_):
        os.makedirs(USER_SF_DIR, exist_ok=True)
        Gtk.FileLauncher.new(Gio.File.new_for_path(USER_SF_DIR)).launch(self, None, None)

    def _on_close(self, *_):
        self._save_settings()
        self.shutdown()
        return False

    def shutdown(self):
        if self.keyboard:
            self.keyboard.shutdown()
            self.keyboard = None
        self.engine.stop()

    def screenshot(self, path):
        """Render the window to a PNG (used with PIANO_GUI_SCREENSHOT)."""
        paintable = Gtk.WidgetPaintable.new(self)
        snap = Gtk.Snapshot()
        paintable.snapshot(snap, self.get_width(), self.get_height())
        node = snap.to_node()
        if node:
            self.get_renderer().render_texture(node, None).save_to_png(path)
