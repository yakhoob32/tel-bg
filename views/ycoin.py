"""متن‌های Y-Coin: اعلام نیمه‌شب، کیف پول، و تایمر ریست."""
from __future__ import annotations

import html
from datetime import datetime

from services.ycoin import COIN_NAME, PRIZES, Award
from storage.coins import KIND_DAILY_RANK, CoinEntry
from views.common import LINE, MEDALS, fa, fa_text, rtl


def prizes_line() -> str:
    parts = " · ".join(f"{MEDALS[i]} {fa(p)}" for i, p in enumerate(PRIZES))
    return f"🎁 جایزه‌ی امشب: {parts} {COIN_NAME}"


def format_duration(seconds: float) -> str:
    minutes = int(seconds // 60)
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{fa(hours)} ساعت و {fa(minutes)} دقیقه"
    if hours:
        return f"{fa(hours)} ساعت"
    if minutes:
        return f"{fa(minutes)} دقیقه"
    return "کمتر از یک دقیقه"


def reset_line(seconds: float) -> str:
    return f"⏳ ریست جدول: {format_duration(seconds)} دیگه"


def announce_text(awards: list[Award]) -> str:
    """اعلام پایان روز برای یه گروه (اسم‌ها بدون mention تا نصفه‌شب کسی پینگ نشه)"""
    lines = ["🌙 <b>پایان روز!</b>", "🏆 برترین‌های امروز:", LINE]
    for a in awards:
        lines.append(f"{MEDALS[a.rank - 1]} <b>{html.escape(a.name)}</b> — +{fa(a.amount)} {COIN_NAME} 💰")
    lines += [LINE, "🔄 جدول امتیاز ریست شد؛ رقابت امروز از صفر شروع شد! 🔥"]
    return rtl(lines)


def _entry_line(e: CoinEntry) -> str:
    sign = "➕" if e.amount >= 0 else "➖"
    if e.kind == KIND_DAILY_RANK and e.rank:
        medal = MEDALS[e.rank - 1] if e.rank <= len(MEDALS) else ""
        what = f"{medal} رتبه‌ی {fa(e.rank)} روز {fa_text(e.period.replace('-', '/'))}"
    else:
        what = e.note or e.kind
    return f"{sign} {fa(abs(e.amount))} — {what}"


def coin_text(name: str, balance: int, history: list[CoinEntry]) -> str:
    lines = [
        f"💰 <b>کیف پول {html.escape(name)}</b>",
        LINE,
        f"موجودی: <b>{fa(balance)}</b> {COIN_NAME}",
    ]
    if history:
        lines += ["", "آخرین تراکنش‌ها:"] + [_entry_line(e) for e in history]
    else:
        lines += ["", "هنوز سکه‌ای نگرفتی؛ هر شب ۳ نفر برتر هر گروه جایزه می‌گیرن!", prizes_line()]
    return rtl(lines)
