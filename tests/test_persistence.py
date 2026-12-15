import asyncio
import random
import tempfile
from pathlib import Path

from games.rps import Choice
from services.game_manager import GameManager, Player, SessionState, Ttl
from services.persistence import (
    CorruptRow,
    Persistence,
    result_row_from_session,
    session_from_row,
    session_to_row,
)
from storage.db import Database
from storage.sessions import SessionRow

A = Player(1, "علی")
B = Player(2, "رضا")
C = Player(3, "سارا")


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def make_mgr(mono=None, wall=None, ttl=None):
    mono = mono or Clock(1000.0)
    wall = wall or Clock(1_700_000_000.0)
    return GameManager(rng=random.Random(1), clock=mono, wall=wall, ttl=ttl), mono, wall


def run(coro):
    return asyncio.run(coro)


async def with_persistence(db, mgr, body):
    """persistence رو بالا میاره، body رو اجرا می‌کنه و صف رو کامل می‌نویسه"""
    p = Persistence(db, mgr)
    p.attach()
    await p.start()
    try:
        await body(p)
    finally:
        await p.stop()
    return p


# ---------- تبدیل خالص نشست ↔ ردیف ----------

def test_row_roundtrip_waiting_lobby():
    m, mono, wall = make_mgr()
    s = m.create(10, 20, "rps", A, join_creator=True, settings={"target": 5})
    row = session_to_row(s)
    assert row.game_state is None and row.state == "waiting"
    s2 = session_from_row(row, mono(), wall())
    assert s2.players == [A] and s2.creator == A
    assert s2.settings == {"target": 5}
    assert s2.state == SessionState.WAITING and s2.game is None


