#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
flktux.numpad_listener: Physical 10-key (NumPad) & DIY / Arduino device integration.
Supports:
1. Specific device binding (e.g. /dev/input/by-id/usb-Arduino...) with EVIOCGRAB
   so DIY keypads / push-phones do not leak keystrokes into other desktop applications.
2. Global X11 grab fallback for standard PC/Bluetooth numpads.
"""

import os
import sys
import time
import threading
import select
import struct
from typing import Callable, Optional

try:
    from gi.repository import GLib
except Exception:
    GLib = None

try:
    from .device_scanner import scan_devices
except (ImportError, ValueError):
    from flktux.device_scanner import scan_devices

LOG_FILE = os.path.expanduser("~/.config/flktux/flktux.log")


def _log_numpad(msg: str):
    """Write numpad listener status/diagnostics to ~/.config/flktux/flktux.log and stderr."""
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [numpad] {msg}"
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    print(f"[flktux.numpad] {msg}", file=sys.stderr)


DEDICATED_NUMPAD_CATEGORIES = ("external_numpad", "diy_keypad")


def default_exclusive_grab_for_category(category: Optional[str]) -> bool:
    """専用外付け10キー・自作キーパッドは既定で EVIOCGRAB=ON、標準キーボード等は OFF"""
    return category in DEDICATED_NUMPAD_CATEGORIES


# Physical KeyPad symbol names to 10-key grid positions (row, col)
# IMPORTANT: NEVER include main-keyboard keys like "BackSpace" here so X11 grab
# (when explicitly opted in) cannot hijack the main keyboard!
NUMPAD_GRID_MAP = {
    "Num_Lock":    (0, 0),  # Row 0, Col 0: Num (モード切替)
    "KP_Divide":   (0, 1),  # Row 0, Col 1: / (スラッシュ)
    "KP_Multiply": (0, 2),  # Row 0, Col 2: * (アスタリスク)
    "KP_Delete":   (0, 3),  # Row 0, Col 3: ⌫ (BackSpace)

    "KP_7":        (1, 0),  # Row 1, Col 0: 7 (あ / ア / abc / 7)
    "KP_Home":     (1, 0),  # NumLock OFF: 7
    "KP_8":        (1, 1),  # Row 1, Col 1: 8 (か / カ / def / 8)
    "KP_Up":       (1, 1),  # NumLock OFF: 8
    "KP_9":        (1, 2),  # Row 1, Col 2: 9 (さ / サ / ghi / 9)
    "KP_Prior":    (1, 2),  # NumLock OFF: 9
    "KP_Subtract": (1, 3),  # Row 1, Col 3: - (マイナス)

    "KP_4":        (2, 0),  # Row 2, Col 0: 4 (た / タ / jkl / 4)
    "KP_Left":     (2, 0),  # NumLock OFF: 4
    "KP_5":        (2, 1),  # Row 2, Col 1: 5 (な / ナ / mno / 5)
    "KP_Begin":    (2, 1),  # NumLock OFF: 5
    "KP_6":        (2, 2),  # Row 2, Col 2: 6 (は / ハ / pqrs / 6)
    "KP_Right":    (2, 2),  # NumLock OFF: 6
    "KP_Add":      (2, 3),  # Row 2, Col 3: + (プラス)

    "KP_1":        (3, 0),  # Row 3, Col 0: 1 (ま / マ / tuv / 1)
    "KP_End":      (3, 0),  # NumLock OFF: 1
    "KP_2":        (3, 1),  # Row 3, Col 1: 2 (や / ヤ / wxyz / 2)
    "KP_Down":     (3, 1),  # NumLock OFF: 2
    "KP_3":        (3, 2),  # Row 3, Col 2: 3 (ら / ラ / @._/ / 3)
    "KP_Next":     (3, 2),  # NumLock OFF: 3

    "KP_0":        (4, 0),  # Row 4, Col 0: 0 (わ / ワ / ␣ / 0)
    "KP_Insert":   (4, 0),  # NumLock OFF: 0
    "KP_Decimal":  (4, 2),  # Row 4, Col 2: . (、。 / .,?! / .)
    "KP_Enter":    (4, 3),  # Row 4, Col 3: Enter (確定 / Tab)
}

# Linux evdev keycode mapping to grid position (row, col)
# Used ONLY when reading a dedicated bound evdev device (never affects main keyboard).
EVDEV_CODE_MAP = {
    69: (0, 0),   # KEY_NUMLOCK (モード切替)
    98: (0, 1),   # KEY_KPSLASH (/)
    55: (0, 2),   # KEY_KPASTERISK (*)
    14: (0, 3),   # KEY_BACKSPACE (⌫)
    111: (0, 3),  # KEY_DELETE (⌫)

    71: (1, 0),   # KEY_KP7 (7)
    72: (1, 1),   # KEY_KP8 (8)
    73: (1, 2),   # KEY_KP9 (9)
    74: (1, 3),   # KEY_KPMINUS (-)

    75: (2, 0),   # KEY_KP4 (4)
    76: (2, 1),   # KEY_KP5 (5)
    77: (2, 2),   # KEY_KP6 (6)
    78: (2, 3),   # KEY_KPPLUS (+)

    79: (3, 0),   # KEY_KP1 (1)
    80: (3, 1),   # KEY_KP2 (2)
    81: (3, 2),   # KEY_KP3 (3)

    82: (4, 0),   # KEY_KP0 (0)
    83: (4, 2),   # KEY_KPDOT (.)
    96: (4, 3),   # KEY_KPENTER (Enter)
    28: (4, 3),   # KEY_ENTER

    # Top-row digits (used by some DIY Arduino/QMK keypads & push-phone adapters)
    8: (1, 0),    # KEY_7
    9: (1, 1),    # KEY_8
    10: (1, 2),   # KEY_9
    5: (2, 0),    # KEY_4
    6: (2, 1),    # KEY_5
    7: (2, 2),    # KEY_6
    2: (3, 0),    # KEY_1
    3: (3, 1),    # KEY_2
    4: (3, 2),    # KEY_3
    11: (4, 0),   # KEY_0
}


class NumpadListener:
    """外付け10キー / 自作キーパッド専用リスナー。
    通常キーボードとの競合を防ぐため、デフォルトでは専用デバイスの evdev のみを監視し、
    グローバル X11 グラブは明示的に allow_x11_grab=True が指定された場合のみ有効化する。
    排他キャプチャ (EVIOCGRAB) は明示指定 (True/False) が無い場合、専用外付け10キー
    (external_numpad / diy_keypad) では既定 ON、標準キーボードでは既定 OFF になる。
    """

    def __init__(
        self,
        callback: Callable[[int, int], None],
        device_path: Optional[str] = None,
        exclusive_grab: Optional[bool] = None,
        allow_x11_grab: bool = False,
    ):
        self.callback = callback
        self.device_path = device_path
        self.exclusive_grab = exclusive_grab
        self.allow_x11_grab = allow_x11_grab
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.d = None
        self.root = None
        self.grabbed_keycodes = {}
        self.evdev_fd: Optional[int] = None
        self.active_device_path: Optional[str] = None
        self._active_exclusive_grab: bool = False
        self.status_message: str = "停止中"

    def _resolve_device_category(self, target_path: str) -> Optional[str]:
        """対象デバイスパスに対応するカテゴリを device_scanner 結果から取得する"""
        try:
            target_real = os.path.realpath(target_path)
        except Exception:
            target_real = target_path
        try:
            for dev in scan_devices():
                if (
                    dev.get("path") == target_path
                    or dev.get("real_path") == target_path
                    or dev.get("real_path") == target_real
                ):
                    return dev.get("category")
        except Exception as e:
            _log_numpad(f"Device category lookup failed: {e}")
        return None

    def _resolve_effective_exclusive_grab(self, target_path: str) -> bool:
        """明示設定を優先し、未指定時は専用外付け10キー/自作キーパッドのみ既定 ON を返す"""
        if self.exclusive_grab is not None:
            return bool(self.exclusive_grab)
        category = self._resolve_device_category(target_path)
        return default_exclusive_grab_for_category(category)

    def _resolve_target_device(self) -> Optional[str]:
        """明示指定されたデバイス、または接続中の専用外付け10キー/自作キーパッドを自動検出する"""
        if self.device_path and self.device_path != "none":
            return self.device_path

        try:
            for dev in scan_devices():
                if dev.get("category") in DEDICATED_NUMPAD_CATEGORIES:
                    return dev.get("path") or dev.get("real_path")
        except Exception as e:
            _log_numpad(f"Device auto-scan failed: {e}")
        return None

    def _start_x11_fallback(self):
        """Opt-in global X11 keypad grab (only when allow_x11_grab=True)."""
        try:
            from Xlib import X, display, XK
            self.X = X
            self.display = display
            self.XK = XK
            self.status_message = "X11グローバルテンキー監視中 (opt-in)"
            _log_numpad("Starting opt-in X11 global keypad grab (KP_* only; BackSpace excluded).")
            self.thread = threading.Thread(target=self._run_x11, daemon=True)
            self.thread.start()
            return True
        except ImportError:
            self.status_message = "python3-xlib 未導入のため X11 監視無効"
            _log_numpad("python3-xlib not installed; X11 keypad listener disabled.")
            return False

    def start(self):
        if self.running:
            return
        self.running = True

        target = self._resolve_target_device()
        if target and os.path.exists(target):
            if os.access(target, os.R_OK):
                effective_grab = self._resolve_effective_exclusive_grab(target)
                self.active_device_path = target
                self._active_exclusive_grab = effective_grab
                self.status_message = f"evdev 接続中: {target} (exclusive={effective_grab})"
                _log_numpad(f"Starting evdev numpad listener on {target} (exclusive={effective_grab})")
                self.thread = threading.Thread(
                    target=self._run_evdev,
                    args=(target, effective_grab),
                    daemon=True,
                )
                self.thread.start()
                return
            self.status_message = (
                f"権限不足: {target} を読み取れません (install.sh / setup_udev.sh 実行後に再ログインが必要)"
            )
            _log_numpad(self.status_message)
        elif target:
            self.status_message = f"デバイス未接続: {target}"
            _log_numpad(self.status_message)
        else:
            self.status_message = "外付け10キー未設定（flktux-settings の「外部10キー」タブでデバイスを選択してください）"
            _log_numpad("No dedicated external numpad detected or bound; leaving main keyboard untouched.")

        # NEVER silently grab global X11 keys (conflicts with main keyboard) unless explicitly opted in
        if self.allow_x11_grab:
            self._start_x11_fallback()
        else:
            self.running = False

    def stop(self):
        self.running = False
        self.active_device_path = None
        if self.evdev_fd is not None:
            try:
                if self._active_exclusive_grab:
                    import fcntl
                    # EVIOCGRAB = 0x40044590 (release grab: arg 0)
                    fcntl.ioctl(self.evdev_fd, 0x40044590, 0)
                os.close(self.evdev_fd)
            except Exception:
                pass
            self.evdev_fd = None
        self._active_exclusive_grab = False

        if self.d and self.root:
            try:
                for kc in self.grabbed_keycodes.values():
                    self.root.ungrab_key(kc, self.X.AnyModifier)
                self.d.sync()
            except Exception:
                pass
        self.status_message = "停止中"

    def _dispatch(self, r_pos: int, c_pos: int):
        if GLib is not None:
            GLib.idle_add(self.callback, r_pos, c_pos)
        else:
            self.callback(r_pos, c_pos)

    def _run_evdev(self, target_path: str, effective_grab: Optional[bool] = None):
        """Direct evdev reader for dedicated external numpad / DIY keypad (with optional EVIOCGRAB)"""
        use_grab = (
            self._resolve_effective_exclusive_grab(target_path)
            if effective_grab is None
            else bool(effective_grab)
        )
        self._active_exclusive_grab = use_grab
        try:
            real_path = os.path.realpath(target_path)
            self.evdev_fd = os.open(real_path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError as e:
            self.status_message = f"evdev オープン失敗 ({target_path}): {e}"
            _log_numpad(self.status_message)
            if self.running and self.allow_x11_grab:
                self._start_x11_fallback()
            else:
                self.running = False
            return

        try:
            if use_grab:
                try:
                    import fcntl
                    # EVIOCGRAB = 0x40044590 (exclusive grab: arg 1)
                    fcntl.ioctl(self.evdev_fd, 0x40044590, 1)
                    _log_numpad(f"Exclusive EVIOCGRAB enabled on {real_path}")
                except Exception as e:
                    _log_numpad(f"Warning: Could not enable EVIOCGRAB on {real_path}: {e}")

            self.status_message = f"evdev 監視中: {os.path.basename(target_path)} ({real_path})"
            _log_numpad(f"Listening on {real_path}")

            # Linux input_event structure
            EVENT_FORMAT = "llHHI"
            EVENT_SIZE = struct.calcsize(EVENT_FORMAT)

            while self.running and self.evdev_fd is not None:
                r, _, _ = select.select([self.evdev_fd], [], [], 0.3)
                if self.evdev_fd in r:
                    data = os.read(self.evdev_fd, EVENT_SIZE * 16)
                    for i in range(0, len(data), EVENT_SIZE):
                        chunk = data[i:i + EVENT_SIZE]
                        if len(chunk) == EVENT_SIZE:
                            _, _, ev_type, ev_code, ev_val = struct.unpack(EVENT_FORMAT, chunk)
                            if ev_type == 1 and ev_val == 1:  # EV_KEY Press
                                if ev_code in EVDEV_CODE_MAP:
                                    r_pos, c_pos = EVDEV_CODE_MAP[ev_code]
                                    self._dispatch(r_pos, c_pos)
        except Exception as e:
            if self.running:
                self.status_message = f"evdev 監視エラー: {e}"
                _log_numpad(self.status_message)

    def _run_x11(self):
        """Opt-in X11 Grab fallback for KP_* keys only (never grabs main BackSpace/letters)."""
        try:
            self.d = self.display.Display()
            # Suppress noisy BadAccess X protocol errors
            self.d.set_error_handler(lambda err, req=None: None)
            self.root = self.d.screen().root

            for key_name in NUMPAD_GRID_MAP.keys():
                try:
                    ks = self.XK.string_to_keysym(key_name)
                    if ks:
                        kc = self.d.keysym_to_keycode(ks)
                        if kc:
                            self.root.grab_key(
                                kc,
                                self.X.AnyModifier,
                                True,
                                self.X.GrabModeAsync,
                                self.X.GrabModeAsync
                            )
                            self.grabbed_keycodes[key_name] = kc
                except Exception:
                    pass
            self.d.sync()

            while self.running:
                event = self.d.next_event()
                if event.type == self.X.KeyPress:
                    for name, kc in self.grabbed_keycodes.items():
                        if event.detail == kc:
                            r, c = NUMPAD_GRID_MAP[name]
                            self._dispatch(r, c)
                            break
        except Exception as e:
            if self.running:
                self.status_message = f"X11 監視停止: {e}"
                _log_numpad(self.status_message)
