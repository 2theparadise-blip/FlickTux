#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
flktux.wacom: Wacom tablet control, sensitivity tuning, and profiles
Supports Bamboo CTH-470 and all xsetwacom compatible graphic tablets.
"""

import os
import json
import subprocess
from typing import Dict, Any, List, Optional, Tuple

SETTINGS_DIR = os.path.expanduser("~/.config/flktux")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "tablet_settings.json")
LEGACY_WACOM_SETTINGS_FILE = os.path.join(SETTINGS_DIR, "wacom_settings.json")

# Preset Profiles
PROFILES = {
    "art": {
        "name": "🎨 お絵描き・イラスト制作",
        "description": "手ブレ補正ON、なめらか線画、筆圧柔らかめ、16:9正円比率維持、手のひら誤爆防止(タッチOFF)",
        "pressure_curve": "5 20 80 100",  # 柔らかめ (軽い力で強弱が出る)
        "pressure_curve_level": 2,
        "raw_sample": 6,                  # 手ブレ補正・スムージング
        "suppress": 2,
        "threshold": 12,                  # 軽いタッチ
        "aspect_ratio_16_9": True,        # デバイスのネイティブ座標から16:9正円Areaを動的算出
        "touch_enabled": False,           # パームリジェクション (タッチOFF)
        "pointer_speed": 1.2,
        "scroll_distance": 30,
    },
    "fast": {
        "name": "⚡ 超機敏・快速デスクトップ",
        "description": "遅延ゼロ(RawSample 1)、最高速レスポンス、羽のように軽いクリック、トラックパッド高速モード",
        "pressure_curve": "0 0 100 100",  # リニア
        "pressure_curve_level": 3,
        "raw_sample": 1,                  # 遅延ゼロ (ペン先に完全追従)
        "suppress": 0,                    # 微細な動きも即座に検知
        "threshold": 8,                   # 超高感度クリック
        "aspect_ratio_16_9": False,       # 盤面全域を使う
        "touch_enabled": True,            # 指タッチON
        "pointer_speed": 1.8,             # 高速トラックパッド
        "scroll_distance": 25,
    },
    "standard": {
        "name": "⚖️ 標準・バランス",
        "description": "Wacom公式推奨の標準バランス設定",
        "pressure_curve": "0 0 100 100",
        "pressure_curve_level": 3,
        "raw_sample": 4,
        "suppress": 2,
        "threshold": 27,
        "aspect_ratio_16_9": False,
        "touch_enabled": True,
        "pointer_speed": 1.4,
        "scroll_distance": 30,
    }
}

# Curve presets based on 5-level slider (1:非常柔らか 〜 5:硬め)
PRESSURE_CURVES = {
    1: "0 40 60 100",  # 非常に柔らかい
    2: "5 20 80 100",  # やや柔らかい
    3: "0 0 100 100",  # 標準 (リニア)
    4: "20 0 100 80",  # やや硬め
    5: "40 0 100 60",  # しっかり硬め
}

DEFAULT_PRESSURE_CURVE = ["0", "0", "100", "100"]


def parse_pressure_curve(curve: Any) -> List[str]:
    """筆圧カーブ設定を xsetwacom 用の4要素引数リストへ安全に正規化する"""
    if isinstance(curve, (list, tuple)):
        tokens = [str(v).strip() for v in curve]
    elif isinstance(curve, str):
        tokens = curve.split()
    else:
        return list(DEFAULT_PRESSURE_CURVE)

    if len(tokens) != 4:
        return list(DEFAULT_PRESSURE_CURVE)

    try:
        vals = [int(t) for t in tokens]
    except ValueError:
        return list(DEFAULT_PRESSURE_CURVE)

    if any(v < 0 or v > 100 for v in vals):
        return list(DEFAULT_PRESSURE_CURVE)
    return [str(v) for v in vals]


def parse_area(output: str) -> Optional[Tuple[int, int, int, int]]:
    """`xsetwacom get <dev> Area` の出力 (`x0 y0 x1 y1`) をタプルへ変換する"""
    parts = output.strip().split()
    if len(parts) != 4:
        return None
    try:
        x0, y0, x1, y1 = (int(p) for p in parts)
    except ValueError:
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


def compute_aspect_area(
    area: Tuple[int, int, int, int],
    target_w: int = 16,
    target_h: int = 9,
) -> Tuple[int, int, int, int]:
    """
    タブレット固有のフル座標領域から、指定アスペクト比（既定 16:9）に内接する
    正円維持エリア `(x0, y0, new_x1, new_y1)` を算出する。
    """
    x0, y0, x1, y1 = area
    width = x1 - x0
    height = y1 - y0
    if width <= 0 or height <= 0 or target_w <= 0 or target_h <= 0:
        return area

    # width / height < target_w / target_h (例: 16:10 盤面を 16:9 に合わせる) -> 縦を詰める
    if width * target_h < height * target_w:
        new_height = max(1, round(width * target_h / target_w))
        return (x0, y0, x1, y0 + new_height)
    # width / height > target_w / target_h (例: 21:9 盤面を 16:9 に合わせる) -> 横を詰める
    if width * target_h > height * target_w:
        new_width = max(1, round(height * target_w / target_h))
        return (x0, y0, x0 + new_width, y1)
    return area


def get_native_area(device_name: str) -> Optional[Tuple[int, int, int, int]]:
    """
    デバイスを一度 ResetArea してから現在のネイティブ最大 Area を取得する。
    すでに縮小済みの Area を再縮小してしまう事故を防ぐ。
    """
    try:
        subprocess.run(["xsetwacom", "set", device_name, "ResetArea"], check=False)
        out = subprocess.check_output(
            ["xsetwacom", "get", device_name, "Area"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return parse_area(out)
    except Exception:
        return None


def apply_wacom_area(
    device_name: str,
    aspect_ratio_16_9: bool,
    target_w: int = 16,
    target_h: int = 9,
) -> bool:
    """デバイスの描画領域をネイティブ全域または動的アスペクト比補正エリアに設定する"""
    if not aspect_ratio_16_9:
        subprocess.run(["xsetwacom", "set", device_name, "ResetArea"], check=False)
        return True

    native = get_native_area(device_name)
    if native is None:
        return False

    x0, y0, x1, y1 = compute_aspect_area(native, target_w=target_w, target_h=target_h)
    subprocess.run(
        ["xsetwacom", "set", device_name, "Area", str(x0), str(y0), str(x1), str(y1)],
        check=False,
    )
    return True


def load_tablet_settings(
    settings_file: Optional[str] = None,
    legacy_file: Optional[str] = None,
) -> Dict[str, Any]:
    """
    統一設定ファイル (`tablet_settings.json`) からロードする。
    未作成の場合は旧 `wacom_settings.json` へフォールバックし、それもなければ 'art' を返す。
    """
    primary = settings_file or SETTINGS_FILE
    legacy = legacy_file or LEGACY_WACOM_SETTINGS_FILE
    for path in (primary, legacy):
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
    return dict(PROFILES["art"])


def save_tablet_settings(cfg: Dict[str, Any], settings_file: Optional[str] = None):
    """統一設定ファイル (`tablet_settings.json`) へ保存する"""
    target = settings_file or SETTINGS_FILE
    os.makedirs(os.path.dirname(target), exist_ok=True)
    try:
        with open(target, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[flktux.wacom] Failed to save settings: {e}")


class WacomManager:
    """Wacom デバイスの検出と設定適用・永続化を管理"""

    def __init__(self):
        self.stylus_name: Optional[str] = None
        self.touch_name: Optional[str] = None
        self.pad_name: Optional[str] = None
        self.eraser_name: Optional[str] = None
        self.detect_devices()

    def detect_devices(self):
        try:
            out = subprocess.check_output(
                ["xsetwacom", "--list", "devices"],
                stderr=subprocess.DEVNULL,
                text=True
            )
            for line in out.strip().splitlines():
                if "type: STYLUS" in line:
                    self.stylus_name = line.split("\tid:")[0].strip()
                elif "type: TOUCH" in line:
                    self.touch_name = line.split("\tid:")[0].strip()
                elif "type: PAD" in line:
                    self.pad_name = line.split("\tid:")[0].strip()
                elif "type: ERASER" in line:
                    self.eraser_name = line.split("\tid:")[0].strip()
        except Exception:
            pass

    def load_settings(self) -> Dict[str, Any]:
        """統一設定ファイル (tablet_settings.json / 旧 wacom_settings.json 互換) からロード"""
        return load_tablet_settings()

    def save_settings(self, cfg: Dict[str, Any]):
        save_tablet_settings(cfg)

    def _apply_pen_device(self, device_name: str, cfg: Dict[str, Any]):
        """スタイラスおよび消しゴムに共通の筆圧・スムージング・Area 設定を適用"""
        curve_args = parse_pressure_curve(cfg.get("pressure_curve", "0 0 100 100"))
        raw = str(cfg.get("raw_sample", 4))
        sup = str(cfg.get("suppress", 2))
        thresh = str(cfg.get("threshold", 20))

        subprocess.run(["xsetwacom", "set", device_name, "PressureCurve", *curve_args], check=False)
        subprocess.run(["xsetwacom", "set", device_name, "RawSample", raw], check=False)
        subprocess.run(["xsetwacom", "set", device_name, "Suppress", sup], check=False)
        subprocess.run(["xsetwacom", "set", device_name, "Threshold", thresh], check=False)
        apply_wacom_area(device_name, bool(cfg.get("aspect_ratio_16_9", False)))

    def apply_settings(self, cfg: Dict[str, Any]):
        """設定を live に適用 (xsetwacom / xinput)"""
        self.detect_devices()

        # 1. スタイラスペン設定
        if self.stylus_name:
            self._apply_pen_device(self.stylus_name, cfg)

        # 2. 消しゴム設定 (スタイラスと連動)
        if self.eraser_name:
            self._apply_pen_device(self.eraser_name, cfg)

        # 3. 指タッチ設定
        if self.touch_name:
            touch_on = "on" if cfg.get("touch_enabled", True) else "off"
            scroll_dist = str(cfg.get("scroll_distance", 30))
            subprocess.run(["xsetwacom", "set", self.touch_name, "Touch", touch_on], check=False)
            subprocess.run(["xsetwacom", "set", self.touch_name, "ScrollDistance", scroll_dist], check=False)

            # トラックパッド速度
            speed = float(cfg.get("pointer_speed", 1.4))
            s_str = f"{speed:.2f}"
            matrix = [s_str, "0", "0", "0", s_str, "0", "0", "0", "1"]
            subprocess.run(
                ["xinput", "set-prop", self.touch_name, "Coordinate Transformation Matrix"] + matrix,
                check=False
            )


# Global singleton instance
WACOM = WacomManager()
