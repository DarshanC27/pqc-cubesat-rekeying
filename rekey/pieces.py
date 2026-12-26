"""Cut a long message into numbered pieces, and put it together again in any order, over any number of passes."""


def split(data, room):
    """As few pieces as fit, all about the same length."""
    count = max(1, -(-len(data) // room))
    size = -(-len(data) // count)
    return [data[i * size:(i + 1) * size] for i in range(count)]


def missing(have, total):
    return [i for i in range(total) if str(i) not in have]


def add(have, index, data):
    """Keep one piece (as text, so that it can be saved). A piece that is already there is never replaced."""
    return have if str(index) in have else {**have, str(index): data.hex()}


def join(have, total):
    """The whole message, or None if it is incomplete."""
    if total < 1 or missing(have, total):
        return None
    return bytes.fromhex("".join(have[str(i)] for i in range(total)))


def bitmap(indices):
    return sum(1 << i for i in indices)
