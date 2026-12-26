"""The experiments. Each one writes its results as it goes, so that a run that was stopped can continue.

    python -m rekey.campaign NAME [--runs N] [--out FOLDER]

    single   (a) every single fault, at every step, for the real and the naive version
    pairs    (a) two faults in one key change
    random   (b) key changes with random trouble, for the real and the naive version
    sweep    (c) passes needed against loss, pass length and link speed
    designs  (d) classical, hybrid and signed: bytes, frames, time
    rules    (e) one rule of the state table switched off at a time: does it matter?
    orders   (f) every order of events, while the ground speaks at most N times (--runs N)
"""
import argparse, collections, json, os, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from . import explore, faults, frames as fr, ground, keys, messages as ms, pieces as pc, sim, trouble
from .link import Passes

RULES = {
    "test-deletes-old": "the satellite deletes the old key for the first good command, the test itself",
    "repeated-test-counts": "a repeated test counts as the second good command",
    "time-deletes-old": "when its time is up, the satellite deletes the old key and not the new one",
    "forget-old-early": "the ground deletes the old key as soon as the satellite answers under the new one",
    "counter-not-saved": "the ground's frame counter is lost in a reboot",
    "narrow-window": "the satellite refuses frame numbers more than 8 ahead of the last one",
    "speak-before-saving": "both ends send first and save afterwards",
    "any-number": "the satellite accepts a key change with an old number"}


