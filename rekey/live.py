"""The live demo: the same two state machines, each in its own container, with real processes that really die.

    ground-keys  10.77.9.10:8000    ground's state machine and its saved state
    station      10.77.9.11:8010    pass planner and antenna: passes frames on while the satellite is overhead
    link         10.77.9.30 and 10.77.9.158:9600    the link emulator, the only way between the two networks
    conditions   10.77.9.40 and 10.77.9.168         sets loss, repeats and cuts in the emulator
    radio        10.77.9.150:8020   the satellite's radio
    space-keys   10.77.9.151:8030   satellite's state machine and its saved state

Everything is UDP between these containers. Nothing here is a radio, and nothing is reachable from outside.
"""
import hashlib, heapq, json, os, random, select, socket, sys, time
from . import frames as fr, ground, keys, satellite, store
from .link import Link, Passes

NET = os.environ.get("NET", "10.77.9")
KEYS, STATION, LINK_G, LINK_S = (f"{NET}.10", 8000), (f"{NET}.11", 8010), (f"{NET}.30", 9600), (f"{NET}.158", 9600)
RADIO, SPACE = (f"{NET}.150", 8020), (f"{NET}.151", 8030)
CONTROL = 9601
T0 = float(os.environ.get("T0", 0))
PASSES = Passes(float(os.environ.get("PASS", 20)), float(os.environ.get("PERIOD", 26)))


def log(what, **more):
    print(json.dumps({"t": round(time.time() - T0, 3), "what": what, **more}), flush=True)


def sock(address):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(address)
    return s


def finger(key):
    """A short fingerprint, so that two keys can be compared without printing them."""
    return hashlib.sha256(b"fingerprint" + key["up"].encode()).hexdigest()[:12] if key else None


def summary(st):
    return {"phase": st["phase"], "main": st["main"]["n"], "spare": st["spare"]["n"] if st["spare"] else None,
            "key": finger(st["main"]), "commands_done": st.get("done", st.get("last_done"))}


def computer(name, machine, new_state, address, peer, cfg):
    """One end. It crashes once after each row named in CRASH_AFTER_SAVING, after the save and before it sends."""
    folder = "/state"
    slots = store.FileSlots(folder, new_state(keys.launch_key(bytes.fromhex(os.environ["LAUNCH_SECRET"]))))
    st, _, _ = machine.step(slots.load(), time.time(), ("boot",), cfg)
    slots.save(st, wipe=True)
    log("boot", end=name, **summary(st))
    s = sock(("0.0.0.0", address[1]))
    while True:
        wake = machine.wake(st)
        ready, _, _ = select.select([s], [], [], 1.0 if wake is None else min(1.0, max(0.0, wake - time.time())))
        event = ("tick",)
        if ready:
            data, _ = s.recvfrom(2048)
            if data[:1] == b"F":
                event = ("frame", data[1:])
            elif data[:1] == b"P":
                if st["pass_end"] > time.time():
                    continue                                    # it knows about this pass already
                event = ("pass", time.time() + float(data[1:]))
            elif data[:1] == b"O":
                event = ("operator", data[1:].decode())
        new, out, rows = machine.step(st, time.time(), event, cfg)
        if new is st and not out:
            if rows:
                log("refused a frame", end=name)
            continue
        slots.save(new, wipe=any(r in machine.WIPES for r in rows))
        if rows and not (event[0] == "tick" and new["phase"] == st["phase"]):
            log("step", end=name, rows=rows, before=st["phase"], **summary(new))
        for row in rows:
            if row in os.environ.get("CRASH_AFTER_SAVING", "").split(","):
                mark = f"{folder}/crashed-{row}"
                if not os.path.exists(mark):
                    open(mark, "w").close()
                    log("CRASH: saved, but nothing sent", end=name, rows=rows, **summary(new))
                    os._exit(137)                               # no clean-up of any kind
        st = new
        for raw in out:
            s.sendto(b"F" + raw, peer)


