import random, unittest
from common import fr, ground, heard, keys, link, ms, pair, pc, satellite, sim, to_pending, up

H = 3600


def tell(st, cfg, key, number, message, now=2):
    return satellite.step(st, now, ("frame", up(key, number, message)), cfg)


class PerfectLink(unittest.TestCase):
    def test_a_change_works_and_both_ends_delete_the_old_key(self):
        for design in keys.DESIGNS:
            w = sim.World(seed=1, design=design)
            old = w.S["main"]["up"].encode()
            r = sim.key_change(w, "none")
            self.assertEqual((r["keys"], r["outcome"], r["passes"], r["waited"]), ({"G": [2, None], "S": [2, None]}, [2, True], 1, 1))
            self.assertEqual(w.G["main"], w.S["main"])
            for node in w.nodes.values():
                self.assertNotIn(old, b"".join(node.slots.slots))       # not even in the older slot
            self.assertNotIn(b'"kem"', b"".join(w.nodes["S"].slots.slots))

    def test_ten_changes_in_a_row(self):
        w = sim.World(seed=3, link={"loss": 0.1})
        for n in range(2, 12):
            w.feed(w.nodes["G"], ("operator", "change"))
            w.feed(w.nodes["G"], ("pass", w.now + 300))
            w.run(w.now + 299)
            self.assertEqual(w.keys(), {"G": [n, None], "S": [n, None]})
            w.run(w.passes.next(w.now))
        self.assertLessEqual(w.max_keys, 2)


class SatelliteRules(unittest.TestCase):
    def test_only_a_second_command_deletes_the_old_key_and_a_repeated_test_is_not_one(self):
        old, new, _, st, cfg, n = to_pending()
        for i in range(3):
            st, out, rows = tell(st, cfg, new, n + i, ms.test(2))
            self.assertEqual((st["phase"], rows, st["spare"]), ("TRIAL", ["S8"] if i == 0 else ["S11"], old))
            self.assertEqual(heard(out, new)[0][1]["main"], 2)
        st, _, rows = tell(st, cfg, old, n + 3, ms.command(1))          # the old key still works
        self.assertEqual((rows, st["done"], st["spare"]), (["S13"], 1, old))
        st, _, rows = tell(st, cfg, new, n + 4, ms.confirm(2))
        self.assertEqual((rows, st["main"], st["spare"], st["phase"]), (["S12"], new, None, "IDLE"))
        st, out, rows = tell(st, cfg, old, n + 5, ms.command(2))
        self.assertEqual((rows, out, st["done"]), (["S18"], [], 1))

    def test_a_normal_command_under_the_new_key_is_a_second_command_too(self):
        _, new, _, st, cfg, n = to_pending()
        st = tell(st, cfg, new, n, ms.test(2))[0]
        st, _, rows = tell(st, cfg, new, n + 1, ms.command(1))
        self.assertEqual((rows, st["done"], st["spare"]), (["S12"], 1, None))

    def test_a_pending_key_accepts_nothing_but_a_test(self):
        _, new, _, st, cfg, n = to_pending()
        for message in (ms.command(1), ms.confirm(2), ms.ask(), ms.begin(3, 2, ms.ALL), ms.test(3)):
            self.assertEqual(tell(st, cfg, new, n, message), (st, [], ["S18"]))

    def test_every_time_limit_leads_back_to_the_old_key(self):
        old, new, _, pending, cfg, n = to_pending()
        launch, fresh, cfg1, _ = pair()
        collecting = tell(fresh, cfg1, launch, 1, ms.begin(2, 2, ms.ALL))[0]
        trial = tell(pending, cfg, new, n, ms.test(2))[0]
        for st, key, row in ((collecting, launch, "S7"), (pending, old, "S9"), (trial, old, "S14")):
            self.assertEqual(satellite.step(st, st["until"] - 1, ("tick",), cfg), (st, [], []))
            after, _, rows = satellite.step(st, st["until"], ("tick",), cfg)
            self.assertEqual((rows, after["phase"], after["main"], after["spare"], after["private"], after["until"]),
                             ([row], "IDLE", key, None, None, None))

    def test_a_clock_that_restarts_cannot_stretch_a_time_limit(self):
        _, _, _, st, cfg, _ = to_pending()
        late = {**st, "until": 10**9}
        self.assertEqual(satellite.step(late, 0, ("boot",), cfg)[0]["until"], 12 * H)

    def test_numbers_only_go_up(self):
        old, new, _, st, cfg, n = to_pending()
        st = tell(st, cfg, new, n, ms.test(2))[0]
        st = tell(st, cfg, new, n + 1, ms.confirm(2))[0]
        for i, c in enumerate((0, 1, 2)):
            st, _, rows = tell(st, cfg, new, n + 2 + i, ms.begin(c, 2, ms.ALL))
            self.assertEqual((rows, st["phase"]), (["S17"], "IDLE"))
        st, _, rows = tell(st, cfg, new, n + 9, ms.begin(3, 2, ms.ALL))
        self.assertEqual((rows, st["phase"], st["change"]), (["S1"], "COLLECTING", 3))

    def test_a_new_change_replaces_an_unfinished_one(self):
        old, new, _, pending, cfg, n = to_pending()
        launch, fresh, cfg1, _ = pair()
        collecting = tell(fresh, cfg1, launch, 1, ms.begin(2, 2, ms.ALL))[0]
        trial = tell(pending, cfg, new, n, ms.test(2))[0]
        for st, key, row in ((collecting, launch, "S3"), (pending, old, "S10"), (trial, old, "S15")):
            after, out, rows = tell(st, cfg, key, n + 5, ms.begin(3, 2, ms.ALL))
            self.assertEqual((rows, after["phase"], after["main"], after["spare"], after["change"], len(out)),
                             ([row], "COLLECTING", key, None, 3, 6))

    def test_a_weaker_design_is_refused(self):
        """With the signed design, somebody who has the current key cannot ask for the unsigned one."""
        launch, st, cfg, _ = pair("signed")
        for d in (1, 2):
            after, _, rows = tell(st, cfg, launch, d, ms.begin(2, d, ms.ALL))
            self.assertEqual((rows, after["phase"]), (["S17"], "IDLE"))

    def test_an_answer_with_a_wrong_signature_is_dropped(self):
        launch, st, cfg, _ = pair("signed")
        st, out, _ = tell(st, cfg, launch, 1, ms.begin(2, 3, ms.ALL))
        attacker, _ = keys.signing_pair()
        offer = b"".join(f["data"] for _, f in heard(out, launch))
        parts = pc.split(keys.make_answer("signed", launch, 2, offer, attacker)[0], ground.PIECE_ROOM)
        for i, part in enumerate(parts):
            st, out, rows = tell(st, cfg, launch, 2 + i, ms.piece(2, i, len(parts), part, False))
        self.assertEqual((rows, st["phase"], st["main"], st["spare"]), (["S6"], "IDLE", launch, None))


