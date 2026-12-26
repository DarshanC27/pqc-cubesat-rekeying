"""The link emulator and the pass planner. Time is a number that the simulator moves, so a week takes milliseconds."""
from . import frames as fr

PERIOD = 95 * 60        # one pass in each orbit of 95 minutes


class Passes:
    """The pass planner: the satellite is overhead for `length` seconds at the start of every `period`."""

    def __init__(self, length=300, period=PERIOD):
        self.length, self.period = length, period

    def number(self, t):
        return int(t // self.period)

    def end(self, t):
        """When the pass that is on at time t ends, or None if there is none."""
        start = self.number(t) * self.period
        return start + self.length if t < start + self.length else None

    def next(self, t):
        return (self.number(t) + 1) * self.period


class Link:
    """One radio channel in each direction. Every probability is for each frame."""

    def __init__(self, passes, rng, up=9600, down=9600, delay=0.005, loss=0.0, repeat=0.0, late=0.0, alter=0.0, replay=0.0):
        self.passes, self.rng = passes, rng
        self.speed, self.delay = {"up": up, "down": down}, delay
        self.loss, self.repeat, self.late, self.alter, self.replay = loss, repeat, late, alter, replay
        self.free = {"up": 0.0, "down": 0.0}            # when each transmitter has finished what it was given
        self.cut_until = -1.0
        self.frames, self.bytes, self.busy = {"up": 0, "down": 0}, {"up": 0, "down": 0}, {"up": 0.0, "down": 0.0}

    def airtime(self, direction, length):
        size = fr.tc_radio_bytes(length) if direction == "up" else fr.tm_radio_bytes(length)
        return size * 8 / self.speed[direction]

    def send(self, now, direction, raw, fault=None):
        """Send one frame. Gives the copies that arrive, as (time, bytes)."""
        begin, took = max(now, self.free[direction]), self.airtime(direction, len(raw))
        done = self.free[direction] = begin + took
        self.frames[direction] += 1
        self.bytes[direction] += len(raw)
        self.busy[direction] += took
        end = self.passes.end(begin)
        if end is None or done > end or begin < self.cut_until or fault == "lose":
            return []
        r, there = self.rng, done + self.delay
        if self.loss and r.random() < self.loss:
            return []
        if fault == "late" or (self.late and r.random() < self.late):       # held back, so that others overtake it
            there += r.uniform(0.5, 3.0)
        first = raw
        if fault == "alter" or (self.alter and r.random() < self.alter):
            first = flip(raw, r)
        copies = [(there, first)]
        if fault == "repeat" or (self.repeat and r.random() < self.repeat):
            copies.append((there + r.uniform(0.001, 1.0), raw))
        if fault == "replay":                           # somebody recorded it and sends it again, later
            copies += [(there + self.passes.period, raw), (there + 86400, raw)]
        elif self.replay and r.random() < self.replay:
            copies.append((there + r.uniform(1, 2 * 86400), raw))
        return copies

    def arrives(self, now):
        return now >= self.cut_until


def flip(raw, rng):
    """Change between one and eight bits."""
    out = bytearray(raw)
    for _ in range(rng.randint(1, 8)):
        out[rng.randrange(len(out))] ^= 1 << rng.randrange(8)
    return bytes(out) if bytes(out) != raw else bytes([raw[0] ^ 1]) + raw[1:]
