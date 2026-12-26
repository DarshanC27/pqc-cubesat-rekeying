"""The satellite's side as a pure state machine: saved state, time and event in; new state, frames and row names out.

No clock, no socket and no file in here. The row names (S1 to S18) are those of docs/state-table.md.
The caller must save the new state before it sends the frames.
"""
from . import frames as fr, keys, messages as ms, pieces as pc

HOUR = 3600
LIMITS = {"IDLE": None, "COLLECTING": 12 * HOUR, "PENDING": 12 * HOUR, "TRIAL": 12 * HOUR}
TABLE = {"S1": ("IDLE", "COLLECTING"), "S2": ("COLLECTING", "COLLECTING"), "S3": ("COLLECTING", "COLLECTING"),
         "S4": ("COLLECTING", "COLLECTING"), "S5": ("COLLECTING", "PENDING"), "S6": ("COLLECTING", "IDLE"),
         "S7": ("COLLECTING", "IDLE"), "S8": ("PENDING", "TRIAL"), "S9": ("PENDING", "IDLE"),
         "S10": ("PENDING", "COLLECTING"), "S11": ("TRIAL", "TRIAL"), "S12": ("TRIAL", "IDLE"), "S13": ("TRIAL", "TRIAL"),
         "S14": ("TRIAL", "IDLE"), "S15": ("TRIAL", "COLLECTING"), "S16": (None, "same"), "S17": (None, "same"),
         "S18": (None, "same")}
WIPES = {"S3", "S5", "S6", "S7", "S9", "S10", "S12", "S14", "S15"}      # rows that delete a key: write both slots
OFFER_ROOM = fr.TM_ROOM - ms.OFFER_HEAD
_NOTHING = {"private": None, "offer": "", "have": {}, "total": 0, "proof": "", "until": None}


def new_state(launch):
    return {"phase": "IDLE", "main": launch, "spare": None, "change": 1, **_NOTHING,
            "rx": 0, "tx": 1, "last": 0, "done": 0}


def step(st, now, event, cfg):
    """cfg: design, ground_public (for the signed design), limits, broken (rules switched off on purpose, for tests)."""
    if event[0] == "boot":
        limit = cfg["limits"][st["phase"]]
        if limit and st["until"] > now + limit:         # the clock went back: wait one full limit from here, no longer
            st = {**st, "until": now + limit}
        return st, [], []
    rows = []
    if st["until"] is not None and now >= st["until"]:
        st, row = _time_is_up(st, cfg)
        rows.append(row)
    if event[0] == "frame":
        st, out, row = _hear(st, now, event[1], cfg)
        return st, out, rows + [row]
    return st, [], rows


def wake(st):
    """When to call step() again if nothing else happens."""
    return st["until"]


def _time_is_up(st, cfg):
    if st["phase"] == "COLLECTING":
        return {**st, "phase": "IDLE", **_NOTHING}, "S7"
    if st["phase"] == "PENDING":
        return {**st, "phase": "IDLE", "spare": None, **_NOTHING}, "S9"
    if "time-deletes-old" in cfg["broken"]:
        return {**st, "phase": "IDLE", "spare": None, **_NOTHING}, "S14"
    return {**st, "phase": "IDLE", "main": st["spare"], "spare": None, **_NOTHING}, "S14"


