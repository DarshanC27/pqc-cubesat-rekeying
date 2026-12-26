"""The words of the report, the readme and the pages. Every number is filled in from the saved results (see report.py)."""
import pagekit as k

SLUG = "pqc-cubesat-rekeying"
TITLE = "Changing a satellite's keys with post-quantum key agreement, without a lockout"
TAGLINE = "Post-quantum key changes for a simulated small satellite that survive a cut link or a power cut at any step"
SITE = "https://darshanc27.github.io/post-quantum-lab/"
CODE = f"https://github.com/DarshanC27/{SLUG}"

RULE_NAMES = {
    "test-deletes-old": "The old key goes only after a second command (here: it goes after the test)",
    "repeated-test-counts": "A repeated test is not a second command (here: it counts as one)",
    "time-deletes-old": "When time is up, the new key goes (here: the old key goes)",
    "forget-old-early": "The ground keeps the old key until the satellite has deleted it (here: it forgets it early)",
    "counter-not-saved": "The ground's frame counter is saved (here: a reboot loses it)",
    "narrow-window": "Any higher frame number is accepted (here: at most 8 ahead)",
    "speak-before-saving": "Save, then speak (here: speak, then save)",
    "any-number": "Key changes have rising numbers (here: any number is accepted)"}


def lead(v):
    good = not (v["real_lost"] or v["random_lost"] or v["pairs_lost"])
    return (("Yes, in this simulation. " if good else "Not always. ") +
            f"{v['real_faults']} different single faults, spread over every step, caused {v['real_lost']} lockouts, and {v['random_runs']:,} random key changes caused "
            f"{v['random_lost']}. A version that switches at once was locked out by {v['naive_lost']} of its {v['naive_faults']} single faults.")


def single_note(v):
    return (f"A normal command worked in pass {v['real_worst_wait']} at the latest, counted from the first pass after the trouble. The limit was two. "
            f"Every fault was tried three times: with a command straight after it, in the next pass, and after the key change was over. "
            f"In {v['real_old']} of the {v['real_faults']} faults both ends went back to the old key"
            + (". All of those are 30-hour cuts, which are longer than the time limits." if v["real_old_kinds"] == ["cut long"] else f" (kinds of fault: {', '.join(v['real_old_kinds'])})."))


def naive_note(v):
    *most, last = map(str, v["naive_lost_steps"])
    return (f"{v['naive_lost']} of {v['naive_faults']} single faults ended in a permanent lockout. They hit steps {', '.join(most)} and {last}. In each of them the satellite "
            "had deleted the old key, and the ground did not hear of it, or lost the news in a crash. One lost telemetry frame is enough.")


def pairs_words(v):
    how = "Every fault was" if v["pairs_firsts"] == v["pairs_of"] else f"{v['pairs_firsts']} of the {v['pairs_of']} faults were"
    return (f"{how} also combined with a second fault later in the same key change: {v['pairs_runs']:,} pairs, {v['pairs_lost']} lockouts, "
            f"and a command worked in pass {v['pairs_wait']} at the latest")


def random_note(v):
    waits = {int(x): n for x, n in v["random_wait"].items() if x != "None"}
    late = sum(n for x, n in waits.items() if x > 2)
    return (f"{v['random_happened']:,} crashes and cuts really happened in the {v['random_runs']:,} runs of the careful version. A normal command worked in the first pass "
            f"after the trouble in {waits.get(1, 0):,} runs, in the second in {waits.get(2, 0):,}, and later in {late}. No lockout in {v['random_runs']:,} runs does not mean that one is "
            f"impossible: it means that the true rate is probably below {v['bound']:,.0f} in 100,000 (95% confidence, 3 divided by the number of runs), for trouble like this. "
            f"{pairs_words(v)}. The satellite never held more than {max(v['random_keys'], v['real_keys'], v['pairs_keys'])} command keys, counting both slots of its saved state. "
            f"The naive version was locked out in {v['random_naive_lost']:,} of {v['random_naive_runs']:,} runs.")


