import random, unittest
from common import fr, ground, keys, link, ms, pc


class Pieces(unittest.TestCase):
    def test_any_mix_of_lost_repeated_and_shuffled_pieces_gives_the_data_or_incomplete(self):
        r = random.Random(1)
        complete = 0
        for _ in range(3000):
            data, room = r.randbytes(r.randrange(1, 5000)), r.randrange(300, 1000)
            parts, have = pc.split(data, room), {}
            self.assertTrue(all(0 < len(p) <= room for p in parts))
            arrivals = [i for i in range(len(parts)) for _ in range(r.choice((0, 1, 1, 1, 2)))]
            r.shuffle(arrivals)
            for i in arrivals:
                have = pc.add(have, i, parts[i])
            whole = pc.join(have, len(parts))
            self.assertEqual(whole, data if set(arrivals) == set(range(len(parts))) else None)
            complete += whole is not None
        self.assertGreater(complete, 300)
        self.assertLess(complete, 2700)

    def test_a_piece_that_is_there_is_never_replaced(self):
        have = pc.add({}, 0, b"good")
        self.assertIs(pc.add(have, 0, b"evil"), have)

    def test_how_many_pieces(self):
        self.assertEqual(ground.PIECE_ROOM, 989)
        counts = {d: len(pc.split(bytes(keys.ANSWER_LEN[d]), ground.PIECE_ROOM)) for d in keys.DESIGNS}
        self.assertEqual(counts, {"classical": 1, "hybrid": 2, "signed": 5})


class Emulator(unittest.TestCase):
    def new(self, **k):
        return link.Link(link.Passes(300), random.Random(2), **k)

    def test_send_times_match_the_calculation(self):
        up, down = self.new().send(10.0, "up", bytes(595)), self.new().send(10.0, "down", bytes(256))
        self.assertAlmostEqual(up[0][0], 10 + (2 + 85 * 8 + 8) * 8 / 9600 + 0.005)     # start, 85 code blocks, tail
        self.assertAlmostEqual(down[0][0], 10 + 260 * 8 / 9600 + 0.005)                # sync marker and frame
        slow = self.new(up=1200, delay=0.25).send(0.0, "up", bytes(7))
        self.assertAlmostEqual(slow[0][0], 18 * 8 / 1200 + 0.25)

    def test_frames_wait_for_each_other(self):
        l = self.new()
        times = [l.send(0.0, "up", bytes(595))[0][0] for _ in range(3)]
        self.assertAlmostEqual(times[2] - times[1], times[1] - times[0])
        self.assertAlmostEqual(times[1] - times[0], 690 * 8 / 9600)

    def test_the_two_frames_and_one_second_estimate(self):
        guess = (1088 + 2 * 45) * 8 / 9600
        self.assertAlmostEqual(guess, 0.98, places=2)
        parts = pc.split(bytes(32 + 1088), ground.PIECE_ROOM)
        sizes = [len(fr.tc_seal(bytes(32), 1, 1, ms.piece(2, i, 2, p, False))) for i, p in enumerate(parts)]
        self.assertEqual(sizes, [595, 595])
        self.assertAlmostEqual(sum(sizes) * 8 / 9600, 0.99, places=2)                  # the frames alone
        self.assertAlmostEqual(sum(map(fr.tc_radio_bytes, sizes)) * 8 / 9600, 1.15, places=2)  # as radiated

    def test_nothing_gets_through_outside_a_pass_or_during_a_cut(self):
        l = self.new()
        self.assertEqual(l.send(299.9, "up", bytes(595)), [])                           # would end after the pass
        self.assertEqual(l.send(400.0, "up", bytes(35)), [])
        l.cut_until = 100.0
        self.assertEqual(self.new().send(50.0, "up", bytes(35)) and l.send(50.0, "up", bytes(35)), [])
        self.assertTrue(l.send(5700.0, "up", bytes(35)))                                # the next pass

    def test_loss_repeats_and_reordering_happen_as_often_as_asked(self):
        l = self.new(loss=0.3, repeat=0.2, late=0.1, up=10**9)
        n = 20000
        got = [l.send(i * 0.01, "up", bytes(35)) for i in range(n)]
        lost = sum(not g for g in got) / n
        twice = sum(len(g) == 2 for g in got) / sum(bool(g) for g in got)
        self.assertAlmostEqual(lost, 0.3, delta=0.015)
        self.assertAlmostEqual(twice, 0.2, delta=0.015)
        order = [g[0][0] for g in got if g]
        self.assertGreater(sum(a > b for a, b in zip(order, order[1:])), 500)

    def test_the_planner(self):
        p = link.Passes(300)
        self.assertEqual((p.end(0), p.end(299.9), p.end(300), p.next(10), p.next(5700)), (300, 300, None, 5700, 11400))
