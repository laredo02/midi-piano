"""Find SoundFonts and read their preset lists without loading the samples."""
import os
import re
import struct
import sys

# General MIDI programs 0–7 are the piano family.
GM_PIANO_PROGRAMS = range(8)

GENERIC_NAMES = {"", "sound bank", "soundbank", "new sound bank", "untitled",
                 "instrument", "preset", "default"}


def read_soundfont(path):
    """Return (font name, [(bank, prog, preset name)]) reading only headers."""
    with open(path, "rb") as f:
        riff, _size, form = struct.unpack("<4sI4s", f.read(12))
        if riff != b"RIFF" or form != b"sfbk":
            raise ValueError("not a SoundFont")
        name, presets = None, []
        while True:
            hdr = f.read(12)
            if len(hdr) < 8:
                break
            cid, size = struct.unpack("<4sI", hdr[:8])
            kind = hdr[8:12]
            if cid != b"LIST" or kind == b"sdta":   # skip sample data
                f.seek(size - 4 + (size & 1), 1)
                continue
            body = f.read(size - 4)
            off = 0
            while off + 8 <= len(body):
                sid, ssz = struct.unpack("<4sI", body[off:off + 8])
                data = body[off + 8:off + 8 + ssz]
                if kind == b"INFO" and sid == b"INAM":
                    name = data.split(b"\0")[0].decode("latin-1").strip()
                elif kind == b"pdta" and sid == b"phdr":
                    for i in range(len(data) // 38 - 1):  # last one is EOP
                        rec = data[i * 38:(i + 1) * 38]
                        pname = rec[:20].split(b"\0")[0].decode("latin-1").strip()
                        prog, bank = struct.unpack("<HH", rec[20:24])
                        presets.append((bank, prog, pname))
                off += 8 + ssz + (ssz & 1)
    presets.sort()
    if not name or name.lower() in GENERIC_NAMES:
        name = pretty_filename(path)
    if len(presets) == 1 and presets[0][2].lower() in GENERIC_NAMES:
        presets = [(presets[0][0], presets[0][1], name)]
    return name, presets


def pretty_filename(path):
    """'SalamanderGrandPiano-V3+20200602.sf2' -> 'Salamander Grand Piano'."""
    stem = os.path.splitext(os.path.basename(path))[0]
    stem = re.split(r"[-_ ]v?\d", stem, flags=re.I)[0] or stem
    stem = re.sub(r"[_\-]+", " ", stem)
    stem = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem)
    return stem.strip()


def find_soundfonts(dirs, user_dir=None):
    """Scan *dirs* for .sf2/.sf3 files (deduplicated by real path)."""
    seen, fonts = set(), []
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.lower().endswith((".sf2", ".sf3")):
                continue
            real = os.path.realpath(os.path.join(d, fn))
            if real in seen or not os.path.isfile(real):
                continue
            seen.add(real)
            try:
                name, presets = read_soundfont(real)
            except Exception as e:  # noqa: BLE001
                print(f"skip {real}: {e}", file=sys.stderr)
                continue
            fonts.append({"path": real, "name": name, "presets": presets,
                          "size": os.path.getsize(real),
                          "gm": len(presets) >= 100})
    # The user's own folder first, then dedicated (non-GM) fonts, biggest first.
    user_dir = os.path.realpath(user_dir) if user_dir else None
    fonts.sort(key=lambda f: (not (user_dir and f["path"].startswith(user_dir)),
                              f["gm"], -f["size"]))
    return fonts


def piano_presets(font, show_all):
    if show_all or not font["gm"]:
        return font["presets"]
    return [p for p in font["presets"] if p[0] == 0 and p[1] in GM_PIANO_PROGRAMS]


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