def orders_note(v):
    """What the search through every order of events did, found and cannot show: three paragraphs."""
    c, rules = v["orders"]["careful"], v["orders"]["rules"]
    found, not_found = ([r for r in rules if bool(rules[r]["no_shared_key"]) == hit] for hit in (True, False))
    limit = max(x["sends"] for x in rules.values())
    name = lambda r: '"' + RULE_NAMES[r].split(" (")[0] + '"'
    return (f"In every state the search tries everything that can happen next: a frame that was sent arrives now, late, again, after a newer one or never; a time limit runs out at either end; "
            f"the ground speaks again with either key; the operator gives an order. A crash needs no step of its own: each end saves before it speaks, so a crash only loses frames. "
            f"While the ground speaks at most {c['sends']} times, with up to {c['changes']} key changes and {c['commands']} normal command, {c['states']:,} different states can be reached. "
            f"In {c['no_shared_key']} of them the two ends share no key for commands. They come down to {c['pairs']:,} pairs of saved states, and from {c['pairs'] - c['no_command']:,} of those a normal command works in the next good pass. "
            f"Neither end ever holds more than {c['max_keys']} command keys.",
            f"With a rule switched off and at most {limit} messages from the ground, the search finds a lockout for {len(found)} of {len(rules)} rules: {', '.join(map(name, found))}. "
            f"It can't see what the others are for ({', '.join(map(name, not_found))}): a counter lost in a reboot, a long silence and the order inside one step are not part of it, and old numbers are already stopped by the frame numbers.",
            "This is not a proof. Longer stories are left out, and the search uses the X25519-only design, which has one piece in each direction. The switch is the same in all three designs.")


def lockouts(v, rule):
    x = v["rules"][rule]
    return sum(x[kind].get("lockout", 0) for kind in ("single", "pairs", "random"))


def rules_note(v):
    idle = [r for r in v["rules"] if not lockouts(v, r)]
    text = ("The fault tester is only worth something if it finds broken versions. "
            f"Of {len(v['rules'])} rules, {len(v['rules']) - len(idle)} led to lockouts when they were switched off. ")
    if idle:
        text += ("These runs found no lockout without: " + "; ".join(f'"{RULE_NAMES[r].split(" (")[0]}"' for r in idle) + ". That does not make a rule useless. ")
        if "repeated-test-counts" in idle:
            text += ("The rule about repeated tests is needed when the ground sends its test twice, both arrive, every answer is lost, and the ground then gives up and deletes "
                     "the new key. That takes several faults in a row, so a direct test in tests/test_switch.py covers it"
                     + (", and the search through every order of events finds it. " if v["orders"]["rules"]["repeated-test-counts"]["no_shared_key"] else ". "))
        if "any-number" in idle:
            text += "For the numbers of key changes, the frame numbers already stop old messages, so that rule is a second line of defence. "
    return text + ("The narrow window is worth a thought: the security standard lets a mission choose how far ahead a frame number may be. A ground station that "
                   "calls into a dead link runs past a small window and is then refused for good.")


def sweep_note(v):
    fast = [x for x in v["sweep"] if x["speed"] == 9600]
    more = sum(x["runs"] - x["passes"].get("1", 0) for x in fast)
    return (f"At 9,600 bit/s, {more} of {sum(x['runs'] for x in fast):,} key changes needed more than one pass, even at 30% loss in 2-minute passes. "
            "The number of passes only becomes interesting on slower links, so 1,200 and 300 bit/s were added. "
            "The time limits were switched off here, so that every key change could run to its end.")


def design_note(v):
    c, s, e = v["clean"], v["designs"]["sizes"]["hybrid"], v["designs"]["estimate"]
    o, t = v["designs"]["ciphertext_only"], v["designs"]["today"]
    return (f"The estimate before the project was {e['frames']} frames and about 1 second for the ciphertext, with {e['overhead']} bytes of overhead in each frame ({e['seconds']} s). "
            f"The real overhead is {s['overhead']} bytes, and the ciphertext alone needs {o['frames']} frames and {o['seconds_frames']} s. With the X25519 key in the same message it is "
            f"{s['frames']} frames and {s['seconds_frames']} s, or {s['seconds_radiated']} s with the channel code of the telecommand standard, which turns every 7 bytes into 8. "
            f"The whole hybrid change takes {c['hybrid']['seconds']:.2f} s of contact, against {c['classical']['seconds']:.2f} s for X25519 alone and {c['signed']['seconds']:.2f} s with an ML-DSA-65 signature. "
            f"For comparison, sending one key up under a master key, as the standard does today, is a single command of {t['command_bytes']} bytes.")


