"""متن جدول امتیاز و آمار شخصی.

- اسم هر نفر روی یه خط جدا و آمارش خط بعدی می‌نشینه؛ اینجوری اسم لاتین جهت خط آمار رو خراب نمی‌کنه.
- هر خط با علامت راست‌چین (RLM) شروع می‌شه و عددها فارسی‌ان.
- اسم‌ها فقط escape می‌شن (mention نمی‌کنیم تا کسی اذیت نشه).
"""
from __future__ import annotations

import html

from games.registry import GAMES
from services.stats import BestReport, Leaderboard, UserReport
from services.ycoin import COIN_NAME
from storage.results import PlayerStats
from views.common import LINE, MEDALS, RLM, fa, rtl as _rtl  # noqa: F401  (RLM و fa برای تست‌ها از همین‌جا هم import می‌شن)
from views.ycoin import prizes_line, reset_line

POPUP_LIMIT = 200  # حداکثر طول متن پنجره‌ی پاپ‌آپ تلگرام


def _pct(s: PlayerStats) -> int:
    return round(100 * s.wins / s.played) if s.played else 0


def _game_title(game_id: str | None) -> str:
    return "🎮 همه‌ی بازی‌ها" if game_id is None else GAMES[game_id].title


def leaderboard_text(game_id: str | None, board: Leaderboard, chat_title: str | None) -> str:
    daily = board.reset_in is not None  # جدول روزانه (با ریست نیمه‌شب)
    lines = [f"🏆 <b>{'جدول امروز' if daily else 'جدول امتیاز'}</b> — {_game_title(game_id)}"]
    if chat_title:
        lines.append(f"👥 {html.escape(chat_title)}")
    lines.append(LINE)

    if not board.rows:
        lines += [
            "امروز هنوز بازی‌ای ثبت نشده 🎮" if daily else "هنوز هیچ بازی‌ای ثبت نشده 🎮",
            "با /panel یه بازی شروع کن و اولین قهرمان باش! 🔥",
        ]
        if daily:
            lines += [LINE, prizes_line(), reset_line(board.reset_in)]
        return _rtl(lines)

    for i, s in enumerate(board.rows):
        rank = MEDALS[i] if i < len(MEDALS) else f"{fa(i + 1)}."
        lines.append(f"{rank} <b>{html.escape(s.name)}</b>")
        lines.append(f"      🏆 {fa(s.wins)} برد · 🤝 {fa(s.draws)} مساوی · 💔 {fa(s.losses)} باخت")
    lines += [LINE, f"📈 {fa(board.total_games)} بازی ثبت شده | مرتب‌سازی: برد بیشتر، بازی کمتر"]
    if daily:
        lines += [prizes_line(), reset_line(board.reset_in)]
    return _rtl(lines)


def _stat_line(s: PlayerStats) -> str:
    return (
        f"{fa(s.played)} بازی · 🏆 {fa(s.wins)} برد · 🤝 {fa(s.draws)} مساوی · "
        f"💔 {fa(s.losses)} باخت · {fa(_pct(s))}٪"
    )


def me_text(name: str, report: UserReport) -> str:
    lines = [f"📊 <b>آمار {html.escape(name)}</b>", LINE]
    if report.balance or report.overall is not None:
        lines.append(f"💰 موجودی: <b>{fa(report.balance)}</b> {COIN_NAME}")
    if report.overall is None:
        lines += ["", "هنوز هیچ بازی‌ای تموم نکرده 🎮", "با /panel یه بازی شروع کن! 🔥"]
        return _rtl(lines)

    lines += ["", "🎮 <b>همه‌ی بازی‌ها</b>", _stat_line(report.overall)]
    for game_id, spec in GAMES.items():
        s = report.per_game.get(game_id)
        if s is not None:
            lines += ["", spec.title, _stat_line(s)]

    if report.in_chat is not None and report.chat_rank is not None:
        rank, total = report.chat_rank
        lines += [
            "",
            LINE,
            f"🏅 رتبه‌ی امروز توی این گروه: <b>{fa(rank)}</b> از {fa(total)} نفر ({fa(report.in_chat.wins)} برد)",
        ]
    elif report.in_group:
        lines += ["", LINE, "🏅 امروز هنوز توی این گروه بازی نکردی؛ جدول از نیمه‌شب ریست می‌شه."]
    return _rtl(lines)


# ---------- پنجره‌ی «برترین‌ها» (پاپ‌آپ؛ متن ساده، حداکثر ۲۰۰ کاراکتر) ----------

def _short(name: str, cap: int) -> str:
    name = " ".join(name.split())
    return name if len(name) <= cap else name[: max(cap - 1, 1)] + "…"


def best_popup_text(game_id: str | None, report: BestReport, viewer_name: str) -> str:
    """۳ نفر برتر + رتبه‌ی کسی که دکمه رو زده. اگه طولانی شد، اسم‌ها کوتاه می‌شن."""
    title = "همه‌ی بازی‌ها" if game_id is None else GAMES[game_id].title

    def build(cap: int) -> str:
        lines = [f"🏅 برترین‌ها — {title}"]
        if not report.top:
            lines.append("هنوز بازی‌ای ثبت نشده 🎮")
        for i, s in enumerate(report.top):
            lines.append(f"{MEDALS[i]} {_short(s.name, cap)} — {fa(s.wins)} برد")
        if report.you is not None and report.rank is not None:
            rank, total = report.rank
            lines.append(f"🎯 {_short(viewer_name, cap)}: رتبه‌ی {fa(rank)} از {fa(total)} ({fa(report.you.wins)} برد)")
        else:
            lines.append(f"🎯 {_short(viewer_name, cap)}: هنوز بازی نکردی")
        return _rtl(lines)

    text = ""
    for cap in (16, 12, 9, 6, 4):
        text = build(cap)
        if len(text) <= POPUP_LIMIT:
            return text
    return text[: POPUP_LIMIT - 1] + "…"
