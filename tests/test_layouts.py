#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/test_layouts.py: Regression tests for flick data completeness across all layouts/modes,
physical 10-key grid coordinate alignment, and default EVIOCGRAB policy.
"""

import unittest
from unittest.mock import patch

from flktux.layouts import (
    KANA_FLICKS,
    NUMBER_FLICKS,
    TOGGLE_CYCLES,
    get_layout,
)
from flktux.numpad_listener import (
    EVDEV_CODE_MAP,
    NUMPAD_GRID_MAP,
    NumpadListener,
    default_exclusive_grab_for_category,
)

ALL_LAYOUTS = ("Google", "Galaxy", "iPhone", "ガラケー", "10キー", "プッシュボタン")
ALL_MODES = ("kana", "katakana", "alpha", "number", "nav")


class TestLayoutsCompleteness(unittest.TestCase):
    def test_no_flick_cell_has_none_flick_data_across_all_layouts_and_modes(self):
        for layout_name in ALL_LAYOUTS:
            for mode in ALL_MODES:
                matrix = get_layout(layout_name, mode)
                self.assertTrue(len(matrix) > 0, f"Empty matrix for {layout_name}/{mode}")
                for r, row in enumerate(matrix):
                    for c, cell in enumerate(row):
                        if cell.get("type") == "flick":
                            fd = cell.get("flick_data")
                            self.assertIsInstance(
                                fd,
                                dict,
                                f"flick_data missing/invalid at {layout_name}/{mode} ({r},{c}) key={cell.get('key')!r}",
                            )
                            self.assertTrue(
                                fd.get("center"),
                                f"flick_data['center'] empty at {layout_name}/{mode} ({r},{c}) key={cell.get('key')!r}",
                            )

    def test_kana_ya_row_flick_and_toggle(self):
        expected = {"center": "や", "left": "（", "up": "ゆ", "right": "）", "down": "よ"}
        self.assertEqual(KANA_FLICKS["や"], expected)
        self.assertEqual(TOGGLE_CYCLES["や"], ["や", "ゆ", "よ", "（", "）"])

        mat = get_layout("10キー", "kana")
        ya_cell = mat[3][1]
        self.assertEqual(ya_cell["key"], "や")
        self.assertEqual(ya_cell["flick_data"], expected)

    def test_number_mode_dot_flick_data_unified_across_layouts(self):
        expected_dot = {"center": ".", "left": ",", "up": ":", "right": ";", "down": "."}
        self.assertEqual(NUMBER_FLICKS["."], expected_dot)

        for layout_name in ("Google", "Galaxy", "iPhone", "ガラケー", "10キー"):
            mat = get_layout(layout_name, "number")
            dot_cells = [
                cell
                for row in mat
                for cell in row
                if cell.get("type") == "flick" and cell.get("key") == "."
            ]
            self.assertEqual(len(dot_cells), 1, f"Expected 1 '.' cell in {layout_name}/number")
            self.assertEqual(dot_cells[0]["flick_data"], expected_dot)


class TestNumpadGridAlignment(unittest.TestCase):
    def test_physical_numpad_keys_match_10key_screen_grid(self):
        for mode in ("kana", "katakana", "alpha", "number"):
            mat = get_layout("10キー", mode)

            # Row 0: NumLock -> mode, / -> slash, * -> asterisk, BS/Del -> backspace
            self.assertEqual(NUMPAD_GRID_MAP["Num_Lock"], (0, 0))
            self.assertEqual(EVDEV_CODE_MAP[69], (0, 0))
            self.assertEqual(mat[0][0]["action"], "mode")

            self.assertEqual(NUMPAD_GRID_MAP["KP_Divide"], (0, 1))
            self.assertEqual(EVDEV_CODE_MAP[98], (0, 1))
            self.assertEqual(mat[0][1]["action"], "slash")
            self.assertEqual(mat[0][1]["num"], "/")

            self.assertEqual(NUMPAD_GRID_MAP["KP_Multiply"], (0, 2))
            self.assertEqual(EVDEV_CODE_MAP[55], (0, 2))
            self.assertEqual(mat[0][2]["action"], "asterisk")
            self.assertEqual(mat[0][2]["num"], "*")

            self.assertEqual(NUMPAD_GRID_MAP["KP_Delete"], (0, 3))
            self.assertEqual(EVDEV_CODE_MAP[14], (0, 3))
            self.assertEqual(EVDEV_CODE_MAP[111], (0, 3))
            self.assertEqual(mat[0][3]["action"], "backspace")

            # Arithmetic operators - and +
            self.assertEqual(NUMPAD_GRID_MAP["KP_Subtract"], (1, 3))
            self.assertEqual(EVDEV_CODE_MAP[74], (1, 3))
            self.assertEqual(mat[1][3]["action"], "minus")

            self.assertEqual(NUMPAD_GRID_MAP["KP_Add"], (2, 3))
            self.assertEqual(EVDEV_CODE_MAP[78], (2, 3))
            self.assertEqual(mat[2][3]["action"], "plus")
            self.assertEqual(mat[2][3]["num"], "+")

            # Digits 0..9 match their num label on screen
            digit_pairs = [
                ("KP_7", 71, "7"), ("KP_8", 72, "8"), ("KP_9", 73, "9"),
                ("KP_4", 75, "4"), ("KP_5", 76, "5"), ("KP_6", 77, "6"),
                ("KP_1", 79, "1"), ("KP_2", 80, "2"), ("KP_3", 81, "3"),
                ("KP_0", 82, "0"),
            ]
            for sym, evcode, expected_num in digit_pairs:
                r, c = NUMPAD_GRID_MAP[sym]
                self.assertEqual(EVDEV_CODE_MAP[evcode], (r, c))
                self.assertEqual(mat[r][c]["num"], expected_num)

            # Decimal '.' hits (4, 2) -> num == "." (never dakuten / 00 at (4, 1))
            self.assertEqual(NUMPAD_GRID_MAP["KP_Decimal"], (4, 2))
            self.assertEqual(EVDEV_CODE_MAP[83], (4, 2))
            self.assertEqual(mat[4][2]["num"], ".")
            self.assertEqual(mat[4][2]["type"], "flick")

            # Enter hits (4, 3)
            self.assertEqual(NUMPAD_GRID_MAP["KP_Enter"], (4, 3))
            self.assertEqual(EVDEV_CODE_MAP[96], (4, 3))
            self.assertEqual(EVDEV_CODE_MAP[28], (4, 3))


class TestExclusiveGrabDefaults(unittest.TestCase):
    def test_category_default_helper(self):
        self.assertTrue(default_exclusive_grab_for_category("external_numpad"))
        self.assertTrue(default_exclusive_grab_for_category("diy_keypad"))
        self.assertFalse(default_exclusive_grab_for_category("standard_keyboard"))
        self.assertFalse(default_exclusive_grab_for_category(None))

    @patch("flktux.numpad_listener.scan_devices")
    def test_listener_defaults_on_for_external_numpad_and_off_for_standard_keyboard(self, mock_scan):
        mock_scan.return_value = [
            {
                "name": "USB HID Numpad",
                "path": "/dev/input/event7",
                "real_path": "/dev/input/event7",
                "category": "external_numpad",
                "readable": True,
            },
            {
                "name": "Arduino Pro Micro",
                "path": "/dev/input/event8",
                "real_path": "/dev/input/event8",
                "category": "diy_keypad",
                "readable": True,
            },
            {
                "name": "AT Translated Set 2 keyboard",
                "path": "/dev/input/event0",
                "real_path": "/dev/input/event0",
                "category": "standard_keyboard",
                "readable": True,
            },
        ]

        # Default (exclusive_grab=None): ON for dedicated numpad/DIY, OFF for standard keyboard
        l_auto = NumpadListener(callback=lambda r, c: None)
        self.assertTrue(l_auto._resolve_effective_exclusive_grab("/dev/input/event7"))
        self.assertTrue(l_auto._resolve_effective_exclusive_grab("/dev/input/event8"))
        self.assertFalse(l_auto._resolve_effective_exclusive_grab("/dev/input/event0"))

        # Explicit user override False must turn grab OFF even on external_numpad
        l_off = NumpadListener(callback=lambda r, c: None, exclusive_grab=False)
        self.assertFalse(l_off._resolve_effective_exclusive_grab("/dev/input/event7"))

        # Explicit user override True must turn grab ON even on standard_keyboard
        l_on = NumpadListener(callback=lambda r, c: None, exclusive_grab=True)
        self.assertTrue(l_on._resolve_effective_exclusive_grab("/dev/input/event0"))


if __name__ == "__main__":
    unittest.main()