def live_line(x):
    names = {"S1": "fresh key pairs made, public keys sent", "S2": "missing pieces of the public keys sent again", "S4": "a piece of the answer saved",
             "S5": "all pieces in, new key saved as pending", "S8": "test under the new key accepted, old key kept", "S11": "another test, nothing deleted",
             "S12": "second command under the new key, old key deleted", "S13": "command under the old key accepted", "S16": "normal command carried out",
             "S17": "already done, reported again", "G1": "operator starts a key change", "G2": "a piece of the public keys saved", "G3": "new key saved, answer sent in pieces",
             "G4": "asks again for missing pieces", "G6": "sends missing pieces again", "G7": "proof is right, test sent under the new key", "G9": "sends the test again", "S9": "goes back to the old key", "S14": "goes back to the old key",
             "G10": "satellite uses the new key, confirm sent", "G12": "sends the confirm again", "G13": "satellite has deleted the old key, so the ground does too",
             "G16": "normal command", "G5": "gives up this change", "G8": "gives up this change", "G11": "gives up this change", "G14": "satellite went back, so the ground does too"}
    if x["what"] == "conditions":
        return f"loss {x['loss']:.0%}, repeats {x['repeat']:.0%}" + (f", link cut for {x['cut_for']:.0f} s" if x["cut_for"] else "")
    if x["what"].startswith("CRASH"):
        saved = {"S5": "new key saved as pending", "G10": "saved that the satellite uses the new key"}
        return "; ".join(saved.get(r, "new state saved") for r in x.get("rows", [])) + ". POWER CUT before anything is sent"
    return "; ".join(names.get(r, r) for r in x.get("rows", [])) if x["what"] == "step" else x["what"]


STANDARD_PARTS = [
    ("Telecommand frame: 5-byte header, segment header, 16-bit CRC, at most 1,024 bytes", "CCSDS 232.0-B-4", "Type BD frames only. The spacecraft number is made up"),
    ("Security header and trailer: 16-bit key index, 32-bit rising number, 128-bit AES-256-CMAC tag, default mask", "CCSDS 355.0-B-2, annex E2", "The baseline for telecommand. The window for numbers is set as wide as the field"),
    ("Telemetry frame: 6-byte header, one fixed length, 16-bit CRC", "CCSDS 132.0-B-3", "256 bytes is a choice made here, and so is CMAC: the baseline for telemetry is AES-GCM"),
    ("Time on the radio: start and tail sequence, 8 bytes for every 7", "CCSDS 231.0-B-4", "Only counted. The code itself is not computed"),
    ("ML-KEM-768, ML-DSA-65, X25519, HKDF, CMAC", "FIPS 203, FIPS 204, RFC 7748, RFC 5869, SP 800-38B", "From the cryptography package"),
    ("Everything inside the data field: begin, piece, test, confirm, report. The way the secrets are joined. The state table and its time limits", "None", "This project's own, and experimental")]


def method_html(v):
    e = k.esc
    return ("<ul>" + "".join(f"<li>{e(x)}</li>" for x in (
        "Both ends are state machines without a clock or a socket. One process runs them with a fast simulated clock. The live demo runs the same code in containers.",
        "Real ML-KEM-768 and X25519 in every run, with fresh keys. Nothing is stubbed out.",
        "Each end works out its new state, saves it, and then sends. A crash can come between any two of those, and in the middle of a save.",
        f"A lockout means: no normal command worked in {24} passes after the last fault, which is longer than every time limit.",
        "Passes come every 95 minutes. They last 5 minutes, unless another length is given.")) + "</ul><h3>Limits</h3><ul>"
            + "".join(f"<li>{e(x)}</li>" for x in limits(v)) + "</ul><h3>What follows a standard, and what does not</h3>"
            + k.table(["Part", "Document", "Note"], STANDARD_PARTS))


