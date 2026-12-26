"""Random trouble: every run draws its own bad link, and up to three crashes or cuts at random steps."""
import math, random
from . import sim
from .link import Passes

CRASHES = ["before-save", "during-save", "after-save", ("mid-send", 0), "after-send"]


def draw(seed):
    """The trouble of one run. The same seed always gives the same trouble."""
    r = random.Random(seed)
    link = {"loss": r.uniform(0, 0.4), "repeat": r.uniform(0, 0.1), "late": r.uniform(0, 0.1), "alter": r.uniform(0, 0.05),
            "replay": r.uniform(0, 0.1), "delay": r.uniform(0.002, 0.02)}
    faults = {}
    for _ in range(r.choices((0, 1, 2, 3), (1, 3, 3, 3))[0]):
        x = r.random()
        if x < 0.4:
            what = ("crash", r.choice(CRASHES))
        elif x < 0.6:
            what = ("crash other",)
        elif x < 0.8:
            what = ("cut", "pass")
        else:
            what = ("cut", math.exp(r.uniform(0, math.log(36 * 3600))))         # from a second to 36 hours
        faults[("step", r.randint(1, 30))] = what
    return link, faults, r.choice((120, 300, 600)), r.choice(("now", "next", "none"))


def one(seed, **how):
    link, faults, length, probe = draw(seed)
    w = sim.World(seed=seed, link=link, passes=Passes(length), faults=faults, **how)
    r = sim.key_change(w, probe, retry=not how.get("simple"))
    r["planned"], r["rows"] = len(faults), w.rows
    r["happened"] = sum(1 for (_, k) in faults if k <= r["steps"])
    return r
