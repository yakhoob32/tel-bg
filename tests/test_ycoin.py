import asyncio
import sqlite3
from datetime import date, datetime, timedelta, timezone

import pytest

from services.stats import StatsService
from services.ycoin import MAX_CATCHUP_DAYS, PRIZES, Award, YCoinService
from services.ycoin_scheduler import announce, tick
from storage.coins import CoinStore
from storage.db import Database
from storage.results import ResultRow, ResultStore
from views.common import RLM
from views.stats import best_popup_text, leaderboard_text, me_text
from views.ycoin import announce_text, coin_text, format_duration, prizes_line, reset_line
from services.stats import Leaderboard, UserReport
from storage.results import PlayerStats

TZ = timezone(timedelta(hours=3, minutes=30))  # مثل تهران (بدون ساعت تابستانی)
D1 = date(2026, 10, 18)
D2 = date(2026, 10, 19)
D3 = date(2026, 10, 20)


def at(day: date, hh=0, mm=0, ss=0) -> float:
    return datetime(day.year, day.month, day.day, hh, mm, ss, tzinfo=TZ).timestamp()


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def make(start=None):
    db = Database(":memory:")
    results, coins = ResultStore(db), CoinStore(db)
    clock = Clock(start if start is not None else at(D1, 12))
    svc = YCoinService(db, results, coins, TZ, clock=clock)
    return svc, results, coins, clock, db


_msg = [0]


def add(results, chat, game, winner, when, players=((1, "A"), (2, "B"))):
    _msg[0] += 1
    results.record(ResultRow(
        chat_id=chat, message_id=_msg[0], game_id=game,
        outcome="draw" if winner is None else "win", winner_id=winner, finished_at=when,
        players=[(pid, name, pid == winner) for pid, name in players], settings={}, details={},
    ))


def win(results, chat, winner, when, loser=99):
    names = {1: "A", 2: "B", 3: "C", 4: "D", 5: "E", 99: "X"}
    add(results, chat, "ttt", winner, when, players=((winner, names.get(winner, "?")), (loser, names.get(loser, "?"))))


# ---------- بازه‌ی زمانی در ResultStore ----------

def test_window_boundaries_start_inclusive_end_exclusive():
    svc, results, *_ = make()
    start, end = svc.day_window(D1)
    win(results, 1, 1, start)           # دقیقاً ۰۰:۰۰ ← مال همین روز
    win(results, 1, 2, end)             # دقیقاً ۰۰:۰۰ روز بعد ← مال روز بعد
    win(results, 1, 3, start - 1)       # یه ثانیه قبل ← روز قبل
    ids = [r.user_id for r in results.leaderboard(None, 1, since=start, until=end)]
    assert 1 in ids and 2 not in ids and 3 not in ids
    assert results.count(None, 1, since=start, until=end) == 1
    assert results.count(None, 1, since=end) == 1


def test_window_applies_to_stats_and_rank():
    svc, results, *_ = make()
    start, end = svc.day_window(D1)
    win(results, 1, 1, start - 100)
    win(results, 1, 1, start + 100)
    win(results, 1, 2, start + 200)
    assert results.user_stats(1).played == 2
    assert results.user_stats(1, since=start).played == 1
    assert results.user_stats(1, chat_id=1, since=end) is None
    assert results.user_rank(2, chat_id=1, since=start) is not None
    assert results.user_rank(3, chat_id=1, since=start) is None


def test_active_chats_in_window():
    svc, results, *_ = make()
    start, end = svc.day_window(D1)
    win(results, 10, 1, start + 5)
    win(results, 20, 1, start + 6)
    win(results, 30, 1, end + 5)
    assert results.active_chats(start, end) == [10, 20]
    assert results.active_chats() == [10, 20, 30]


# ---------- CoinStore ----------

def award(coins, user, amount, period="2026-10-18", chat=1, rank=1, kind="daily_rank", now=1.0):
    return coins.award(user_id=user, amount=amount, kind=kind, period=period, chat_id=chat, rank=rank, now=now)


def test_award_updates_wallet_and_ledger():
    svc, results, coins, clock, db = make()
    assert coins.balance(1) == 0
    assert award(coins, 1, 150) is True
    assert coins.balance(1) == 150
    assert award(coins, 1, 100, chat=2) is True  # گروه دیگه
    assert coins.balance(1) == 250
    assert coins.total_in_circulation() == 250


def test_daily_award_is_idempotent():
    svc, results, coins, clock, db = make()
    assert award(coins, 1, 150) is True
    assert award(coins, 1, 150) is False      # همون روز/گروه/کاربر
    assert coins.balance(1) == 150
    assert len(coins.history(1)) == 1