def limits(v):
    return ["Everything is simulated. No radio, no real orbit and no satellite hardware. The key-change messages are experimental and approved by nobody.",
            "The argument for no lockout is a table, tests and a search with a limit, not a proof. Beyond that limit, three or more faults were only tried at random.",
            "An attacker who already has the current key and can also transmit can replace the ground in the hybrid design. The signed design stops that at the satellite, but not a false satellite that talks to the ground.",
            "Saved state is assumed to stay as it was written. Memory that goes bad later, and wear of the flash, are left out."]


def fmt_rules(v):
    return "\n".join(f"| {RULE_NAMES[r]} | " + " | ".join(f"{x[kind].get('lockout', 0):,} of {sum(x[kind].values()):,}" for kind in ("single", "pairs", "random")) + " |"
                     for r, x in v["rules"].items())


def fmt_designs(v):
    names, c, d = {"classical": "Classical: X25519", "hybrid": "Hybrid: X25519 and ML-KEM-768", "signed": "Hybrid with an ML-DSA-65 signature"}, v["clean"], v["designs"]
    return "\n".join(f"| {names[x]} | {c[x]['bytes_up']:,.0f} | {c[x]['bytes_down']:,.0f} | {c[x]['frames_up']:.0f} | {c[x]['frames_down']:.0f} | "
                     + " | ".join(f"{v['at'][(x, l)]['seconds']:.1f}" for l in (0, 10, 30)) + f" | {(d['compute_us'][x]['offer'] + d['compute_us'][x]['accept']) / 1000:.2f} |" for x in names)


def fmt_sweep(v):
    rows = []
    for sp in (9600, 1200, 300):
        for m in (2, 5, 10):
            cells = []
            for l in (0, 10, 20, 30):
                x = v["sw"][(sp, m, l)]
                worst = max(int(p) for p in x["passes"])
                cells.append(f"{100 * x['passes'].get('1', 0) / x['runs']:.0f}%" + (f" ({worst})" if worst > 1 else ""))
            rows.append(f"| {sp:,} bit/s, {m} min | " + " | ".join(cells) + " |")
    return "\n".join(rows)


def fault_summary(v):
    """One line for each kind of fault, for the careful and the naive version."""
    import collections, report
    out = []
    for key, name in report.FAULT_COLUMNS:
        line = [name]
        for which in ("real", "naive"):
            c = collections.Counter(r["verdict"] for r in v["single"]["runs"][which] if r["kind"] == key)
            line += [f"{sum(c.values())}", f"{c['new key']} / {c['old key']} / {c['lockout']}"]
        out.append("| " + " | ".join(line) + " |")
    return "\n".join(out)


