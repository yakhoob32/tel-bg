import asyncio

import pytest

from services.stats import StatsService
from storage.db import Database
from storage.results import PlayerStats, ResultRow, ResultStore
from services.stats import BestReport, Leaderboard, UserReport
from views.stats import POPUP_LIMIT, RLM, best_popup_text, fa, leaderboard_text, me_text
from keyboards import top_keyboard


def row(chat, msg, game, winner, at, players):
    return ResultRow(
        chat_id=chat, message_id=msg, game_id=game,
        outcome="draw" if winner is None else "win", winner_id=winner, finished_at=at,
        players=[(pid, name, pid == winner) for pid, name in players], settings={}, details={},
    )


def flat(markup):
    return [b for r in markup.inline_keyboard for b in r]


# ---------- سرویس ----------

def make_service():
    store = ResultStore(Database(":memory:"))
    svc = StatsService()
    svc.bind(store)
    return svc, store


def test_service_unavailable_until_bound():
    svc = StatsService()
    assert not svc.available
    with pytest.raises(RuntimeError):
        asyncio.run(svc.top(None, 1))


def test_service_top_and_report():
    svc, store = make_service()
    store.record(row(1, 1, "ttt", 1, 1, [(1, "علی"), (2, "رضا")]))
    store.record(row(1, 2, "rps", 1, 2, [(1, "علی"), (2, "رضا")]))
    store.record(row(2, 1, "ttt", 2, 3, [(1, "علی"), (2, "رضا")]))

    board = asyncio.run(svc.top(None, 1))
    assert [r.user_id for r in board.rows] == [1, 2]
    assert board.total_games == 2
    assert asyncio.run(svc.top("rps", 1)).total_games == 1
    assert asyncio.run(svc.top(None, 999)).rows == []

    rep = asyncio.run(svc.report(1, 1))
    assert rep.overall.played == 3 and rep.overall.wins == 2
    assert set(rep.per_game) == {"ttt", "rps"}
    assert rep.in_chat.played == 2
    assert rep.chat_rank == (1, 2)

    private = asyncio.run(svc.report(1, None))
    assert private.in_chat is None and private.chat_rank is None

    nobody = asyncio.run(svc.report(999, 1))
    assert nobody.overall is None and nobody.per_game == {}


# ---------- متن جدول امتیاز ----------

def stat(uid, name, played, wins, draws):
    return PlayerStats(uid, name, played, wins, draws)


def test_leaderboard_text_medals_and_order():
    board = Leaderboard([stat(1, "علی", 10, 6, 1), stat(2, "رضا", 10, 3, 2),
                         stat(3, "سارا", 5, 2, 0), stat(4, "دانا", 8, 1, 1)], total_games=17)
    text = leaderboard_text(None, board, "گروه تست")
    lines = text.splitlines()
    assert "همه‌ی بازی‌ها" in lines[0]
    assert "گروه تست" in text
    names = [l for l in lines if "<b>" in l and "جدول امتیاز" not in l]
    assert names[0].lstrip(RLM).startswith("🥇") and "علی" in names[0]
    assert names[1].lstrip(RLM).startswith("🥈") and names[2].lstrip(RLM).startswith("🥉")
    assert names[3].lstrip(RLM).startswith("۴.")
    assert "۱۷ بازی" in text


def test_each_player_takes_two_lines_name_then_stats():
    """اسم و آمار روی دو خط جدان تا اسم لاتین جهت خط آمار رو خراب نکنه"""
    text = leaderboard_text(None, Leaderboard([stat(1, "Ali", 5, 3, 1), stat(2, "Reza", 5, 1, 1)], 5), None)
    lines = text.splitlines()
    i = next(k for k, l in enumerate(lines) if "Ali" in l)
    assert "برد" not in lines[i] and "باخت" not in lines[i]      # خط اسم فقط اسمه
    assert "Ali" not in lines[i + 1] and "برد" in lines[i + 1]  # خط بعدی فقط آمار
    assert "🏆 ۳ برد · 🤝 ۱ مساوی · 💔 ۱ باخت" in lines[i + 1]


def test_every_text_line_starts_with_rtl_mark_and_uses_persian_digits():
    text = leaderboard_text("ttt", Leaderboard([stat(1, "Ali", 12, 7, 2)], 12), "Group")
    for line in text.splitlines():
        assert line == "" or line.startswith(RLM)
    stats_line = next(l for l in text.splitlines() if "برد" in l and "جدول" not in l)
    assert not any(ch in "0123456789" for ch in stats_line)


def test_leaderboard_text_shows_losses():
    text = leaderboard_text("ttt", Leaderboard([stat(1, "علی", 10, 6, 1)], 10), None)
    assert "۳ باخت" in text and "۱ مساوی" in text and "۶ برد" in text
    assert "دوز" in text.splitlines()[0]


def test_fa_digits():
    assert fa(0) == "۰" and fa(1234567890) == "۱۲۳۴۵۶۷۸۹۰" and fa(-3) == "-۳"


def test_leaderboard_text_empty():
    text = leaderboard_text(None, Leaderboard([], 0), "گروه")
    assert "هنوز هیچ بازی‌ای" in text and "/panel" in text


def test_leaderboard_text_escapes_names_and_never_mentions():
    text = leaderboard_text(None, Leaderboard([stat(1, "<b>x</b>&", 1, 1, 0)], 1), "<i>گروه</i>")
    assert "<b>x</b>&" not in text and "&lt;b&gt;x&lt;/b&gt;&amp;" in text
    assert "&lt;i&gt;گروه&lt;/i&gt;" in text
    assert "tg://" not in text  # پینگ نمی‌کنیم


# ---------- متن آمار شخصی ----------

