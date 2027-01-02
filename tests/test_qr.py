"""scripts/qr.py. The digests are of pictures that another reader (zxing) confirmed on 2 January 2027."""
from hashlib import sha256
from pathlib import Path
import runpy
import unittest

QR = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/qr.py"))


class Qr(unittest.TestCase):
    def test_pictures_that_were_read_by_other_programs(self):
        for length, size, digest in DIGESTS:
            rows = QR["squares"](("dincharya://connect?" + "0123456789aB-_" * 20)[:length])
            with self.subTest(length=length):
                self.assertEqual(len(rows), size)
                self.assertEqual(sha256("".join("01"[dark] for row in rows for dark in row).encode()).hexdigest()[:16], digest)

    def test_the_terminal_picture_has_a_white_edge_and_an_end(self):
        made = QR["lines"]("x" * 120)
        self.assertEqual({len(line) for line in made}, {len(made[0])})
        self.assertEqual(made[0].strip("\x1b[0m37;1 "), "")
        with self.assertRaises(ValueError):
            QR["squares"]("x" * 272)


DIGESTS = ((106, 37, '242bbc3374f8da54'),
           (134, 41, 'ce63db131c82f7d3'),
           (154, 45, 'a5e996e0f09b6f0c'),
           (192, 49, '8d080e9f012b5a99'),
           (230, 53, '05e75a94917eacd9'),
           (271, 57, 'b3f5af62916ebc5d'))
if __name__ == "__main__":
    unittest.main()