def test_row_roundtrip_ttt_in_progress():
    m, mono, wall = make_mgr()
    s = m.create(10, 20, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    m.play(s, s.game.current_player, 4)
    s2 = session_from_row(session_to_row(s), mono(), wall())
    assert s2.state == SessionState.IN_PROGRESS
    assert s2.game.round.board == s.game.round.board
    assert s2.game.round.turn == s.game.round.turn
    assert s2.game.players == s.game.players


def test_row_roundtrip_rps_keeps_hidden_pick():
    m, mono, wall = make_mgr()
    s = m.create(10, 20, "rps", A, settings={"target": 3})
    m.join(s, A)
    m.join(s, B)
    m.play(s, A.id, Choice.ROCK)
    s2 = session_from_row(session_to_row(s), mono(), wall())
    assert s2.game.has_picked(A.id) and not s2.game.has_picked(B.id)
    assert s2.game.target_wins == 3
    m2 = GameManager(rng=random.Random(2))
    m2.restore(s2)
    m2.play(s2, B.id, Choice.SCISSORS)  # بعد از بازیابی ادامه می‌ده
    assert s2.game.scores[A.id] == 1


def test_idle_time_is_preserved_across_restart():
    m, mono, wall = make_mgr()
    s = m.create(1, 1, "ttt", A, join_creator=True)
    row = session_to_row(s)
    # بات ۴۰۰ ثانیه خاموش بوده، و ساعت یکنواخت بعد از ریستارت از صفره
    new_mono, new_wall = Clock(5.0), Clock(wall() + 400)
    s2 = session_from_row(row, new_mono(), new_wall())
    assert new_mono() - s2.updated_at == 400
    assert s2.updated_epoch == s.updated_epoch


def test_long_downtime_makes_lobby_expire_right_after_restore():
    ttl = Ttl(waiting=600)
    m, mono, wall = make_mgr()
    s = m.create(1, 1, "ttt", A, join_creator=True)
    row = session_to_row(s)
    m2, _, _ = make_mgr(Clock(0.0), Clock(wall() + 3600), ttl)
    m2.restore(session_from_row(row, m2.clock_now(), m2.wall_now()))
    assert len(m2.expired_candidates()) == 1


def test_corrupt_rows_are_rejected():
    def base(**kw):
        d = dict(
            chat_id=1, message_id=1, game_type="ttt", state="waiting", creator_id=1, creator_name="a",
            players="[]", settings="{}", game_version=None, game_state=None, created_at=0.0, updated_at=0.0,
        )
        d.update(kw)
        return SessionRow(**d)

    bad = [
        base(game_type="chess"),
        base(state="weird"),
        base(players="not json"),
        base(settings="[]"),
        base(state="in_progress"),                                      # بازی ذخیره نشده
        base(state="in_progress", game_version=1, game_state="{bad"),   # JSON خراب
        base(state="in_progress", game_version=1, game_state='{"type":"x"}'),  # کلیدهای گم‌شده
    ]
    for row in bad:
        try:
            session_from_row(row, 0.0, 0.0)
        except CorruptRow:
            continue
        raise AssertionError(f"باید CorruptRow پرتاب می‌شد: {row}")


def test_result_row_only_for_finished_games():
    m, _, _ = make_mgr()
    s = m.create(1, 1, "rps", A, settings={"target": 1})
    assert result_row_from_session(s) is None
    m.join(s, A)
    m.join(s, B)
    assert result_row_from_session(s) is None
    m.play(s, A.id, Choice.ROCK)
    m.play(s, B.id, Choice.SCISSORS)
    r = result_row_from_session(s)
    assert r.game_id == "rps" and r.outcome == "win" and r.winner_id == A.id
    assert (A.id, "علی", True) in r.players and (B.id, "رضا", False) in r.players
    assert r.settings == {"target": 1} and r.details["target"] == 1


# ---------- سرویس کامل با SQLite واقعی ----------

def test_events_are_saved_and_restored_after_restart():
    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "bot.db")
        mono, wall = Clock(1000.0), Clock(1_700_000_000.0)

        async def phase1():
            db = Database(path)
            m, _, _ = make_mgr(mono, wall)

            async def body(p):
                lobby = m.create(5, 1, "rps", A, join_creator=True, settings={"target": 5})
                game = m.create(5, 2, "ttt", B)
                m.join(game, B)
                m.join(game, C)
                m.play(game, game.game.current_player, 4)
                done = m.create(5, 3, "rps", B, settings={"target": 1})  # A از قبل یه لابی باز داره
                m.join(done, A)
                m.join(done, B)
                m.play(done, A.id, Choice.ROCK)
                m.play(done, B.id, Choice.SCISSORS)
                assert lobby and done.state == SessionState.FINISHED

            await with_persistence(db, m, body)
            db.close()

        run(phase1())

        # «ریستارت»: بات و مدیر جدید، همون فایل
        db = Database(path)
        m2, _, _ = make_mgr(Clock(0.0), Clock(1_700_000_050.0))
        report = Persistence(db, m2).restore()
        assert (report.restored, report.dropped) == (3, 0)
        lobby = m2.get(5, 1)
        assert lobby.state == SessionState.WAITING and lobby.settings == {"target": 5}
        assert lobby.players == [A] and lobby.creator == A
        game = m2.get(5, 2)
        assert game.state == SessionState.IN_PROGRESS
        assert game.game.round.board.count(None) == 8
        done = m2.get(5, 3)
        assert done.state == SessionState.FINISHED and done.game.winner == A.id
        # نتیجه‌ی بازی تموم‌شده دقیقاً یک بار ثبت شده
        p = Persistence(db, m2)
        assert p.results.count() == 1
        assert p.results.leaderboard("rps")[0].user_id == A.id
        db.close()


def test_removed_sessions_are_deleted_from_db():
    db = Database(":memory:")
    m, _, _ = make_mgr()

    async def body(p):
        a = m.create(1, 1, "ttt", A, join_creator=True)
        b = m.create(1, 2, "ttt", B, join_creator=True)
        c = m.create(1, 3, "ttt", C, join_creator=True)
        m.cancel(a, A.id)       # لغو
        m.remove(b)             # حذف دستی
        assert c

    run(with_persistence(db, m, body))
    left = Persistence(db, make_mgr()[0]).sessions.load_all()
    assert [r.message_id for r in left] == [3]