def report(v):
    import report as report_tools
    t, c = v["tests"], v["clean"]
    s = v["designs"]["sizes"]
    return f"""# {TITLE}

A simulated small satellite changes its command keys over a poor link, using X25519 and ML-KEM-768 together. Everything here is simulated. No radio is involved. The key-change messages are experimental.

## The question

Can keys be changed with post-quantum key agreement over a poor link, so that both ends always recover, whatever moment something fails?

Today's standard way, CCSDS 355.1-B-1, sends new keys up under a master key that the satellite already holds. If that master key leaks, everyone who recorded the link can open every key that was sent under it. Fresh key agreement avoids that. But a key change that fails half-way can leave the ground with a key that the satellite no longer accepts, and nobody can fly up to press reset.

## The short answer

{lead(v)}

- **Single faults.** {v['real_faults']} faults (a crash of either end, a cut link, or a lost, repeated, altered or late frame, at each of {v['real_steps']} steps), each tried with a command at three moments: {v['real_runs']} runs, {v['real_lost']} lockouts. A normal command worked in pass {v['real_worst_wait']} at the latest. The limit was two.
- **Pairs of faults.** {pairs_words(v)}.
- **Random trouble.** {v['random_runs']:,} key changes, {v['random_lost']} lockouts. That does not mean "impossible". It means that the true rate is probably below {v['bound']:,.0f} in 100,000 (3 divided by the number of runs, 95% confidence), for trouble like the trouble drawn here.
- **The naive version** switches at once. {v['naive_lost']} of its {v['naive_faults']} single faults ended in a permanent lockout, and {v['random_naive_lost']:,} of {v['random_naive_runs']:,} random runs.
- **The cost is small.** A whole hybrid key change takes {c['hybrid']['seconds']:.1f} seconds of contact at 9,600 bit/s. The difficulty is the switch, not the size.

## How the switch works

The old key is kept until the new one has been used twice. [The state table](docs/state-table.md) has every state, event and time limit. It was written before the code, and a test compares the two.

| Step | Ground | Satellite | Keys that work |
|---|---|---|---|
| 1 | asks for a key change | makes a fresh ML-KEM-768 and X25519 key pair, sends the public keys in telemetry | old |
| 2 | makes the ciphertext and its own X25519 key, saves the new key, sends the pieces | collects the pieces, over several passes if needed | old |
| 3 | waits | works out the new key, saves it as pending, then reports it with a proof | old |
| 4 | sends a test under the new key | accepts it, uses the new key, keeps the old one | both |
| 5 | sees a report under the new key, saves that, sends a second command | deletes the old key | new |
| 6 | sees the report that the old key is gone, deletes it too | | new |

If anything stops half-way, time limits lead back to the old key, or on to the new one.

The new key is HKDF-SHA-256 with the old key's secret as salt, the ML-KEM secret and the X25519 secret as input, and a hash of the whole exchange as context. So for someone who only listens, it stays secret as long as one of the three does, provided that HKDF does its job.

## Method

- **Two state machines without a clock, a socket or a file** (`rekey/ground.py`, `rekey/satellite.py`): saved state and an event go in, a new state and frames come out. One process can run them with a fast simulated clock. The containers of the live demo run the same code.
- **Save, then speak.** An end works out its state, saves it in one of two slots with a checksum, and only then sends. The simulator can stop it between any two of these, and in the middle of a save. After a crash only the saved bytes are left.
- **The link emulator** has a speed (9,600 bit/s unless stated), delay, loss, repeats, reordering, altered frames, recorded frames that come back up to two days later, cuts, and a pass of 5 minutes every 95 minutes.
- **The fault tester** takes a key change on a perfect link ({v['real_steps']} steps, {v['real_frames']} frames) and breaks it at every point. After a fault, the operator sends a normal command straight away, in the next pass, or after the key change.
- **A lockout** means that no command worked in 24 passes (38 hours) after the last fault. That is longer than every time limit. "Within two passes" counts from the first pass after the trouble.
- **Real cryptography in every run.** No run uses a stand-in for ML-KEM-768 or X25519.

## Results

### Every cut point

On which key did both ends finish? One fault in each run. A cell joins the three moments of the command and all frames of that step, and shows the worst case. `results.html` has the same table with the keys that each end held right after the fault and at the end.

{report_tools.fault_lines(v, "real")}

The naive version:

{report_tools.fault_lines(v, "naive")}

Counted by kind of fault: ended on the new key / on the old key / locked out.

| Fault | Runs, careful | New / old / lockout | Runs, naive | New / old / lockout |
|---|---|---|---|---|
{fault_summary(v)}

{single_note(v)} {naive_note(v)}

### Two faults, and random trouble

{random_note(v)}

### Which rule matters

One rule of the state table was switched off at a time. The numbers are lockouts. The careful version has none in any of these columns.

| Rule that was switched off | Single faults | Pairs of faults | Random trouble |
|---|---|---|---|
{fmt_rules(v)}

{rules_note(v)}

### Every order of events, up to a limit

Single faults and random runs only see some orders of events. So a search goes through all of them, with the real code of both state machines and not with a drawing of it.

{(chr(10) * 2).join(orders_note(v))}

### Passes needed

Share of key changes that were complete in one pass, for {v['sweep'][0]['runs']} key changes each. In brackets: the most passes that any of them needed.

| Link and pass | 0% loss | 10% loss | 20% loss | 30% loss |
|---|---|---|---|---|
{fmt_sweep(v)}

{sweep_note(v)}

### Three designs

| Design | Bytes up | Bytes down | Frames up | Frames down | Seconds, no loss | 10% loss | 30% loss | Work on the satellite (ms) |
|---|---|---|---|---|---|---|---|---|
{fmt_designs(v)}

{design_note(v)}

The answer needs {s['classical']['frames']}, {s['hybrid']['frames']} and {s['signed']['frames']} command frames in the three designs. Computing times are from a laptop. A satellite's processor is much slower.

### The live demo

Six containers on two internal networks that only the link emulator and its condition control join. Two key changes with 15% loss and 15% repeats. The satellite's process is stopped dead right after it saved the pending key and before it reported it. The ground's process is stopped dead right after it saved the switch and before it sent the confirm. In the second change the link is cut for the rest of the pass. {live_result(v)}

## The checks, and where they are

| Check | Result | Where |
|---|---|---|
| After any single fault, a normal command works within two passes | pass {v['real_worst_wait']} at the latest, in {v['real_runs']} runs | `tests/test_faults.py` |
| The naive version does get locked out | by {v['naive_lost']} of {v['naive_faults']} single faults | `tests/test_faults.py` |
| Repeated old frames never change a key | every frame of three key changes, played back in five different orders | `tests/test_switch.py` |
| An altered piece never damages the pieces already received | 2,000 copies of one piece, each with 1 to 8 bits changed | `tests/test_switch.py` |
| Both ends derive the same key 10,000 times | 10,000 different keys in a chain, each the same at both ends | `tests/test_keys_and_store.py` |
| The satellite never holds more than two command keys | {max(v['random_keys'], v['real_keys'], v['pairs_keys'])} at most, counted in both slots of the saved state after every save | all runs |
| 2 frames and about 1 second for the ciphertext | {v['designs']['ciphertext_only']['frames']} frames and {v['designs']['ciphertext_only']['seconds_frames']} s; {s['hybrid']['seconds_radiated']} s for the whole answer with the channel code | `tests/test_pieces_and_link.py` |

{t['passed']} tests passed, {t['failed']} failed and {t['skipped']} were skipped. The list is in [results/tests.txt](results/tests.txt).

## What was surprising

- **A deleted key was still there.** With two slots of saved state, the older slot keeps the deleted key until the next save. So a deletion now writes both slots, and a test looks for the old key in the raw bytes.
- **The frame counter can lock you out on its own.** If the ground loses its counter in a reboot, the satellite refuses everything as a repeat. The same happens with a narrow window for frame numbers after a long silence.
- **"Save, then speak" matters.** Speaking first gave {v['rules']['speak-before-saving']['single'].get('lockout', 0)} lockouts among {sum(v['rules']['speak-before-saving']['single'].values())} single-fault runs.
- **The number of passes is hardly a question at 9,600 bit/s.** The key change fits into one short pass many times over.

## Limits

{chr(10).join('- ' + x for x in limits(v))}
- Commands are authenticated, not hidden. That is the standard's baseline for telecommand. Anyone who listens can read them.

### Left out or made smaller

- The optional last stage, using a changed key with NASA's CryptoLib, was not attempted.
- {v['pairs_firsts']} of the {v['pairs_of']} single faults were combined with every later second fault, not all of them.
- The table of passes comes from {v['sweep'][0]['runs']} key changes for each setting. The table of rules uses {sum(v['rules']['narrow-window']['random'].values())} random runs for each rule. `python run.py` does more of all three.

## Next steps

1. Take the limit away from the search through every order of events, for example with a proof in TLA+.
2. Let the satellite sign its public keys too, so that a stolen current key can't fool the ground.
3. Run the satellite's side on a small ARM board, and measure time and memory.
4. Use a changed key with CryptoLib.

## What follows a standard, and what does not

| Part | Document | Note |
|---|---|---|
{chr(10).join(f'| {a} | {b} | {n} |' for a, b, n in STANDARD_PARTS)}

## Versions, checked on 26 December 2026

| Part | Version |
|---|---|
| Python | 3.13, image `python:3.13-slim`, pinned by digest in [docker/Dockerfile](docker/Dockerfile) |
| cryptography | 51.0.1 with its own OpenSSL 4.1.1, pinned by hash in [docker/requirements.txt](docker/requirements.txt) |
| Telecommand frames | CCSDS 232.0-B-4, October 2021 |
| Space data link security | CCSDS 355.0-B-2, July 2022. Extended procedures: 355.1-B-1, February 2020 |
| Telemetry frames | CCSDS 132.0-B-3, October 2021 |
| Telecommand channel coding | CCSDS 231.0-B-4, July 2021 |
| ML-KEM, ML-DSA | FIPS 203 and FIPS 204, August 2024 |

The parts of the CCSDS documents that this project uses were checked on that date. Nothing in them changes the design.
"""


