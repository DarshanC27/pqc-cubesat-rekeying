"""What the frames carry. These messages are EXPERIMENTAL: they are this project's own and follow no standard."""
import struct

BEGIN, PIECE, TEST, CONFIRM, COMMAND, ASK = 1, 2, 3, 4, 5, 6     # up
REPORT, OFFER = 0x11, 0x12                                       # down
ANSWER = 0x80                                                    # added to the type: "report to me after this frame"
NAMES = {BEGIN: "begin", PIECE: "piece", TEST: "test", CONFIRM: "confirm", COMMAND: "command", ASK: "question",
         REPORT: "report", OFFER: "public key piece"}
PHASES = ["IDLE", "COLLECTING", "PENDING", "TRIAL"]
PIECE_HEAD, OFFER_HEAD = 5, 7
ALL = 0xFFFF


def begin(change, design, want):
    return struct.pack(">BHBH", BEGIN | ANSWER, change, design, want)


def piece(change, index, total, data, answer):
    return struct.pack(">BHBB", PIECE | (ANSWER if answer else 0), change, index, total) + data


def test(change):
    return struct.pack(">BH", TEST | ANSWER, change)


def confirm(change):
    return struct.pack(">BH", CONFIRM | ANSWER, change)


def command(number, text=b""):
    return struct.pack(">BI", COMMAND | ANSWER, number) + text


def ask():
    return struct.pack(">B", ASK | ANSWER)


def read_up(data):
    """Read an uplink message: (type, wants an answer, fields)."""
    kind, answer, rest = data[0] & 0x7F, bool(data[0] & ANSWER), data[1:]
    if kind == BEGIN:
        return kind, answer, struct.unpack(">HBH", rest)
    if kind == PIECE:
        return kind, answer, (*struct.unpack(">HBB", rest[:4]), rest[4:])
    if kind in (TEST, CONFIRM):
        return kind, answer, struct.unpack(">H", rest)
    if kind == COMMAND:
        return kind, answer, (struct.unpack(">I", rest[:4])[0], rest[4:])
    if kind == ASK and not rest:
        return kind, answer, ()
    raise ValueError("not a message of this project")


_REPORT = ">BBHHHH16sII"


def report(phase, main, spare, change, have, proof, last_command, heard):
    return struct.pack(_REPORT, REPORT, PHASES.index(phase), main, spare, change, have, proof, last_command, heard)


def offer(change, index, total, data):
    return struct.pack(">BHBBH", OFFER, change, index, total, len(data)) + data


def read_down(data):
    """Read a telemetry message: ("report", fields) or ("offer", fields)."""
    if data[0] == REPORT:
        _, phase, main, spare, change, have, proof, last, heard = struct.unpack_from(_REPORT, data)
        return "report", {"phase": PHASES[phase], "main": main, "spare": spare, "change": change, "have": have,
                          "proof": proof, "last": last, "heard": heard}
    if data[0] == OFFER:
        _, change, index, total, size = struct.unpack_from(">BHBBH", data)
        return "offer", {"change": change, "index": index, "total": total, "data": data[OFFER_HEAD:OFFER_HEAD + size]}
    raise ValueError("not a message of this project")