def test_same_user_can_be_awarded_on_other_days_and_chats():
    svc, results, coins, clock, db = make()
    assert award(coins, 1, 150, period="2026-10-18")
    assert award(coins, 1, 150, period="2026-10-19")
    assert award(coins, 1, 50, period="2026-10-18", chat=2)
    assert coins.balance(1) == 350


def test_history_is_newest_first_and_limited():
    svc, results, coins, clock, db = make()
    for i in range(7):
        award(coins, 1, 10 + i, period=f"2026-10-{10 + i}")
    h = coins.history(1, limit=3)
    assert [e.amount for e in h] == [16, 15, 14]
    assert h[0].kind == "daily_rank" and h[0].rank == 1 and h[0].chat_id == 1
    assert coins.history(999) == []


def test_wallet_never_goes_negative_and_rolls_back():
    svc, results, coins, clock, db = make()
    award(coins, 1, 50)
    with pytest.raises(sqlite3.IntegrityError):
        award(coins, 1, -100, kind="spend", period="x")  # خرج بیشتر از موجودی
    assert coins.balance(1) == 50
    assert len(coins.history(1)) == 1  # تراکنش ناموفق ثبت نشده


def test_spending_within_balance_works():
    svc, results, coins, clock, db = make()
    award(coins, 1, 150)
    assert award(coins, 1, -100, kind="spend", period="shop1", chat=0, rank=None)
    assert coins.balance(1) == 50


def test_meta_roundtrip():
    svc, results, coins, clock, db = make()
    assert coins.get_meta("k") is None
    coins.set_meta("k", "a")
    coins.set_meta("k", "b")
    assert coins.get_meta("k") == "b"


# ---------- زمان و پنجره‌ی روز ----------

def test_prizes_are_150_100_50():
    assert PRIZES == (150, 100, 50)


def test_day_window_is_local_midnight_to_midnight():
    svc, *_ = make()
    start, end = svc.day_window(D1)
    assert end - start == 86400
    assert datetime.fromtimestamp(start, TZ).hour == 0 and datetime.fromtimestamp(start, TZ).day == 18
    assert datetime.fromtimestamp(end, TZ).day == 19


def test_today_changes_exactly_at_local_midnight():
    svc, results, coins, clock, db = make()
    clock.t = at(D1, 23, 59, 59)
    assert svc.today() == D1
    clock.t = at(D2, 0, 0, 0)
    assert svc.today() == D2
    assert svc.today_start() == at(D2)


def test_seconds_until_reset():
    svc, results, coins, clock, db = make()
    clock.t = at(D1, 21, 0, 0)
    assert svc.seconds_until_reset() == 3 * 3600
    clock.t = at(D1, 23, 59, 30)
    assert svc.seconds_until_reset() == 30


# ---------- جایزه‌ی روزانه ----------

def seed_day(results, chat=1, day=D1):
    t = at(day, 15)
    for _ in range(3):
        win(results, chat, 1, t)        # A: ۳ برد
    for _ in range(2):
        win(results, chat, 2, t, loser=1)  # B: ۲ برد
    win(results, chat, 3, t)            # C: ۱ برد
    add(results, chat, "ttt", None, t, players=((4, "D"), (99, "X")))  # D فقط مساوی کرده (برد ندارد)


def test_top_three_get_150_100_50():
    svc, results, coins, clock, db = make()
    seed_day(results)
    awards = svc.settle_day(D1)
    assert [(a.rank, a.user_id, a.amount) for a in awards] == [(1, 1, 150), (2, 2, 100), (3, 3, 50)]
    assert (coins.balance(1), coins.balance(2), coins.balance(3)) == (150, 100, 50)
    assert coins.balance(4) == 0   # بدون برد جایزه‌ای نیست
    assert awards[0].name == "A" and awards[0].chat_id == 1


def test_fewer_than_three_winners_gets_fewer_awards():
    svc, results, coins, clock, db = make()
    win(results, 1, 1, at(D1, 10))
    awards = svc.settle_day(D1)
    assert [(a.rank, a.amount) for a in awards] == [(1, 150)]


def test_nobody_wins_when_only_draws():
    svc, results, coins, clock, db = make()
    add(results, 1, "ttt", None, at(D1, 10))
    assert svc.settle_day(D1) == []
    assert coins.total_in_circulation() == 0


def test_tie_is_broken_by_fewer_games_then_id():
    svc, results, coins, clock, db = make()
    t = at(D1, 10)
    win(results, 1, 1, t)                              # A: ۱ برد از ۱ بازی
    win(results, 1, 2, t)
    add(results, 1, "ttt", None, t, players=((2, "B"), (99, "X")))  # B: ۱ برد از ۲ بازی
    awards = svc.settle_day(D1)
    assert [a.user_id for a in awards] == [1, 2]