def live_result(v):
    if not v["live"]:
        return "It has not been run for these results."
    good = sum(v["live"]["checks"].values())
    return f"{good} of its {len(v['live']['checks'])} checks held: " + "; ".join(x for x, ok in v["live"]["checks"].items() if ok) + "."


def readme(v):
    c, t = v["clean"], v["tests"]
    return f"""# {TITLE}

A simulated small satellite changes its command keys over a poor radio link with X25519 and ML-KEM-768 together, and a fault tester tries to make the ground station lose it.

Live pages: [results]({SITE}{SLUG}/results.html) · [the story, for a child and a grown-up]({SITE}{SLUG}/story.html) · [all projects]({SITE})

![The data flow in eleven numbered steps](docs/architecture.svg)

## What it found

- **No single fault caused a lockout.** {v['real_faults']} different faults, spread over every step of a key change, {v['real_lost']} lockouts. A normal command worked in pass {v['real_worst_wait']} at the latest.
- **No random run did either.** {v['random_runs']:,} key changes with random loss, repeats, crashes and cuts, {v['random_lost']} lockouts. So the true rate is probably below {v['bound']:,.0f} in 100,000 (95% confidence). It is not "impossible".
- **No order of events did, up to a limit.** A search tried everything that can happen next in every state, while the ground speaks at most {v['orders']['careful']['sends']} times: {v['orders']['careful']['states']:,} states, {v['orders']['careful']['no_shared_key'] + v['orders']['careful']['no_command']} lockouts. It also finds a broken rule that all the runs above miss.
- **Switching at once does lose the satellite.** The naive version was locked out by {v['naive_lost']} of {v['naive_faults']} single faults and in {v['random_naive_lost']:,} of {v['random_naive_runs']:,} random runs.
- **The post-quantum part is small.** A whole key change takes {c['hybrid']['seconds']:.1f} seconds of contact at 9,600 bit/s, against {c['classical']['seconds']:.1f} for X25519 alone.

[REPORT.md](REPORT.md) has the question, method, results and limits.

## Run it

You need Python 3 and Docker. On Windows, macOS or Linux:

```
python run.py
```

| Command | What it does |
|---|---|
| `python run.py` | Tests, live demo, all experiments and the pages (about half an hour) |
| `python run.py quick` | The same with small numbers, kept apart in `results/work` (a few minutes) |
| `python run.py tests` | Only the tests, with the live demo as the last one |
| `python run.py live` | Only the live demo: six containers on two networks |
| `python run.py report` | Only rebuilds the pages from the saved results |

The containers can't reach the internet. Only making the image, the first time, downloads anything. If a full run is stopped half-way through the random key changes, the next one goes on from there.

## How it works

The numbers are those in the picture.

1. The satellite puts a fresh ML-KEM-768 public key in telemetry, with a fresh X25519 key.
2. Telemetry frames reach the ground station.
3. The pass planner knows when the satellite is overhead.
4. The ground makes a ciphertext and a fresh X25519 key, works out the new key and saves it.
5. A splitter makes numbered command frames, each tagged with the current key.
6. The link emulator drops, delays or repeats frames.
7. The reassembler can finish on a later pass.
8. The satellite saves the new key as pending, and only then reports it. The old key stays. A test under the new key makes it active, and a second command deletes the old one.
9. Every step has a time limit. When it runs out, both ends can still use the old key.
10. The fault tester reboots either end or cuts the link after any step.
11. The results show which key each end holds after every fault.

[The state table](docs/state-table.md) lists every state, event, time limit and way out. It was written first, and a test compares it with the code.

## Tests

`python run.py tests` last gave: {t['passed']} passed, {t['failed']} failed, {t['skipped']} skipped. The list is in [results/tests.txt](results/tests.txt).

The tests also switch off six rules of the state table, one at a time, and check that the fault tester notices. A seventh is only noticed by the search through every order of events.

## Limits

{chr(10).join('- ' + x for x in limits(v))}

## Layout

| Path | Contents |
|---|---|
| [rekey/ground.py](rekey/ground.py), [rekey/satellite.py](rekey/satellite.py) | The two state machines, without a clock or a socket |
| [rekey/keys.py](rekey/keys.py), [rekey/frames.py](rekey/frames.py), [rekey/messages.py](rekey/messages.py), [rekey/pieces.py](rekey/pieces.py) | Key agreement, frames, messages, splitting and reassembly |
| [rekey/store.py](rekey/store.py), [rekey/link.py](rekey/link.py) | Saved state in two slots; link emulator and pass planner |
| [rekey/sim.py](rekey/sim.py), [rekey/faults.py](rekey/faults.py), [rekey/trouble.py](rekey/trouble.py), [rekey/explore.py](rekey/explore.py) | Simulator, fault tester, random trouble, every order of events |
| [rekey/naive.py](rekey/naive.py) | The version that switches at once |
| [rekey/campaign.py](rekey/campaign.py), [rekey/live.py](rekey/live.py) | The experiments; the live demo in containers |
| [docs/](docs) | The state table, the [message formats](docs/formats.md), the picture |
| [tests/](tests), [results/](results), [tools/](tools), [docker/](docker) | Tests, saved results, page makers, the image |

## Standards and credits

Telecommand frames follow CCSDS 232.0-B-4, telemetry frames 132.0-B-3, and the security fields the telecommand baseline of 355.0-B-2. The key agreement uses ML-KEM-768 (FIPS 203), ML-DSA-65 (FIPS 204), X25519 (RFC 7748) and HKDF (RFC 5869) from the [cryptography](https://cryptography.io) package. The key-change messages, the way the secrets are joined and the state table are this project's own and experimental. [docs/formats.md](docs/formats.md) says which part follows which document.

## Licence

MIT. See [LICENSE](LICENSE).
"""


