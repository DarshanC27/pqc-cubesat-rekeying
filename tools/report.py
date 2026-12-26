"""Builds results.html, story.html, REPORT.md, README.md, project.json and docs/architecture.svg from the saved results.

    python tools/report.py [FOLDER]      without a folder: results/ in, the project's own files out
"""
import collections, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import archkit, pagekit as k, story_page, texts  # noqa: E402

FAULT_COLUMNS = [("crash before-save", "Crash before saving"), ("crash during-save", "Crash while saving"),
                 ("crash after-save", "Crash after saving, before sending"), ("crash mid-send", "Crash between two frames"),
                 ("crash after-send", "Crash after sending"), ("crash other", "The other end crashes"), ("cut pass", "Link cut for this pass"),
                 ("cut long", "Link cut for 30 hours"), ("lose", "Frame lost"), ("repeat", "Frame repeated"),
                 ("replay", "Frame sent again later"), ("alter", "Frame altered"), ("late", "Frame overtaken")]
STEP_NAMES = {
    "G1": "Ground: the operator starts a key change", "pass": 'Ground: the pass begins, sends "begin"',
    "S1": "Satellite: makes fresh keys, sends the public keys", "G2": "Ground: a piece of the public keys arrives",
    "G3": "Ground: makes the new key, saves it, sends the answer", "S4": "Satellite: the first piece of the answer arrives",
    "S5": "Satellite: works out the new key, saves it as pending", "G7": "Ground: sends a test under the new key",
    "S8": "Satellite: the test works, keeps both keys", "G10": 'Ground: hears the new key, sends "confirm"',
    "S12": "Satellite: second command, deletes the old key", "G13": "Ground: deletes the old key",
    "S5 naive": "Satellite: works out the new key, deletes the old one", "G13 naive": "Ground: hears the new key, deletes the old one"}
WORST = ["lockout", "late", "not settled", "old key", "new key"]


def load(folder, name):
    p = folder / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def step_name(s, naive=False):
    row = s["rows"][0] if s["rows"] else "pass"
    if row == "switched":
        row = "S5 naive" if s["end"] == "S" else "G13 naive"
    return STEP_NAMES.get(row, row)


def show_keys(pair):
    """[main, spare] in words."""
    names = {1: "old", 2: "new"}
    return names.get(pair[0], str(pair[0])) + (f" (and {names.get(pair[1], pair[1])})" if pair[1] else "")


def fault_table(data, which):
    """Rows: the steps. Columns: the kinds of fault. A cell joins all frames and all moments of the command: the worst counts."""
    steps, runs = data["steps"][which], data["runs"][which]
    of_frame = {n: s["step"] for s in steps for n, _, _ in s.get("frames", [])}
    cells = collections.defaultdict(list)
    for r in runs:
        kind, n = r["fault"][0]
        cells[(n if kind == "step" else of_frame[n], r["kind"])].append(r)
    rows, alike = [], {}
    for s in steps:                                         # steps that do the same thing in a row share a line
        name = step_name(s)
        if rows and alike.get("name") == name:
            alike["steps"].append(s["step"])
        else:
            alike = {"name": name, "steps": [s["step"]]}
            rows.append(alike)
    lines = []
    for r in rows:
        row, own = [], r["steps"]
        for key, _ in FAULT_COLUMNS:
            got = [x for n in own for x in cells.get((n, key), [])]
            if not got:
                row.append(None)
                continue
            worst = min(got, key=lambda r: WORST.index(r["verdict"]))
            v, after = worst["verdict"], worst["right_after"]
            n = sum(r["verdict"] == v for r in got)
            state, text = {"lockout": ("bad", "Out"), "late": ("warn", "Late"), "not settled": ("warn", "Open"),
                           "old key": ("info", "Old"), "new key": ("good", "New")}[v]
            passes = max((r["waited"] or 0) for r in got)
            row.append((state, text, f"{n} of {len(got)} runs. Right after the fault: ground holds {show_keys(after['G'])}, satellite holds "
                        f"{show_keys(after['S'])}. At the end: ground {show_keys(worst['keys']['G'])}, satellite {show_keys(worst['keys']['S'])}. "
                        + ("No command works any more." if v == "lockout" else f"A normal command worked in pass {passes} at the latest.")))
        lines.append((f"{own[0]}{f' to {own[-1]}' if len(own) > 1 else ''}. {r['name']}", row))
    return lines


