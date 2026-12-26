"""The simulator: both ends, the link between them, a fast clock, and faults at chosen points.

Each end is a small computer: it takes an event, works out its new state, saves it, then sends. A crash can come between
any two of those. After a crash only the saved bytes are left, exactly as on a real computer.
"""
import heapq, random
from . import ground, keys, naive, satellite, store
from .link import Link, Passes

BOOT = {"G": 60.0, "S": 30.0}       # seconds until a computer is back after a crash
LONG_CUT = 30 * 3600.0              # longer than every time limit that deletes a key
GIVE_UP = 24                        # passes to wait for a command before the ground counts as locked out
EARLIER = 5000                      # frames already sent each way: the satellite has been in use for a while
MARGIN = 0.25                       # seconds that the ground waits beyond the calculated time of an answer


class Node:
    def __init__(self, name, machine, step, state, cfg):
        self.name, self.machine, self.do, self.cfg = name, machine, step, cfg
        self.state, self.up, self.slots, self.wake = state, True, store.TwoSlots(state), None


class World:
    def __init__(self, seed=0, design="hybrid", link=None, passes=None, faults=None, broken=(), simple=False, limits=None,
                 trace=False, launch=None):
        self.rng = random.Random(seed)
        self.passes = passes or Passes()
        self.link = Link(self.passes, self.rng, **(link or {}))
        self.now, self.heap, self.order = 0.0, [], 0
        self.faults, self.broken, self.simple = dict(faults or {}), frozenset(broken), simple
        self.steps, self.sent, self.log = 0, 0, [] if trace else None
        self.rows, self.moves = set(), set()
        self.fault_time, self.fault_over = None, 0.0    # when the first fault came, and when the last one was over
        self.right_after = None                         # which keys each end held at the moment of the first fault
        self.max_keys, self.on_fault = 0, None
        launch = launch or keys.launch_key()
        signer, public = keys.signing_pair() if design == "signed" else (None, None)
        g = {"design": design, "signer": signer, "broken": self.broken, "limits": {**ground.LIMITS, **(limits or {})},
             "link": {"up": self.link.speed["up"], "down": self.link.speed["down"], "delay": self.link.delay, "margin": MARGIN}}
        s = {"design": design, "ground_public": public, "broken": self.broken, "limits": {**satellite.LIMITS, **(limits or {})}}
        used = {"tx": EARLIER + 1, "rx": EARLIER}
        self.nodes = {"G": Node("G", ground, naive.ground_step if simple else ground.step, {**ground.new_state(launch), **used}, g),
                      "S": Node("S", satellite, naive.satellite_step if simple else satellite.step, {**satellite.new_state(launch), **used}, s)}
        self.known = {launch["up"].encode()}

    G = property(lambda self: self.nodes["G"].state)
    S = property(lambda self: self.nodes["S"].state)

    # ---- events

    def at(self, t, target, event):
        self.order += 1
        heapq.heappush(self.heap, (t, self.order, target, event))

    def run(self, until, stop=None):
        """Move the clock to `until`, or to the moment when stop() becomes true."""
        while self.heap and self.heap[0][0] <= until:
            self.now, _, target, event = heapq.heappop(self.heap)
            if target == "call":
                event()
            else:
                self.feed(self.nodes[target], event)
            if stop and stop():
                return True
        self.now = until
        return False

    def feed(self, node, event):
        if not node.up:
            return
        if event[0] == "frame" and not self.link.arrives(self.now):
            return
        if event[0] == "tick" and (node.wake is None or self.now < node.wake):
            return                                      # an old alarm clock
        old = node.state
        new, out, rows = node.do(old, self.now, event, node.cfg)
        self.rows.update(rows)
        if new is old and not out:
            self._set_alarm(node)
            return
        self.steps += 1
        k = self.steps
        self.moves.add((node.name, tuple(rows), old["phase"], new["phase"]))
        if self.log is not None:
            self.log.append({"step": k, "t": round(self.now, 3), "end": node.name, "event": event[0], "rows": rows, "from": old["phase"],
                             "to": new["phase"], "keys": key_numbers(new), "sends": len(out)})
        fault = self.faults.get(("step", k))
        crash = fault[1] if fault and fault[0] == "crash" else None
        if crash == "before-save":
            return self.crash(node)
        if crash == "during-save":
            node.slots.save(new, cut=self.rng.randrange(1, 400))
            return self.crash(node)
        early = "speak-before-saving" in self.broken    # a rule switched off on purpose
        if early:
            for raw in out:
                self.transmit(node, raw)
            if crash:
                return self.crash(node)
        if new is not old:
            node.slots.save(new, wipe=any(r in node.machine.WIPES for r in rows) or "switched" in rows)
            node.state = new
            if node.name == "S":
                self._count_keys(node)
        if fault and fault[0] == "cut":
            self.cut(fault[1])
        if crash == "after-save":
            return self.crash(node)
        if not early:
            for i, raw in enumerate(out):
                self.transmit(node, raw)
                if crash == ("mid-send", i):
                    return self.crash(node)
        if crash == "after-send":
            return self.crash(node)
        if fault and fault[0] == "crash other":
            self.crash(self.nodes["S" if node.name == "G" else "G"])
        self._set_alarm(node)

    def _set_alarm(self, node):
        wake = node.machine.wake(node.state)
        if wake is not None and wake != node.wake:
            self.at(max(wake, self.now), node.name, ("tick",))
        node.wake = wake

    def transmit(self, node, raw):
        self.sent += 1
        fault = self.faults.get(("frame", self.sent))
        direction, other = ("up", "S") if node.name == "G" else ("down", "G")
        if self.log is not None:
            self.log[-1].setdefault("frames", []).append([self.sent, direction, len(raw)])
        for t, data in self.link.send(self.now, direction, raw, fault):
            self.at(t, other, ("frame", data))
        if fault:
            self._fault(self.now)

    # ---- faults

    def _fault(self, over):
        if self.fault_time is None:
            self.fault_time, self.right_after = self.now, self.keys()
        self.fault_over = max(self.fault_over, over)
        if self.on_fault:
            self.on_fault()

    def crash(self, node):
        if not node.up:
            return
        node.up, node.state, node.wake = False, None, None
        back = self.now + BOOT[node.name]
        self.at(back, "call", lambda: self.boot(node))
        self._fault(back)

    def boot(self, node):
        node.up = True
        state = node.slots.load()
        state, _, _ = node.do(state, self.now, ("boot",), node.cfg)
        node.state = state
        node.slots.save(state, wipe=True)               # both slots good again, whatever the crash left behind
        self._set_alarm(node)
        if node.name == "G" and self.passes.end(self.now):
            self.feed(node, ("pass", self.passes.end(self.now)))

    def cut(self, how_long):
        end = self.passes.end(self.now) or self.now
        self.link.cut_until = max(self.link.cut_until, end if how_long == "pass" else self.now + how_long)
        self._fault(self.link.cut_until)

    # ---- what is true now

    def _count_keys(self, node):
        """How many command keys can be found in everything that the satellite has saved, old slot included?"""
        for k in (node.state["main"], node.state["spare"]):
            if k:
                self.known.add(k["up"].encode())
        saved = b"".join(node.slots.slots)
        self.max_keys = max(self.max_keys, sum(k in saved for k in self.known))

    def keys(self):
        """Which keys each end holds: [main, spare] by number. A computer that is off is read from its saved state."""
        return {n: key_numbers(x.state if x.up else x.slots.load()) for n, x in self.nodes.items()}

    def share_a_key(self):
        g, s = (x.state if x.up else x.slots.load() for x in self.nodes.values())
        ups = lambda st: {k["up"] for k in (st["main"], st["spare"]) if k}
        return bool(ups(g) & ups(s))

    def settled(self):
        return all(x.up and x.state["phase"] == "IDLE" for x in self.nodes.values())


