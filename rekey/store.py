"""Saved state that survives a power cut at any moment: two slots, written in turn, each with its own checksum.

A cut in the middle of a write spoils only the slot being written, so the other one still holds the state before it.
After a key has been deleted, both slots are written, so that the key is not left behind in the older one.
"""
import hashlib, json, os, struct
from pathlib import Path


_encode = json.JSONEncoder(separators=(",", ":"), check_circular=False).encode


def dumps(state):
    return _encode(state).encode()


def _seal(version, data):
    body = struct.pack(">QI", version, len(data)) + data
    return body + hashlib.sha256(body).digest()


def _open(raw):
    if len(raw) < 44:
        return None
    version, size = struct.unpack(">QI", raw[:12])
    body, check = raw[:12 + size], raw[12 + size:12 + size + 32]
    return (version, body[12:]) if len(body) == 12 + size and hashlib.sha256(body).digest() == check else None


class TwoSlots:
    """In memory, for the simulator. `cut` stops the write after that many bytes, as a power cut would."""

    def __init__(self, state):
        self.slots, self.version, self.writes = [b"", b""], 0, 0
        self.save(state, wipe=True)

    def _write(self, slot, raw):
        self.slots[slot] = raw

    def _read(self, slot):
        return self.slots[slot]

    def save(self, state, wipe=False, cut=None):
        self.version += 1
        slot, raw = self.version % 2, _seal(self.version, dumps(state))
        self.writes += 1
        if cut is not None:
            self._write(slot, raw[:cut % len(raw)] + self._read(slot)[cut % len(raw):])
            return
        self._write(slot, raw)
        if wipe:
            self.writes += 1
            self._write(1 - slot, raw)

    def load(self):
        good = [x for x in (_open(self._read(0)), _open(self._read(1))) if x]
        if not good:
            raise RuntimeError("no readable saved state")
        self.version, data = max(good)
        return json.loads(data)


class FileSlots(TwoSlots):
    """The same on disk, for the containers."""

    def __init__(self, folder, state=None):
        self.folder, self.version, self.writes = Path(folder), 0, 0
        self.folder.mkdir(parents=True, exist_ok=True)
        if not self._read(0) and not self._read(1):
            self.save(state, wipe=True)

    def _write(self, slot, raw):
        with open(self.folder / f"slot{slot}", "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())

    def _read(self, slot):
        p = self.folder / f"slot{slot}"
        return p.read_bytes() if p.exists() else b""
