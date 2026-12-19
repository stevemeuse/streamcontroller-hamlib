"""Tests for formatting.py."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import formatting as f  # noqa: E402


class FormatTests(unittest.TestCase):
    def test_format_khz(self):
        self.assertEqual(f.format_khz(14074000), "14.074")
        self.assertEqual(f.format_khz(50313000), "50.313")
        self.assertEqual(f.format_khz(14074999), "14.074")  # truncated, like the radio
        self.assertEqual(f.format_khz(7030550), "7.030")
        self.assertEqual(f.format_khz(475000), "0.475")
        self.assertEqual(f.format_khz(144174004), "144.174")
        self.assertEqual(f.format_khz(1296100000), "1296.100")
        self.assertEqual(f.format_khz(None), "—")

    def test_fit_font_size(self):
        def measure(text, size):  # 0.6 em per character, like a sans-serif face
            return len(text) * size * 0.6
        self.assertEqual(f.fit_font_size("14.074", 18, 8, 72, measure), 18)
        self.assertEqual(f.fit_font_size("1296.100", 18, 8, 72, measure), 15)
        self.assertEqual(f.fit_font_size("x" * 40, 18, 8, 72, measure), 8)
        self.assertEqual(f.fit_font_size("", 18, 8, 72, measure), 18)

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


class SettingsParseTests(unittest.TestCase):
    def test_host(self):
        self.assertEqual(f.parse_host(" localhost "), "localhost")
        self.assertEqual(f.parse_host("192.168.1.20"), "192.168.1.20")
        for bad in ["", "   ", "my host"]:
            self.assertIsNone(f.parse_host(bad), bad)

    def test_port(self):
        self.assertEqual(f.parse_port("4532"), 4532)
        self.assertEqual(f.parse_port(" 4532 "), 4532)
        self.assertEqual(f.parse_port(4532), 4532)
        # Half-typed or out of range: not saved.
        for bad in ["", "45x", "0", "65536", "-1", "4532.5"]:
            self.assertIsNone(f.parse_port(bad), bad)

    def test_poll_interval(self):
        self.assertEqual(f.parse_poll_interval("1"), 1.0)
        self.assertEqual(f.parse_poll_interval("0.5"), 0.5)
        for bad in ["", "fast", "0", "0.1", "61"]:
            self.assertIsNone(f.parse_poll_interval(bad), bad)


if __name__ == "__main__":
    unittest.main()
