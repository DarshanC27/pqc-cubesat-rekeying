"""The version to compare with: each end switches at once and keeps only one key. It looks reasonable, and it fails.

It uses the same frames, the same key agreement, the same numbering and the same saved state as the real one.
Only the switch differs: no pending key, no test, no second command, no way back.
"""
from . import frames as fr, ground, keys, messages as ms, pieces as pc, satellite

GROUND_LIMITS, SAT_LIMITS = ground.LIMITS, satellite.LIMITS


def satellite_step(st, now, event, cfg):
    new, out, rows = satellite.step(st, now, event, cfg)
    if new["phase"] == "PENDING" and st["phase"] == "COLLECTING":       # it has the new key: use it, forget the old one
        key = new["spare"]
        new = {**st, "phase": "IDLE", "main": key, "private": None, "offer": "", "have": {}, "total": 0, "until": None,
               "rx": new["rx"]}
        new, out, _ = satellite._report(new, key, True, "")
        rows = ["switched"]
    return new, out, rows


def ground_step(st, now, event, cfg):
    old = st
    if event[0] == "frame" and st["phase"] == "SENDING":                # is it the report under the new key?
        try:
            index, number, data = fr.tm_open(event[1], {st["spare"]["n"]: bytes.fromhex(st["spare"]["down"])})
            kind, f = ms.read_down(data)
            if number > st["rx"] and kind == "report" and f["main"] == index:
                st = ground._over({**st, "rx": number, "main": st["spare"]}, True, spare=None)
                if st["command"] and f["last"] == st["command"]:
                    st = {**st, "command": None, "last_done": f["last"]}
                st, out, rows = ground._speak(st, now, cfg)
                return st, out, ["switched"] + rows
        except fr.Refused:
            pass
        st = old
    return ground.step(st, now, event, cfg)