def fault_lines(v, which):
    """The same table for REPORT.md."""
    head = ["Step", *(name for _, name in FAULT_COLUMNS)]
    words_ = {"New": "new", "Old": "old", "Out": "**lockout**", "Late": "late", "Open": "unsettled"}
    rows = [[label, *(words_[c[1]] if c else "–" for c in cells)] for label, cells in fault_table(v["single"], which)]
    return "\n".join("| " + " | ".join(r) + " |" for r in (head, ["---"] * len(head), *rows))


def numbers(folder):
    """Everything that the texts and pages say, taken from the saved runs."""
    s, tests = load(folder, "single-faults.json"), (folder / "tests.txt")
    v = {"date": s["date"]}
    for which in ("real", "naive"):
        runs = s["runs"][which]
        by_fault = collections.defaultdict(list)
        for r in runs:
            by_fault[json.dumps(r["fault"])].append(r)
        v[f"{which}_runs"], v[f"{which}_faults"] = len(runs), len(by_fault)
        v[f"{which}_lost"] = sum(any(r["verdict"] == "lockout" for r in rs) for rs in by_fault.values())
        v[f"{which}_lost_runs"] = sum(r["verdict"] == "lockout" for r in runs)
        v[f"{which}_old"] = sum(any(r["verdict"] == "old key" for r in rs) for rs in by_fault.values())
        v[f"{which}_worst_wait"] = max(r["waited"] or 0 for r in runs)
        v[f"{which}_keys"] = max(r["max_keys"] for r in runs)
        of_frame = {n: x["step"] for x in s["steps"][which] for n, _, _ in x.get("frames", [])}
        v[f"{which}_old_kinds"] = sorted({r["kind"] for r in runs if r["verdict"] == "old key"})
        v[f"{which}_lost_steps"] = sorted({r["fault"][0][1] if r["fault"][0][0] == "step" else of_frame[r["fault"][0][1]] for r in runs if r["verdict"] == "lockout"})
        v[f"{which}_steps"], v[f"{which}_frames"] = len(s["steps"][which]), sum(len(x.get("frames", [])) for x in s["steps"][which])
    r, n = load(folder, "random-real.json"), load(folder, "random-naive.json")
    v |= {"random_runs": r["runs"], "random_lost": r["ends"].get("lockout", 0), "random_late": r["ends"].get("late", 0),
          "random_new": r["ends"].get("new key", 0), "random_keys": r["max_keys"], "random_happened": r["happened"],
          "random_wait": r["waited"], "random_frames": r["frames"], "random_starts": r["starts"],
          "random_naive_runs": n["runs"], "random_naive_lost": n["ends"].get("lockout", 0)}
    v["bound"] = 3 / r["runs"] * 100_000                    # the "rule of three", as so many in 100,000
    p = load(folder, "pairs.json")
    v |= {"pairs_runs": p["real"]["runs"], "pairs_lost": p["real"]["ends"].get("lockout", 0), "pairs_late": p["real"]["ends"].get("late", 0),
          "pairs_unsettled": p["real"]["ends"].get("not settled", 0), "pairs_firsts": p["first_faults"], "pairs_of": p["of"],
          "pairs_wait": max(int(x) for x in p["real"]["waited"] if x != "None"), "pairs_keys": p["real"]["max_keys"]}
    v["designs"], v["sweep"], v["rules"], v["orders"], v["live"] = (load(folder, x) for x in ("designs.json", "sweep.json", "rules.json", "orders.json", "live-demo.json"))
    v["single"] = s
    first, about = tests.read_text(encoding="utf-8").splitlines()[:2]
    v["tests"] = dict(zip(("passed", "failed", "skipped"), (int(x.split()[0]) for x in first.split(","))))
    v["tests_date"] = about.split(",")[0]
    d = {x["design"]: x for x in v["designs"]["runs"] if x["loss"] == 0}
    v["clean"] = d
    v["at"] = {(x["design"], round(x["loss"] * 100)): x for x in v["designs"]["runs"]}
    fast = [x for x in v["sweep"] if x["speed"] == 9600]
    v["fast_runs"], v["fast_one_pass"] = sum(x["runs"] for x in fast), f"{sum(x['passes'].get('1', 0) for x in fast):,}"
    v["sw"] = {(x["speed"], x["minutes"], round(x["loss"] * 100)): x for x in v["sweep"]}
    return v