def test_each_chat_has_its_own_podium_and_user_can_win_in_both():
    svc, results, coins, clock, db = make()
    seed_day(results, chat=1)
    win(results, 2, 3, at(D1, 16))  # C توی گروه ۲ تنهاست و می‌بره
    awards = svc.settle_day(D1)
    by_chat = {c: [(a.rank, a.user_id) for a in awards if a.chat_id == c] for c in (1, 2)}
    assert by_chat[1] == [(1, 1), (2, 2), (3, 3)]
    assert by_chat[2] == [(1, 3)]
    assert coins.balance(3) == 50 + 150  # از هر دو گروه


def test_only_that_days_results_count():
    svc, results, coins, clock, db = make()
    win(results, 1, 1, at(D1, 23, 59, 59))
    win(results, 1, 2, at(D2, 0, 0, 0))
    awards = svc.settle_day(D1)
    assert [a.user_id for a in awards] == [1]
    awards2 = svc.settle_day(D2)
    assert [a.user_id for a in awards2] == [2]


def test_settle_is_idempotent():
    svc, results, coins, clock, db = make()
    seed_day(results)
    assert len(svc.settle_day(D1)) == 3
    assert svc.settle_day(D1) == []
    assert (coins.balance(1), coins.balance(2), coins.balance(3)) == (150, 100, 50)


def test_empty_day_is_fine():
    svc, results, coins, clock, db = make()
    assert svc.settle_day(D1) == []
    assert coins.get_meta("ycoin.last_settled_day") == "2026-10-18"


# ---------- روزهای معوق و اولین اجرا ----------

def test_first_run_bootstraps_without_back_pay():
    svc, results, coins, clock, db = make(at(D2, 12))
    win(results, 1, 1, at(D1, 10))      # بازی دیروز، قبل از وجود سیستم
    assert svc.pending_days() == []     # اولین اجرا: برای گذشته جایزه‌ای نیست
    assert coins.get_meta("ycoin.last_settled_day") == "2026-10-18"


def test_tonight_awards_todays_games_after_first_start():
    svc, results, coins, clock, db = make(at(D1, 15))
    assert svc.run_due() == []          # راه‌اندازی وسط روز
    win(results, 1, 1, at(D1, 16))
    assert svc.run_due() == []          # هنوز نیمه‌شب نشده
    clock.t = at(D2, 0, 0, 30)
    done = svc.run_due()
    assert [(d, [(a.user_id, a.amount) for a in aw]) for d, aw in done] == [(D1, [(1, 150)])]
    assert svc.run_due() == []          # دوباره حساب نمی‌شه


def test_catch_up_after_downtime_runs_each_day_in_order():
    svc, results, coins, clock, db = make(at(D1, 12))
    svc.run_due()
    win(results, 1, 1, at(D1, 13))
    win(results, 1, 2, at(D2, 13))
    clock.t = at(D3, 1)                 # بات ۲ شب خاموش بوده
    done = svc.run_due()
    assert [d for d, _ in done] == [D1, D2]
    assert coins.balance(1) == 150 and coins.balance(2) == 150


def test_catch_up_is_capped():
    svc, results, coins, clock, db = make(at(D1, 12))
    svc.run_due()
    clock.t = at(D1 + timedelta(days=100), 1)
    days = svc.pending_days()
    assert len(days) == MAX_CATCHUP_DAYS
    assert days[-1] == D1 + timedelta(days=99)


# ---------- زمان‌بند و اعلام ----------

class FakeBot:
    def __init__(self, fail_chats=()):
        self.sent = []
        self.fail_chats = set(fail_chats)

    async def send_message(self, chat_id, text):
        if chat_id in self.fail_chats:
            raise RuntimeError("bot was kicked")
        self.sent.append((chat_id, text))


def awards_for_two_chats():
    return [
        Award(1, 2, 20, "Reza", 100), Award(1, 1, 10, "Ali", 150), Award(1, 3, 30, "Sara", 50),
        Award(2, 1, 10, "Ali", 150),
    ]


def test_announce_sends_one_message_per_chat_sorted_by_rank():
    bot = FakeBot()
    assert asyncio.run(announce(bot, awards_for_two_chats(), delay=0)) == 2
    chats = {c: t for c, t in bot.sent}
    assert set(chats) == {1, 2}
    text = chats[1]
    assert text.index("Ali") < text.index("Reza") < text.index("Sara")
    assert "+۱۵۰ Y-Coin" in text and "+۱۰۰ Y-Coin" in text and "+۵۰ Y-Coin" in text
    assert "tg://" not in text