def workers():
    return max(1, min(4, len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def jsonable(where, what):
    return [list(where), what if isinstance(what, str) else [list(x) if isinstance(x, tuple) else x for x in what]]


# ---- (a) single faults and pairs

def _single(job):
    where, what, probe, how = job
    r = faults.try_faults({where: what}, probe, **how)
    return {"fault": jsonable(where, what), "kind": faults.kind(what), "probe": probe, "verdict": faults.verdict(r),
            "waited": r["waited"], "right_after": r["right_after"], "keys": r["keys"], "max_keys": r["max_keys"]}


def single(out, pool, **_):
    data = {"date": time.strftime("%Y-%m-%d"), "steps": {}, "runs": {}}
    for name, how in (("real", {}), ("naive", {"simple": True})):
        base = faults.trace(**how)
        data["steps"][name] = base.log
        jobs = [(where, what, probe, how) for where, what in faults.points(base) for probe in faults.PROBES]
        data["runs"][name] = list(pool.map(_single, jobs, chunksize=8))
        ends = collections.Counter(r["verdict"] for r in data["runs"][name])
        print(f"single faults, {name}: {len(jobs)} runs, {dict(ends)}", flush=True)
    save(out / "single-faults.json", data)


def _pairs(job):
    """Every second fault after one given first fault."""
    where, what, how = job
    base = faults.trace({where: what}, **how)
    if where[0] == "step":
        k = where[1]
        after = (k, max([n for s in base.log if s["step"] <= k for n, _, _ in s.get("frames", [])], default=0))
    else:
        k = next((s["step"] for s in base.log for n, _, _ in s.get("frames", []) if n == where[1]), 1)
        after = (k - 1, where[1])
    c, waited, most, bad = collections.Counter(), collections.Counter(), 0, []
    for where2, what2 in faults.points(base, after, alike=2):
        r = faults.try_faults({where: what, where2: what2}, "next", **how)
        v = faults.verdict(r)
        c[v] += 1
        waited[str(r["waited"])] += 1
        most = max(most, r["max_keys"])
        if v in ("late", "lockout", "not settled") and len(bad) < 3:
            bad.append([jsonable(where, what), jsonable(where2, what2), v])
    return {"first": jsonable(where, what), "ends": c, "waited": waited, "max_keys": most, "bad": bad}


def add_up(parts):
    ends, waited = collections.Counter(), collections.Counter()
    for p in parts:
        ends.update(p["ends"])
        waited.update(p["waited"])
    return {"runs": sum(ends.values()), "ends": dict(ends), "waited": dict(waited), "max_keys": max(p["max_keys"] for p in parts),
            "bad": [b for p in parts for b in p["bad"]][:20]}


def pairs(out, pool, runs=None, **_):
    base = faults.points(faults.trace())
    step = 1 if not runs else max(1, len(base) // runs)
    parts = []
    for i, p in enumerate(pool.map(_pairs, [(where, what, {}) for where, what in base[::step]])):
        parts.append(p)
        if i % 20 == 19:
            save(out / "pairs.json", {"first_faults": len(parts), "of": len(base), "real": add_up(parts)})
    data = {"first_faults": len(parts), "of": len(base), "real": add_up(parts)}
    save(out / "pairs.json", data)
    print("pairs of faults:", data["real"]["runs"], "runs", data["real"]["ends"], "passes", data["real"]["waited"], flush=True)


# ---- (b) random trouble

def _random(job):
    chunk, size, how = job
    ends, waited, passes, kinds = (collections.Counter() for _ in range(4))
    most, starts, happened, frames, contact, bad = 0, 0, 0, 0, 0.0, []
    for seed in range(chunk * size, (chunk + 1) * size):
        r = trouble.one(seed, **how)
        v = faults.verdict(r)
        ends[v] += 1
        waited[str(r["waited"])] += 1
        passes[str(min(r["passes"], 25)) if r["passes"] else "never"] += 1
        kinds[str(r["happened"])] += 1
        most, starts, happened = max(most, r["max_keys"]), starts + r["starts"], happened + r["happened"]
        frames, contact = frames + sum(r["frames"].values()), contact + (r["contact"] or 0)
        if v in ("late", "lockout", "not settled") and len(bad) < 5:
            bad.append([seed, v])
    return {"chunk": chunk, "runs": size, "ends": ends, "waited": waited, "passes": passes, "faults": kinds, "max_keys": most,
            "starts": starts, "happened": happened, "frames": frames, "contact": round(contact, 1), "bad": bad}


def random_(out, pool, runs=None, **_):
    total = runs or 100_000
    size = min(1000, max(50, total // 40))
    for name, how, n in (("real", {}, total), ("naive", {"simple": True}, max(200, total // 10))):
        path = out / f"random-{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        done = {json.loads(line)["chunk"] for line in path.read_text().splitlines()} if path.exists() else set()
        if len(done) * size >= n:                           # finished before: start again. Stopped half-way: go on
            path.unlink()
            done = set()
        jobs = [(c, size, how) for c in range(-(-n // size)) if c not in done]
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            for i, part in enumerate(pool.map(_random, jobs)):
                f.write(json.dumps(part, separators=(",", ":")) + "\n")
                f.flush()
                if i % 10 == 9:
                    print(f"random trouble, {name}: {(i + 1) * size} of {len(jobs) * size}", flush=True)
        parts = [json.loads(line) for line in path.read_text().splitlines()]
        total_ = {**add_up(parts), "chunks": len(parts)}
        for k in ("passes", "faults"):
            c = collections.Counter()
            for p in parts:
                c.update(p[k])
            total_[k] = dict(c)
        for k in ("starts", "happened", "frames", "contact"):
            total_[k] = sum(p[k] for p in parts)
        save(out / f"random-{name}.json", total_)
        print(f"random trouble, {name}: {total_['runs']} runs, {total_['ends']}, passes for a command {total_['waited']}", flush=True)


# ---- (c) passes needed

def _sweep(job):
    loss, minutes, speed, runs = job
    passes, contact = collections.Counter(), []
    for i in range(runs):
        w = sim.World(seed=(int(loss * 100) * 1000 + minutes) * 10007 + i, link={"loss": loss, "up": speed, "down": speed},
                      passes=Passes(60 * minutes), limits={k: 9e9 for k in ("ASKING", "SENDING", "TESTING", "CONFIRMING", "COLLECTING", "PENDING", "TRIAL")})
        r = sim.key_change(w, "none", passes=200)
        passes[str(r["passes"])] += 1
        contact.append(r["contact"])
    contact.sort()
    return {"loss": loss, "minutes": minutes, "speed": speed, "runs": runs, "passes": passes,
            "contact_median": round(statistics.median(contact), 2), "contact_95": round(contact[int(0.95 * (runs - 1))], 2),
            "contact_worst": round(contact[-1], 2)}


def sweep(out, pool, runs=None, **_):
    n = runs or 200
    jobs = [(loss / 100, minutes, speed, n) for speed in (9600, 1200, 300) for minutes in (2, 5, 10) for loss in (0, 5, 10, 15, 20, 25, 30)]
    data = list(pool.map(_sweep, jobs))
    save(out / "sweep.json", data)
    print(f"sweep: {len(data)} settings, {n} key changes each", flush=True)


# ---- (d) three designs

def _design(job):
    design, loss, runs = job
    rows = [sim.key_change(sim.World(seed=77 + i, design=design, link={"loss": loss}), "none") for i in range(runs)]
    mean = lambda f: round(statistics.mean(f(r) for r in rows), 3)
    return {"design": design, "loss": loss, "runs": runs, "seconds": mean(lambda r: r["contact"]), "passes": max(r["passes"] for r in rows),
            "frames_up": mean(lambda r: r["frames"]["up"]), "frames_down": mean(lambda r: r["frames"]["down"]),
            "bytes_up": mean(lambda r: r["bytes"]["up"]), "bytes_down": mean(lambda r: r["bytes"]["down"]),
            "air_up": mean(lambda r: r["busy"]["up"]), "air_down": mean(lambda r: r["busy"]["down"]),
            "saves_ground": mean(lambda r: r["saves"]["G"]), "saves_satellite": mean(lambda r: r["saves"]["S"])}


def _speed(design, n=300):
    """Median time of each half of the key agreement, in microseconds, on this computer."""
    old, (signer, public) = keys.launch_key(), keys.signing_pair()
    out = {k: [] for k in ("offer", "answer", "accept")}
    for i in range(n):
        t0 = time.perf_counter()
        private, offer = keys.new_offer(design)
        t1 = time.perf_counter()
        answer, a, _ = keys.make_answer(design, old, 2, offer, signer)
        t2 = time.perf_counter()
        b, _ = keys.take_answer(design, old, 2, private, offer, answer, public)
        t3 = time.perf_counter()
        assert a == b
        for k, d in zip(out, (t1 - t0, t2 - t1, t3 - t2)):
            out[k].append(d * 1e6)
    return {k: round(statistics.median(v)) for k, v in out.items()}


def message_sizes(design):
    """What one answer costs on the way up: with this project's frames, and with the 45 bytes of overhead of the estimate."""
    parts = pc.split(bytes(keys.ANSWER_LEN[design]), ground.PIECE_ROOM)
    sizes = [fr.TC_OVERHEAD + ms.PIECE_HEAD + len(p) for p in parts]
    return {"answer": keys.ANSWER_LEN[design], "offer": keys.OFFER_LEN[design], "frames": len(parts), "frame_sizes": sizes,
            "overhead": fr.TC_OVERHEAD + ms.PIECE_HEAD, "seconds_frames": round(sum(sizes) * 8 / 9600, 3),
            "seconds_radiated": round(sum(map(fr.tc_radio_bytes, sizes)) * 8 / 9600, 3)}


def designs(out, pool, runs=None, **_):
    n = runs or 300
    jobs = [(d, loss, 1 if loss == 0 else n) for d in keys.DESIGNS for loss in (0, 0.1, 0.3)]
    data = {"runs": list(pool.map(_design, jobs)), "sizes": {d: message_sizes(d) for d in keys.DESIGNS},
            "compute_us": {d: _speed(d) for d in keys.DESIGNS},
            "estimate": {"bytes": 1088, "overhead": 45, "frames": 2, "seconds": round((1088 + 2 * 45) * 8 / 9600, 3)},
            "ciphertext_only": {"frames": len(pc.split(bytes(keys.KEM_CT), ground.PIECE_ROOM)),
                                "seconds_frames": round((keys.KEM_CT + 2 * (fr.TC_OVERHEAD + ms.PIECE_HEAD)) * 8 / 9600, 3)},
            "today": {"what": "one key sent up under a master key: the command of CCSDS 355.1-B-1, annex D", "command_bytes": 3 + (272 + 240) // 8,
                      "frame_bytes": 3 + (272 + 240) // 8 + fr.TC_OVERHEAD}}
    save(out / "designs.json", data)
    for r in data["runs"]:
        print(f"{r['design']:10} loss {r['loss']:.0%}: {r['seconds']} s, {r['frames_up']} frames up, {r['frames_down']} down", flush=True)


# ---- (e) one rule switched off at a time

def _rule(job):
    rule, kind, arg = job
    how, by = {"broken": (rule,)}, []                       # by: the single faults that end in a lockout
    if kind == "single":
        got = [faults.verdict(faults.try_faults({where: what}, probe, **how)) for where, what in arg for probe in faults.PROBES]
        by = [arg[i] for i in range(len(arg)) if "lockout" in got[i * len(faults.PROBES):(i + 1) * len(faults.PROBES)]]
    elif kind == "pairs":
        return rule, kind, _pairs((*arg, how))["ends"], by
    else:
        got = [faults.verdict(trouble.one(seed, **how)) for seed in arg]
    return rule, kind, collections.Counter(got), by


def rules(out, pool, runs=None, **_):
    n = runs or 2000
    base = faults.points(faults.trace())
    jobs = []
    for rule in RULES:
        jobs += [(rule, "single", base[i::4]) for i in range(4)]
        jobs += [(rule, "pairs", b) for b in base[::18 if runs is None else 60]]
        jobs += [(rule, "random", range(i, min(n, i + 250))) for i in range(0, n, 250)]
    data = {rule: {"what": text, **{k: collections.Counter() for k in ("single", "pairs", "random")}, "by": []} for rule, text in RULES.items()}
    for rule, kind, ends, by in pool.map(_rule, jobs):
        data[rule][kind].update(ends)
        data[rule]["by"] += by
    save(out / "rules.json", data)
    for rule, d in data.items():
        print(f"without this rule: {rule}: " + ", ".join(f"{k} {d[k]['lockout']} lockouts + {d[k]['late']} late of {sum(d[k].values())}"
                                                        for k in ("single", "pairs", "random")), flush=True)


# ---- (f) every order of events, up to a limit

def _orders(job):
    rule, sends = job
    return rule, explore.explore(sends, broken=(rule,) if rule else ())


def orders(out, pool, runs=None, **_):
    """The careful version as far as the limit, and each rule switched off with a smaller one."""
    data = {"careful": None, "rules": {}}
    for rule, r in pool.map(_orders, [(None, runs or 8), *((rule, 5) for rule in RULES)]):
        if rule:
            data["rules"][rule] = r
        else:
            data["careful"] = r
        print(f"every order, {rule or 'careful version'}: {r['states']:,} states, {r['no_shared_key']} without a shared key, "
              f"{r['no_command']} where a command fails", flush=True)
    save(out / "orders.json", data)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("name", choices=["single", "pairs", "random", "sweep", "designs", "rules", "orders"])
    p.add_argument("--runs", type=int)
    p.add_argument("--out", default="results")
    a = p.parse_args()
    began = time.time()
    with ProcessPoolExecutor(workers()) as pool:
        {"random": random_}.get(a.name, globals().get(a.name))(Path(a.out), pool, runs=a.runs)
    print(f"-- {a.name}: {time.time() - began:.0f} s", flush=True)
    sys.stdout.flush()
