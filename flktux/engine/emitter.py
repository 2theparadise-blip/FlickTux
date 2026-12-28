#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
flktux.engine.emitter: Low-latency keystroke and character emitter
Eliminates process spawn overhead and ensures display environment inheritance.
"""

import os
import sys
import time
import shutil
import subprocess
from typing import Optional

TERMINAL_CLASSES = (
    "gnome-terminal",
    "xfce4-terminal",
    "mate-terminal",
    "tilix",
    "konsole",
    "kitty",
    "alacritty",
    "wezterm",
    "terminator",
    "xterm",
    "uxterm",
    "urxvt",
    "lxterminal",
    "qterminal",
    "st-256color",
)


def is_pure_printable_ascii(text: str) -> bool:
    """Return True if text is non-empty and consists solely of printable ASCII (0x20..=0x7E)."""
    return bool(text) and all(32 <= ord(c) <= 126 for c in text)


def format_xdo_arg(text: str) -> str:
    """Safely quote a single argument for `xdotool -` stdin script mode."""
    if "'" not in text:
        return f"'{text}'"
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


class XdoEmitter:
    """
    xdotool 常駐プロセスを通じた高速・不可分キー送出エミッタ。
    - 印字可能 ASCII 文字: 常駐 `xdotool -` パイプで低遅延直接送出
    - 日本語・全角記号 (非ASCII UTF-8): X11 `xdotool type` の文字抜けを防ぐため
      `xclip -selection clipboard` + 同期 `ctrl+v` (端末では `ctrl+shift+v`) で確実に送出
    """

    def __init__(self, display: Optional[str] = None):
        self.display = display
        self.proc: Optional[subprocess.Popen] = None

    def _get_env(self) -> dict:
        env = dict(os.environ)
        if self.display:
            env["DISPLAY"] = self.display
        elif "DISPLAY" not in env or not env["DISPLAY"]:
            env["DISPLAY"] = ":0"
        return env

    def _ensure(self):
        if self.proc is None or self.proc.poll() is not None:
            self.proc = subprocess.Popen(
                ["xdotool", "-"],
                stdin=subprocess.PIPE,
                text=True,
                bufsize=1,
                env=self._get_env(),
            )

    def send(self, script: str):
        """xdotool スクリプトを常駐パイプラインへ直接流し込む"""
        try:
            self._ensure()
            if self.proc and self.proc.stdin:
                self.proc.stdin.write(script)
                self.proc.stdin.flush()
        except Exception:
            self.proc = None
            try:
                subprocess.Popen(
                    ["xdotool", "-"],
                    stdin=subprocess.PIPE,
                    text=True,
                    env=self._get_env(),
                ).communicate(script)
            except Exception as e:
                print(f"[flktux.engine.emitter] Error: {e}", file=sys.stderr)

    def _detect_paste_shortcut(self) -> str:
        """アクティブウィンドウが端末エミュレータなら ctrl+shift+v、それ以外は ctrl+v を返す"""
        try:
            out = subprocess.check_output(
                ["xdotool", "getactivewindow", "getwindowclassname"],
                stderr=subprocess.DEVNULL,
                text=True,
                env=self._get_env(),
                timeout=0.3,
            ).strip().lower()
            if any(term in out for term in TERMINAL_CLASSES):
                return "ctrl+shift+v"
        except Exception:
            pass
        return "ctrl+v"

    def _copy_to_clipboard(self, text: str) -> bool:
        """xclip で UTF-8 テキストを X11 クリップボードへコピー (stdout/stderr を DEVNULL にしてハング防止)"""
        if not shutil.which("xclip"):
            return False
        try:
            proc = subprocess.Popen(
                ["xclip", "-selection", "clipboard"],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=self._get_env(),
            )
            proc.communicate(text.encode("utf-8"), timeout=1.5)
            return proc.returncode == 0
        except Exception as e:
            print(f"[flktux.engine.emitter] xclip copy failed: {e}", file=sys.stderr)
            return False

    def _run_xdo_sync(self, *args: str):
        """Run an xdotool command synchronously so clipboard operations remain strictly ordered."""
        try:
            subprocess.run(
                ["xdotool", *args],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=self._get_env(),
                check=False,
                timeout=2.0,
            )
        except Exception as e:
            print(f"[flktux.engine.emitter] xdotool sync error: {e}", file=sys.stderr)

    def _paste_utf8(self, text: str, replace_prev: bool = False) -> bool:
        """UTF-8 文字列をクリップボード経由で同期貼付（連続フリック時の上書き競合を防止）"""
        if not self._copy_to_clipboard(text):
            return False
        paste_key = self._detect_paste_shortcut()
        if replace_prev:
            self._run_xdo_sync("key", "--clearmodifiers", "BackSpace")
            time.sleep(0.05)
        self._run_xdo_sync("key", "--clearmodifiers", paste_key)
        # 入力先アプリが X11 SelectionNotify を処理する猶予を確保
        time.sleep(0.03)
        return True

    def key(self, key_name: str):
        """特殊キーやショートカットを送出 (例: 'Return', 'BackSpace', 'ctrl+z', 'Tab')"""
        self.send(f"key --clearmodifiers {key_name}\n")

    def type_char(self, char: str):
        """文字・文字列の送出 (ASCII は xdotool type、日本語等非ASCII は xclip + 同期貼付)"""
        if not char:
            return
        if char == "\n":
            self.key("Return")
            return
        if char == "\t":
            self.key("Tab")
            return

        if is_pure_printable_ascii(char):
            quoted = format_xdo_arg(char)
            self.send(f"type --delay 10 --clearmodifiers -- {quoted}\n")
            return

        # 非ASCII (日本語かな・カナ・漢字・全角記号等): xclip + 同期貼付で確実に送出
        if self._paste_utf8(char, replace_prev=False):
            return

        # xclip 不在時のフォールバック
        quoted = format_xdo_arg(char)
        self.send(f"type --delay 10 --clearmodifiers -- {quoted}\n")

    # Backwards-compatible alias for callers using XDO.type(...)
    def type(self, char: str):
        """type_char の互換エイリアス (`XDO.type(...)` 呼び出し対応)"""
        self.type_char(char)

    def replace(self, char: str):
        """直前の1文字を BackSpace で消去し、新文字をアトミックに送信（濁点・小文字・トグル用）"""
        if not char:
            return
        if is_pure_printable_ascii(char):
            quoted = format_xdo_arg(char)
            self.send(
                f"key --clearmodifiers BackSpace\nsleep 0.05\n"
                f"type --delay 10 --clearmodifiers -- {quoted}\n"
            )
            return

        if self._paste_utf8(char, replace_prev=True):
            return

        quoted = format_xdo_arg(char)
        self.send(
            f"key --clearmodifiers BackSpace\nsleep 0.05\n"
            f"type --delay 10 --clearmodifiers -- {quoted}\n"
        )

    def close(self):
        """プロセスの正常終了"""
        if self.proc:
            try:
                if self.proc.stdin:
                    self.proc.stdin.close()
                self.proc.terminate()
                self.proc.wait(timeout=0.5)
            except Exception:
                pass
            self.proc = None


# グローバルシングルトンインスタンス
EMITTER = XdoEmitter()