def test_announce_survives_a_failing_chat():
    bot = FakeBot(fail_chats={1})
    assert asyncio.run(announce(bot, awards_for_two_chats(), delay=0)) == 1
    assert [c for c, _ in bot.sent] == [2]


def test_tick_announces_only_yesterdays_awards():
    svc, results, coins, clock, db = make(at(D1, 12))
    svc.run_due()
    win(results, 1, 1, at(D1, 13))
    win(results, 1, 2, at(D2, 13))
    clock.t = at(D3, 1)  # دو روز عقب‌افتاده
    bot = FakeBot()
    assert asyncio.run(tick(bot, svc, delay=0)) == 2     # هر دو روز جایزه گرفتن
    assert len(bot.sent) == 1                            # ولی فقط برای «دیروز» (D2) اعلام شد
    assert "Ali" not in bot.sent[0][1] and "B" in bot.sent[0][1]


def test_tick_with_nothing_to_do_sends_nothing():
    svc, results, coins, clock, db = make(at(D1, 12))
    bot = FakeBot()
    assert asyncio.run(tick(bot, svc, delay=0)) == 0
    assert bot.sent == []


def test_tick_midnight_flow_end_to_end():
    svc, results, coins, clock, db = make(at(D1, 12))
    asyncio.run(tick(FakeBot(), svc, delay=0))
    seed_day(results, day=D1)
    clock.t = at(D1, 23, 59, 59)
    bot = FakeBot()
    asyncio.run(tick(bot, svc, delay=0))
    assert bot.sent == []                    # هنوز نیمه‌شب نشده
    clock.t = at(D2, 0, 0, 1)
    asyncio.run(tick(bot, svc, delay=0))
    assert len(bot.sent) == 1 and "پایان روز" in bot.sent[0][1]
    asyncio.run(tick(bot, svc, delay=0))
    assert len(bot.sent) == 1                # تکرار نمی‌شه
    assert coins.balance(1) == 150


# ---------- سرویس آمار روزانه ----------

def make_stats(start=None):
    svc, results, coins, clock, db = make(start)
    stats = StatsService()
    stats.bind(results, ycoin=svc)
    return stats, svc, results, coins, clock


def test_top_shows_only_today_and_has_reset_timer():
    stats, svc, results, coins, clock = make_stats(at(D2, 21))
    win(results, 1, 1, at(D1, 15))    # دیروز
    win(results, 1, 2, at(D2, 10))    # امروز
    board = asyncio.run(stats.top(None, 1))
    ids = [r.user_id for r in board.rows]
    assert ids[0] == 2 and 1 not in ids      # فقط بازی امروز؛ برد دیروزِ ۱ حساب نمی‌شه
    assert board.total_games == 1
    assert board.reset_in == 3 * 3600


def test_board_resets_at_midnight_but_data_is_kept():
    stats, svc, results, coins, clock = make_stats(at(D1, 23, 59))
    win(results, 1, 1, at(D1, 20))
    assert asyncio.run(stats.top(None, 1)).rows != []
    clock.t = at(D2, 0, 1)
    assert asyncio.run(stats.top(None, 1)).rows == []     # جدول خالی شد
    assert results.count() == 1                           # ولی هیچ داده‌ای پاک نشده
    assert results.user_stats(1).wins == 1                # آمار کل تاریخچه سر جاشه


def test_report_has_lifetime_stats_todays_rank_and_balance():
    stats, svc, results, coins, clock = make_stats(at(D2, 12))
    win(results, 1, 1, at(D1, 15))
    win(results, 1, 1, at(D2, 10))
    win(results, 1, 2, at(D2, 11))
    award(coins, 1, 150)
    rep = asyncio.run(stats.report(1, 1))
    assert rep.overall.played == 2 and rep.overall.wins == 2   # کل تاریخچه
    assert rep.in_chat.played == 1                             # فقط امروز
    assert rep.chat_rank == (1, 3)   # کاربر ۱، کاربر ۲ و حریف‌ها؛ برد و بازی برابر ← آیدی کمتر اول
    assert rep.balance == 150 and rep.in_group is True
    private = asyncio.run(stats.report(1, None))
    assert private.in_group is False and private.chat_rank is None


def test_best_popup_data_is_today_only():
    stats, svc, results, coins, clock = make_stats(at(D2, 12))
    win(results, 1, 1, at(D1, 15))
    win(results, 1, 2, at(D2, 10))
    rep = asyncio.run(stats.best(None, 1, 1))
    ids = [s.user_id for s in rep.top]
    assert ids[0] == 2 and 1 not in ids
    assert rep.you is None and rep.rank is None   # کاربر ۱ امروز بازی نکرده


