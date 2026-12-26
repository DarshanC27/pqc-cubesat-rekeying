"""Every order of events, up to a limit: can the two ends ever get into a state where they share no working key?

A search over the real state machines, not over a drawing of them. In every state it tries everything that could happen
next: any frame that was ever sent arrives now (so a frame may be lost, late, repeated or overtaken), a time limit runs out at
either end at any moment, the ground speaks again with either key, or the operator gives an order. A crash needs no step of
its own: before the save nothing has happened, after the save the frames are lost, and a restart only makes the ground speak again.

The X25519-only design is used here, because it has one piece in each direction. The switch is the same in all three designs.
States that differ only in the random bytes of the keys, or in how high the frame numbers are, count as one.
"""
import collections
from . import frames as fr, ground, keys, messages as ms, satellite

LINK = {"up": 9600, "down": 9600, "delay": 0.005, "margin": 0.25}
PASS = 300


def settings(broken=()):
    return ({"design": "classical", "limits": satellite.LIMITS, "broken": broken},
            {"design": "classical", "limits": ground.LIMITS, "broken": broken, "link": LINK})


def held(st, way):
    return {k["n"]: bytes.fromhex(k[way]) for k in (st["main"], st["spare"]) if k}


def up_label(g, raw):
    index, number, data = fr.tc_open(raw, held(g, "up"))
    kind, _, f = ms.read_up(data)
    return number, raw, (index, kind, *(x for x in f if not isinstance(x, bytes)))


def down_label(keys_, raw):
    index, number, data = fr.tm_open(raw, keys_)
    kind, f = ms.read_down(data)
    if kind == "offer":
        return number, raw, (index, "offer", f["change"], f["index"]), 0
    return number, raw, (index, f["phase"], f["main"], f["spare"], f["change"], f["have"], any(f["proof"]), f["last"]), f["heard"]


def number(key):
    return key["n"] if key else 0


def same(s, g, up, down):
    """What tells two states apart, without random bytes and with frame numbers counted back from the ground's next one."""
    n = g["tx"]
    return ((s["phase"], number(s["main"]), number(s["spare"]), s["change"], *s["have"], s["until"] is None, s["last"], n - s["rx"]),
            (g["phase"], number(g["main"]), number(g["spare"]), g["change"], g["offer_total"], g["acked"], g["until"] is None,
             g["command"], g["next_command"], g["wait"] is None),
            tuple((n - i, label) for i, _, label in up), tuple((label, n - heard) for _, _, label, heard in down))


def share(s, g):
    """Is there a key that the ground tries for a normal command and that the satellite accepts for one?"""
    accepts = {number(s["main"])} | ({number(s["spare"])} if s["phase"] == "TRIAL" else set())
    tries = {number(g["main"])} | ({number(g["spare"])} if g["phase"] == "CONFIRMING" else set())
    return bool(accepts & tries - {0})


def works(s, g, cfg_s, cfg_g):
    """From here on the weather is good and nothing crashes. Does a normal command work in the next pass?"""
    g = ground.step(g, 0, ("boot",), cfg_g)[0]
    g = ground.step(g, 0, ("operator", "command"), cfg_g)[0]
    goal, now = g["command"], 0
    g, out, _ = ground.step(g, now, ("pass", PASS), cfg_g)
    while True:
        while out:
            back = []
            for raw in out:
                s, more, _ = satellite.step(s, now, ("frame", raw), cfg_s)
                back += more
            out = []
            for raw in back:
                g, more, _ = ground.step(g, now, ("frame", raw), cfg_g)
                out += more
        if g["command"] != goal:
            return s["last"] == goal
        if g["wait"] is None or g["wait"] >= PASS:
            return False
        now = g["wait"]
        g, out, _ = ground.step(g, now, ("tick",), cfg_g)


def explore(sends, changes=2, commands=1, broken=()):
    """Every state that can be reached while the ground speaks at most this many times. Gives the counts and the bad states."""
    cfg_s, cfg_g = settings(broken)
    launch = keys.launch_key()
    first = (satellite.new_state(launch), {**ground.new_state(launch), "pass_end": PASS}, (), ())
    layers = [collections.deque([(first, ())])] + [collections.deque() for _ in range(sends)]
    seen, pairs, events, unshared, moves = set(), {}, 0, [], collections.Counter()

    def add(level, s, g, up, down, path):
        nonlocal events
        events += 1
        up = tuple(x for x in up if x[0] > s["rx"])         # an older frame is refused for ever
        down = tuple(x for x in down if x[0] > g["rx"])
        layers[level].append(((s, g, up, down), path))

    def ground_moves(level, s, g, up, down, now, event, path):
        new, out, rows = ground.step(g, now, event, cfg_g)
        moves.update(rows)
        if out and level == sends:
            return                                          # the limit of this search
        if new["wait"] is not None:
            new = {**new, "wait": 1.0}
        add(level + bool(out), s, {**new, "pass_end": PASS}, up + tuple(up_label(new, raw) for raw in out), down, path)

    for level, todo in enumerate(layers):
        while todo:
            (s, g, up, down), path = todo.pop()
            name = same(s, g, up, down)
            if name in seen:
                continue
            seen.add(name)
            pairs.setdefault(name[:2], (s, g, path))
            if not share(s, g):
                unshared.append(path)
                continue
            for i, raw, label in up:                        # a command frame arrives
                before = held(s, "down")
                new, out, rows = satellite.step(s, 0, ("frame", raw), cfg_s)
                moves.update(rows)
                if new is not s:
                    known = {**before, **held(new, "down")}
                    add(level, new, g, up, down + tuple(down_label(known, x) for x in out), (*path, f"{rows[-1]}"))
            for i, raw, label, _ in down:                   # a telemetry frame arrives
                ground_moves(level, s, g, up, down, 0, ("frame", raw), (*path, f"ground hears {label}"))
            if s["until"] is not None:                      # time is up at the satellite
                new, _, rows = satellite.step(s, s["until"], ("tick",), cfg_s)
                moves.update(rows)
                add(level, new, g, up, down, (*path, rows[0]))
            if g["until"] is not None:                      # time is up at the ground
                ground_moves(level, s, {**g, "wait": None, "silent": 0}, up, down, g["until"], ("tick",), (*path, "ground: time is up"))
            for silent in (0, ground.SILENT_TRIES):         # the ground speaks again, with either key
                ground_moves(level, s, {**g, "wait": None, "silent": silent}, up, down, 0, ("tick",), (*path, f"ground speaks ({silent})"))
            if g["phase"] == "IDLE" and g["change"] <= changes:
                ground_moves(level, s, g, up, down, 0, ("operator", "change"), (*path, "order: change"))
            if not g["command"] and g["next_command"] <= commands:
                ground_moves(level, s, g, up, down, 0, ("operator", "command"), (*path, "order: command"))
    stuck = [path for s, g, path in pairs.values() if not works(s, g, cfg_s, cfg_g)]
    return {"sends": sends, "changes": changes, "commands": commands, "states": len(seen), "events": events, "pairs": len(pairs),
            "no_shared_key": len(unshared), "no_command": len(stuck), "example": list((unshared or stuck or [()])[0]),
            "max_keys": max(bool(s["main"]) + bool(s["spare"]) for s, _, _ in pairs.values()), "rows": dict(sorted(moves.items()))}