def ground_keys():
    cfg = {"design": "hybrid", "signer": None, "broken": frozenset(), "limits": ground.LIMITS,
           "link": {"up": 9600, "down": 9600, "delay": 0.01, "margin": 0.4}}
    computer("ground", ground, ground.new_state, KEYS, STATION, cfg)


def space_keys():
    cfg = {"design": "hybrid", "ground_public": None, "broken": frozenset(), "limits": satellite.LIMITS}
    computer("satellite", satellite, satellite.new_state, SPACE, RADIO, cfg)


def station():
    s, was = sock(("0.0.0.0", STATION[1])), None
    while True:
        now = time.time() - T0
        end = PASSES.end(now) if now >= 0 else None
        if end:
            s.sendto(b"P%f" % (end - now), KEYS)                # "the satellite is overhead for so many seconds"
        if bool(end) != was:
            was = bool(end)
            log("a pass begins" if end else "the pass is over", end="station")
        until = time.time() + 0.5
        while time.time() < until:
            if select.select([s], [], [], max(0, until - time.time()))[0]:
                data, sender = s.recvfrom(2048)
                if data[:1] == b"F" and PASSES.end(time.time() - T0):
                    s.sendto(data, LINK_G if sender[0] == KEYS[0] else KEYS)


def radio():
    s = sock(("0.0.0.0", RADIO[1]))
    while True:
        data, sender = s.recvfrom(2048)
        s.sendto(data, LINK_S if sender[0] == SPACE[0] else SPACE)


def link():
    g, s, control = sock(LINK_G), sock(LINK_S), sock(("0.0.0.0", CONTROL))
    channel = Link(PASSES, random.Random(int(os.environ.get("SEED", 1))))
    waiting, number = [], 0
    while True:
        now = time.time() - T0
        while waiting and waiting[0][0] <= now:
            _, _, out, raw, to = heapq.heappop(waiting)
            if channel.arrives(now):
                out.sendto(b"F" + raw, to)
        ready, _, _ = select.select([g, s, control], [], [], 0.5 if not waiting else max(0.0, min(0.5, waiting[0][0] - now)))
        for x in ready:
            data, sender = x.recvfrom(2048)
            now = time.time() - T0
            if x is control:
                new = json.loads(data)
                if "cut" in new:
                    channel.cut_until = now + new.pop("cut")
                for k, v in new.items():
                    setattr(channel, k, float(v))
                log("conditions", end="link", loss=channel.loss, repeat=channel.repeat, late=channel.late,
                    cut_for=round(max(0.0, channel.cut_until - now), 1), set_by=sender[0])
                continue
            direction, out, to = ("up", s, RADIO) if x is g else ("down", g, STATION)
            raw, number = data[1:], number + 1
            copies = channel.send(now, direction, raw)
            log("frame", end="link", number=number, direction=direction, bytes=len(raw),
                fate="lost" if not copies else "repeated" if len(copies) > 1 else "ok")
            for i, (t, copy) in enumerate(copies):
                heapq.heappush(waiting, (t, number * 10 + i, out, copy, to))


def conditions():
    log("ready", end="conditions")
    while True:
        time.sleep(3600)


def set_(text):
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(json.dumps(json.loads(text)).encode(), (LINK_G[0], CONTROL))


def order(what):
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"O" + what.encode(), ("127.0.0.1", KEYS[1]))


def status():
    print(json.dumps(summary(store.FileSlots("/state").load())))


def reach(address, port):
    """Can this container open a connection there? Used to show that the two networks are apart."""
    try:
        socket.create_connection((address, int(port)), 2).close()
        print("reached")
    except ConnectionRefusedError:
        print("reached")                                        # something answered
    except OSError as e:
        print("not reachable:", type(e).__name__)


if __name__ == "__main__":
    name, *rest = sys.argv[1:]
    {"ground-keys": ground_keys, "space-keys": space_keys, "station": station, "radio": radio, "link": link,
     "conditions": conditions, "set": set_, "order": order, "status": status, "reach": reach}[name](*rest)
