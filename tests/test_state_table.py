import re, unittest
from common import ROOT, faults, ground, satellite, sim

DOC = (ROOT / "docs/state-table.md").read_text(encoding="utf-8")


def tables():
    out = []
    for block in re.findall(r"(?:^\|.*\n)+", DOC, re.M):
        rows = [[c.strip() for c in line.strip("|\n ").split(" | ")] for line in block.splitlines()]
        out.append(rows[2:])
    return out


class DocumentAndCode(unittest.TestCase):
    sat_states, sat_rows, ground_states, ground_rows = tables()

    def test_the_states_and_time_limits_are_the_same(self):
        for table, limits in ((self.sat_states, satellite.LIMITS), (self.ground_states, ground.LIMITS)):
            written = {r[0]: None if r[3] == "none" else int(r[3].removesuffix(" h")) * 3600 for r in table}
            self.assertEqual(written, limits)
            for r in table:
                self.assertTrue(r[4], "every state has a safe way out")

    def test_the_rows_are_the_same(self):
        for table, code in ((self.sat_rows, satellite.TABLE), (self.ground_rows, ground.TABLE)):
            written = {r[0]: (r[1], r[3]) if r[3] != "same" else (None, "same") for r in table}
            self.assertEqual(written, code)

    def test_every_change_of_state_in_the_simulator_is_in_the_table_and_every_row_is_reached(self):
        seen, moves = set(), set()
        base = faults.trace()
        worlds = [({where: what}, True) for where, what in faults.points(base)]
        # the ground gives up after 8 hours and starts again while the satellite still holds the unfinished change
        worlds += [({("step", k): ("cut", 9 * 3600.0)}, True) for k in range(1, 17)]
        # the satellite's limits run out first, because the ground is told to wait for ever
        slow = {"ASKING": 9e9, "SENDING": 9e9, "TESTING": 9e9}
        for f, retry in worlds:
            for limits in (None, slow) if ("cut", sim.LONG_CUT) in f.values() else (None,):
                w = sim.World(seed=1, faults=f, limits=limits)
                sim.key_change(w, "next", retry=retry)
                seen |= w.rows
                moves |= w.moves
        for end, rows, before, after in moves:
            table = satellite.TABLE if end == "S" else ground.TABLE
            path = before
            for row in rows:
                start, stop = table[row]
                self.assertIn(start, (None, path), (end, rows, before, after))
                path = path if stop == "same" else stop
            self.assertEqual(path, after, (end, rows, before, after))
        # S6, S17 and G8 need a wrong answer or a wrong proof: test_switch.py reaches those
        missing = (set(satellite.TABLE) | set(ground.TABLE)) - seen
        self.assertLessEqual(missing, {"S6"}, missing)
