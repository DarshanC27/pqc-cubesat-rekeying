# Changing a satellite's keys with post-quantum key agreement, without a lockout

A simulated small satellite changes its command keys over a poor radio link with X25519 and ML-KEM-768 together, and a fault tester tries to make the ground station lose it.

Live pages: [results](https://darshanc27.github.io/post-quantum-lab/pqc-cubesat-rekeying/results.html) · [the story, for a child and a grown-up](https://darshanc27.github.io/post-quantum-lab/pqc-cubesat-rekeying/story.html) · [all projects](https://darshanc27.github.io/post-quantum-lab/)

![The data flow in eleven numbered steps](docs/architecture.svg)

## What it found

- **No single fault caused a lockout.** 180 different faults, spread over every step of a key change, 0 lockouts. A normal command worked in pass 1 at the latest.
- **No random run did either.** 100,000 key changes with random loss, repeats, crashes and cuts, 0 lockouts. So the true rate is probably below 3 in 100,000 (95% confidence). It is not "impossible".
- **No order of events did, up to a limit.** A search tried everything that can happen next in every state, while the ground speaks at most 8 times: 237,802 states, 0 lockouts. It also finds a broken rule that all the runs above miss.
- **Switching at once does lose the satellite.** The naive version was locked out by 10 of 132 single faults and in 2,558 of 10,000 random runs.
- **The post-quantum part is small.** A whole key change takes 3.3 seconds of contact at 9,600 bit/s, against 1.1 for X25519 alone.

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

`python run.py tests` last gave: 56 passed, 0 failed, 0 skipped. The list is in [results/tests.txt](results/tests.txt).

The tests also switch off six rules of the state table, one at a time, and check that the fault tester notices. A seventh is only noticed by the search through every order of events.

## Limits

- Everything is simulated. No radio, no real orbit and no satellite hardware. The key-change messages are experimental and approved by nobody.
- The argument for no lockout is a table, tests and a search with a limit, not a proof. Beyond that limit, three or more faults were only tried at random.
- An attacker who already has the current key and can also transmit can replace the ground in the hybrid design. The signed design stops that at the satellite, but not a false satellite that talks to the ground.
- Saved state is assumed to stay as it was written. Memory that goes bad later, and wear of the flash, are left out.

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
