# Piano

A small GTK 4 / libadwaita app that turns your computer into a piano for your
MIDI keyboard. It runs [FluidSynth](https://www.fluidsynth.org/) in the
background, connects any MIDI keyboard you plug in, and lets you switch
between the piano sounds of every SoundFont on your system.

- Lists every `.sf2` / `.sf3` in `~/SoundFonts` and the system SoundFont folders
- Dedicated piano SoundFonts show all their presets; General MIDI sets show
  just the piano family (or everything, with *Show all instruments*)
- Switch sounds live; big SoundFonts are loaded once and kept loaded
- Volume and reverb sliders, and a button that silences stuck notes
- Shows which keyboard is connected and wires up new ones when you plug them in
- A second window draws an 88-key piano and lights up the keys you play
  (brighter for harder hits, faded while the sustain pedal holds them)
- No MIDI keyboard at hand? Play that window with the mouse (click or drag;
  lower on the key is louder) or with the computer keyboard:

  | Keys | Plays |
  |------|-------|
  | `A S D F G H J K L Ñ '` | white keys, from C |
  | `W E · T Y U · O P · ]` | black keys (the row above, between the whites) |
  | `1`–`7`, or `Z` / `X` | choose the octave (`4`: `A` is middle C) |
  | `Space` | sustain pedal |

  The keys go by position, so they work the same on any layout; the window
  labels each key with the letter your layout prints on it.
- Warns you if another FluidSynth is running (you'd hear every note twice)
- Remembers the last sound, volume, reverb, octave and whether the keys window was open

## Requirements

Linux with PipeWire and ALSA MIDI, plus:

| Need | Debian / Ubuntu package |
|------|------------------------|
| FluidSynth | `fluidsynth` |
| `aconnect`, `aseqdump` | `alsa-utils` |
| Python 3.10+ with PyGObject, GTK 4, libadwaita | `python3-gi gir1.2-gtk-4.0 gir1.2-adw-1` |
| A SoundFont | `fluid-soundfont-gm` (or any `.sf2` in `~/SoundFonts`) |

PyGObject comes from the distro instead of PyPI on purpose: building it from
pip needs the GTK and GObject development headers, and the system bindings
always match the installed GTK.

For a proper grand piano, put the
[Salamander Grand Piano](https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html)
SoundFont in `~/SoundFonts`.

## Install

```sh
./install.sh      # per-user, no root
./uninstall.sh
```

`install.sh` creates a venv in `~/.local/share/piano-gui/venv` (with access to
the system PyGObject), links `piano-gui` into `~/.local/bin`, and installs the
desktop entry, icon and AppStream metadata into `~/.local/share`.

## Development

```sh
PYTHONPATH=src python3 -m piano_gui     # run from the source tree
python3 -m unittest discover -s tests  # tests (no audio or GTK needed)
```

Layout:

```
src/piano_gui/
  app.py         Adw.Application and entry point
  window.py      the main window
  keyboard.py    the keys window (drawing, mouse and computer-key playing)
                 and the `aseqdump` process that feeds it
  notes.py       parses `aseqdump` output, tracks held and sustained notes,
                 maps computer keys to notes
  engine.py      drives FluidSynth through its stdin command shell
  soundfonts.py  finds SoundFonts and reads preset names from the file headers
  midi.py        parses `aconnect -l`, auto-connects keyboards (to the synth
                 and to the keys window)
  config.py      paths and FluidSynth options
data/            desktop entry, icon, AppStream metainfo
```

Logs from FluidSynth go to `~/.cache/piano-gui.log`; settings live in
`~/.config/piano-gui.json`.

## License

BSD 3-Clause — see [LICENSE](LICENSE).