def project(v):
    c, t = v["clean"], v["tests"]
    return {"id": "P09", "slug": SLUG, "title": TITLE, "tagline": TAGLINE,
            "question": "Can keys be changed with post-quantum key agreement over a poor link, so that both ends always recover, whatever moment something fails?",
            "answer": lead(v), "headline": [
                {"value": f"{v['real_lost']} of {v['real_faults']}", "label": "single faults locked the ground out"},
                {"value": f"{v['random_lost']} of {v['random_runs']:,}", "label": "random key changes ended in a lockout"},
                {"value": f"{c['hybrid']['seconds']:.1f} s", "label": "of contact for a whole key change at 9,600 bit/s"}],
            "steps": ["The satellite sends fresh public keys in telemetry", "The ground answers with a ciphertext and its own fresh key, cut into tagged pieces",
                      "The satellite saves the new key as pending and only then reports it", "A test under the new key makes it active. The old key stays",
                      "Only a second command deletes the old key", "Time limits lead back to the old key", "A fault tester breaks every step"],
            "stack": ["Python 3.13", "Docker", "cryptography 51.0.1"], "algorithms": ["ML-KEM-768", "X25519", "ML-DSA-65", "HKDF-SHA-256", "AES-256-CMAC"],
            "standards": ["CCSDS 232.0-B-4", "CCSDS 355.0-B-2", "CCSDS 132.0-B-3", "FIPS 203", "FIPS 204"], "limits": limits(v),
            "tests": {**t, "command": "python run.py tests", "date": v["tests_date"]}}
