"""Drive a FluidSynth process through its command shell on stdin."""
import os
import queue
import re
import subprocess
import threading

from gi.repository import GLib

from .config import FLUID_ARGS, LOG


class Engine:
    def __init__(self, on_event):
        self.on_event = on_event          # called (in GTK thread) with dicts
        self.proc = None
        self.loaded = {}                  # path -> sfont id
        self.jobs = queue.Queue()
        self.load_reply = queue.Queue()
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        self.log = open(LOG, "a", buffering=1)

    def start(self):
        self.proc = subprocess.Popen(
            FLUID_ARGS, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1)
        threading.Thread(target=self._reader, daemon=True).start()
        threading.Thread(target=self._worker, daemon=True).start()

    @property
    def pid(self):
        return self.proc.pid if self.proc else None

    def _emit(self, **ev):
        GLib.idle_add(self.on_event, ev)

    def _reader(self):
        for line in self.proc.stdout:
            self.log.write(line)
            m = re.search(r"loaded SoundFont has ID (\d+)", line)
            if m:
                self.load_reply.put(int(m.group(1)))
            elif "load" in line.lower() and ("failed" in line.lower() or "error" in line.lower()):
                self.load_reply.put(None)
        self._emit(type="died", code=self.proc.wait())

    def send(self, cmd):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(cmd + "\n")
                self.proc.stdin.flush()
            except BrokenPipeError:
                pass

    def _worker(self):
        while True:
            job = self.jobs.get()
            if job is None:
                return
            # Only the most recent sound request matters.
            while True:
                try:
                    nxt = self.jobs.get_nowait()
                except queue.Empty:
                    break
                if nxt is None:
                    return
                job = nxt
            path, bank, prog, label = job
            sfid = self.loaded.get(path)
            if sfid is None:
                self._emit(type="loading", label=label)
                while not self.load_reply.empty():
                    self.load_reply.get_nowait()
                self.send(f'load "{path}" 0')
                try:
                    sfid = self.load_reply.get(timeout=300)
                except queue.Empty:
                    sfid = None
                if sfid is None:
                    self._emit(type="error", msg=f"Couldn't load {os.path.basename(path)}")
                    continue
                self.loaded[path] = sfid
            self.panic()
            for ch in range(16):
                self.send(f"select {ch} {sfid} {bank} {prog}")
            self._emit(type="ready", label=label, key=(path, bank, prog))

    def choose(self, path, bank, prog, label):
        self.jobs.put((path, bank, prog, label))

    def panic(self):
        for ch in range(16):
            self.send(f"cc {ch} 64 0")   # sustain pedal up
            self.send(f"cc {ch} 123 0")  # all notes off

    def note_on(self, ch, note, vel):
        self.send(f"noteon {ch} {note} {vel}")

    def note_off(self, ch, note):
        self.send(f"noteoff {ch} {note}")

    def sustain(self, ch, down):
        self.send(f"cc {ch} 64 {127 if down else 0}")

    def set_gain(self, v):
        self.send(f"gain {v:.2f}")

    def set_reverb(self, v):
        self.send(f"rev_setlevel {v:.2f}")

    def stop(self):
        self.jobs.put(None)
        if self.proc and self.proc.poll() is None:
            self.send("quit")
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