def architecture():
    nodes = {
        "plan": (0, 1, "Pass planner", "When is the satellite overhead?"),
        "split": (1, 0, "Splitter", "Numbered pieces, each tagged with the current key"),
        "gkm": (1, 1, "Ground key manager", "Makes the ciphertext and the new key"),
        "res": (1, 2, "Saved results", "Which key each end holds"),
        "up": (2, 0, "Link emulator, up", "Loss, delay, repeats, short passes"),
        "down": (2, 1, "Link emulator, down", "Telemetry frames"),
        "test": (2, 2, "Fault tester", "Reboots either end or cuts the link after any step"),
        "re": (3, 0, "Reassembler", "Can finish on a later pass"),
        "skm": (3, 1, "Spacecraft key manager", "Fresh keys, test, then switch"),
        "mem": (3, 2, "Saved state", "Old key and pending key, two slots")}
    edges = [("skm", "down", "1"), ("down", "gkm", "2"), ("plan", "gkm", "3"), ("gkm", "split", "4"), ("split", "up", "5"), ("up", "re", "6"),
             ("re", "skm", "7"), ("skm", "mem", "8"), ("mem", "skm", "9"), ("test", "mem", "10"), ("test", "res", "11")]
    return archkit.diagram("Changing a satellite's keys: the data flow in eleven numbered steps", nodes, edges,
                           [("Ground network 10.77.9.0/25", 0, 0, 1, 1), ("Space network 10.77.9.128/25", 3, 0, 3, 2)])


def words(table):
    """A table of words: left-aligned."""
    return table.replace("<table", '<table class="words"', 1)


def live_rows(log):
    """The log of the live demo as table rows. The same thing several times in a row is one line."""
    rows, last = [], None
    log = [x for x in log if x["what"] in ("step", "a pass begins", "the pass is over", "conditions") or x["what"].startswith("CRASH")]
    for x, after in zip(log, log[1:] + [None]):
        if after and after["what"].startswith("CRASH") and after["end"] == x["end"] and x["what"] == "step":
            continue                                        # the line of the crash tells it
        what, state = texts.live_line(x), f"{x['phase']}, key {x['main']}" + (f" and key {x['spare']}" if x.get("spare") else "") if "phase" in x else ""
        if last == (x["end"], what, state):
            n = rows[-1][4] + 1
            rows[-1] = [*rows[-1][:2], f"{what} ({n} times)", state, n]
        else:
            rows.append([f"{x['t']:.1f}", x["end"].capitalize(), what, state, 1])
        last = (x["end"], what, state)
    return [r[:4] for r in rows]