def key_numbers(st):
    return [st["main"]["n"], st["spare"]["n"] if st["spare"] else None]


class Operator:
    """The person at the ground station: starts a key change, and sends normal commands.

    probe says when the first command goes out: "now" (straight after the first fault), "next" (at the start of the pass
    after it) or "none" (only when the key change is over). retry: start again when a change ends on the old key.
    """

    def __init__(self, world, probe="next", retry=False):
        self.w, self.probe, self.retry = world, probe, retry
        self.asked, self.number, self.waits, self.starts = None, None, [], 0
        if probe == "now":
            world.on_fault = self.command
        world.at(world.now, "call", self._pass)

    def _pass(self):
        w, g = self.w, self.w.nodes["G"]
        if g.up:
            failed = self.retry and g.state["outcome"] and not g.state["outcome"][1]
            if g.state["phase"] == "IDLE" and (g.state["change"] == 1 or failed):
                self.starts += 1                            # not started yet, or the order was lost in a crash
                w.feed(g, ("operator", "change"))
            if self.probe == "next" and w.fault_time is not None:
                self.command()
        if g.up:
            w.feed(g, ("pass", w.now + w.passes.length))
        w.at(w.passes.next(w.now), "call", self._pass)

    def command(self):
        """Ask for one normal command, unless one is still open or was the probe of an earlier fault."""
        if self.asked is None:
            self.asked, self.number = self.w.now, None
            self.w.at(self.w.now, "call", self._try)

    def _try(self):
        """The order stays on the desk until the ground computer has saved it."""
        w, g = self.w, self.w.nodes["G"]
        if self.number is not None:
            return
        if g.up and not g.state["command"]:
            before = g.state["next_command"]
            w.feed(g, ("operator", "command"))
            if g.up and g.state["next_command"] > before:
                self.number = before
                return
        w.at(w.now + 5.0, "call", self._try)

    def answered(self):
        """Has the command been reported as done? Notes how many passes that took, 1 being the first one possible."""
        w, g = self.w, self.w.nodes["G"]
        if self.number is not None and g.up and g.state["last_done"] >= self.number and len(self.waits) < self.number:
            since = max(self.asked, w.fault_over)
            first = w.passes.number(since) + (0 if w.passes.end(since) else 1)          # the first pass there was to use
            self.waits.append(max(1, w.passes.number(w.now) - first + 1))
        return self.number is not None and len(self.waits) >= self.number


