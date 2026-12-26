"""One command for the whole project (Windows, macOS or Linux; needs only Python 3 and Docker).

  python run.py          everything: tests, live demo, all experiments, pages (about half an hour)
  python run.py quick    the same with small numbers, kept apart in results/work (a few minutes)
  python run.py tests    only the tests, with the live demo as the last one
  python run.py live     only the live demo: six containers on two networks
  python run.py report   only rebuild the pages from the saved results

The containers have no way to the internet and a memory limit. Only making the image (the first time) downloads anything.
If this computer inspects web traffic, set EXTRA_CA_CERT to the file with its root certificate before the first run.
"""
import json, os, secrets, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IMAGE, PREFIX, NET = "pqclab-p09-lab:1", "pqclab-p09-", os.environ.get("P09_NET", "10.77.9")
OWNER = ["--user", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []


def docker(*args, check=True, quiet=False):
    r = subprocess.run(["docker", *map(str, args)], capture_output=quiet, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode:
        raise SystemExit(f"docker {' '.join(map(str, args[:3]))} failed ({r.returncode}): {((r.stderr or '') + (r.stdout or ''))[-600:].strip()}")
    return (r.stdout or "").strip()


def make_image():
    try:
        if subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode == 0:
            return
    except FileNotFoundError:
        raise SystemExit("Docker is not installed, or not on the path.")
    print("Making the image (first time only)...", flush=True)
    ca = os.environ.get("EXTRA_CA_CERT")
    docker("build", *(["--secret", f"id=extra_ca,src={ca}"] if ca else []), "-t", IMAGE, ROOT / "docker")


def box(*cmd, memory="900m"):
    """Run one Python command in a container without a network."""
    began = time.time()
    r = subprocess.run(["docker", "run", "--rm", "--name", f"{PREFIX}run-{os.getpid()}", "--network", "none", "--memory", memory,
                        "--cpus", str(min(4, os.cpu_count() or 1)), "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                        *OWNER, "-e", "HOME=/tmp", "-v", f"{ROOT}:/work", IMAGE, "python", *map(str, cmd)])
    print(f"-- {' '.join(map(str, cmd))}: {time.time() - began:.0f} s\n", flush=True)
    return r.returncode


# ---- the live demo

LIVE = {"space-keys": [("space", 151)], "radio": [("space", 150)], "link": [("ground", 30), ("space", 158)],
        "conditions": [("ground", 40), ("space", 168)], "station": [("ground", 11)], "ground-keys": [("ground", 10)]}


def clear_live():
    for name in LIVE:
        docker("rm", "-f", PREFIX + name, check=False, quiet=True)
    for name in ("state-ground", "state-space"):
        docker("volume", "rm", PREFIX + name, check=False, quiet=True)
    for name in ("ground", "space"):
        docker("network", "rm", PREFIX + name, check=False, quiet=True)


def live(out):
    """Two key changes in containers. Each end dies once at a bad moment, and the link is cut once. Gives the result."""

    def inside(name, *cmd):
        """Run something in a running container. A container that has just crashed needs a moment to come back."""
        for _ in range(15):
            r = subprocess.run(["docker", "exec", PREFIX + name, "python", "-m", "rekey.live", *cmd], capture_output=True, text=True)
            if r.returncode == 0:
                return r.stdout.strip()
            time.sleep(1)
        raise SystemExit(f"{name} did not answer: {r.stderr[-300:]}")

    status = lambda: {n: json.loads(inside(n, "status")) for n in ("ground-keys", "space-keys")}
    clear_live()
    try:
        docker("network", "create", "--internal", "--subnet", f"{NET}.0/25", PREFIX + "ground", quiet=True)
        docker("network", "create", "--internal", "--subnet", f"{NET}.128/25", PREFIX + "space", quiet=True)
        t0 = time.time() + 22                                   # the first pass begins when everybody is ready
        settings = {"NET": NET, "T0": t0, "PASS": 20, "PERIOD": 26, "SEED": 4, "LAUNCH_SECRET": secrets.token_hex(32)}
        extra = {"space-keys": ["-e", "CRASH_AFTER_SAVING=S5", "-v", f"{PREFIX}state-space:/state"],
                 "ground-keys": ["-e", "CRASH_AFTER_SAVING=G10", "-v", f"{PREFIX}state-ground:/state"]}
        for name, places in LIVE.items():
            env = [x for k, v in settings.items() if k != "LAUNCH_SECRET" or name in extra for x in ("-e", f"{k}={v}")]
            docker("create", "--name", PREFIX + name, "--network", PREFIX + places[0][0], "--ip", f"{NET}.{places[0][1]}",
                   "--memory", "96m", "--cpus", "1", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                   "--restart", "on-failure:5", *env, *extra.get(name, []), "-v", f"{ROOT / 'rekey'}:/work/rekey:ro", IMAGE,
                   "python", "-m", "rekey.live", name, quiet=True)
            for net, host in places[1:]:
                docker("network", "connect", "--ip", f"{NET}.{host}", PREFIX + net, PREFIX + name, quiet=True)
            docker("start", PREFIX + name, quiet=True)
        apart = {"ground station to the satellite": inside("station", "reach", f"{NET}.151", "8030"),
                 "satellite to the ground's keys": inside("space-keys", "reach", f"{NET}.10", "8000"),
                 "link emulator to the internet": inside("link", "reach", "1.1.1.1", "443")}
        inside("conditions", "set", '{"loss": 0.15, "repeat": 0.15}')

        def wait_for(key, commands, seconds=80):
            until = time.time() + seconds
            while time.time() < until:
                s = status()
                if all(x["phase"] == "IDLE" and x["main"] == key and x["commands_done"] >= commands for x in s.values()):
                    return s
                time.sleep(1)
            return status()

        states = [status()]
        inside("ground-keys", "order", "change")
        wait_for(2, 0)
        inside("ground-keys", "order", "command")
        states.append(wait_for(2, 1))
        # the second change, with the link cut in the middle of it for the rest of that pass
        while (time.time() - t0) % 26 > 4:
            time.sleep(0.1)
        inside("ground-keys", "order", "change")
        time.sleep(1.5)
        inside("conditions", "set", '{"cut": 20}')
        wait_for(3, 1)
        inside("ground-keys", "order", "command")
        states.append(wait_for(3, 2))
        lines = [json.loads(x) for name in LIVE for x in docker("logs", PREFIX + name, quiet=True).splitlines() if x.startswith("{")]
    finally:
        clear_live()
    lines.sort(key=lambda x: x["t"])
    crashes = [x for x in lines if x["what"].startswith("CRASH")]
    last = states[-1]
    checks = {"both ends start with key 1": all(s["main"] == 1 for s in states[0].values()),
              "key 2 works after a crash of each end": all(s["main"] == 2 and s["commands_done"] >= 1 for s in states[1].values()),
              "key 3 works after a cut link": all(s["main"] == 3 and s["commands_done"] >= 2 for s in last.values()),
              "both ends hold the same key": len({s["key"] for s in last.values()}) == 1,
              "each end crashed once, after saving and before sending": sorted(x["end"] for x in crashes) == ["ground", "satellite"],
              "the two networks and the internet are apart": all(x.startswith("not reachable") for x in apart.values())}
    data = {"ok": all(checks.values()), "checks": checks, "reach": apart, "states": states, "log": lines}
    out.mkdir(parents=True, exist_ok=True)
    (out / "live-demo.json").write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    for what, good in checks.items():
        print(("yes  " if good else "NO   ") + what, flush=True)
    return data["ok"]


# ---- the commands

def tests(out):
    """All tests in one container, then the live demo as one more. Writes tests.txt."""
    file = out / "tests.txt"
    file.unlink(missing_ok=True)                            # an old list must never stand in for this run
    box("tests/run_all.py", file.relative_to(ROOT).as_posix())
    text = file.read_text(encoding="utf-8") if file.exists() else "0 passed, 1 failed, 0 skipped\nFAILED the tests did not finish"
    first, _, rest = text.partition("\n")
    passed, failed, skipped = (int(x.split()[0]) for x in first.split(","))
    print("The live demo: six containers, two networks, about a minute and a half...", flush=True)
    began = time.time()
    good = live(out)
    passed, failed = passed + good, failed + (not good)
    line = f"{passed} passed, {failed} failed, {skipped} skipped"
    file.write_text(f"{line}\n{rest.rstrip()}\n{'passed ' if good else 'FAILED '} live demo in containers ({time.time() - began:.0f} s)\n",
                    encoding="utf-8", newline="\n")
    print("\n" + line, flush=True)
    return failed


def experiments(out, small):
    where = ("--out", out.relative_to(ROOT).as_posix())
    n = lambda few: ("--runs", few) if small else ()
    bad = box("-m", "rekey.campaign", "single", *where)
    bad |= box("-m", "rekey.campaign", "designs", *where, *n(30))
    bad |= box("-m", "rekey.campaign", "sweep", *where, *n(20))
    bad |= box("-m", "rekey.campaign", "rules", *where, *n(250))
    bad |= box("-m", "rekey.campaign", "orders", *where, *n(5))
    bad |= box("-m", "rekey.campaign", "pairs", *where, *n(12))
    bad |= box("-m", "rekey.campaign", "random", *where, *n(2000))
    return bad


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what not in ("all", "quick", "tests", "live", "report"):
        sys.exit(__doc__)
    make_image()
    out = ROOT / ("results/work" if what == "quick" else "results")
    out.mkdir(parents=True, exist_ok=True)
    bad = 0
    if what in ("all", "quick", "tests"):
        bad = tests(out)
    if what == "live":
        bad = not live(out)
    if what in ("all", "quick"):
        bad = bad or experiments(out, what == "quick")
    if what in ("all", "quick", "report"):
        bad = box("tools/report.py", *(["results/work"] if what == "quick" else [])) or bad
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