def test_expired_sessions_are_deleted_but_finished_result_is_kept():
    db = Database(":memory:")
    ttl = Ttl(waiting=10, playing=10, finished=10)
    m, mono, _ = make_mgr(ttl=ttl)

    async def body(p):
        lobby = m.create(1, 1, "ttt", A, join_creator=True)
        done = m.create(1, 2, "rps", B, settings={"target": 1})
        m.join(done, B)
        m.join(done, C)
        m.play(done, B.id, Choice.PAPER)
        m.play(done, C.id, Choice.ROCK)
        mono.t += 100
        assert m.expire(lobby) == SessionState.WAITING
        assert m.expire(done) == SessionState.FINISHED

    p = run(with_persistence(db, m, body))
    assert p.sessions.count() == 0
    assert p.results.count() == 1  # نتیجه با پاک شدن نشست از بین نمی‌ره


def test_finished_result_recorded_once_even_with_many_saves():
    db = Database(":memory:")
    m, _, _ = make_mgr()

    async def body(p):
        s = m.create(1, 1, "rps", A, settings={"target": 2})
        m.join(s, A)
        m.join(s, B)
        for _ in range(2):
            m.play(s, A.id, Choice.ROCK)
            m.play(s, B.id, Choice.SCISSORS)

    p = run(with_persistence(db, m, body))
    assert p.results.count() == 1
    stats = p.results.user_stats(A.id, "rps")
    assert (stats.played, stats.wins) == (1, 1)


def test_draw_result_for_ttt():
    db = Database(":memory:")
    m, _, _ = make_mgr()

    async def body(p):
        s = m.create(1, 1, "ttt", A)
        m.join(s, A)
        m.join(s, B)
        for c in [0, 1, 2, 4, 3, 5, 7, 6, 8]:
            m.play(s, s.game.current_player, c)

    p = run(with_persistence(db, m, body))
    b = p.results.leaderboard("ttt")
    assert all(x.draws == 1 and x.wins == 0 for x in b)


def test_stop_flushes_everything_in_order():
    db = Database(":memory:")
    m, _, _ = make_mgr()

    async def body(p):
        for i in range(200):
            s = m.create(1, i, "ttt", Player(1000 + i, f"u{i}"), join_creator=True)
            if i % 2 == 0:
                m.cancel(s, s.creator.id)

    p = run(with_persistence(db, m, body))
    ids = sorted(r.message_id for r in p.sessions.load_all())
    assert ids == [i for i in range(200) if i % 2 == 1]


def test_restore_drops_corrupt_rows_and_keeps_good_ones():
    db = Database(":memory:")
    m, _, _ = make_mgr()
    p = Persistence(db, m)
    good = m.create(1, 1, "ttt", A, join_creator=True)
    p.sessions.upsert(session_to_row(good))
    p.sessions.upsert(SessionRow(1, 2, "chess", "waiting", 1, "x", "[]", "{}", None, None, 0.0, 0.0))
    m2, _, _ = make_mgr()
    report = Persistence(db, m2).restore()
    assert (report.restored, report.dropped) == (1, 1)
    assert m2.get(1, 1) is not None and m2.get(1, 2) is None
    assert [r.message_id for r in p.sessions.load_all()] == [1]  # ردیف خراب از دیتابیس هم پاک شد


