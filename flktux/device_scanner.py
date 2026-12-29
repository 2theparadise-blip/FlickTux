#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
flktux.device_scanner: Discovers pen tablets (Wacom, XP-Pen, Huion, Gaomon, Weylus)
and DIY / Arduino 10-key devices (RP2040, Teensy, QMK, Arduino Pro Micro).
Provides live event sniffer for testing keypad presses.
"""

import os
import re
import glob
import grp
import json
import pwd
import struct
import threading
from typing import List, Dict, Any, Optional, Callable, Set

DIY_VENDORS = {
    0x2341: "Arduino SA",
    0x1b4f: "SparkFun",
    0x239a: "Adafruit",
    0x2e8a: "Raspberry Pi (Pico/RP2040)",
    0x16c0: "PJRC (Teensy)",
    0x303a: "Espressif (ESP32)",
    0xfeed: "QMK Firmware",
    0x4653: "QMK / VIA Keypad",
}

TABLET_VENDORS = {
    0x056a: "Wacom",
    0x28bd: "XP-Pen",
    0x256c: "Huion",
    0x5543: "UC-Logic / Gaomon",
    0x0b57: "Hanvon",
    0x2e2c: "Xencelabs",
}

# Linux evdev keycodes for capability-based numpad / keyboard classification
EV_KEY_BIT = 1
NUMPAD_DIGIT_CODES = {71, 72, 73, 75, 76, 77, 79, 80, 81, 82}  # KEY_KP7..KEY_KP0
ALPHA_SAMPLE_CODES = {16, 17, 18, 19, 30, 31, 32, 33, 44, 45}  # Q,W,E,R, A,S,D,F, Z,X


def parse_capability_bitmap(hex_str: str, word_bits: Optional[int] = None) -> Set[int]:
    """
    Linux sysfs `/sys/class/input/eventN/device/capabilities/*` の16進ビットマップ文字列を
    有効ビット番号（イベントコード）の集合へデコードする。
    """
    bits = word_bits or (struct.calcsize("L") * 8)
    result: Set[int] = set()
    tokens = [t for t in hex_str.strip().split() if t]
    # sysfs は最上位ワードから最下位ワードの順に出力される
    for word_idx, token in enumerate(reversed(tokens)):
        try:
            val = int(token, 16)
        except ValueError:
            continue
        base = word_idx * bits
        bit_pos = 0
        while val:
            if val & 1:
                result.add(base + bit_pos)
            val >>= 1
            bit_pos += 1
    return result


def _read_sysfs_capabilities(sys_device_dir: str, cap_name: str) -> Set[int]:
    cap_file = os.path.join(sys_device_dir, "capabilities", cap_name)
    if not os.path.exists(cap_file):
        return set()
    try:
        with open(cap_file, "r", encoding="utf-8", errors="ignore") as f:
            return parse_capability_bitmap(f.read())
    except Exception:
        return set()


def scan_devices() -> List[Dict[str, Any]]:
    """システムに接続されている液タブ・ペンタブ、外付け10キー、自作10キー、キーボードを網羅走査"""
    devices = []
    visited_events = set()

    # 1. /dev/input/by-id から優先的にスキャン (永続的シンボリックリンク)
    by_id_pattern = "/dev/input/by-id/*"
    for link_path in sorted(glob.glob(by_id_pattern)):
        try:
            real_path = os.path.realpath(link_path)
            if not os.path.basename(real_path).startswith("event"):
                continue
            visited_events.add(real_path)
            info = _inspect_device_path(link_path, real_path)
            if info:
                devices.append(info)
        except Exception:
            pass

    # 2. 残りの /dev/input/event* をスキャン (Bluetooth テンキーや by-id 非生成 USB 機器を含む)
    for event_path in sorted(glob.glob("/dev/input/event*")):
        if event_path not in visited_events:
            try:
                info = _inspect_device_path(event_path, event_path)
                if info:
                    devices.append(info)
            except Exception:
                pass

    # 推奨度とカテゴリ優先度でソート
    category_order = {
        "external_numpad": 0,
        "diy_keypad": 1,
        "tablet_stylus": 2,
        "tablet_touch": 3,
        "standard_keyboard": 4,
    }
    devices.sort(
        key=lambda d: (
            not d.get("is_recommended", False),
            category_order.get(d.get("category", ""), 9),
            d.get("name", ""),
        )
    )
    return devices


def _inspect_device_path(display_path: str, real_path: str) -> Optional[Dict[str, Any]]:
    event_name = os.path.basename(real_path)
    sys_device_dir = f"/sys/class/input/{event_name}/device"

    if not os.path.exists(sys_device_dir):
        return None

    name = "Unknown Device"
    name_file = os.path.join(sys_device_dir, "name")
    if os.path.exists(name_file):
        try:
            with open(name_file, "r", encoding="utf-8", errors="ignore") as f:
                name = f.read().strip()
        except Exception:
            pass

    # Ignore FlickTux's own virtual keyboard to prevent feedback loops
    if "flicktux virtual keyboard" in name.lower():
        return None

    vid, pid = 0, 0
    id_file = os.path.join(sys_device_dir, "id/vendor")
    if os.path.exists(id_file):
        try:
            with open(id_file, "r") as f:
                vid = int(f.read().strip(), 16)
        except Exception:
            pass

    pid_file = os.path.join(sys_device_dir, "id/product")
    if os.path.exists(pid_file):
        try:
            with open(pid_file, "r") as f:
                pid = int(f.read().strip(), 16)
        except Exception:
            pass

    ev_caps = _read_sysfs_capabilities(sys_device_dir, "ev")
    key_caps = _read_sysfs_capabilities(sys_device_dir, "key") if (EV_KEY_BIT in ev_caps) else set()
    has_numpad_keys = len(NUMPAD_DIGIT_CODES & key_caps) >= 8
    has_alpha_keys = len(ALPHA_SAMPLE_CODES & key_caps) >= 8
    readable = os.access(real_path, os.R_OK)

    name_lower = name.lower()

    # Weylus Detection
    if "weylus stylus" in name_lower:
        return {
            "path": display_path,
            "real_path": real_path,
            "name": name,
            "vendor_id": vid,
            "product_id": pid,
            "category": "tablet_stylus",
            "is_recommended": True,
            "readable": readable,
            "has_numpad_keys": False,
            "description": "Weylus iPad / iPad mini 仮想スタイラス (Apple Pencil)",
        }
    if "weylus touch" in name_lower:
        return {
            "path": display_path,
            "real_path": real_path,
            "name": name,
            "vendor_id": vid,
            "product_id": pid,
            "category": "tablet_touch",
            "is_recommended": True,
            "readable": readable,
            "has_numpad_keys": False,
            "description": "Weylus iPad / iPad mini 仮想マルチタッチ",
        }

    # Tablet detection
    is_tablet_vendor = vid in TABLET_VENDORS or any(t in name_lower for t in [
        "wacom", "xp-pen", "huion", "gaomon", "xencelabs", "ugee", "ug-tablet", "veikk", "parblo", "hanvon", "artisul"
    ])

    if is_tablet_vendor or "stylus" in name_lower or "pen" in name_lower:
        vendor_label = TABLET_VENDORS.get(vid, "液タブ / 板タブ")
        return {
            "path": display_path,
            "real_path": real_path,
            "name": name,
            "vendor_id": vid,
            "product_id": pid,
            "category": "tablet_stylus",
            "is_recommended": True,
            "readable": readable,
            "has_numpad_keys": has_numpad_keys,
            "description": f"{vendor_label}: ペン入力 (筆圧検知対応)",
        }

    # Dedicated external USB / Bluetooth 10-key (has KP0..KP9 without full QWERTY alphabet)
    is_named_numpad = any(k in name_lower for k in [
        "keypad", "numpad", "tenkey", "10key", "macropad", "dialpad", "numeric"
    ])
    if (has_numpad_keys and not has_alpha_keys) or is_named_numpad:
        return {
            "path": display_path,
            "real_path": real_path,
            "name": name,
            "vendor_id": vid,
            "product_id": pid,
            "category": "external_numpad",
            "is_recommended": True,
            "readable": readable,
            "has_numpad_keys": has_numpad_keys,
            "description": "外付け10キー / テンキー専用デバイス (推奨)",
        }

    # DIY Keypad / Arduino / RP2040 / Push-phone
    is_diy = vid in DIY_VENDORS or any(k in name_lower for k in [
        "arduino", "pico", "teensy", "sparkfun", "adafruit", "qmk"
    ])

    if is_diy:
        vendor_label = DIY_VENDORS.get(vid, "自作キーパッド")
        return {
            "path": display_path,
            "real_path": real_path,
            "name": name,
            "vendor_id": vid,
            "product_id": pid,
            "category": "diy_keypad",
            "is_recommended": True,
            "readable": readable,
            "has_numpad_keys": has_numpad_keys,
            "description": f"{vendor_label} (自作10キー / プッシュフォン推奨)",
        }

    # Standard Keyboard or USB numpad whose firmware advertises full QWERTY HID descriptor
    if has_numpad_keys or has_alpha_keys or "keyboard" in name_lower or "-kbd" in display_path:
        desc = "キーボード / テンキー機能あり" if has_numpad_keys else "標準キーボード"
        return {
            "path": display_path,
            "real_path": real_path,
            "name": name,
            "vendor_id": vid,
            "product_id": pid,
            "category": "standard_keyboard",
            "is_recommended": False,
            "readable": readable,
            "has_numpad_keys": has_numpad_keys,
            "description": desc,
        }

    return None


class KeypadSniffer:
    """デバイスからのリアルタイムキー入力をバックグラウンドで監視し、
    押されたキー（1〜9, 0, *, # 等）と接続・権限ステータスをGUIテスト用に通知するスニッファー"""

    def __init__(
        self,
        device_path: str,
        callback: Callable[[str], None],
        on_status: Optional[Callable[[str], None]] = None,
    ):
        self.device_path = device_path
        self.callback = callback
        self.on_status = on_status
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.fd: Optional[int] = None

    def _emit_status(self, msg: str):
        if self.on_status:
            try:
                self.on_status(msg)
            except Exception:
                pass

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        if self.fd is not None:
            try:
                os.close(self.fd)
            except Exception:
                pass
            self.fd = None

    def _run(self):
        real_path = os.path.realpath(self.device_path)
        try:
            # Open evdev node in read-only mode
            self.fd = os.open(real_path, os.O_RDONLY | os.O_NONBLOCK)
        except PermissionError:
            self._emit_status(
                f"権限不足: {real_path} を開けません。"
                "sudo bash setup_udev.sh（または install.sh）後に再ログインしてください。"
            )
            return
        except OSError as e:
            self._emit_status(f"デバイスを開けません ({real_path}): {e}")
            return

        self._emit_status(f"監視中: {os.path.basename(self.device_path)} ({real_path}) - キーを押してください")
        try:
            import select

            # struct input_event { struct timeval time; __u16 type; __u16 code; __s32 value; };
            # 64-bit Linux: 16 (timeval) + 2 (type) + 2 (code) + 4 (value) = 24 bytes
            EVENT_FORMAT = "llHHI"
            EVENT_SIZE = struct.calcsize(EVENT_FORMAT)

            while self.running and self.fd is not None:
                r, _, _ = select.select([self.fd], [], [], 0.2)
                if self.fd in r:
                    data = os.read(self.fd, EVENT_SIZE * 16)
                    for i in range(0, len(data), EVENT_SIZE):
                        chunk = data[i:i + EVENT_SIZE]
                        if len(chunk) == EVENT_SIZE:
                            _, _, ev_type, ev_code, ev_val = struct.unpack(EVENT_FORMAT, chunk)
                            if ev_type == 1 and ev_val == 1:  # EV_KEY KeyPress
                                key_label = self._keycode_to_label(ev_code)
                                if key_label:
                                    self._emit_status(f"入力検知: code={ev_code} -> '{key_label}'")
                                    self.callback(key_label)
                                else:
                                    self._emit_status(f"入力検知 (未マップ): code={ev_code}")
        except Exception as e:
            if self.running:
                self._emit_status(f"監視エラー: {e}")

    @staticmethod
    def _keycode_to_label(code: int) -> Optional[str]:
        # Standard Linux Keycodes
        CODE_MAP = {
            79: "1", 80: "2", 81: "3",  # KP_1, KP_2, KP_3
            75: "4", 76: "5", 77: "6",  # KP_4, KP_5, KP_6
            71: "7", 72: "8", 73: "9",  # KP_7, KP_8, KP_9
            82: "0",                     # KP_0
            55: "*",                     # KP_MULTIPLY
            98: "/",                     # KP_DIVIDE
            74: "-",                     # KP_SUBTRACT
            78: "+",                     # KP_ADD
            83: ".",                     # KP_DOT / KP_DELETE
            96: "#",                     # KP_ENTER (treated as # / Enter)
            28: "Enter",                 # KEY_ENTER
            14: "BS",                    # KEY_BACKSPACE
            2: "1", 3: "2", 4: "3", 5: "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
        }
        return CODE_MAP.get(code)


