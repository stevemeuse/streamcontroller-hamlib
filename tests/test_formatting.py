"""Tests for formatting.py."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import formatting as f  # noqa: E402


class FormatTests(unittest.TestCase):
    def test_format_mhz(self):
        self.assertEqual(f.format_mhz(14074000), "14.074.00")
        self.assertEqual(f.format_mhz(50313000), "50.313.00")
        self.assertEqual(f.format_mhz(7030550), "7.030.55")
        self.assertEqual(f.format_mhz(475000), "0.475.00")
        self.assertEqual(f.format_mhz(144174004), "144.174.00")
        self.assertEqual(f.format_mhz(None), "—")

    def test_format_preset(self):
        self.assertEqual(f.format_preset(14074000), "14.074")
        self.assertEqual(f.format_preset(50313500), "50.3135")
        self.assertEqual(f.format_preset(7000000), "7.000")


class ParseTests(unittest.TestCase):
    def test_parse_khz(self):
        self.assertEqual(f.parse_khz("14074"), 14074000)
        self.assertEqual(f.parse_khz("14074.5"), 14074500)
        self.assertEqual(f.parse_khz(" 14,074.000 kHz "), 14074000)
        self.assertEqual(f.parse_khz("50313"), 50313000)

    def test_parse_khz_rejects(self):
        for bad in ["", "abc", "0", "-7000", "1e12"]:
            self.assertIsNone(f.parse_khz(bad), bad)

    def test_parse_passband(self):
        self.assertEqual(f.parse_passband("3000"), 3000)
        self.assertEqual(f.parse_passband(""), 0)
        self.assertEqual(f.parse_passband("wide"), 0)
        self.assertEqual(f.parse_passband("-5"), 0)

    def test_near(self):
        self.assertTrue(f.near(14074000, 14074400))
        self.assertFalse(f.near(14074000, 14080000))
        self.assertFalse(f.near(None, 14074000))


if __name__ == "__main__":
    unittest.main()
