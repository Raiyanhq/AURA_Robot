"""The printed check-in codes must be a format the robot can read."""
import struct
import unittest
from pathlib import Path

CODES = Path(__file__).resolve().parents[1] / "docs" / "codes"
SCALE, BORDER = 24, 4       # as in scripts/make_codes.py


class CheckInCodes(unittest.TestCase):
    def test_no_micro_qr_codes(self):
        """OpenCV cannot read Micro QR (17 modules or fewer); a standard code has at least 21."""
        images = list(CODES.glob("*.png"))
        self.assertTrue(images)
        for image in images:
            width = struct.unpack(">I", image.read_bytes()[16:20])[0]
            self.assertGreaterEqual(width // SCALE - 2 * BORDER, 21, image.name)


if __name__ == "__main__":
    unittest.main()
