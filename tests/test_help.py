#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/test_help.py: Unit tests for GTK-free help_content module and CLI help subcommand.
"""

import os
import subprocess
import unittest
from xml.etree import ElementTree as ET

from flktux.help_content import (
    FIRST_RUN_HINT,
    HELP_SECTIONS,
    get_context_hint,
    render_help_text,
    render_section_pango,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLKTUX_BIN = os.path.join(REPO_ROOT, "bin", "flktux")


from flktux.layouts import (
    LAYOUT_MENU_OPTIONS,
    PHYSICAL_NUMPAD_LAYOUTS,
    get_layout,
)


class TestHelpContent(unittest.TestCase):
    def test_layout_menu_order_labels_and_external_numpad_split(self):
        self.assertEqual(
            LAYOUT_MENU_OPTIONS,
            [
                ("Google", "Google"),
                ("iPhone", "iPhone"),
                ("Galaxy", "GALAXY"),
                ("10キー", "10キー"),
                ("プッシュボタン", "プッシュ"),
                ("ガラケー", "ガラケー"),
                ("外付け10キー", "外付け10キー"),
            ],
        )
        self.assertIn("外付け10キー", PHYSICAL_NUMPAD_LAYOUTS)
        self.assertIn("プッシュボタン", PHYSICAL_NUMPAD_LAYOUTS)
        self.assertNotIn("10キー", PHYSICAL_NUMPAD_LAYOUTS)

        for mode in ("kana", "katakana", "alpha", "number", "nav"):
            self.assertEqual(get_layout("外付け10キー", mode), get_layout("10キー", mode))

    def test_context_hints_follow_layout_and_mode(self):
        self.assertIn("ああ", get_context_hint("Google", "kana"))
        self.assertIn("あ→い→う", get_context_hint("ガラケー", "kana"))
        self.assertIn("通常テンキー", get_context_hint("10キー", "kana"))
        self.assertIn("物理テンキー連打", get_context_hint("外付け10キー", "kana"))
        self.assertIn("Tab", get_context_hint("10キー", "number"))
        self.assertIn("Tab", get_context_hint("外付け10キー", "number"))
        self.assertIn("Enter", get_context_hint("Google", "number"))
        self.assertIn("矢印キー", get_context_hint("10キー", "nav"))
        self.assertIn("Shift+Tab", get_context_hint("Google", "nav"))
        self.assertIn("aa", get_context_hint("Google", "alpha"))

    def test_first_run_hint_contains_key_onboarding_info(self):
        self.assertIn("はじめまして、FlickTuxです", FIRST_RUN_HINT)
        self.assertIn("F12", FIRST_RUN_HINT)
        self.assertIn("?", FIRST_RUN_HINT)

    def test_render_help_text_includes_updated_specs_and_troubleshooting(self):
        text = render_help_text()
        self.assertIn("中心文字の連続入力", text)
        self.assertIn("ガラケー", text)
        self.assertIn("flktux diag", text)
        self.assertIn("xclip", text)
        self.assertIn("xdotool", text)
        self.assertIn("ログアウト→再ログイン", text)
        self.assertIn("フルキーボード", text)
        # Plain text CLI output must not leak raw Pango XML tags
        self.assertNotIn("<b>", text)
        self.assertNotIn("<span", text)

    def test_render_section_pango_produces_valid_xml_markup(self):
        for section in HELP_SECTIONS:
            markup = render_section_pango(section)
            # Wrapping in a root tag verifies well-formed XML / Pango markup
            ET.fromstring(f"<markup>{markup}</markup>")


class TestHelpCli(unittest.TestCase):
    def test_flktux_help_outputs_full_guide(self):
        res = subprocess.run(
            [FLKTUX_BIN, "help"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("FlickTux 操作ヘルプ", res.stdout)
        self.assertIn("flktux diag", res.stdout)
        self.assertIn("xclip", res.stdout)

    def test_flktux_dash_help_lists_help_diag_and_devices(self):
        res = subprocess.run(
            [FLKTUX_BIN, "--help"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("help", res.stdout)
        self.assertIn("diag", res.stdout)
        self.assertIn("devices", res.stdout)


if __name__ == "__main__":
    unittest.main()
