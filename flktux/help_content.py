#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
flktux.help_content: GTK-independent single source of truth for FlickTux help text,
contextual hint bar messages, and first-run onboarding guidance.
Shared by the standalone HelpWindow, SettingsDialog help tab, FlickTuxWindow hint bar,
and `flktux help` CLI subcommand.
"""

from typing import Dict, List, Tuple
from xml.sax.saxutils import escape as xml_escape

HELP_TITLE = "📖 FlickTux 操作ヘルプ ＆ 使い方ガイド"
HELP_SUBTITLE = "ペンタブ・タッチ・外付け10キーに特化した Linux 用仮想キーボード"

FIRST_RUN_HINT = (
    "はじめまして、FlickTuxです。キーを押したまま上下左右にスライドするとフリック入力、"
    "そのままタップで中心の文字が入ります。開閉は F12 キー、詳しい使い方はヘッダーの「?」ボタンからどうぞ。"
)

# Each section: {"title": str, "items": List[Tuple[label, body]]}
HELP_SECTIONS: List[Dict[str, object]] = [
    {
        "title": "1. 基本的な文字入力（フリック・中心タップ・連打トグル）",
        "items": [
            (
                "フリック入力",
                "キーを押したまま上下左右にスライドして離すと、該当方向の文字を直接入力できます"
                "（例: 「あ」を左へフリック → 「い」、上へフリック → 「う」）。",
            ),
            (
                "中心文字の連続入力（Google / iPhone / GALAXY / 10キー）",
                "フリック系配列でスライドせずにタップすると中心の文字（「あ」「a」など）が即座に確定します。"
                "同じキーを連続タップすると「ああ」「aa」のように連続入力できます。",
            ),
            (
                "連打トグル入力（ガラケー・外付け10キー・プッシュ）",
                "「ガラケー」配列の画面タップ、または「外付け10キー」「プッシュ」選択時の物理10キー入力では、"
                "同じキーを連打するごとに「あ → い → う → え → お」と切り替わります。"
                "設定時間（標準 0.5秒）待つか別のキー・確定を押すと自動確定します。",
            ),
            (
                "濁点・半濁点・小文字",
                "「゛゜小」キーを押すと直前の文字が「か → が」「つ → っ」のように変化します。",
            ),
        ],
    },
    {
        "title": "2. 10キー配列・表計算（Calc / Excel）・移動モード",
        "items": [
            (
                "「10キー」と「外付け10キー」の使い分け",
                "「10キー」は画面タップ・フリック用で物理10キーを掴まないため、手元のテンキーは通常通り数字入力に使えます。"
                "物理10キーでかな連打入力したいときはレイアウトメニューから「外付け10キー」を選んでください。",
            ),
            (
                "モード切替（最上段左端のキー / NumLock）",
                "タップするごとに [かな] → [カナ] → [英字] → [数字] → [移動] の順に切り替わります。"
                "「外付け10キー」選択時は物理テンキーの NumLock キーでも切り替えできます。",
            ),
            (
                "数字モードでの表計算入力",
                "数値（0〜9, 00, .）に加えて [Tab (右)] と [確定 (下)] を備えています。"
                "数字入力 → Tab で右のセルへ、Enter で下のセルへ移動でき、テンキーだけで連続入力が完結します。",
            ),
            (
                "移動・ナビゲーションモード（nav）",
                "十字矢印キー（▲ ▼ ◀ ▶）でカーソルや表の枠を移動できます。"
                "Tab / Shift+Tab、Home / End / PgUp / PgDn、元に戻す（Ctrl+Z）、やり直す（Ctrl+Y）もワンタッチ操作可能です。",
            ),
        ],
    },
    {
        "title": "3. 外付け10キー・自作キーパッド連携",
        "items": [
            (
                "自動認識と通常キーボード非競合",
                "レイアウトメニューで「外付け10キー」（または「プッシュ」）を選ぶと、市販 USB / 2.4GHz / Bluetooth 外付け10キーや"
                "自作キーパッド（Arduino / RP2040 / QMK 等）を evdev 経由で自動認識します。"
                "既定では X11 グローバルグラブを行わないため、起動中も通常のメインキーボードと競合しません。",
            ),
            (
                "自動認識されない場合の手動選択",
                "一部の外付け10キーは内部的に「フルキーボード」として申告されるため自動対象外になります。"
                "設定画面の「外部10キー・自作機」タブから対象デバイスを手動選択してバインドしてください（設定画面を閉じると即時反映されます）。",
            ),
            (
                "排他キャプチャ（EVIOCGRAB）",
                "専用外付け10キーでは既定で排他キャプチャが有効になり、数字の入力漏れを防ぎます。"
                "標準キーボードを手動選択した場合や動作を変更したい場合は、設定画面「外部10キー・自作機」タブで ON/OFF を切り替えられます。",
            ),
            (
                "診断コマンド（flktux diag）",
                "端末で `flktux diag` を実行（または設定画面「外部10キー・自作機」タブの診断ログ欄を確認）すると、"
                "input グループ権限・udev ルール・認識デバイス一覧・直近ログをまとめて確認できます。",
            ),
        ],
    },
    {
        "title": "4. 開閉・ウィンドウ移動・CLI コマンド",
        "items": [
            (
                "キーボードの呼び出し／非表示",
                "F12 キー、タッチパネルでの3本指上下スワイプ（Touchégg）、または端末の `flktux toggle` で瞬時に切り替えできます。",
            ),
            (
                "ウィンドウの移動",
                "最上部のヘッダーバー、またはキーボード外周の黒い縁枠（12px）をドラッグして好きな位置へ移動できます。",
            ),
            (
                "主な CLI コマンド",
                "`flktux toggle`（開閉）/ `flktux ui`（直接起動）/ `flktux settings`（設定画面）/ "
                "`flktux help`（このヘルプを表示）/ `flktux diag`（外付け10キー・権限診断）/ `flktux devices`（入力デバイス一覧）",
            ),
        ],
    },
    {
        "title": "5. よくある質問・トラブルシューティング",
        "items": [
            (
                "Q. 確定しても改行だけが送られる・日本語が入力されない",
                "A. 入力先のアプリ（ブラウザ・エディタ等）をクリックしてカーソルを点滅させてから入力してください。"
                "それでも改行しか送られない場合は `which xclip xdotool` で xclip / xdotool の導入を確認し、"
                "未導入なら `sudo apt install xclip xdotool` または `sudo bash install.sh` を再実行してください。",
            ),
            (
                "Q. 外付け10キーが反応しない・認識されない",
                "A. まずヘッダーのレイアウトメニューで「外付け10キー」が選択されているか確認してください。"
                "次に端末で `flktux diag` を実行し、`input group : MISSING` や対象デバイスの `[権限不足]` が表示されていないか確認してください。"
                "`install.sh` 実行直後など input グループへ追加した直後は、一度デスクトップからログアウト→再ログインが必要です。"
                "また、フルキーボードとして申告される外付け10キーは自動選択されないため、設定画面の「外部10キー・自作機」タブから手動選択してバインドしてください。",
            ),
            (
                "Q. 物理テンキーの入力が他のアプリに漏れてしまう",
                "A. レイアウトを「外付け10キー」にした上で、設定画面「外部10キー・自作機」タブの [排他キャプチャ (EVIOCGRAB)] が有効か確認してください。",
            ),
        ],
    },
]


def get_context_hint(layout_name: str, input_mode: str = "kana") -> str:
    """現在の配列名・入力モードに合った1行の文脈ヒント文面を返す"""
    mode = (input_mode or "kana").lower()
    layout = layout_name or "Google"

    if mode == "number":
        return "数字モード: Tabで右のセル、Enterで下のセルへ移動できます"
    if mode == "nav":
        return "移動モード: 矢印キーでカーソル移動、Tab / Shift+Tab でセル移動"

    if layout == "ガラケー":
        return "ガラケー配列: 同じキーの連打で あ→い→う と変化します"
    if layout == "外付け10キー":
        return "外付け10キー: 物理テンキー連打で あ→い→う、NumLockでモード切替（画面タップも併用可）"
    if layout == "10キー":
        return "10キー配列: 画面フリック・中心タップ連打用（物理10キーは通常テンキーとして使えます）"
    if layout in ("プッシュボタン", "push_phone", "12キー"):
        return "プッシュ配列: 物理10キー連打で あ→い→う、画面タップは中心文字の連続入力"

    if mode == "alpha":
        return "英字モード: フリックで文字入力、中心タップ連打で「aa」のように連続入力できます"
    if mode == "katakana":
        return "カナモード: フリックで文字入力、中心タップ連打で「アア」のように連続入力できます"

    return "フリックで文字入力、中心タップ連打で「ああ」のように連続入力できます"


def render_section_pango(section: Dict[str, object]) -> str:
    """1セクション分のヘルプ項目を GTK Label 用の安全な Pango マークアップへ整形する"""
    lines: List[str] = []
    items: List[Tuple[str, str]] = section["items"]  # type: ignore[assignment]
    for heading, body in items:
        esc_h = xml_escape(heading)
        esc_b = xml_escape(body)
        if heading.startswith("Q."):
            lines.append(f"<b>{esc_h}</b>\n{esc_b}")
        else:
            lines.append(f"<b>・{esc_h}:</b> {esc_b}")
    return "\n\n".join(lines) if any(h.startswith("Q.") for h, _ in items) else "\n".join(lines)


def render_help_text() -> str:
    """端末 (`flktux help`) 向けのプレーンテキスト全文を生成する"""
    lines: List[str] = [
        "==================================================================",
        "  FlickTux 操作ヘルプ ＆ 使い方ガイド",
        f"  {HELP_SUBTITLE}",
        "==================================================================",
        "",
    ]
    for section in HELP_SECTIONS:
        title = str(section["title"])
        lines.append(f"[{title}]")
        items: List[Tuple[str, str]] = section["items"]  # type: ignore[assignment]
        for heading, body in items:
            if heading.startswith("Q."):
                lines.append(f"  {heading}")
                lines.append(f"  {body}")
                lines.append("")
            else:
                lines.append(f"  ・{heading}:")
                lines.append(f"      {body}")
        if lines and lines[-1] != "":
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    print(render_help_text(), end="")
