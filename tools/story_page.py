"""story.html: "A New Key for Little Star". Every number on it comes from the saved results."""
import drawing as d, storykit


def key(col=d.SUN, m=None):
    """A key that stands on its teeth."""
    return (d.R(-9, -92, 18, 92, 6, col) + d.R(4, -26, 26, 14, 4, col) + d.R(4, -52, 20, 14, 4, col) + d.C(0, -128, 42, col)
            + (d.face(0, -128, .8, m) if m else d.C(0, -128, 15, d.WHITE, 5)))


def satellite(m="happy", col=d.PURPLE):
    wing = lambda x: "".join(d.R(x + i * 26, -150, 26, 76, 3, d.BLUE, 5) for i in range(2))
    return (d.P("M0 -196 V-226") + d.C(0, -230, 9, d.CORAL, 5) + wing(-112) + wing(60) + d.R(-60, -196, 120, 150, 20, col)
            + d.face(0, -122, 1.05, m) + d.P("M-26 -46 Q0 -6 26 -46 Z", d.GREY))


def box(two=True):
    return (d.g(-34, -62, .62, key(d.SUN), rot=-10) + (d.g(34, -62, .62, key(d.TEAL), rot=10) if two else "") + d.R(-88, -84, 176, 84, 12, d.BROWN)
            + d.R(-88, -84, 176, 24, 8, d.ORANGE) + d.face(0, -32, .75, "happy", False))


def clock():
    return d.C(0, -100, 88, d.WHITE) + d.C(0, -100, 7, d.O) + d.P("M0 -100 V-160 M0 -100 L38 -82", sw=9) + "".join(
        d.C(x, y, 5, d.O, 0) for x, y in ((0, -172), (72, -100), (0, -28), (-72, -100)))


def lock(m="happy"):
    return d.P("M-44 -112 V-150 Q-44 -200 0 -200 Q44 -200 44 -150", sw=18, o=d.GREY) + d.R(-76, -118, 152, 118, 18, d.SUN) + d.face(0, -62, 1, m)


def scissors():
    return (d.P("M-34 -200 L26 -74 M34 -200 L-26 -74", sw=15, o=d.GREY) + d.C(-38, -44, 30, d.CORAL) + d.C(38, -44, 30, d.CORAL)
            + d.C(-38, -44, 12, d.WHITE, 4) + d.C(38, -44, 12, d.WHITE, 4) + d.C(0, -132, 6, d.O, 0))


def storm(m="sneaky"):
    return d.g(0, -84, 1.15, d.cloud(m, d.GREY)) + d.P("M-14 -80 L-36 -36 H-10 L-26 2 L30 -50 H4 L18 -80 Z", d.SUN, 5)


def notebook():
    return d.book(d.TEAL)


def page(v):
    """v: the few numbers it shows, already read from the results."""
    nodes = {
        "clock": (0, 0, 1, clock(), .62, "Timetable", "Pass planner"),
        "dot": (1, 0, 1, d.robot(), .62, "Dot", "Ground station"),
        "storm": (2, 0, 1, storm(), .62, "The storm", "Link emulator"),
        "star": (3, 0, 1, satellite(), .6, "Little Star", "A small satellite"),
        "lock": (1, 1, 1, lock(), .62, "Open lock", "Key agreement"),
        "cut": (2, 1, 1, scissors(), .62, "Scissors", "Splitter"),
        "box": (3, 1, 1, box(), .7, "Memory box", "Saved state"),
        "book": (2, 2, 1, notebook(), .72, "Notebook", "Saved results"),
        "imp": (3, 2, 1, d.animal("raccoon", "sneaky", pose="hold"), .56, "Rocky", "Fault tester")}
    edges = [("star", "storm"), ("storm", "dot"), ("clock", "dot"), ("dot", "lock"), ("lock", "cut"), ("cut", "storm"),
             ("storm", "star"), ("star", "box"), ("box", "star"), ("imp", "box"), ("imp", "book")]
    steps = [
        ("Little Star sends an open lock.", "The satellite puts a fresh ML-KEM-768 public key in its telemetry.", "star storm"),
        ("The postcard lands on Earth.", "Telemetry frames reach the ground station.", "storm dot"),
        ("The timetable says: time to talk!", "The pass planner knows when the satellite is overhead.", "clock dot"),
        ("Dot puts a secret in the lock.", "The ground makes a ciphertext and a fresh X25519 key.", "dot lock"),
        ("It is too big, so she cuts it in two.", "A splitter makes numbered, tagged command frames.", "lock cut"),
        ("Some pieces get lost in the storm.", "The link emulator drops, delays or repeats frames.", "cut storm"),
        ("Little Star puts the pieces together.", "The reassembler can finish on a later pass.", "storm star"),
        ("She keeps both keys in her box.", "The new key is saved as pending. The old key stays.", "star box"),
        ("If the new key fails, use the old one.", "Fallback, with a time limit for every step.", "box star"),
        ("Oops! Rocky turns the power off.", "The fault tester reboots an end or cuts the link after any step.", "imp box"),
        ("Can they still talk? We write it down.", "The results show which key each end holds after every fault.", "imp book")]
    cast = [
        (d.robot(), "Dot", "She talks to Little Star from Earth.", "The ground station"),
        (satellite(), "Little Star", "She flies high above us, all alone.", "A small satellite, a CubeSat"),
        (key(d.SUN, "happy"), "The old key", "It opens their secret talk today.", "The current command key"),
        (key(d.TEAL, "happy"), "The new key", "They make it together, from far away.", "Made from ML-KEM-768, X25519 and the old key"),
        (box(), "The memory box", "It remembers, even when the power is off.", "Saved state that survives a reboot"),
        (storm(), "The storm", "It eats pieces of letters!", "Lost, late and repeated frames")]
    found = ("How many times did they lose each other?", f"Both had the same kinds of trouble, one at a time, at every step. From the saved run of {v['date']}.", [
        storykit.card(satellite("sad", d.GREY), "Throws the old key away at once", f"{v['naive_lost']} times", f"Lost in {v['naive_lost']} of {v['naive_faults']} single faults: the naive version", min(12, v["naive_lost"])),
        storykit.card(satellite("happy"), "Keeps the old key until the new one works", f"{v['real_lost']} times", f"Lost in {v['real_lost']} of {v['real_faults']} single faults, and in {v['random_lost']} of {v['random_runs']:,} random runs")])
    end = ("Now you! When is it safe to throw a key away?", "Little Star is a computer program. We never talked to a real satellite.",
           d.g(-96, 0, .95, d.robot(d.BLUE, "happy", "wave")) + d.g(108, 0, .9, satellite("happy")), "Dot waves at Little Star.")
    return storykit.story("A New Key for Little Star", cast, nodes, edges, steps, found, end)
