"""Shared by the tests."""
import random, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from rekey import faults, frames as fr, ground, keys, link, messages as ms, naive, pieces as pc, satellite, sim, store  # noqa: E402,F401


def pair(design="hybrid"):
    """A fresh satellite and the settings it needs, without a simulator around it."""
    launch = keys.launch_key()
    signer, public = keys.signing_pair() if design == "signed" else (None, None)
    cfg = {"design": design, "ground_public": public, "broken": frozenset(), "limits": satellite.LIMITS}
    return launch, satellite.new_state(launch), cfg, signer


def up(key, number, message):
    return fr.tc_seal(bytes.fromhex(key["up"]), key["n"], number, message)


def heard(frames, key):
    """Read what the satellite sent under this key."""
    return [ms.read_down(fr.tm_open(f, {key["n"]: bytes.fromhex(key["down"])})[2]) for f in frames]


def offer_of(frames, key):
    parts = {f["index"]: f["data"] for _, f in heard(frames, key)}
    return b"".join(parts[i] for i in sorted(parts))


def to_pending(design="hybrid"):
    """Take a satellite to PENDING by hand. Gives everything needed to go on from there."""
    launch, st, cfg, signer = pair(design)
    st, out, _ = satellite.step(st, 0, ("frame", up(launch, 1, ms.begin(2, keys.DESIGNS[design], ms.ALL))), cfg)
    answer, new, proof = keys.make_answer(design, launch, 2, offer_of(out, launch), signer)
    parts = pc.split(answer, ground.PIECE_ROOM)
    for i, part in enumerate(parts):
        st, out, rows = satellite.step(st, 1, ("frame", up(launch, 2 + i, ms.piece(2, i, len(parts), part, i == len(parts) - 1))), cfg)
    assert st["phase"] == "PENDING"
    return launch, new, proof, st, cfg, 2 + len(parts)