def test_listener_errors_do_not_break_the_game():
    m, _, _ = make_mgr()

    def bad(event, session):
        raise RuntimeError("boom")

    m.add_listener(bad)
    s = m.create(1, 1, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    m.play(s, s.game.current_player, 0)
    assert s.state == SessionState.IN_PROGRESS


def test_events_before_start_are_ignored_safely():
    db = Database(":memory:")
    m, _, _ = make_mgr()
    p = Persistence(db, m)
    p.attach()  # بدون start
    m.create(1, 1, "ttt", A)  # نباید خطا بده
    p.detach()
    assert p.sessions.count() == 0


def test_two_games_keep_separate_state_in_same_chat():
    db = Database(":memory:")
    m, _, _ = make_mgr()

    async def body(p):
        t = m.create(7, 1, "ttt", A)
        r = m.create(7, 2, "rps", B, settings={"target": 10})
        m.join(t, A)
        m.join(t, C)
        m.join(r, B)
        m.join(r, C)

    p = run(with_persistence(db, m, body))
    rows = {r.message_id: r for r in p.sessions.load_all()}
    assert rows[1].game_type == "ttt" and '"board"' in rows[1].game_state
    assert rows[2].game_type == "rps" and '"target_wins": 10' in rows[2].game_state


# ---------- دوز چنددوری و دوز چهارتایی ----------

from games.series import Series  # noqa: E402
from games.tictactoe import TicTacToe  # noqa: E402
from games.connect_four import ConnectFour  # noqa: E402


def test_ttt_series_roundtrip_mid_series():
    m, mono, wall = make_mgr()
    s = m.create(1, 1, "ttt", A, settings={"target": 3})
    m.join(s, A)
    m.join(s, B)
    for c in [0, 3, 1, 4, 2]:       # دور اول تموم می‌شه
        m.play(s, s.game.current_player, c)
    m.play(s, s.game.current_player, 4)  # و دور دوم شروع شده
    s2 = session_from_row(session_to_row(s), mono(), wall())
    assert isinstance(s2.game, Series) and s2.game.target_wins == 3
    assert s2.game.scores == s.game.scores
    assert s2.game.round_no == 2
    assert s2.game.round.board == s.game.round.board
    assert s2.game.last_round == s.game.last_round
    assert s2.settings == {"target": 3}


def test_old_v1_tictactoe_rows_still_load_as_single_game_series():
    """ردیف‌هایی که قبل از حالت چنددوری ذخیره شدن (نسخه‌ی ۱ و فقط یه TicTacToe) باید بازیابی بشن"""
    old = TicTacToe(A.id, B.id)
    old.move(A.id, 4)
    row = SessionRow(
        chat_id=1, message_id=1, game_type="ttt", state="in_progress", creator_id=A.id, creator_name="علی",
        players='[[1, "علی"], [2, "رضا"]]', settings="{}", game_version=1,
        game_state=__import__("json").dumps(old.to_dict()), created_at=0.0, updated_at=0.0,
    )
    s = session_from_row(row, 0.0, 0.0)
    assert isinstance(s.game, Series) and s.game.target_wins == 1
    assert s.game.round.board[4] == "X"
    assert s.game.current_player == B.id
    m = GameManager(rng=random.Random(1))
    m.restore(s)
    m.play(s, B.id, 0)
    assert s.game.round.board[0] == "O"


def test_new_ttt_rows_are_saved_as_version_2():
    m, _, _ = make_mgr()
    s = m.create(1, 1, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    row = session_to_row(s)
    assert row.game_version == 2
    assert '"type": "series"' in row.game_state


def test_c4_roundtrip():
    m, mono, wall = make_mgr()
    s = m.create(1, 1, "c4", A)
    m.join(s, A)
    m.join(s, B)
    for c in [3, 3, 4, 2]:
        m.play(s, s.game.current_player, c)
    s2 = session_from_row(session_to_row(s), mono(), wall())
    assert isinstance(s2.game, ConnectFour)
    assert s2.game.board == s.game.board and s2.game.turn == s.game.turn
    assert s2.game.last_move == s.game.last_move


def test_series_result_is_recorded_with_scores():
    db = Database(":memory:")
    m, _, _ = make_mgr()

    async def body(p):
        s = m.create(1, 1, "ttt", A, settings={"target": 3})
        m.join(s, A)
        m.join(s, B)
        while not s.game.is_finished:
            for c in [0, 3, 1, 4, 2]:
                if s.game.is_finished:
                    break
                m.play(s, s.game.current_player, c)

    p = run(with_persistence(db, m, body))
    assert p.results.count("ttt") == 1
    board = p.results.leaderboard("ttt")
    assert board[0].wins == 1 and board[0].played == 1
    row = db.query("SELECT details FROM results")[0]["details"]
    assert '"target": 3' in row and '"scores"' in row


def test_c4_result_recorded():
    db = Database(":memory:")
    m, _, _ = make_mgr()

    async def body(p):
        s = m.create(1, 1, "c4", A)
        m.join(s, A)
        m.join(s, B)
        for c in [0, 0, 1, 1, 2, 2, 3]:
            m.play(s, s.game.current_player, c)

    p = run(with_persistence(db, m, body))
    assert p.results.count("c4") == 1
    assert p.results.leaderboard("c4")[0].wins == 1
