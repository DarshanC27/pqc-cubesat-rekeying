"""The ground's side as a pure state machine: saved state, time and event in; new state, frames and row names out.

No clock, no socket and no file in here. The row names (G1 to G17) are those of docs/state-table.md.
The caller must save the new state before it sends the frames.

Events: ("operator", "change"), ("operator", "command"), ("pass", its end), ("frame", bytes), ("tick",), ("boot",).
"""
from . import frames as fr, keys, messages as ms, pieces as pc

HOUR = 3600
LIMITS = {"IDLE": None, "ASKING": 8 * HOUR, "SENDING": 8 * HOUR, "TESTING": 8 * HOUR, "CONFIRMING": 24 * HOUR}
TABLE = {"G1": ("IDLE", "ASKING"), "G2": ("ASKING", "ASKING"), "G3": ("ASKING", "SENDING"), "G4": ("ASKING", "ASKING"),
         "G5": ("ASKING", "IDLE"), "G6": ("SENDING", "SENDING"), "G7": ("SENDING", "TESTING"), "G8": ("SENDING", "IDLE"),
         "G9": ("TESTING", "TESTING"), "G10": ("TESTING", "CONFIRMING"), "G11": ("TESTING", "IDLE"),
         "G12": ("CONFIRMING", "CONFIRMING"), "G13": ("CONFIRMING", "IDLE"), "G14": ("CONFIRMING", "IDLE"),
         "G15": ("CONFIRMING", "CONFIRMING"), "G16": (None, "same"), "G17": (None, "same")}
WIPES = {"G8", "G11", "G13", "G14"}                     # rows that delete a key: write both slots
SILENT_TRIES = 4
PIECE_ROOM = fr.TC_MAX - fr.TC_OVERHEAD - ms.PIECE_HEAD
RESEND = {"ASKING": "G4", "SENDING": "G6", "TESTING": "G9", "CONFIRMING": "G12"}
_NOTHING = {"offer": {}, "offer_total": 0, "answer": "", "acked": 0, "proof": "", "until": None}


def new_state(launch):
    return {"phase": "IDLE", "main": launch, "spare": None, "change": 1, **_NOTHING, "rx": 0, "tx": 1,
            "command": None, "next_command": 1, "last_done": 0, "alarm": False, "outcome": None,
            "pass_end": 0, "wait": None, "asked": 0, "silent": 0, "fresh": True}


def step(st, now, event, cfg):
    """cfg: design, signer (for the signed design), limits, link (speeds, delay, margin), broken (for tests)."""
    kind, rows, old = event[0], [], st
    if kind == "boot":
        st = {**st, "pass_end": 0, "wait": None, "silent": 0}
        if "counter-not-saved" in cfg["broken"]:
            st = {**st, "tx": 1}
        return st, [], []
    if st["until"] is not None and now >= st["until"]:
        st, row = _time_is_up(st)
        rows.append(row)
    if kind == "frame":
        st, more = _hear(st, now, event[1], cfg)
        rows += more
        if st is old:
            return st, [], rows                         # refused: nothing changes, nothing is sent
    elif kind == "pass":
        st = {**st, "pass_end": event[1], "wait": None, "silent": 0}
    elif kind == "operator" and event[1] == "command" and not st["command"]:
        st = {**st, "command": st["next_command"], "next_command": st["next_command"] + 1, "wait": None, "fresh": True}
    elif kind == "operator" and event[1] == "change" and st["phase"] == "IDLE" and st["change"] < 65534:
        st = {**st, "phase": "ASKING", "change": st["change"] + 1, **_NOTHING, "outcome": None, "alarm": False,
              "until": now + cfg["limits"]["ASKING"], "wait": None, "fresh": True}
        rows.append("G1")
    st, out, more = _speak(st, now, cfg)
    return st, out, rows + more


def wake(st):
    """When to call step() again if nothing else happens."""
    times = [st["until"]] if st["until"] is not None else []
    if st["wait"] is not None and st["wait"] < st["pass_end"]:      # after the pass there is nobody to talk to
        times.append(st["wait"])
    return min(times) if times else None


def _over(st, ok, **changes):
    return {**st, "phase": "IDLE", **_NOTHING, "outcome": [st["change"], ok], "wait": None, "silent": 0,
            "fresh": True, **changes}


def _time_is_up(st):
    phase = st["phase"]
    if phase == "CONFIRMING":
        return {**st, "alarm": True, "until": None}, "G15"
    return _over(st, False, spare=None), {"ASKING": "G5", "SENDING": "G8", "TESTING": "G11"}[phase]


