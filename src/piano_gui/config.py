"""Paths and FluidSynth settings."""
import os

from gi.repository import GLib

HOME = os.path.expanduser("~")
USER_SF_DIR = os.path.join(HOME, "SoundFonts")
SF_DIRS = [USER_SF_DIR, "/usr/share/sounds/sf2", "/usr/share/sounds/sf3",
           "/usr/share/soundfonts"]
CONFIG = os.path.join(GLib.get_user_config_dir(), "piano-gui.json")
LOG = os.path.join(GLib.get_user_cache_dir(), "piano-gui.log")

FLUID_ARGS = [
    "fluidsynth", "-a", "pipewire", "-m", "alsa_seq",
    "-o", "midi.autoconnect=1", "-o", "synth.default-soundfont=",
    "-r", "48000", "-z", "128", "-g", "0.8",
    "-o", "synth.polyphony=256", "-R", "1", "-C", "0",
    "-o", "synth.reverb.room-size=0.7", "-o", "synth.reverb.damp=0.3",
    "-o", "synth.reverb.width=1.0", "-o", "synth.reverb.level=0.4",
]
