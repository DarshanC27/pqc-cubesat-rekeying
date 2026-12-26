"""The frames on the link, each tagged with a command key.

Up (telecommand):  CCSDS 232.0-B-4 transfer frame of type BD with a segment header, then the security header and
                   trailer that CCSDS 355.0-B-2 (annex E2) gives as its telecommand baseline: a 16-bit key index,
                   a 32-bit rising number and a 128-bit AES-256-CMAC tag. A 16-bit CRC ends the frame.
Down (telemetry):  CCSDS 132.0-B-3 transfer frame of fixed length with the same three security fields.

What the data field carries (messages.py) is this project's own format, and experimental.
"""
import binascii, hmac, struct
from cryptography.hazmat.primitives.ciphers.algorithms import AES
from cryptography.hazmat.primitives.cmac import CMAC

SCID = 0x309                       # a made-up spacecraft number: real ones are assigned
TC_VC, TC_MAP, TM_VC = 1, 1, 0
TC_MAX = 1024                      # the longest telecommand frame that 232.0-B-4 allows
TC_OVERHEAD = 5 + 1 + 6 + 16 + 2   # frame header, segment header, security header, tag, CRC
TM_LEN = 256                       # telemetry frames have one fixed length in a mission; this length is chosen here
TM_OVERHEAD = 6 + 6 + 16 + 2
TM_ROOM = TM_LEN - TM_OVERHEAD

_TC_WORD1 = 0x2000 | SCID          # version 00, bypass 1, control 0, spare 00, spacecraft number
_TC_SEG = 0xC0 | TC_MAP            # "11": the data field is complete in itself
_TM_WORD1 = SCID << 4 | TM_VC << 1 # version 00, spacecraft number, virtual channel, no operational control field
_TM_STATUS = 0x4000                # private data (synchronisation flag 1), no secondary header
# The standard's default mask: of the frame header, only the virtual channel number goes into the tag.
# The other header fields have one legal value here, and the receiver checks each of them.
_TC_MASKED = struct.pack(">HHB", 0, TC_VC << 10, 0)
_TM_MASKED = struct.pack(">HBBH", TM_VC << 1, 0, 0, 0)


class Refused(Exception):
    """A frame that must change nothing. The text says which check it failed."""


def tag(key, data):
    c = CMAC(AES(key))
    c.update(data)
    return c.finalize()


def crc(data):
    return struct.pack(">H", binascii.crc_hqx(data, 0xFFFF))


def tc_seal(key, index, number, data):
    size = TC_OVERHEAD + len(data)
    if size > TC_MAX:
        raise ValueError(f"{size} bytes do not fit in one telecommand frame")
    body = struct.pack(">BHI", _TC_SEG, index, number) + data
    frame = struct.pack(">HHB", _TC_WORD1, TC_VC << 10 | size - 1, 0) + body + tag(key, _TC_MASKED + body)
    return frame + crc(frame)


def tc_open(raw, keys):
    """Check a telecommand frame. Gives (key index, frame number, data), or raises Refused."""
    if not TC_OVERHEAD <= len(raw) <= TC_MAX:
        raise Refused("length")
    if crc(raw[:-2]) != raw[-2:]:
        raise Refused("crc")
    if struct.unpack(">HHB", raw[:5]) != (_TC_WORD1, TC_VC << 10 | len(raw) - 1, 0) or raw[5] != _TC_SEG:
        raise Refused("header")
    index, number = struct.unpack(">HI", raw[6:12])
    key = keys.get(index)
    if key is None:
        raise Refused("unknown key")
    if not hmac.compare_digest(tag(key, _TC_MASKED + raw[5:-18]), raw[-18:-2]):
        raise Refused("tag")
    return index, number, raw[12:-18]


def tm_seal(key, index, number, data):
    if len(data) > TM_ROOM:
        raise ValueError(f"{len(data)} bytes do not fit in one telemetry frame")
    body = struct.pack(">HI", index, number) + data.ljust(TM_ROOM, b"\0")
    count = number & 0xFF
    frame = struct.pack(">HBBH", _TM_WORD1, count, count, _TM_STATUS) + body + tag(key, _TM_MASKED + body)
    return frame + crc(frame)


def tm_open(raw, keys):
    if len(raw) != TM_LEN:
        raise Refused("length")
    if crc(raw[:-2]) != raw[-2:]:
        raise Refused("crc")
    index, number = struct.unpack(">HI", raw[6:12])
    if struct.unpack(">HBBH", raw[:6]) != (_TM_WORD1, number & 0xFF, number & 0xFF, _TM_STATUS):
        raise Refused("header")
    key = keys.get(index)
    if key is None:
        raise Refused("unknown key")
    if not hmac.compare_digest(tag(key, _TM_MASKED + raw[6:-18]), raw[-18:-2]):
        raise Refused("tag")
    return index, number, raw[12:-18]


def tc_radio_bytes(length):
    """Bytes really radiated for a telecommand frame: start and tail sequence, and 8 bytes for every 7 (231.0-B-4, BCH)."""
    return 2 + -(-length // 7) * 8 + 8


def tm_radio_bytes(length=TM_LEN):
    return 4 + length              # the attached sync marker goes in front