class RepeatedAndAlteredFrames(unittest.TestCase):
    def test_yesterdays_frames_never_change_a_key(self):
        """Record every frame of three key changes, then play all of them again, in order and shuffled, to both ends."""
        w = sim.World(seed=5)
        record = []
        send = w.link.send
        w.link.send = lambda now, d, raw, fault=None: record.append((d, raw)) or send(now, d, raw, fault)
        for _ in range(3):
            w.feed(w.nodes["G"], ("operator", "change"))
            w.feed(w.nodes["G"], ("pass", w.now + 300))
            w.run(w.passes.next(w.now))
        self.assertEqual(w.keys(), {"G": [4, None], "S": [4, None]})
        self.assertGreater(len(record), 40)
        for seed in range(5):
            again = random.Random(seed).sample(record, len(record)) if seed else record
            for direction, raw in again:
                end = w.nodes["S" if direction == "up" else "G"]
                new, out, rows = end.do(end.state, w.now, ("frame", raw), end.cfg)
                self.assertIs(new, end.state)
                self.assertEqual((out, rows), ([], ["S18"] if direction == "up" else ["G17"]))

    def test_yesterdays_frames_in_the_middle_of_a_change(self):
        """The same, against a satellite that is collecting, pending or in trial."""
        old, new, _, pending, cfg, n = to_pending()
        frames = [up(old, i, m) for i, m in enumerate((ms.begin(2, 2, 65535), ms.piece(2, 0, 2, b"x", True), ms.command(1)), 1)]
        trial = tell(pending, cfg, new, n, ms.test(2))[0]
        frames.append(up(new, n, ms.test(2)))
        for st in (pending, trial):
            for f in frames:
                if st is pending and f is frames[-1]:
                    continue                                    # that one is not old yet
                self.assertEqual(satellite.step(st, 3, ("frame", f), cfg), (st, [], ["S18"]))

    def test_an_altered_piece_is_refused_and_spoils_nothing(self):
        launch, st, cfg, _ = pair()
        st, out, _ = tell(st, cfg, launch, 1, ms.begin(2, 2, ms.ALL))
        offer = b"".join(f["data"] for _, f in heard(out, launch))
        answer, new, proof = keys.make_answer("hybrid", launch, 2, offer)
        parts = pc.split(answer, ground.PIECE_ROOM)
        st, _, _ = tell(st, cfg, launch, 2, ms.piece(2, 0, 2, parts[0], False))
        good, r = up(launch, 3, ms.piece(2, 1, 2, parts[1], True)), random.Random(4)
        for _ in range(2000):
            bad = link.flip(good, r)
            self.assertEqual(satellite.step(st, 2, ("frame", bad), cfg), (st, [], ["S18"]))
        st, out, rows = satellite.step(st, 2, ("frame", good), cfg)     # the good one still completes the key
        self.assertEqual((rows, st["spare"], heard(out, launch)[0][1]["proof"]), (["S5"], new, proof))

    def test_a_wrong_proof_makes_the_ground_give_up(self):
        w = sim.World(seed=6)
        s = w.nodes["S"]
        real = s.do
        def broken(st, now, event, cfg):
            new, out, rows = real(st, now, event, cfg)
            if "S5" in rows:                                    # a satellite that worked out something else
                new = {**new, "proof": "00" * 16}
                new, out, _ = satellite._report(new, new["main"], True, "")
            return new, out, rows
        s.do = broken
        r = sim.key_change(w, "none")
        self.assertIn("G8", w.rows)
        self.assertEqual((r["keys"]["G"], r["outcome"], r["lockout"]), ([1, None], [2, False], False))