def results_page(v):
    pct = lambda a, b: f"{100 * a / b:.0f}%"
    loss = [0, 5, 10, 15, 20, 25, 30]
    d, c = v["designs"], v["clean"]
    one_pass = lambda sp, m, l: 100 * v["sw"][(sp, m, l)]["passes"].get("1", 0) / v["sw"][(sp, m, l)]["runs"]
    worst = lambda sp, m, l: max(int(x) for x in v["sw"][(sp, m, l)]["passes"])
    names = {"classical": "Classical", "hybrid": "Hybrid", "signed": "Hybrid, signed"}
    legend = [("good", "both ends finish on the new key"), ("info", "both ends finish on the old key"), ("bad", "locked out for good"), ("none", "no such case")]
    rules = [(texts.RULE_NAMES[r], *(f"{x[kind].get('lockout', 0):,} of {sum(x[kind].values()):,}" for kind in ("single", "pairs", "random")))
             for r, x in v["rules"].items()]
    live = live_rows(v["live"]["log"]) if v["live"] else []
    # each step once: how did the two ends stand after it?
    stand, g, s = [], [1, None], [1, None]
    for x in v["single"]["steps"]["real"]:
        g, s = (x["keys"], s) if x["end"] == "G" else (g, x["keys"])
        if not stand or x["rows"] != ["G2"]:
            assert {n for n in g if n} & {n for n in s if n}, "the two ends share no key here"
            stand.append((f"{x['step']}. {step_name(x)}", f"{x['t']:.2f}", show_keys(g), show_keys(s)))
    return k.page(
        "Can a satellite's keys be changed with post-quantum key agreement, without a lockout?", texts.lead(v),
        k.tiles([(f"{v['real_lost']} of {v['real_faults']}", "single faults locked the ground out", f"Every step broken in every way, {v['real_runs']} runs"),
                 (f"{v['random_lost']} of {v['random_runs']:,}", "random key changes ended in a lockout", f"So the true rate is probably below {v['bound']:,.0f} in 100,000 (95% confidence)"),
                 (f"{v['naive_lost']} of {v['naive_faults']}", "single faults locked out the version that switches at once"),
                 (f"{c['hybrid']['seconds']:.1f} s", "of contact for a whole key change", "Hybrid, 9,600 bit/s, no loss")]),
        k.section("After any single fault, both ends finish on the same key" if not v["real_lost"] else f"{v['real_lost']} single faults end in a lockout",
                  k.grid([t for _, t in FAULT_COLUMNS], fault_table(v["single"], "real"), corner="The step that is hit", legend=legend),
                  texts.single_note(v),
                  note="One fault in each run. Point at a cell, or move to it with the Tab key, to see which keys each end held."),
        k.section("Switching at once loses the satellite",
                  k.grid([t for _, t in FAULT_COLUMNS], fault_table(v["single"], "naive"), corner="The step that is hit", legend=legend),
                  texts.naive_note(v), note="The naive version has the same frames, key agreement and saved state. Only the switch differs."),
        k.section("At every moment, both ends share a key that works",
                  words(k.table(["Step", "Seconds", "Ground holds", "Satellite holds"], stand)), note="One key change on a perfect link. The key named first is the one in use."),
        k.section(f"Random trouble: {v['random_lost']} lockouts in {v['random_runs']:,} key changes",
                  k.bars([("Careful version", 100 * v["random_lost"] / v["random_runs"]), ("Naive version", 100 * v["random_naive_lost"] / v["random_naive_runs"])],
                         series=("Key changes that ended in a lockout",), unit="%", top=100), texts.random_note(v),
                  note="Every run draws its own loss (0 to 40%), repeats, delays and altered frames, and up to three crashes or cuts."),
        k.section("Which rule matters? Switch one off and count the lockouts",
                  k.table(["Rule that was switched off", "Single faults", "Pairs of faults", "Random trouble"], rules), texts.rules_note(v),
                  note="Runs that ended in a lockout. The careful version has none in any column."),
        k.section(f"Every order of events, up to a limit: {v['orders']['careful']['states']:,} states, {v['orders']['careful']['no_shared_key'] + v['orders']['careful']['no_command']} lockouts",
                  k.table(["Version", "The ground speaks at most", "States reached", "States without a shared key"],
                          [("Careful version", f"{(o := v['orders']['careful'])['sends']} times", o["states"], o["no_shared_key"]),
                           *((texts.RULE_NAMES[r], f"{x['sends']} times", x["states"], x["no_shared_key"]) for r, x in v["orders"]["rules"].items())]),
                  *texts.orders_note(v), note="A search with the real code of both ends. In every state it tries everything that can happen next."),
        k.section(f"At 9,600 bits a second, {v['fast_one_pass']} of {v['fast_runs']:,} key changes fit into one pass",
                  k.lines(loss, {f"{sp:,} bit/s": [(v["sw"][(sp, 5, l)]["contact_median"],) * 2 + (v["sw"][(sp, 5, l)]["contact_95"],) for l in loss] for sp in (9600, 1200, 300)},
                          xlabel="Frames lost, in %", ylabel="Seconds of contact for one key change (line: median; band: up to the slowest 5%)", unit="s"),
                  k.table(["Link speed and pass length", *(f"{l}% loss" for l in loss)],
                          [(f"{sp:,} bit/s, {m} min", *(f"{one_pass(sp, m, l):.0f}%" + (f" (most: {worst(sp, m, l)})" if worst(sp, m, l) > 1 else "") for l in loss)) for sp in (9600, 1200, 300) for m in (2, 5, 10)],
                          caption="Share of key changes that were complete in one pass. In brackets: the most passes that any of them needed."),
                  texts.sweep_note(v), note=f"{v['sweep'][0]['runs']} key changes for each setting, with 5-minute passes in the chart."),
        k.section("What the post-quantum part costs on the link",
                  k.bars([(names[x], [c[x]["bytes_up"], c[x]["bytes_down"]]) for x in names], series=("Up: commands", "Down: telemetry"), unit="bytes", stacked=True),
                  k.table(["Design", "Frames up", "Frames down", "Seconds, no loss", "Seconds, 10% loss", "Seconds, 30% loss", "Work on the satellite (ms)"],
                          [(names[x], c[x]["frames_up"], c[x]["frames_down"], *(v["at"][(x, l)]["seconds"] for l in (0, 10, 30)),
                            round((d["compute_us"][x]["offer"] + d["compute_us"][x]["accept"]) / 1000, 2)) for x in names]),
                  texts.design_note(v), note="A whole key change, every frame counted. Computing times are from this laptop, not from a satellite's processor."),
        k.section("The same code in six containers, with processes that really die",
                  words(k.table(["Second", "Who", "What happened", "State after it"], live)),
                  note="The live demo: two key changes. Each end is stopped dead once, right after saving, and the link is cut once."),
        k.section("How it was measured, and what it does not show", k.raw(texts.method_html(v))),
        project=texts.TITLE, tagline=texts.TAGLINE, links=[("The story", "story.html"), ("The code", texts.CODE), ("All projects", texts.SITE)])


def main():
    small = len(sys.argv) > 1
    source, out = (ROOT / sys.argv[1], ROOT / sys.argv[1]) if small else (ROOT / "results", ROOT)
    v = numbers(source)
    write = lambda p, text: (p.parent.mkdir(parents=True, exist_ok=True), p.write_text(text, encoding="utf-8", newline="\n"))
    wide = "tbody th { min-width: 104px; } table.words tbody th { min-width: 44px; } table.grid tbody th { min-width: 178px; } table.grid th, table.grid td { padding: 6px 4px; font-size: 13.5px; } table.grid .chip { padding: 2px 6px; white-space: nowrap; } table.words th, table.words td { text-align: left; }"
    write(out / "results.html", results_page(v).replace("</style>", wide + "\n</style>", 1))
    write(out / "story.html", story_page.page(v))
    write(out / "docs/architecture.svg", architecture())
    write(out / "REPORT.md", texts.report(v))
    write(out / "README.md", texts.readme(v))
    write(out / "project.json", json.dumps(texts.project(v), indent=1, ensure_ascii=False) + "\n")
    print("pages written:", ", ".join(("results.html", "story.html", "docs/architecture.svg", "REPORT.md", "README.md", "project.json")))


if __name__ == "__main__":
    main()
