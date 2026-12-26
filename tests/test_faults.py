import collections, unittest
from common import faults, ground, sim


def all_single(probes=faults.PROBES, **how):
    out = []
    for where, what in faults.points(faults.trace(**how)):
        for probe in probes:
            out.append((where, what, probe, faults.try_faults({where: what}, probe, **how)))
    return out


class SingleFaults(unittest.TestCase):
    def test_after_any_single_fault_a_normal_command_works_within_two_passes(self):
        runs = all_single()
        self.assertEqual(len(runs), 540)
        for where, what, probe, r in runs:
            with self.subTest(where=where, what=what, probe=probe):
                self.assertTrue(r["hit"])
                self.assertFalse(r["lockout"])
                self.assertLessEqual(r["waited"], 2)
                self.assertIn(faults.verdict(r), ("new key", "old key"))        # both ends agree, and hold one key each
                self.assertLessEqual(r["max_keys"], 2)

    def test_the_naive_version_does_get_locked_out(self):
        ends = collections.Counter(faults.verdict(r) for *_, r in all_single(("next",), simple=True))
        self.assertGreater(ends["lockout"], 0)

    def test_a_lockout_means_that_no_key_is_shared(self):
        for *_, r in all_single(("none",), simple=True):
            self.assertEqual(r["lockout"], not r["share"])


class RulesSwitchedOff(unittest.TestCase):
    """The fault tester must notice when a rule of the state table is missing."""

    def caught(self, rule, probe="next"):
        return [r for *_, r in all_single((probe,), broken={rule}) if r["lockout"] or r["waited"] > 2]

    def test_the_old_key_deleted_for_the_test_itself(self):
        self.assertTrue(self.caught("test-deletes-old"))

    def test_the_old_key_deleted_when_time_is_up(self):
        self.assertTrue(self.caught("time-deletes-old"))

    def test_the_ground_forgetting_the_old_key_early(self):
        self.assertTrue(self.caught("forget-old-early"))

    def test_a_frame_counter_that_is_not_saved(self):
        self.assertTrue(self.caught("counter-not-saved"))

    def test_a_narrow_window_for_frame_numbers(self):
        self.assertTrue(self.caught("narrow-window"))

    def test_an_end_that_speaks_before_it_saves(self):
        self.assertTrue(self.caught("speak-before-saving", probe="now"))


class RandomTrouble(unittest.TestCase):
    def test_300_random_runs(self):
        from rekey import trouble
        for seed in range(300):
            r = trouble.one(seed)
            self.assertFalse(r["lockout"], seed)
            self.assertLessEqual(r["max_keys"], 2, seed)

    def test_random_trouble_locks_the_naive_version_out(self):
        from rekey import trouble
        self.assertTrue(any(trouble.one(seed, simple=True)["lockout"] for seed in range(60)))
