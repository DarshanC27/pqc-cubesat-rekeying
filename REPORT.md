# Changing a satellite's keys with post-quantum key agreement, without a lockout

A simulated small satellite changes its command keys over a poor link, using X25519 and ML-KEM-768 together. Everything here is simulated. No radio is involved. The key-change messages are experimental.

## The question

Can keys be changed with post-quantum key agreement over a poor link, so that both ends always recover, whatever moment something fails?

Today's standard way, CCSDS 355.1-B-1, sends new keys up under a master key that the satellite already holds. If that master key leaks, everyone who recorded the link can open every key that was sent under it. Fresh key agreement avoids that. But a key change that fails half-way can leave the ground with a key that the satellite no longer accepts, and nobody can fly up to press reset.

## The short answer

Yes, in this simulation. 180 different single faults, spread over every step, caused 0 lockouts, and 100,000 random key changes caused 0. A version that switches at once was locked out by 10 of its 132 single faults.

- **Single faults.** 180 faults (a crash of either end, a cut link, or a lost, repeated, altered or late frame, at each of 16 steps), each tried with a command at three moments: 540 runs, 0 lockouts. A normal command worked in pass 1 at the latest. The limit was two.
- **Pairs of faults.** 9 of the 180 faults were also combined with a second fault later in the same key change: 1,055 pairs, 0 lockouts, and a command worked in pass 1 at the latest.
- **Random trouble.** 100,000 key changes, 0 lockouts. That does not mean "impossible". It means that the true rate is probably below 3 in 100,000 (3 divided by the number of runs, 95% confidence), for trouble like the trouble drawn here.
- **The naive version** switches at once. 10 of its 132 single faults ended in a permanent lockout, and 2,558 of 10,000 random runs.
- **The cost is small.** A whole hybrid key change takes 3.3 seconds of contact at 9,600 bit/s. The difficulty is the switch, not the size.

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
- **The fault tester** takes a key change on a perfect link (16 steps, 14 frames) and breaks it at every point. After a fault, the operator sends a normal command straight away, in the next pass, or after the key change.
- **A lockout** means that no command worked in 24 passes (38 hours) after the last fault. That is longer than every time limit. "Within two passes" counts from the first pass after the trouble.
- **Real cryptography in every run.** No run uses a stand-in for ML-KEM-768 or X25519.

## Results

### Every cut point

On which key did both ends finish? One fault in each run. A cell joins the three moments of the command and all frames of that step, and shows the worst case. `results.html` has the same table with the keys that each end held right after the fault and at the end.

| Step | Crash before saving | Crash while saving | Crash after saving, before sending | Crash between two frames | Crash after sending | The other end crashes | Link cut for this pass | Link cut for 30 hours | Frame lost | Frame repeated | Frame sent again later | Frame altered | Frame overtaken |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1. Ground: the operator starts a key change | new | new | new | – | – | new | new | old | – | – | – | – | – |
| 2. Ground: the pass begins, sends "begin" | new | new | new | – | new | new | new | old | new | new | new | new | new |
| 3. Satellite: makes fresh keys, sends the public keys | new | new | new | new | new | new | new | old | new | new | new | new | new |
| 4 to 8. Ground: a piece of the public keys arrives | new | new | new | – | – | new | new | old | – | – | – | – | – |
| 9. Ground: makes the new key, saves it, sends the answer | new | new | new | new | new | new | new | old | new | new | new | new | new |
| 10. Satellite: the first piece of the answer arrives | new | new | new | – | – | new | new | old | – | – | – | – | – |
| 11. Satellite: works out the new key, saves it as pending | new | new | new | – | new | new | new | old | new | new | new | new | new |
| 12. Ground: sends a test under the new key | new | new | new | – | new | new | new | old | new | new | new | new | new |
| 13. Satellite: the test works, keeps both keys | new | new | new | – | new | new | new | old | new | new | new | new | new |
| 14. Ground: hears the new key, sends "confirm" | new | new | new | – | new | new | new | old | new | new | new | new | new |
| 15. Satellite: second command, deletes the old key | new | new | new | – | new | new | new | new | new | new | new | new | new |
| 16. Ground: deletes the old key | new | new | new | – | – | new | new | new | – | – | – | – | – |

The naive version:

| Step | Crash before saving | Crash while saving | Crash after saving, before sending | Crash between two frames | Crash after sending | The other end crashes | Link cut for this pass | Link cut for 30 hours | Frame lost | Frame repeated | Frame sent again later | Frame altered | Frame overtaken |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1. Ground: the operator starts a key change | new | new | new | – | – | new | new | old | – | – | – | – | – |
| 2. Ground: the pass begins, sends "begin" | new | new | new | – | new | new | new | old | new | new | new | new | new |
| 3. Satellite: makes fresh keys, sends the public keys | new | new | new | new | new | new | new | old | new | new | new | new | new |
| 4 to 8. Ground: a piece of the public keys arrives | new | new | new | – | – | new | new | old | – | – | – | – | – |
| 9. Ground: makes the new key, saves it, sends the answer | new | new | new | new | **lockout** | new | new | old | new | new | new | new | new |
| 10. Satellite: the first piece of the answer arrives | new | new | new | – | – | **lockout** | new | old | – | – | – | – | – |
| 11. Satellite: works out the new key, deletes the old one | new | new | **lockout** | – | new | **lockout** | **lockout** | **lockout** | **lockout** | new | new | **lockout** | new |
| 12. Ground: hears the new key, deletes the old one | **lockout** | **lockout** | new | – | – | new | new | new | – | – | – | – | – |

Counted by kind of fault: ended on the new key / on the old key / locked out.

| Fault | Runs, careful | New / old / lockout | Runs, naive | New / old / lockout |
|---|---|---|---|---|
| Crash before saving | 48 | 48 / 0 / 0 | 36 | 33 / 0 / 3 |
| Crash while saving | 48 | 48 / 0 / 0 | 36 | 33 / 0 / 3 |
| Crash after saving, before sending | 48 | 48 / 0 / 0 | 36 | 33 / 0 / 3 |
| Crash between two frames | 18 | 18 / 0 / 0 | 18 | 18 / 0 / 0 |
| Crash after sending | 24 | 24 / 0 / 0 | 12 | 9 / 0 / 3 |
| The other end crashes | 48 | 48 / 0 / 0 | 36 | 30 / 0 / 6 |
| Link cut for this pass | 48 | 48 / 0 / 0 | 36 | 33 / 0 / 3 |
| Link cut for 30 hours | 48 | 6 / 42 / 0 | 36 | 3 / 30 / 3 |
| Frame lost | 42 | 42 / 0 / 0 | 30 | 27 / 0 / 3 |
| Frame repeated | 42 | 42 / 0 / 0 | 30 | 30 / 0 / 0 |
| Frame sent again later | 42 | 42 / 0 / 0 | 30 | 30 / 0 / 0 |
| Frame altered | 42 | 42 / 0 / 0 | 30 | 27 / 0 / 3 |
| Frame overtaken | 42 | 42 / 0 / 0 | 30 | 30 / 0 / 0 |

A normal command worked in pass 1 at the latest, counted from the first pass after the trouble. The limit was two. Every fault was tried three times: with a command straight after it, in the next pass, and after the key change was over. In 14 of the 180 faults both ends went back to the old key. All of those are 30-hour cuts, which are longer than the time limits. 10 of 132 single faults ended in a permanent lockout. They hit steps 9, 10, 11 and 12. In each of them the satellite had deleted the old key, and the ground did not hear of it, or lost the news in a crash. One lost telemetry frame is enough.

### Two faults, and random trouble

167,644 crashes and cuts really happened in the 100,000 runs of the careful version. A normal command worked in the first pass after the trouble in 99,267 runs, in the second in 733, and later in 0. No lockout in 100,000 runs does not mean that one is impossible: it means that the true rate is probably below 3 in 100,000 (95% confidence, 3 divided by the number of runs), for trouble like this. 9 of the 180 faults were also combined with a second fault later in the same key change: 1,055 pairs, 0 lockouts, and a command worked in pass 1 at the latest. The satellite never held more than 2 command keys, counting both slots of its saved state. The naive version was locked out in 2,558 of 10,000 runs.

### Which rule matters

One rule of the state table was switched off at a time. The numbers are lockouts. The careful version has none in any of these columns.

| Rule that was switched off | Single faults | Pairs of faults | Random trouble |
|---|---|---|---|
| The old key goes only after a second command (here: it goes after the test) | 7 of 540 | 2 of 420 | 0 of 50 |
| A repeated test is not a second command (here: it counts as one) | 0 of 540 | 0 of 420 | 0 of 50 |
| When time is up, the new key goes (here: the old key goes) | 3 of 540 | 2 of 420 | 0 of 50 |
| The ground keeps the old key until the satellite has deleted it (here: it forgets it early) | 3 of 540 | 1 of 420 | 0 of 50 |
| The ground's frame counter is saved (here: a reboot loses it) | 129 of 540 | 182 of 246 | 23 of 50 |
| Any higher frame number is accepted (here: at most 8 ahead) | 196 of 540 | 198 of 420 | 26 of 50 |
| Save, then speak (here: speak, then save) | 4 of 540 | 0 of 420 | 0 of 50 |
| Key changes have rising numbers (here: any number is accepted) | 0 of 540 | 0 of 420 | 0 of 50 |