def test_wallet():
    stats, svc, results, coins, clock = make_stats()
    award(coins, 1, 150)
    award(coins, 1, 100, period="2026-10-19", rank=2)
    balance, history = asyncio.run(stats.wallet(1))
    assert balance == 250 and [e.amount for e in history] == [100, 150]


# ---------- متن‌ها ----------

def test_format_duration():
    assert format_duration(3 * 3600 + 10 * 60) == "۳ ساعت و ۱۰ دقیقه"
    assert format_duration(2 * 3600) == "۲ ساعت"
    assert format_duration(45 * 60) == "۴۵ دقیقه"
    assert format_duration(20) == "کمتر از یک دقیقه"


def test_prizes_and_reset_lines():
    assert "🥇 ۱۵۰" in prizes_line() and "🥈 ۱۰۰" in prizes_line() and "🥉 ۵۰" in prizes_line()
    assert "Y-Coin" in prizes_line()
    assert "۲ ساعت" in reset_line(2 * 3600)


def test_announce_text_escapes_names_and_is_rtl():
    text = announce_text([Award(1, 1, 5, "<b>x</b>&", 150)])
    assert "<b>x</b>&" not in text and "&lt;b&gt;x&lt;/b&gt;&amp;" in text
    assert "ریست شد" in text
    for line in text.splitlines():
        assert line == "" or line.startswith(RLM)


def stat(uid, name, played, wins, draws):
    return PlayerStats(uid, name, played, wins, draws)


def test_daily_leaderboard_header_prizes_and_timer():
    board = Leaderboard([stat(1, "Ali", 3, 2, 0)], total_games=3, reset_in=3 * 3600 + 600)
    text = leaderboard_text(None, board, "Group")
    assert "جدول امروز" in text.splitlines()[0]
    assert "🎁 جایزه‌ی امشب" in text and "ریست جدول: ۳ ساعت و ۱۰ دقیقه دیگه" in text


def test_daily_leaderboard_empty_shows_prizes_and_timer():
    text = leaderboard_text(None, Leaderboard([], 0, reset_in=600), "G")
    assert "امروز هنوز بازی‌ای ثبت نشده" in text
    assert "🎁" in text and "۱۰ دقیقه" in text


def test_all_time_board_has_no_prizes_or_timer():
    text = leaderboard_text(None, Leaderboard([stat(1, "Ali", 3, 2, 0)], 3), "G")
    assert "جدول امتیاز" in text.splitlines()[0]
    assert "🎁" not in text and "ریست جدول" not in text


def test_me_text_shows_balance():
    rep = UserReport(stat(1, "A", 2, 1, 0), {"ttt": stat(1, "A", 2, 1, 0)}, None, None, balance=450)
    text = me_text("A", rep)
    assert "💰 موجودی: <b>۴۵۰</b> Y-Coin" in text


def test_me_text_in_group_without_games_today():
    rep = UserReport(stat(1, "A", 2, 1, 0), {"ttt": stat(1, "A", 2, 1, 0)}, None, None, balance=0, in_group=True)
    assert "امروز هنوز توی این گروه بازی نکردی" in me_text("A", rep)


def test_coin_text_with_history():
    svc, results, coins, clock, db = make()
    award(coins, 7, 150, period="2026-10-18", rank=1)
    award(coins, 7, 50, period="2026-10-19", rank=3)
    text = coin_text("Mamad", 200, coins.history(7))
    assert "موجودی: <b>۲۰۰</b> Y-Coin" in text
    assert "➕ ۵۰ — 🥉 رتبه‌ی ۳ روز ۲۰۲۶/۱۰/۱۹" in text
    assert "➕ ۱۵۰ — 🥇 رتبه‌ی ۱ روز ۲۰۲۶/۱۰/۱۸" in text
    assert text.index("۵۰ —") < text.index("۱۵۰ —")  # جدیدترین اول


def test_coin_text_empty_wallet_explains_how_to_earn():
    text = coin_text("Newbie", 0, [])
    assert "هنوز سکه‌ای نگرفتی" in text and "🎁" in text


def test_coin_text_shows_spend_entries():
    svc, results, coins, clock, db = make()
    award(coins, 7, 150)
    coins.award(user_id=7, amount=-100, kind="spend", period="shop", chat_id=0, now=2.0, note="خرید تست")
    assert "➖ ۱۰۰ — خرید تست" in coin_text("M", 50, coins.history(7))