def key_change(world, probe="next", passes=GIVE_UP, retry=False):
    """One key change with whatever trouble the world has in store, and normal commands. Gives what happened."""
    op, w, n = Operator(world, probe, retry), world, world.passes
    ended = lambda: w.settled() and w.G["outcome"] is not None and (w.G["outcome"][1] or not retry)

    def finished():
        answered = op.answered()
        return ended() and (answered or (op.asked is None and (probe == "none" or w.fault_time is None)))

    def go_on(stop, since):
        p = n.number(w.now)
        while p <= n.number(since()) + passes and not w.run((p + 1) * n.period - 1e-3, stop):
            p += 1

    go_on(finished, lambda: w.fault_over)
    over = n.number(w.now) if ended() else None                     # the pass in which the change was settled
    contact = None if over is None else over * n.length + min(n.length, w.now - over * n.period)
    used = {"frames": dict(w.link.frames), "bytes": dict(w.link.bytes), "busy": dict(w.link.busy),
            "saves": {k: x.slots.writes for k, x in w.nodes.items()}}
    lockout = False
    if op.asked is None or op.answered():                           # and one normal command at the very end
        op.asked, start = None, w.now
        op.command()
        go_on(op.answered, lambda: max(start, w.fault_over))
    lockout = not op.answered()
    g = w.nodes["G"]
    return {"waited": None if lockout else max(op.waits), "waits": op.waits, "lockout": lockout, "right_after": w.right_after,
            "keys": w.keys(), "share": w.share_a_key(), "outcome": (g.state if g.up else g.slots.load())["outcome"],
            "passes": None if over is None else over + 1, "contact": contact, "starts": op.starts, "max_keys": w.max_keys,
            "steps": w.steps, "sent": w.sent, **used}