The fault tester is only worth something if it finds broken versions. Of 8 rules, 6 led to lockouts when they were switched off. These runs found no lockout without: "A repeated test is not a second command"; "Key changes have rising numbers". That does not make a rule useless. The rule about repeated tests is needed when the ground sends its test twice, both arrive, every answer is lost, and the ground then gives up and deletes the new key. That takes several faults in a row, so a direct test in tests/test_switch.py covers it, and the search through every order of events finds it. For the numbers of key changes, the frame numbers already stop old messages, so that rule is a second line of defence. The narrow window is worth a thought: the security standard lets a mission choose how far ahead a frame number may be. A ground station that calls into a dead link runs past a small window and is then refused for good.

### Every order of events, up to a limit

Single faults and random runs only see some orders of events. So a search goes through all of them, with the real code of both state machines and not with a drawing of it.

In every state the search tries everything that can happen next: a frame that was sent arrives now, late, again, after a newer one or never; a time limit runs out at either end; the ground speaks again with either key; the operator gives an order. A crash needs no step of its own: each end saves before it speaks, so a crash only loses frames. While the ground speaks at most 8 times, with up to 2 key changes and 1 normal command, 237,802 different states can be reached. In 0 of them the two ends share no key for commands. They come down to 1,603 pairs of saved states, and from 1,603 of those a normal command works in the next good pass. Neither end ever holds more than 2 command keys.

With a rule switched off and at most 5 messages from the ground, the search finds a lockout for 4 of 8 rules: "The old key goes only after a second command", "A repeated test is not a second command", "When time is up, the new key goes", "The ground keeps the old key until the satellite has deleted it". It can't see what the others are for ("The ground's frame counter is saved", "Any higher frame number is accepted", "Save, then speak", "Key changes have rising numbers"): a counter lost in a reboot, a long silence and the order inside one step are not part of it, and old numbers are already stopped by the frame numbers.

This is not a proof. Longer stories are left out, and the search uses the X25519-only design, which has one piece in each direction. The switch is the same in all three designs.

### Passes needed

Share of key changes that were complete in one pass, for 100 key changes each. In brackets: the most passes that any of them needed.

| Link and pass | 0% loss | 10% loss | 20% loss | 30% loss |
|---|---|---|---|---|
| 9,600 bit/s, 2 min | 100% | 100% | 100% | 100% |
| 9,600 bit/s, 5 min | 100% | 100% | 100% | 100% |
| 9,600 bit/s, 10 min | 100% | 100% | 100% | 100% |
| 1,200 bit/s, 2 min | 100% | 100% | 100% | 100% |
| 1,200 bit/s, 5 min | 100% | 100% | 100% | 100% |
| 1,200 bit/s, 10 min | 100% | 100% | 100% | 100% |
| 300 bit/s, 2 min | 100% | 58% (3) | 6% (3) | 1% (6) |
| 300 bit/s, 5 min | 100% | 100% | 97% (2) | 85% (2) |
| 300 bit/s, 10 min | 100% | 100% | 100% | 100% |

At 9,600 bit/s, 0 of 2,100 key changes needed more than one pass, even at 30% loss in 2-minute passes. The number of passes only becomes interesting on slower links, so 1,200 and 300 bit/s were added. The time limits were switched off here, so that every key change could run to its end.

### Three designs

| Design | Bytes up | Bytes down | Frames up | Frames down | Seconds, no loss | 10% loss | 30% loss | Work on the satellite (ms) |
|---|---|---|---|---|---|---|---|---|
| Classical: X25519 | 169 | 1,024 | 4 | 4 | 1.1 | 1.6 | 5.3 | 0.33 |
| Hybrid: X25519 and ML-KEM-768 | 1,292 | 2,304 | 5 | 9 | 3.3 | 4.6 | 11.3 | 0.90 |
| Hybrid with an ML-DSA-65 signature | 4,706 | 2,304 | 8 | 9 | 6.6 | 9.0 | 20.0 | 1.21 |

The estimate before the project was 2 frames and about 1 second for the ciphertext, with 45 bytes of overhead in each frame (0.982 s). The real overhead is 35 bytes, and the ciphertext alone needs 2 frames and 0.965 s. With the X25519 key in the same message it is 2 frames and 0.992 s, or 1.15 s with the channel code of the telecommand standard, which turns every 7 bytes into 8. The whole hybrid change takes 3.27 s of contact, against 1.11 s for X25519 alone and 6.56 s with an ML-DSA-65 signature. For comparison, sending one key up under a master key, as the standard does today, is a single command of 67 bytes.