def test_me_text_full_report():
    rep = UserReport(
        overall=stat(1, "علی", 10, 5, 2),
        per_game={"ttt": stat(1, "علی", 6, 4, 1), "rps": stat(1, "علی", 4, 1, 1)},
        in_chat=stat(1, "علی", 3, 2, 0),
        chat_rank=(2, 7),
    )
    text = me_text("علی", rep)
    assert "آمار علی" in text
    assert "۱۰ بازی" in text and "۵۰٪" in text
    assert "دوز" in text and "سنگ‌کاغذ‌قیچی" in text
    assert "دوز چهارتایی" not in text  # بازی نکرده
    assert "رتبه‌ی امروز توی این گروه" in text and "<b>۲</b> از ۷" in text
    for line in text.splitlines():
        assert line == "" or line.startswith(RLM)


def test_me_text_private_has_no_rank_line():
    rep = UserReport(stat(1, "علی", 2, 1, 0), {"ttt": stat(1, "علی", 2, 1, 0)}, None, None)
    assert "رتبه" not in me_text("علی", rep)


def test_me_text_no_games():
    text = me_text("علی", UserReport(None, {}, None, None))
    assert "هیچ بازی‌ای تموم نکرده" in text


def test_me_text_escapes_name():
    text = me_text("<b>x</b>", UserReport(None, {}, None, None))
    assert "<b>x</b>" not in text.replace("<b>آمار", "") or "&lt;b&gt;" in text


# ---------- دکمه‌ها ----------

def test_top_keyboard_marks_selected_and_carries_owner():
    kb = top_keyboard("rps", 42)
    all_datas = [b.callback_data for b in flat(kb)]
    datas = [d for d in all_datas if d.startswith("top:")]
    assert datas[0] == "top:all:42"
    assert set(datas) == {"top:all:42", "top:rps:42", "top:ttt:42", "top:c4:42", "top:hokm:42"}
    assert all_datas[-1] == "best:rps"  # دکمه‌ی «برترین‌ها» با فیلتر فعلی
    texts = {b.callback_data: b.text for b in flat(kb)}
    assert texts["top:rps:42"].startswith("✅")
    assert not texts["top:ttt:42"].startswith("✅")
    assert all(len(d.encode()) <= 64 for d in all_datas)


def test_top_keyboard_all_selected():
    texts = {b.callback_data: b.text for b in flat(top_keyboard("all", 9_999_999_999_999))}
    assert texts["top:all:9999999999999"].startswith("✅")


# ---------- پاپ‌آپ «برترین‌ها» ----------

def best(top, you=None, rank=None):
    return BestReport(top=top, you=you, rank=rank)


def test_best_popup_shows_top3_and_viewer_rank():
    rep = best([stat(1, "Ali", 9, 6, 0), stat(2, "Reza", 9, 4, 0), stat(3, "Sara", 9, 2, 0)],
               you=stat(7, "Mamad", 4, 1, 1), rank=(5, 12))
    text = best_popup_text(None, rep, "Mamad")
    assert "🥇 Ali — ۶ برد" in text and "🥈 Reza — ۴ برد" in text and "🥉 Sara — ۲ برد" in text
    assert "Mamad: رتبه‌ی ۵ از ۱۲ (۱ برد)" in text
    assert "همه‌ی بازی‌ها" in text.splitlines()[0]
    assert len(text) <= POPUP_LIMIT


def test_best_popup_for_a_specific_game_has_its_title():
    text = best_popup_text("rps", best([stat(1, "Ali", 3, 3, 0)]), "x")
    assert "سنگ‌کاغذ‌قیچی" in text.splitlines()[0]


def test_best_popup_viewer_who_never_played():
    text = best_popup_text(None, best([stat(1, "Ali", 3, 3, 0)]), "Newbie")
    assert "Newbie: هنوز بازی نکردی" in text


def test_best_popup_empty_group():
    text = best_popup_text(None, best([]), "Me")
    assert "هنوز بازی‌ای ثبت نشده" in text and "Me: هنوز بازی نکردی" in text


def test_best_popup_fewer_than_three_players():
    text = best_popup_text(None, best([stat(1, "Ali", 3, 3, 0)], stat(1, "Ali", 3, 3, 0), (1, 1)), "Ali")
    assert "🥇" in text and "🥈" not in text and "رتبه‌ی ۱ از ۱" in text


def test_best_popup_never_exceeds_telegram_limit_even_with_huge_names():
    long = "ع" * 80
    rep = best([stat(1, long, 9, 6, 0), stat(2, long, 9, 4, 0), stat(3, long, 9, 2, 0)],
               you=stat(7, long, 4, 1, 1), rank=(500, 1234))
    text = best_popup_text("rps", rep, long)
    assert len(text) <= POPUP_LIMIT
    assert "🥇" in text and "🥉" in text and "رتبه‌ی ۵۰۰" in text  # اطلاعات مهم حفظ می‌شه


def test_best_popup_is_plain_text_without_html():
    text = best_popup_text(None, best([stat(1, "<b>x</b>", 1, 1, 0)]), "me")
    assert "<b>x</b>" in text  # پاپ‌آپ HTML نیست، پس escape نباید بشه
    assert "&lt;" not in text


def test_service_best_report():
    svc, store = make_service()
    for i in range(4):
        store.record(row(1, i, "ttt", 1, i, [(1, "علی"), (2, "رضا")]))
    store.record(row(1, 10, "ttt", 2, 10, [(2, "رضا"), (3, "سارا")]))
    rep = asyncio.run(svc.best(None, 1, 3))
    assert [s.user_id for s in rep.top] == [1, 2, 3]
    assert rep.you.user_id == 3 and rep.rank == (3, 3)
    rep2 = asyncio.run(svc.best("rps", 1, 1))
    assert rep2.top == [] and rep2.you is None and rep2.rank is None
