# The state table

This table was written before the code. A test (`tests/test_state_table.py`) reads it and compares it with the code: every state, every time limit, every row and every change of state that the simulator ever sees must match. Nothing here is a standard. The key-change messages are experimental.

## Rules that every row follows

1. **Save, then speak.** An end works out its new state, saves it, and only then sends anything.
2. **Every key change has a number, and numbers only go up.** The launch key is number 1.
3. **The satellite holds at most two command keys.**
4. **The satellite deletes the old key only for a second good command under the new key.** A repeated test is not a second command. Time alone never deletes the old key.
5. **The ground deletes a key only when the satellite can no longer depend on it.** Either the satellite has said so, or the ground never sent more than tests under it.
6. **Every frame has a number that never goes back, not even when the key changes.** Anything not higher than the last accepted number is refused.
7. **A refused frame changes nothing.**
8. Time limits tidy up. No row needs both clocks to agree.

"The old key" is the key in use when the change starts. "The new key" is the one being agreed.

## Satellite: states

| State | Meaning | Command keys held | Time limit | Safe way out when time is up |
|---|---|---|---|---|
| IDLE | One key, no change in progress | the current key | none | none needed: the satellite listens for ever |
| COLLECTING | It has sent a fresh public key and is collecting the pieces of the answer | the old key | 12 h | drop the fresh private key and the pieces, back to IDLE on the old key |
| PENDING | The new key is worked out and saved, but not used yet | the old key, and the new key as pending | 12 h | delete the new key, back to IDLE on the old key |
| TRIAL | A test under the new key has arrived. Both keys work | the new key, and the old key as fallback | 12 h | delete the new key, back to IDLE on the old key |

## Satellite: events

| Row | State | Event | Next state | What it does |
|---|---|---|---|---|
| S1 | IDLE | "begin" with a higher number | COLLECTING | makes a fresh ML-KEM-768 and X25519 key pair, sends the public keys |
| S2 | COLLECTING | "begin" with the same number | COLLECTING | sends the pieces of the public keys that were asked for |
| S3 | COLLECTING | "begin" with a higher number | COLLECTING | drops the unfinished change, makes fresh key pairs, sends the public keys |
| S4 | COLLECTING | a piece, others still missing | COLLECTING | keeps the piece |
| S5 | COLLECTING | the last missing piece | PENDING | works out the new key, deletes the private keys and the pieces, reports "pending" with a proof |
| S6 | COLLECTING | the last missing piece, but the answer is not acceptable | IDLE | drops everything about this change |
| S7 | COLLECTING | time is up | IDLE | drops everything about this change |
| S8 | PENDING | a test under the new key | TRIAL | starts to use the new key, keeps the old one, reports under the new key |
| S9 | PENDING | time is up | IDLE | deletes the new key |
| S10 | PENDING | "begin" with a higher number | COLLECTING | deletes the new key, makes fresh key pairs, sends the public keys |
| S11 | TRIAL | another test under the new key | TRIAL | reports again, deletes nothing |
| S12 | TRIAL | any other command under the new key | IDLE | deletes the old key, carries out the command, reports |
| S13 | TRIAL | a command under the old key | TRIAL | carries it out, keeps both keys, reports under the old key |
| S14 | TRIAL | time is up | IDLE | deletes the new key, goes back to the old key |
| S15 | TRIAL | "begin" with a higher number under the old key | COLLECTING | deletes the new key, goes back to the old key, makes fresh key pairs |
| S16 | IDLE, COLLECTING, PENDING | a command or a question under the key in use | same | carries it out, reports |
| S17 | any | a key-change message that does not fit where it stands: an old change number, another design, a piece it already has, a late test or confirm | same | does nothing except report where it stands |
| S18 | any | a frame that is damaged, altered, repeated, or under a key it does not hold | same | nothing at all: no save, no answer |

## Ground: states

| State | Meaning | Command keys held | Time limit | Safe way out when time is up |
|---|---|---|---|---|
| IDLE | One key, no change in progress | the current key | none | none needed |
| ASKING | It has asked for fresh public keys and is collecting their pieces | the old key | 8 h | give up this change, back to IDLE on the old key |
| SENDING | The new key is worked out and saved. The answer is being sent in pieces | the old key, and the new key as pending | 8 h | delete the new key, back to IDLE. Safe: nothing was ever sent under it |
| TESTING | The satellite has the new key as pending. Tests are being sent under it | the old key, and the new key as pending | 8 h | delete the new key, back to IDLE. Safe: only tests were sent under it, and a test never makes the satellite delete the old key |
| CONFIRMING | The satellite has answered under the new key. A second command is being sent | the new key, and the old key as fallback | 24 h | tell the operator, keep both keys, go on trying both. Dropping either one here could lock the ground out |

## Ground: events

| Row | State | Event | Next state | What it does |
|---|---|---|---|---|
| G1 | IDLE | the operator starts a key change | ASKING | takes the next number, sends "begin" |
| G2 | ASKING | a piece of the public keys, others still missing | ASKING | keeps the piece |
| G3 | ASKING | the last missing piece of the public keys | SENDING | makes the ciphertext and a fresh X25519 key, works out the new key, sends the answer in pieces under the old key |
| G4 | ASKING | no answer, or pieces missing | ASKING | asks for the missing pieces again |
| G5 | ASKING | time is up, or the satellite has dropped this change | IDLE | drops everything about this change |
| G6 | SENDING | no answer, or pieces missing | SENDING | sends the missing pieces again |
| G7 | SENDING | the report "pending" with the right proof | TESTING | sends a test under the new key |
| G8 | SENDING | time is up, a wrong proof, or the satellite has dropped this change | IDLE | deletes the new key |
| G9 | TESTING | no answer | TESTING | sends the test again. After 4 silent tries it asks under the old key |
| G10 | TESTING | a report that the satellite uses the new key | CONFIRMING | makes the new key the main one, keeps the old one, sends "confirm" under the new key |
| G11 | TESTING | time is up, or the satellite has dropped the new key | IDLE | deletes the new key |
| G12 | CONFIRMING | no answer | CONFIRMING | sends "confirm" again. After 4 silent tries it asks under the old key, then the new key again |
| G13 | CONFIRMING | a report that the old key is deleted | IDLE | deletes the old key. The change is complete |
| G14 | CONFIRMING | a report that the satellite went back to the old key | IDLE | deletes the new key, goes back to the old key |
| G15 | CONFIRMING | time is up | CONFIRMING | tells the operator, keeps both keys |
| G16 | any | the operator sends a normal command | same | sends it under the main key until it is reported as done. With two keys in CONFIRMING, it tries the other one after 4 silent tries |
| G17 | any | a frame that is damaged, altered, repeated, or under a key it does not hold | same | nothing at all |

## Why this cannot lock the ground out, as an argument

This is reasoning, not a machine-checked proof.

- The only row in which the satellite deletes the old key is S12. It needs a command under the new key that is not a test.
- The ground sends such a command only in CONFIRMING, and it saved that state first. So at that moment the ground has saved both keys.
- The ground leaves CONFIRMING only by G13 or G14. In both, the satellite has just said which key it holds, and the ground keeps that one.
- In every other state, the satellite still accepts the old key, and the ground still holds it.

So the two ends always share a key that the satellite accepts and the ground will try. The tests look for a way to break this argument.