def _hear(st, now, raw, cfg):
    held = [st["main"]] + ([st["spare"]] if st["spare"] and st["phase"] in ("TESTING", "CONFIRMING") else [])
    try:
        index, number, data = fr.tm_open(raw, {k["n"]: bytes.fromhex(k["down"]) for k in held})
        if number <= st["rx"]:
            raise fr.Refused("old number")
        kind, f = ms.read_down(data)
    except fr.Refused:
        return st, ["G17"]
    st = {**st, "rx": number, "silent": 0}
    phase, c = st["phase"], st["change"]
    if kind == "offer":
        return _hear_offer(st, now, f, cfg) if phase == "ASKING" and f["change"] == c else (st, [])

    rows, answers = [], f["heard"] >= st["asked"]       # is this the answer to the latest thing that was sent?
    if answers:
        st = {**st, "wait": None}
    if st["command"] and f["last"] == st["command"]:
        st = {**st, "command": None, "last_done": f["last"], "wait": None, "fresh": True}
        rows.append("G16")
    dropped = f["change"] >= c and f["main"] == st["main"]["n"]     # the satellite knows of this change ...
    if phase == "ASKING" and dropped and not (f["phase"] == "COLLECTING" and f["change"] == c):     # ... and left it
        return _over(st, False, change=max(c, f["change"])), rows + ["G5"]
    if phase == "SENDING" and dropped:
        if f["change"] == c and f["phase"] == "COLLECTING":
            return {**st, "acked": f["have"]}, rows
        if f["change"] == c and f["phase"] == "PENDING" and f["proof"].hex() == st["proof"]:
            return {**st, "phase": "TESTING", **_NOTHING, "until": now + cfg["limits"]["TESTING"], "wait": None,
                    "fresh": True}, rows + ["G7"]
        return _over(st, False, spare=None), rows + ["G8"]
    if phase == "TESTING":
        if f["main"] == c:
            st = {**st, "phase": "CONFIRMING", "main": st["spare"], "spare": st["main"], "wait": None,
                  "until": now + cfg["limits"]["CONFIRMING"], "fresh": True}
            return ({**st, "spare": None} if "forget-old-early" in cfg["broken"] else st), rows + ["G10"]
        if dropped and f["phase"] != "PENDING":
            return _over(st, False, spare=None), rows + ["G11"]
    if phase == "CONFIRMING":
        if f["main"] == c and not f["spare"]:
            return _over(st, True, spare=None), rows + ["G13"]
        if st["spare"] and f["main"] == st["spare"]["n"]:
            return _over(st, False, main=st["spare"], spare=None), rows + ["G14"]
    return st, rows


def _hear_offer(st, now, f, cfg):
    if st["offer_total"] not in (0, f["total"]) or not f["index"] < f["total"] <= 16:
        return st, []
    st = {**st, "offer": pc.add(st["offer"], f["index"], f["data"]), "offer_total": f["total"]}
    offer = pc.join(st["offer"], f["total"])
    if offer is None:
        return st, ["G2"]
    try:
        answer, new, proof = keys.make_answer(cfg["design"], st["main"], st["change"], offer, cfg.get("signer"))
    except (keys.BadAnswer, ValueError):
        return _over(st, False), ["G5"]
    return {**st, "phase": "SENDING", "spare": new, **_NOTHING, "answer": answer.hex(), "proof": proof.hex(),
            "until": now + cfg["limits"]["SENDING"], "wait": None, "fresh": True}, ["G3"]


def _speak(st, now, cfg):
    """Send the next thing, if a pass is on and nothing is being waited for."""
    if not now < st["pass_end"] or (st["phase"] == "IDLE" and not st["command"]):
        return st, [], []
    if st["wait"] is not None:
        if now < st["wait"]:
            return st, [], []
        st = {**st, "wait": None, "silent": st["silent"] + 1}       # the time for an answer has passed
    key, burst, replies = _burst(st, cfg)
    link = cfg["link"]
    up = sum(fr.tc_radio_bytes(fr.TC_OVERHEAD + len(b)) for b in burst) * 8 / link["up"]
    if now + up > st["pass_end"]:
        return st, [], []                               # it would not all get out in this pass
    tx, out = st["tx"], []
    for b in burst:
        out.append(fr.tc_seal(bytes.fromhex(key["up"]), key["n"], tx, b))
        tx += 1
    # the longer the silence, the longer the pause: a dead link is not worth a thousand frames
    patience = link["margin"] * (2 ** min(st["silent"], 3) if st["silent"] < 16 else 240)
    wait = now + up + replies * fr.tm_radio_bytes() * 8 / link["down"] + 2 * link["delay"] + patience
    rows = ["G16"] if st["command"] else [] if st["fresh"] else [RESEND[st["phase"]]]
    return {**st, "tx": tx, "asked": tx - 1, "wait": wait, "fresh": False}, out, rows


def _burst(st, cfg):
    """What to send now: (key, messages, telemetry frames expected back)."""
    phase, c, main = st["phase"], st["change"], st["main"]
    # four silent tries with one key, then four with the other, for as long as there are two that may work
    other = phase in ("TESTING", "CONFIRMING") and st["spare"] and st["silent"] // SILENT_TRIES % 2 == 1
    if st["command"]:                                   # a normal command goes first, in every state
        return (st["spare"] if phase == "CONFIRMING" and other else main), [ms.command(st["command"])], 1
    if phase == "ASKING":
        parts = st["offer_total"] or -(-keys.OFFER_LEN[cfg["design"]] // (fr.TM_ROOM - ms.OFFER_HEAD))
        want = pc.missing(st["offer"], parts)
        return main, [ms.begin(c, keys.DESIGNS[cfg["design"]], pc.bitmap(want))], len(want)
    if phase == "SENDING":
        parts = pc.split(bytes.fromhex(st["answer"]), PIECE_ROOM)
        want = [i for i in range(len(parts)) if not st["acked"] >> i & 1] or [len(parts) - 1]
        return main, [ms.piece(c, i, len(parts), parts[i], i == want[-1]) for i in want], 1
    if phase == "TESTING":
        return (main, [ms.ask()], 1) if other else (st["spare"], [ms.test(c)], 1)
    return (st["spare"], [ms.ask()], 1) if other else (main, [ms.confirm(c)], 1)
