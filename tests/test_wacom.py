#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/test_wacom.py: Unit tests for dynamic Wacom Area calculation,
pressure curve parsing, and xsetwacom command invocation.
"""

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flktux.wacom import (
    WacomManager,
    apply_wacom_area,
    compute_aspect_area,
    parse_area,
    parse_pressure_curve,
)
from flktux.tablet import TabletManager


class TestWacomMath(unittest.TestCase):
    def test_parse_area_valid(self):
        self.assertEqual(parse_area("0 0 14720 9200\n"), (0, 0, 14720, 9200))
        self.assertEqual(parse_area("100 200 21600 13500"), (100, 200, 21600, 13500))

    def test_parse_area_invalid(self):
        for bad in ["", "0 0 100", "0 0 a b", "100 100 100 200", "0 0 -10 100"]:
            self.assertIsNone(parse_area(bad))

    def test_parse_pressure_curve(self):
        self.assertEqual(parse_pressure_curve("5 20 80 100"), ["5", "20", "80", "100"])
        self.assertEqual(parse_pressure_curve([0, 40, 60, 100]), ["0", "40", "60", "100"])
        # Malformed or out-of-range falls back safely to linear curve
        self.assertEqual(parse_pressure_curve("bad input"), ["0", "0", "100", "100"])
        self.assertEqual(parse_pressure_curve("0 0 100 150"), ["0", "0", "100", "100"])
        self.assertEqual(parse_pressure_curve("-5 0 100 100"), ["0", "0", "100", "100"])

    def test_compute_aspect_area_bamboo_cth470(self):
        # Wacom Bamboo CTH-470 native 16:10 -> 16:9 matches legacy 14720 x 8280
        self.assertEqual(compute_aspect_area((0, 0, 14720, 9200)), (0, 0, 14720, 8280))

    def test_compute_aspect_area_intuos_m(self):
        # Wacom Intuos M native 21600 x 13500 (16:10) -> 21600 x 12150 (16:9)
        self.assertEqual(compute_aspect_area((0, 0, 21600, 13500)), (0, 0, 21600, 12150))

    def test_compute_aspect_area_intuos_pro_m(self):
        # Wacom Intuos Pro M native 44800 x 29600 (~3:2) -> 44800 x 25200 (16:9)
        self.assertEqual(compute_aspect_area((0, 0, 44800, 29600)), (0, 0, 44800, 25200))

    def test_compute_aspect_area_ultrawide_crops_width(self):
        # Tablet wider than 16:9 -> keep full height and crop width
        self.assertEqual(compute_aspect_area((0, 0, 25600, 10800)), (0, 0, 19200, 10800))

    def test_compute_aspect_area_exact_and_nonzero_origin(self):
        self.assertEqual(compute_aspect_area((0, 0, 19200, 10800)), (0, 0, 19200, 10800))
        self.assertEqual(compute_aspect_area((100, 200, 14820, 9400)), (100, 200, 14820, 8480))


class TestWacomCommands(unittest.TestCase):
    @patch("flktux.wacom.subprocess.check_output")
    @patch("flktux.wacom.subprocess.run")
    def test_wacom_manager_splits_pressure_curve_and_uses_dynamic_area(self, mock_run, mock_out):
        def fake_check_output(cmd, **kwargs):
            if cmd == ["xsetwacom", "--list", "devices"]:
                return (
                    "Wacom Intuos M Pen stylus\tid: 10\ttype: STYLUS\n"
                    "Wacom Intuos M Pen eraser\tid: 11\ttype: ERASER\n"
                )
            if cmd == ["xsetwacom", "get", "Wacom Intuos M Pen stylus", "Area"]:
                return "0 0 21600 13500\n"
            if cmd == ["xsetwacom", "get", "Wacom Intuos M Pen eraser", "Area"]:
                return "0 0 21600 13500\n"
            raise AssertionError(f"Unexpected check_output: {cmd}")

        mock_out.side_effect = fake_check_output

        mgr = WacomManager()
        mgr.apply_settings({
            "pressure_curve": "5 20 80 100",
            "raw_sample": 6,
            "suppress": 2,
            "threshold": 12,
            "aspect_ratio_16_9": True,
        })

        calls = [c.args[0] for c in mock_run.call_args_list]
        self.assertIn(
            ["xsetwacom", "set", "Wacom Intuos M Pen stylus", "PressureCurve", "5", "20", "80", "100"],
            calls,
        )
        self.assertIn(
            ["xsetwacom", "set", "Wacom Intuos M Pen stylus", "Area", "0", "0", "21600", "12150"],
            calls,
        )
        self.assertIn(
            ["xsetwacom", "set", "Wacom Intuos M Pen eraser", "Area", "0", "0", "21600", "12150"],
            calls,
        )

    @patch("flktux.wacom.subprocess.check_output", side_effect=OSError("no xsetwacom"))
    @patch("flktux.wacom.subprocess.run")
    def test_apply_wacom_area_graceful_fallback_on_error(self, mock_run, _mock_out):
        self.assertFalse(apply_wacom_area("Unknown Device", True))
        # ResetArea was attempted, and no bogus hardcoded Area was forced
        calls = [c.args[0] for c in mock_run.call_args_list]
        self.assertEqual(calls, [["xsetwacom", "set", "Unknown Device", "ResetArea"]])

    @patch("flktux.tablet.TabletManager.save_settings")
    @patch("subprocess.check_output")
    @patch("subprocess.run")
    def test_tablet_manager_applies_wacom_area_and_suppress(
        self, mock_run, mock_out, _mock_save
    ):
        mock_out.return_value = "0 0 15200 9500\n"  # Intuos S (16:10 -> 15200 x 8550)

        mgr = TabletManager.__new__(TabletManager)
        mgr.device_name = "Wacom Intuos S Pen stylus"
        mgr.stylus_name = "Wacom Intuos S Pen stylus"
        mgr.eraser_name = None
        mgr.touch_name = None
        mgr.vendor = "wacom"
        mgr.is_wacom = True
        mgr.is_weylus = False

        ok = mgr.apply_settings({
            "pressure_curve": "0 40 60 100",
            "raw_sample": 4,
            "suppress": 3,
            "threshold": 10,
            "aspect_ratio_16_9": True,
        })
        self.assertTrue(ok)

        calls = [c.args[0] for c in mock_run.call_args_list]
        self.assertIn(
            ["xsetwacom", "set", "Wacom Intuos S Pen stylus", "Suppress", "3"],
            calls,
        )
        self.assertIn(
            ["xsetwacom", "set", "Wacom Intuos S Pen stylus", "PressureCurve", "0", "40", "60", "100"],
            calls,
        )
        self.assertIn(
            ["xsetwacom", "set", "Wacom Intuos S Pen stylus", "Area", "0", "0", "15200", "8550"],
            calls,
        )


class TestUnifiedSettings(unittest.TestCase):
    def test_profiles_and_settings_file_are_shared(self):
        import flktux.tablet as tablet_mod
        import flktux.wacom as wacom_mod

        self.assertIs(tablet_mod.PROFILES, wacom_mod.PROFILES)
        self.assertIs(tablet_mod.PRESSURE_CURVES, wacom_mod.PRESSURE_CURVES)
        self.assertEqual(tablet_mod.SETTINGS_FILE, wacom_mod.SETTINGS_FILE)

    def test_load_falls_back_to_legacy_wacom_settings(self):
        import json
        import tempfile
        from flktux.wacom import load_tablet_settings, save_tablet_settings

        with tempfile.TemporaryDirectory() as tmpdir:
            primary = os.path.join(tmpdir, "tablet_settings.json")
            legacy = os.path.join(tmpdir, "wacom_settings.json")
            with open(legacy, "w", encoding="utf-8") as f:
                json.dump({"raw_sample": 7, "aspect_ratio_16_9": True}, f)

            # Reads legacy when primary does not exist yet
            loaded = load_tablet_settings(settings_file=primary, legacy_file=legacy)
            self.assertEqual(loaded["raw_sample"], 7)

            # Primary takes precedence once saved
            save_tablet_settings({"raw_sample": 3}, settings_file=primary)
            loaded2 = load_tablet_settings(settings_file=primary, legacy_file=legacy)
            self.assertEqual(loaded2["raw_sample"], 3)


if __name__ == "__main__":
    unittest.main()
