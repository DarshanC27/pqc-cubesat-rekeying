"""The fault tester: takes one key change on a perfect link, step by step, and breaks it at every point.

A "step" is one event that an end handles: work out the new state, save it, send. The single faults are:

    crash       the computer that is handling the step loses power: before it saves, half-way through saving, after saving
                but before sending, between two frames, or after sending
    crash other the computer at the other end loses power at that moment
    cut         the link is gone from that step to the end of the pass, or for 30 hours (longer than every time limit)
    frame       one frame is lost, repeated at once, recorded and sent again 95 minutes and a day later, altered, or held back
"""
import collections
from . import sim

FRAME_FAULTS = ("lose", "repeat", "replay", "alter", "late")
PROBES = ("now", "next", "none")        # when the operator sends a normal command: at once, next pass, after the change


def trace(faults=None, **how):
    """The steps and frames of one key change, up to the moment when both ends are done."""
    w = sim.World(seed=1, trace=True, faults=faults, **how)
    sim.Operator(w, "none")
    over = lambda: w.settled() and w.G["outcome"] is not None and w.now >= w.fault_over
    for p in range(40):
        if w.run((p + 1) * w.passes.period - 1e-3, over):
            break
    return w


def points(world, after=(0, 0), alike=None):
    """Every single fault that can hit the steps and frames of this run, after the given (step, frame).

    alike: of steps that look the same (such as sending "test" into a dead link for hours), take only that many.
    """
    out, seen = [], collections.Counter()
    for s in world.log:
        if s["step"] <= after[0]:
            continue
        k, sends = s["step"], s["sends"]
        look = (s["end"], s["event"], tuple(s["rows"]), s["from"], s["to"], sends)
        seen[look] += 1
        if alike and seen[look] > alike:
            continue
        modes = ["before-save", "during-save", "after-save"] + [("mid-send", i) for i in range(sends - 1)] + (["after-send"] if sends else [])
        out += [(("step", k), ("crash", m)) for m in modes]
        out += [(("step", k), ("crash other",)), (("step", k), ("cut", "pass")), (("step", k), ("cut", sim.LONG_CUT))]
        for n, _, _ in s.get("frames", []):
            if n > after[1]:
                out += [(("frame", n), f) for f in FRAME_FAULTS]
    return out


def kind(action):
    """The column of the results table that a fault belongs to."""
    if isinstance(action, str):
        return action
    if action[0] == "crash":
        return "crash " + ("mid-send" if isinstance(action[1], tuple) else action[1])
    return action[0] if action[0] == "crash other" else "cut " + ("pass" if action[1] == "pass" else "long")


def try_faults(faults, probe="next", seed=1, retry=False, **how):
    w = sim.World(seed=seed, faults=faults, **how)
    r = sim.key_change(w, probe, retry=retry)
    r["rows"], r["moves"], r["hit"] = sorted(w.rows), w.moves, w.fault_time is not None
    return r


def verdict(r):
    """One word for how it ended."""
    if r["lockout"]:
        return "lockout"
    if r["waited"] > 2:
        return "late"
    g, s = r["keys"]["G"], r["keys"]["S"]
    if g != s or g[1] is not None:
        return "not settled"
    return "old key" if g[0] == 1 else "new key"