def format_diagnostics() -> str:
    """実機での10キー認識・権限・設定・ログ状態を一括確認するための診断テキストを生成"""
    lines = ["=== FlickTux Device & Permission Diagnostics ==="]
    try:
        user = pwd.getpwuid(os.getuid()).pw_name
    except Exception:
        user = os.environ.get("USER", "unknown")
    group_names = []
    for gid in os.getgroups():
        try:
            group_names.append(grp.getgrgid(gid).gr_name)
        except Exception:
            group_names.append(str(gid))
    in_input = "input" in group_names
    lines.append(f"User        : {user}")
    lines.append(f"Groups      : {', '.join(group_names)}")
    lines.append(f"input group : {'OK (active in current session)' if in_input else 'MISSING (run install.sh/setup_udev.sh and re-login)'}")
    lines.append(f"udev rule   : {'OK' if os.path.exists('/etc/udev/rules.d/99-flicktux.rules') else 'NOT FOUND (/etc/udev/rules.d/99-flicktux.rules)'}")
    lines.append(f"/dev/uinput : {'OK (rw)' if os.access('/dev/uinput', os.R_OK | os.W_OK) else 'NO ACCESS'}")

    cfg_path = os.path.expanduser("~/.config/flktux/config.json")
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            lines.append(f"Config      : layout={cfg.get('layout')}, mode={cfg.get('mode')}, numpad_device={cfg.get('numpad_device')}")
        except Exception as e:
            lines.append(f"Config      : error reading {cfg_path}: {e}")
    else:
        lines.append(f"Config      : not created yet ({cfg_path})")

    devs = scan_devices()
    lines.append(f"\nDetected input devices ({len(devs)}):")
    if not devs:
        lines.append("  (none)")
    for d in devs:
        perm = "READABLE" if d.get("readable") else "NO-PERM"
        kp = "KP" if d.get("has_numpad_keys") else "--"
        rec = "*" if d.get("is_recommended") else " "
        lines.append(
            f"  {rec} [{d['category']:<17}] [{perm:<8}] [{kp}] "
            f"{d['name']} ({d['path']} -> {d['real_path']})"
        )

    log_path = os.path.expanduser("~/.config/flktux/flktux.log")
    if os.path.exists(log_path):
        try:
            with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                tail = f.read().splitlines()[-15:]
            if tail:
                lines.append(f"\nRecent log ({log_path}):")
                for entry in tail:
                    lines.append(f"  {entry}")
        except Exception:
            pass

    return "\n".join(lines)


if __name__ == "__main__":
    print(format_diagnostics())
