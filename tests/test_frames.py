import struct, unittest
from common import fr, keys


class Frames(unittest.TestCase):
    key = bytes(range(32))

    def test_telecommand_header_is_the_one_in_232_0_B_4(self):
        f = fr.tc_seal(self.key, 7, 9, b"hello")
        bits = "".join(f"{b:08b}" for b in f[:5])
        self.assertEqual(bits[:6], "001000")                    # version 00, bypass 1, control 0, spare 00: type BD
        self.assertEqual(int(bits[6:16], 2), fr.SCID)
        self.assertEqual(int(bits[16:22], 2), fr.TC_VC)
        self.assertEqual(int(bits[22:32], 2), len(f) - 1)       # the length field counts one less
        self.assertEqual(bits[32:], "0" * 8)                    # frame sequence number, all zeros in type BD
        self.assertEqual(f[5] >> 6, 3)                          # segment header: not segmented
        self.assertEqual(struct.unpack(">HI", f[6:12]), (7, 9))
        self.assertEqual(len(f), 5 + fr.TC_OVERHEAD)

    def test_telemetry_header_is_the_one_in_132_0_B_3(self):
        f = fr.tm_seal(self.key, 7, 300, b"hello")
        bits = "".join(f"{b:08b}" for b in f[:6])
        self.assertEqual((bits[:2], int(bits[2:12], 2), int(bits[12:15], 2), bits[15]), ("00", fr.SCID, fr.TM_VC, "0"))
        self.assertEqual((f[2], f[3], len(f)), (300 & 255, 300 & 255, fr.TM_LEN))

    def test_no_telecommand_frame_is_longer_than_1024_bytes(self):
        self.assertEqual(len(fr.tc_seal(self.key, 1, 1, bytes(1024 - fr.TC_OVERHEAD))), 1024)
        with self.assertRaises(ValueError):
            fr.tc_seal(self.key, 1, 1, bytes(1025 - fr.TC_OVERHEAD))

    def test_known_answers_for_the_checksum_and_the_tag(self):
        self.assertEqual(fr.crc(b"123456789"), bytes.fromhex("29b1"))
        key = bytes.fromhex("603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4")     # NIST SP 800-38B, AES-256
        self.assertEqual(fr.tag(key, b"").hex(), "028962f61b7bf89efc6b551f4667d983")
        self.assertEqual(fr.tag(key, bytes.fromhex("6bc1bee22e409f96e93d7e117393172a")).hex(), "28a7023f452e8f82bd4bf28d8c37c35c")

    def test_round_trip_and_wrong_key(self):
        for seal, open_ in ((fr.tc_seal, fr.tc_open), (fr.tm_seal, fr.tm_open)):
            f = seal(self.key, 3, 77, b"abc")
            index, number, data = open_(f, {3: self.key})
            self.assertEqual((index, number, data.rstrip(b"\0")), (3, 77, b"abc"))
            for held in ({}, {4: self.key}, {3: bytes(32)}):
                with self.assertRaises(fr.Refused):
                    open_(f, held)

    def test_every_single_changed_bit_is_refused_even_with_a_corrected_checksum(self):
        for seal, open_ in ((fr.tc_seal, fr.tc_open), (fr.tm_seal, fr.tm_open)):
            f = seal(self.key, 3, 77, b"abc")
            for bit in range(8 * len(f)):
                g = bytearray(f)
                g[bit // 8] ^= 128 >> bit % 8
                with self.assertRaises(fr.Refused):
                    open_(bytes(g), {3: self.key})
                if bit < 8 * (len(f) - 2):
                    with self.assertRaises(fr.Refused):
                        open_(bytes(g[:-2]) + fr.crc(bytes(g[:-2])), {3: self.key})
