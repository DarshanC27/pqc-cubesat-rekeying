# What is on the link

Numbers are bytes unless a line says otherwise. Every field is big-endian. "Standard" names the document that the part follows. "Own" means that it is this project's own and experimental: no standards body has seen it.

## A command frame (up)

| Part | Size | Source |
|---|---|---|
| Transfer frame header: type BD, made-up spacecraft number 0x309, virtual channel, length, frame number 0 | 5 | CCSDS 232.0-B-4 |
| Segment header: "complete in itself" and a channel number | 1 | CCSDS 232.0-B-4 |
| Security header: 16-bit key index, 32-bit rising number | 6 | CCSDS 355.0-B-2, annex E2 |
| Data field: one of the messages below | up to 994 | Own |
| Security trailer: AES-256-CMAC tag | 16 | CCSDS 355.0-B-2, annex E2 |
| CRC | 2 | CCSDS 232.0-B-4 |

So a frame has 30 bytes of overhead, and at most 1,024 bytes in all. On the radio, the telecommand code (CCSDS 231.0-B-4) adds a start sequence of 2, one byte for every 7, and a tail of 8. The simulator counts those bytes in the time on the link. It does not compute the code.

The receiver refuses a frame whose number is not higher than the last one it accepted, as the standard asks. The standard also lets a mission limit how far ahead a number may be. Here there is no such limit. A narrow window locked the ground out in the tests after a long silence.

## A telemetry frame (down)

| Part | Size | Source |
|---|---|---|
| Transfer frame header | 6 | CCSDS 132.0-B-3 |
| Security header: 16-bit key index, 32-bit rising number | 6 | The same fields as going up. The standard's baseline for telemetry is AES-GCM with a longer header |
| Data field | 226 | Own |
| Security trailer: AES-256-CMAC tag | 16 | The same fields as going up |
| CRC | 2 | CCSDS 132.0-B-3 |

Telemetry frames have one fixed length in a mission. 256 is the choice made here.

## The messages (all own, all experimental)

The top bit of the type asks the satellite to report after this frame.

| Message | Direction | Fields | Size |
|---|---|---|---|
| begin | up | type 1, change number 2, design 1, wanted pieces 2 | 6 |
| piece | up | type 1, change number 2, piece 1, of 1, then the data | 5 + data |
| test | up | type 1, change number 2 | 3 |
| confirm | up | type 1, change number 2 | 3 |
| command | up | type 1, operator's number 4, then the text | 5 + text |
| question | up | type 1 | 1 |
| report | down | type 1, state 1, key in use 2, spare key 2, change number 2, pieces in hand 2, proof 16, last command 4, highest frame number heard 4 | 34 |
| public key piece | down | type 1, change number 2, piece 1, of 1, length 2, then the data | 7 + data |

- The offer (down) is the X25519 public key and the ML-KEM-768 public key: 32 + 1,184 = 1,216 bytes.
- The answer (up) is the ground's X25519 public key and the ML-KEM-768 ciphertext: 32 + 1,088 = 1,120 bytes. The signed design adds an ML-DSA-65 signature of 3,309 bytes over the whole exchange.
- The proof is a tag that only somebody with the new key can make. The satellite sends it when it has saved the new key as pending.

## The new key (own, experimental)

```
new keys = HKDF-SHA-256(salt = chain secret of the old key,
                        input = ML-KEM-768 secret, then X25519 secret,
                        info  = label and the hash of everything both ends sent,
                        length = 128)
```

The 128 bytes are cut into a key for commands, a key for telemetry, the next chain secret and a key for the proof. An attacker has to break ML-KEM-768 and X25519 and also know the old key's secret, provided that HKDF does its job. This way of joining the secrets has not been reviewed by anyone.

## Which messages can change a key

Only these, and only when they fit the [state table](state-table.md): the last missing piece of an answer (adds a pending key), a test under the pending key (makes it the one in use), and a later command under the new key that is not a test (deletes the old one). Everything else leaves the keys alone.
