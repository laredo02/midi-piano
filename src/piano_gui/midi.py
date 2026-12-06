"""ALSA sequencer helpers (via `aconnect -l`)."""
import re
import subprocess

# System (0) and Midi Through (14) are not keyboards.
IGNORED_CLIENTS = (0, 14)


def aconnect_listing():
    try:
        return subprocess.run(["aconnect", "-l"], capture_output=True,
                              text=True, timeout=2).stdout
    except Exception:  # noqa: BLE001
        return None


def connected_keyboards(fluid_pid, listing=None):
    """Names of MIDI clients currently feeding our FluidSynth (None on error)."""
    out = aconnect_listing() if listing is None else listing
    if out is None:
        return None
    names, ours, cur = {}, None, None
    for line in out.splitlines():
        m = re.match(r"client (\d+): '(.*?)'", line)
        if m:
            cur = int(m.group(1))
            names[cur] = m.group(2).strip()
            if f"pid={fluid_pid}" in line or f"({fluid_pid})" in line:
                ours = cur
        m = re.search(r"Connected From: (.*)", line)
        if m and ours is not None and cur == ours:
            srcs = {int(s.split(":")[0]) for s in m.group(1).split(",")}
            return sorted(names.get(s, str(s)) for s in srcs
                          if s not in IGNORED_CLIENTS)
    return []


def hardware_ports_to_connect(fluid_pid, listing):
    """Return ((client, port) list of hardware MIDI ports not yet wired, our client)."""
    ours, hw_ports, cur, cur_hw = None, [], None, False
    connected = set()
    for line in listing.splitlines():
        m = re.match(r"client (\d+): '.*?' \[(.*)\]", line)
        if m:
            cur, cur_hw = int(m.group(1)), "card=" in m.group(2)
            if f"pid={fluid_pid}" in m.group(2):
                ours = cur
            continue
        m = re.match(r"\s+(\d+) '", line)
        if m:
            if cur_hw:
                hw_ports.append((cur, int(m.group(1))))
            continue
        m = re.search(r"Connected From: (.*)", line)
        if m and cur == ours:
            connected = {tuple(int(x) for x in s.strip().split(":")[:2])
                         for s in m.group(1).split(",")}
    if ours is None:
        return [], None
    return [cp for cp in hw_ports if cp not in connected], ours


def connect_new_keyboards(fluid_pid):
    """Hot-plug safety net: wire any hardware MIDI port into our synth."""
    out = aconnect_listing()
    if out is None:
        return
    missing, ours = hardware_ports_to_connect(fluid_pid, out)
    for c, p in missing:
        subprocess.run(["aconnect", f"{c}:{p}", f"{ours}:0"], capture_output=True)


def _sources_by_client(listing):
    """{client: set of (client, port) it receives from}, plus {pid: client}."""
    sources, pids, cur = {}, {}, None
    for line in listing.splitlines():
        m = re.match(r"client (\d+): '.*?' \[(.*)\]", line)
        if m:
            cur = int(m.group(1))
            sources.setdefault(cur, set())
            p = re.search(r"pid=(\d+)", m.group(2))
            if p:
                pids[int(p.group(1))] = cur
            continue
        m = re.search(r"Connected From: (.*)", line)
        if m and cur is not None:
            sources[cur] |= {(int(c), int(p))
                             for c, p in re.findall(r"(\d+):(\d+)", m.group(1))}
    return sources, pids


def sources_to_mirror(fluid_pid, monitor_pid, listing):
    """Ports that feed our FluidSynth but not yet the note monitor.

    The keyboard window shows exactly what the synth hears, so whatever is
    wired into FluidSynth (keyboards, virtual keyboards, players) gets wired
    into the monitor too.

    Returns (list of (client, port) to connect, the monitor's client number).
    """
    sources, pids = _sources_by_client(listing)
    ours, mon = pids.get(fluid_pid), pids.get(monitor_pid)
    if ours is None or mon is None:
        return [], mon
    return sorted(cp for cp in sources[ours] - sources[mon]
                  if cp[0] not in (0, mon)), mon


def mirror_into_monitor(fluid_pid, monitor_pid, listing=None):
    out = aconnect_listing() if listing is None else listing
    if out is None:
        return
    missing, mon = sources_to_mirror(fluid_pid, monitor_pid, out)
    for c, p in missing:
        subprocess.run(["aconnect", f"{c}:{p}", f"{mon}:0"], capture_output=True)


def other_fluidsynths(own_pid):
    try:
        out = subprocess.run(["pgrep", "-x", "fluidsynth"], capture_output=True,
                             text=True).stdout
    except Exception:  # noqa: BLE001
        return []
    return [int(p) for p in out.split() if int(p) != own_pid]