def _hear(st, now, raw, cfg):
    held = {k["n"]: k for k in (st["main"], st["spare"]) if k}
    try:
        index, number, data = fr.tc_open(raw, {n: bytes.fromhex(k["up"]) for n, k in held.items()})
        if number <= st["rx"]:
            raise fr.Refused("old number")
        if "narrow-window" in cfg["broken"] and number > st["rx"] + 8:
            raise fr.Refused("number too far ahead")
        kind, answer, f = ms.read_up(data)
        role = "main" if index == st["main"]["n"] else "pending" if st["phase"] == "PENDING" else "old"
        if role == "pending" and (kind != ms.TEST or f[0] != index):
            raise fr.Refused("only a test may use a pending key")
    except fr.Refused:
        return st, [], "S18"
    st = {**st, "rx": number}
    speak = held[index]                                 # the report goes back under the key that the frame used
    phase, change = st["phase"], st["change"]
    trial_new = phase == "TRIAL" and role == "main"

    if kind == ms.TEST and role == "pending":
        st = {**st, **_NOTHING, "phase": "TRIAL", "main": st["spare"], "spare": st["main"], "until": now + cfg["limits"]["TRIAL"]}
        if "test-deletes-old" in cfg["broken"]:
            st = {**st, "phase": "IDLE", "spare": None, "until": None}
        return _report(st, speak, True, "S8")
    if kind == ms.TEST and trial_new and "repeated-test-counts" not in cfg["broken"]:
        return _report(st, speak, answer, "S11")
    if trial_new:                                       # the second good command under the new key
        st = _carry_out({**st, "phase": "IDLE", "spare": None, **_NOTHING}, kind, f)
        return _report(st, speak, answer, "S12")

    if kind == ms.BEGIN:
        c, design, want = f
        higher = c > change or ("any-number" in cfg["broken"] and c != change)
        if higher and design == keys.DESIGNS[cfg["design"]] and c < 65535:
            row = {"IDLE": "S1", "COLLECTING": "S3", "PENDING": "S10", "TRIAL": "S15"}[phase]
            private, offer = keys.new_offer(cfg["design"])
            st = {**st, "phase": "COLLECTING", "main": st["spare"] if phase == "TRIAL" else st["main"], "spare": None,
                  "change": c, **_NOTHING, "private": private, "offer": offer.hex(), "until": now + cfg["limits"]["COLLECTING"]}
            return _offer(st, speak, want, row)
        if phase == "COLLECTING" and c == change:
            return _offer(st, speak, want, "S2")
        return _report(st, speak, answer, "S17")

    if kind == ms.PIECE:
        c, index_, total, body = f
        fits = phase == "COLLECTING" and c == change and index_ < total <= 16 and st["total"] in (0, total)
        if not fits or str(index_) in st["have"]:
            return _report(st, speak, answer, "S17")
        st = {**st, "have": pc.add(st["have"], index_, body), "total": total}
        whole = pc.join(st["have"], total)
        if whole is None:
            return _report(st, speak, answer, "S4")
        try:
            new, proof = keys.take_answer(cfg["design"], st["main"], c, st["private"], bytes.fromhex(st["offer"]), whole,
                                          cfg.get("ground_public"))
        except keys.BadAnswer:
            return _report({**st, "phase": "IDLE", **_NOTHING}, speak, True, "S6")
        st = {**st, "phase": "PENDING", "spare": new, **_NOTHING, "proof": proof.hex(), "until": now + cfg["limits"]["PENDING"]}
        return _report(st, speak, True, "S5")

    if kind in (ms.COMMAND, ms.ASK):
        return _report(_carry_out(st, kind, f), speak, answer, "S13" if role == "old" else "S16")
    return _report(st, speak, answer, "S17")            # a late test or confirm


def _carry_out(st, kind, f):
    """Do a normal command, once: the same command number again is only reported again."""
    if kind != ms.COMMAND or f[0] == st["last"]:
        return st
    return {**st, "last": f[0], "done": st["done"] + 1}


def _report(st, key, wanted, row):
    if not wanted:
        return st, [], row
    data = ms.report(st["phase"], st["main"]["n"], st["spare"]["n"] if st["spare"] else 0, st["change"],
                     pc.bitmap(int(i) for i in st["have"]), bytes.fromhex(st["proof"]) or bytes(16), st["last"], st["rx"])
    return {**st, "tx": st["tx"] + 1}, [fr.tm_seal(bytes.fromhex(key["down"]), key["n"], st["tx"], data)], row


def _offer(st, key, want, row):
    parts, out, tx = pc.split(bytes.fromhex(st["offer"]), OFFER_ROOM), [], st["tx"]
    for i, part in enumerate(parts):
        if want >> i & 1:
            out.append(fr.tm_seal(bytes.fromhex(key["down"]), key["n"], tx, ms.offer(st["change"], i, len(parts), part)))
            tx += 1
    return {**st, "tx": tx}, out, row
