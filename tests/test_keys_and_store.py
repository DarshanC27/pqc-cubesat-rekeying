import os, random, unittest
from common import keys, store


class Agreement(unittest.TestCase):
    def test_both_ends_derive_the_same_key_10000_times(self):
        old, seen = keys.launch_key(), set()
        for i in range(10000):
            private, offer = keys.new_offer("hybrid")
            answer, a, proof_a = keys.make_answer("hybrid", old, 2 + i, offer)
            b, proof_b = keys.take_answer("hybrid", old, 2 + i, private, offer, answer)
            self.assertEqual((a, proof_a), (b, proof_b))
            seen.add(a["up"])
            old = b                                             # each key leads to the next
        self.assertEqual(len(seen), 10000)

    def test_sizes(self):
        for d in keys.DESIGNS:
            signer, public = keys.signing_pair()
            private, offer = keys.new_offer(d)
            answer, a, _ = keys.make_answer(d, keys.launch_key(b"x" * 32), 2, offer, signer)
            self.assertEqual((len(offer), len(answer)), (keys.OFFER_LEN[d], keys.ANSWER_LEN[d]))
            self.assertEqual(a, keys.take_answer(d, keys.launch_key(b"x" * 32), 2, private, offer, answer, public)[0])

    def test_every_ingredient_changes_the_key(self):
        """Break one thing at a time: the two ends must then not agree."""
        old = keys.launch_key()
        private, offer = keys.new_offer("hybrid")
        answer, good, proof = keys.make_answer("hybrid", old, 2, offer)
        self.assertEqual(keys.take_answer("hybrid", old, 2, private, offer, answer), (good, proof))
        other_private, other_offer = keys.new_offer("hybrid")
        flipped = bytearray(answer)
        flipped[500] ^= 1                                       # one bit of the ML-KEM ciphertext
        wrong = {"old key": (keys.launch_key(), 2, private, offer, answer),
                 "number": (old, 3, private, offer, answer),
                 "ML-KEM private key": (old, 2, {**private, "kem": other_private["kem"]}, offer, answer),
                 "X25519 private key": (old, 2, {**private, "x": other_private["x"]}, offer, answer),
                 "offer in the transcript": (old, 2, private, other_offer, answer),
                 "ciphertext": (old, 2, private, offer, bytes(flipped))}
        for what, (o, c, p, f, a) in wrong.items():
            with self.subTest(what):
                bad, bad_proof = keys.take_answer("hybrid", o, c, p, f, a)
                self.assertNotEqual(bad["up"], good["up"])
                self.assertNotEqual(bad_proof, proof)

    def test_bad_answers_are_refused(self):
        old = keys.launch_key()
        private, offer = keys.new_offer("hybrid")
        answer, _, _ = keys.make_answer("hybrid", old, 2, offer)
        with self.assertRaises(keys.BadAnswer):
            keys.take_answer("hybrid", old, 2, private, offer, answer[:-1])
        with self.assertRaises(keys.BadAnswer):                 # an X25519 key that gives the all-zero secret
            keys.take_answer("hybrid", old, 2, private, offer, bytes(32) + answer[32:])

    def test_a_stolen_current_key_is_enough_against_the_hybrid_design_but_not_against_the_signed_one(self):
        """The attacker has the key in use and can send. The limit of the hybrid design, and what the signature adds."""
        old = keys.launch_key()
        private, offer = keys.new_offer("hybrid")
        answer, theirs, _ = keys.make_answer("hybrid", old, 2, offer)                   # made by the attacker
        self.assertEqual(keys.take_answer("hybrid", old, 2, private, offer, answer)[0], theirs)
        signer, public = keys.signing_pair()
        attacker, _ = keys.signing_pair()
        private, offer = keys.new_offer("signed")
        answer, _, _ = keys.make_answer("signed", old, 2, offer, attacker)
        with self.assertRaises(keys.BadAnswer):
            keys.take_answer("signed", old, 2, private, offer, answer, public)
        good, ours, _ = keys.make_answer("signed", old, 2, offer, signer)
        self.assertEqual(keys.take_answer("signed", old, 2, private, offer, good, public)[0], ours)


class SavedState(unittest.TestCase):
    old, new = {"key": "a" * 64, "n": 1}, {"key": "b" * 64, "n": 2}

    def test_a_power_cut_at_every_byte_of_a_write_leaves_the_state_before_it(self):
        size = len(store._seal(1, store.dumps(self.new)))
        for cut in range(size):
            s = store.TwoSlots(self.old)
            s.save(self.new, cut=cut)
            self.assertEqual(s.load(), self.old)
            s.save(self.new)                                    # and the next write works
            self.assertEqual(s.load(), self.new)

    def test_a_deleted_key_is_in_neither_slot(self):
        s = store.TwoSlots(self.old)
        s.save(self.new)
        self.assertIn(b"a" * 64, b"".join(s.slots))             # an ordinary save leaves it in the older slot
        s.save(self.new, wipe=True)
        self.assertNotIn(b"a" * 64, b"".join(s.slots))

    def test_the_same_on_disk(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            store.FileSlots(d, self.old).save(self.new)
            again = store.FileSlots(d)
            self.assertEqual(again.load(), self.new)
            again.save(self.old, cut=30)
            self.assertEqual(store.FileSlots(d).load(), self.new)
