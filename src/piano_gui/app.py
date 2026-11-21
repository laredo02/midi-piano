"""Application entry point."""
import os
import signal
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import APP_ID, __version__  # noqa: E402


class PianoApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.win = None

    def do_activate(self):
        from .window import PianoWindow

        if not self.win:
            self.win = PianoWindow(self)
        self.win.present()
        shot = os.environ.get("PIANO_GUI_SCREENSHOT")
        if shot:
            delay = int(os.environ.get("PIANO_GUI_DELAY", "8"))
            GLib.timeout_add_seconds(delay, lambda: (self.win.screenshot(shot), False)[1])


def _add_signal_handler(sig, callback):
    try:
        gi.require_version("GLibUnix", "2.0")
        from gi.repository import GLibUnix
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, callback)
    except (ImportError, ValueError, AttributeError):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, callback)


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if "--version" in argv[1:]:
        print(f"piano-gui {__version__}")
        return 0
    Gtk.Window.set_default_icon_name(APP_ID)
    app = PianoApp()
    for sig in (signal.SIGTERM, signal.SIGINT):
        _add_signal_handler(sig, lambda: (app.quit(), False)[1])
    try:
        return app.run(argv)
    finally:
        if app.win:
            app.win.engine.stop()


if __name__ == "__main__":
    sys.exit(main())