The answer needs 1, 2 and 5 command frames in the three designs. Computing times are from a laptop. A satellite's processor is much slower.

### The live demo

Six containers on two internal networks that only the link emulator and its condition control join. Two key changes with 15% loss and 15% repeats. The satellite's process is stopped dead right after it saved the pending key and before it reported it. The ground's process is stopped dead right after it saved the switch and before it sent the confirm. In the second change the link is cut for the rest of the pass. 6 of its 6 checks held: both ends start with key 1; key 2 works after a crash of each end; key 3 works after a cut link; both ends hold the same key; each end crashed once, after saving and before sending; the two networks and the internet are apart.

## The checks, and where they are

| Check | Result | Where |
|---|---|---|
| After any single fault, a normal command works within two passes | pass 1 at the latest, in 540 runs | `tests/test_faults.py` |
| The naive version does get locked out | by 10 of 132 single faults | `tests/test_faults.py` |
| Repeated old frames never change a key | every frame of three key changes, played back in five different orders | `tests/test_switch.py` |
| An altered piece never damages the pieces already received | 2,000 copies of one piece, each with 1 to 8 bits changed | `tests/test_switch.py` |
| Both ends derive the same key 10,000 times | 10,000 different keys in a chain, each the same at both ends | `tests/test_keys_and_store.py` |
| The satellite never holds more than two command keys | 2 at most, counted in both slots of the saved state after every save | all runs |
| 2 frames and about 1 second for the ciphertext | 2 frames and 0.965 s; 1.15 s for the whole answer with the channel code | `tests/test_pieces_and_link.py` |

56 tests passed, 0 failed and 0 were skipped. The list is in [results/tests.txt](results/tests.txt).

## What was surprising

- **A deleted key was still there.** With two slots of saved state, the older slot keeps the deleted key until the next save. So a deletion now writes both slots, and a test looks for the old key in the raw bytes.
- **The frame counter can lock you out on its own.** If the ground loses its counter in a reboot, the satellite refuses everything as a repeat. The same happens with a narrow window for frame numbers after a long silence.
- **"Save, then speak" matters.** Speaking first gave 4 lockouts among 540 single-fault runs.
- **The number of passes is hardly a question at 9,600 bit/s.** The key change fits into one short pass many times over.

## Limits

- Everything is simulated. No radio, no real orbit and no satellite hardware. The key-change messages are experimental and approved by nobody.
- The argument for no lockout is a table, tests and a search with a limit, not a proof. Beyond that limit, three or more faults were only tried at random.
- An attacker who already has the current key and can also transmit can replace the ground in the hybrid design. The signed design stops that at the satellite, but not a false satellite that talks to the ground.
- Saved state is assumed to stay as it was written. Memory that goes bad later, and wear of the flash, are left out.
- Commands are authenticated, not hidden. That is the standard's baseline for telecommand. Anyone who listens can read them.

### Left out or made smaller

- The optional last stage, using a changed key with NASA's CryptoLib, was not attempted.
- 9 of the 180 single faults were combined with every later second fault, not all of them.
- The table of passes comes from 100 key changes for each setting. The table of rules uses 50 random runs for each rule. `python run.py` does more of all three.

## Next steps

1. Take the limit away from the search through every order of events, for example with a proof in TLA+.
2. Let the satellite sign its public keys too, so that a stolen current key can't fool the ground.
3. Run the satellite's side on a small ARM board, and measure time and memory.
4. Use a changed key with CryptoLib.

## What follows a standard, and what does not

| Part | Document | Note |
|---|---|---|
| Telecommand frame: 5-byte header, segment header, 16-bit CRC, at most 1,024 bytes | CCSDS 232.0-B-4 | Type BD frames only. The spacecraft number is made up |
| Security header and trailer: 16-bit key index, 32-bit rising number, 128-bit AES-256-CMAC tag, default mask | CCSDS 355.0-B-2, annex E2 | The baseline for telecommand. The window for numbers is set as wide as the field |
| Telemetry frame: 6-byte header, one fixed length, 16-bit CRC | CCSDS 132.0-B-3 | 256 bytes is a choice made here, and so is CMAC: the baseline for telemetry is AES-GCM |
| Time on the radio: start and tail sequence, 8 bytes for every 7 | CCSDS 231.0-B-4 | Only counted. The code itself is not computed |
| ML-KEM-768, ML-DSA-65, X25519, HKDF, CMAC | FIPS 203, FIPS 204, RFC 7748, RFC 5869, SP 800-38B | From the cryptography package |
| Everything inside the data field: begin, piece, test, confirm, report. The way the secrets are joined. The state table and its time limits | None | This project's own, and experimental |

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
