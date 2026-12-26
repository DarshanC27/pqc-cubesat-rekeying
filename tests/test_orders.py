import unittest
import common
from rekey import explore


class EveryOrder(unittest.TestCase):
    """A small version of the search in results/orders.json: every order of events while the ground speaks only a few times."""

    def test_no_order_of_events_ends_in_a_lockout(self):
        r = explore.explore(5)
        self.assertGreater(r["states"], 5000)
        self.assertEqual((r["no_shared_key"], r["no_command"]), (0, 0), r["example"])
        self.assertLessEqual(r["max_keys"], 2)
        for row in ("S8", "S9", "S11", "S12", "S14", "S15", "G10", "G11", "G13", "G14", "G15"):      # the switch itself was really searched
            self.assertIn(row, r["rows"])

    def test_the_search_finds_the_rule_about_repeated_tests(self):
        """No single fault, pair of faults or random run finds a lockout without this rule. The search has to."""
        r = explore.explore(4, broken=("repeated-test-counts",))
        self.assertGreater(r["no_shared_key"], 0)
        self.assertEqual(r["example"][-1], "S12")           # the repeated test arrives after the ground has given up

    def test_the_search_finds_three_more_broken_rules(self):
        for rule in ("test-deletes-old", "time-deletes-old", "forget-old-early"):
            with self.subTest(rule):
                self.assertGreater(explore.explore(4, broken=(rule,))["no_shared_key"], 0)
