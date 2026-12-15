import tempfile
from pathlib import Path

import pytest

from games.registry import GameSpec, game_migrations
from storage.db import Database, MigrationError
from storage.results import ResultRow, ResultStore
from storage.sessions import SessionRow, SessionStore


CORE = ["core_0001_init", "core_0002_ycoin", "core_0003_challenges"]


def mem(migrations=()):
    return Database(":memory:", migrations=migrations)


def tables(db):
    return {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}


# ---------- مهاجرت‌ها ----------

def test_core_tables_created():
    db = mem()
    assert {"sessions", "results", "result_players", "_migrations", "challenge_questions", "challenge_suggestions"} <= tables(db)
    assert db.applied_migrations() == CORE


def test_migrations_are_applied_once_and_reopen_is_safe():
    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "sub" / "bot.db")  # پوشه‌ی sub خودکار ساخته می‌شه
        db = Database(path)
        db.close()
        db = Database(path)
        assert db.applied_migrations() == CORE
        db.close()


def test_game_specific_migration_is_applied_independently():
    db = mem([("rps_0001_stats", "CREATE TABLE rps_stats (user_id INTEGER PRIMARY KEY, streak INTEGER)")])
    assert "rps_stats" in tables(db)
    assert db.applied_migrations() == CORE + ["rps_0001_stats"]


def test_new_migration_on_existing_db_applies_only_the_new_one():
    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "bot.db")
        Database(path).close()
        db = Database(path, migrations=[("ttt_0001_x", "CREATE TABLE ttt_x (a INTEGER)")])
        assert "ttt_x" in tables(db)
        assert db.applied_migrations() == CORE + ["ttt_0001_x"]
        db.close()


def test_failing_migration_rolls_back_and_is_not_recorded():
    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "bot.db")
        Database(path).close()
        with pytest.raises(MigrationError):
            Database(path, migrations=[("rps_0001_bad", "CREATE TABLE rps_ok (a INTEGER); CREATE TABLE rps_ok (b INTEGER);")])
        db = Database(path)  # بعد از شکست، دیتابیس سالمه
        assert "rps_ok" not in tables(db)
        assert "rps_0001_bad" not in db.applied_migrations()
        db.close()


def test_failed_migration_closes_the_connection():
    """اگه ساخت Database شکست بخوره، اتصال نباید باز بمونه (روی ویندوز فایل رو قفل می‌کرد)"""
    import sqlite3

    real_connect = sqlite3.connect
    opened = []

    def spy(*args, **kwargs):
        conn = real_connect(*args, **kwargs)
        opened.append(conn)
        return conn

    sqlite3.connect = spy
    try:
        with pytest.raises(MigrationError):
            mem([("rps_0001_bad", "THIS IS NOT SQL")])
    finally:
        sqlite3.connect = real_connect
    assert len(opened) == 1
    with pytest.raises(sqlite3.ProgrammingError):
        opened[0].execute("SELECT 1")  # بسته شده


def test_duplicate_migration_names_rejected():
    with pytest.raises(MigrationError):
        mem([("a_1", "SELECT 1"), ("a_1", "SELECT 2")])


def test_game_migrations_must_use_game_prefix():
    def spec(game_id, migrations):
        return GameSpec(id=game_id, title="t", blurb="b", factory=None, parse_action=None, migrations=migrations)

    ok = {"x": spec("x", (("x_0001_init", "SELECT 1"),))}
    assert game_migrations(ok) == [("x_0001_init", "SELECT 1")]
    bad = {"x": spec("x", (("y_0001_init", "SELECT 1"),))}
    with pytest.raises(ValueError):
        game_migrations(bad)


def test_real_registry_has_no_extra_migrations_yet():
    assert game_migrations() == []


# ---------- تراکنش ----------

def test_transaction_commits_and_rolls_back():
    db = mem()
    with db.transaction() as c:
        c.execute("INSERT INTO sessions VALUES (1,1,'ttt','waiting',1,'a','[]','{}',NULL,NULL,0,0)")
    assert len(db.query("SELECT * FROM sessions")) == 1
    with pytest.raises(RuntimeError):
        with db.transaction() as c:
            c.execute("INSERT INTO sessions VALUES (2,2,'ttt','waiting',1,'a','[]','{}',NULL,NULL,0,0)")
            raise RuntimeError("boom")
    assert len(db.query("SELECT * FROM sessions")) == 1


def test_nested_transaction_only_outer_commits():
    db = mem()
    with pytest.raises(RuntimeError):
        with db.transaction():
            with db.transaction() as c:
                c.execute("INSERT INTO sessions VALUES (1,1,'ttt','waiting',1,'a','[]','{}',NULL,NULL,0,0)")
            raise RuntimeError("outer fails")
    assert db.query("SELECT * FROM sessions") == []


# ---------- SessionStore ----------

def row(chat=1, msg=1, state="waiting", **kw):
    base = dict(
        chat_id=chat, message_id=msg, game_type="ttt", state=state, creator_id=5, creator_name="علی",
        players='[[5, "علی"]]', settings="{}", game_version=None, game_state=None,
        created_at=100.0, updated_at=100.0,
    )
    base.update(kw)
    return SessionRow(**base)


def test_session_upsert_load_delete():
    store = SessionStore(mem())
    store.upsert(row())
    store.upsert(row(msg=2, game_type="rps", settings='{"target": 5}'))
    loaded = store.load_all()
    assert [(r.chat_id, r.message_id) for r in loaded] == [(1, 1), (1, 2)]
    assert loaded[0].creator_name == "علی"
    assert loaded[1].settings == '{"target": 5}'
    store.delete(1, 1)
    assert [r.message_id for r in store.load_all()] == [2]
    store.delete(9, 9)  # حذف چیزی که نیست خطا نمی‌ده
    assert store.count() == 1


def test_session_upsert_updates_in_place_and_keeps_created_at():
    store = SessionStore(mem())
    store.upsert(row(created_at=10.0, updated_at=10.0))
    store.upsert(row(state="in_progress", game_version=1, game_state='{"a":1}', created_at=999.0, updated_at=50.0))
    (r,) = store.load_all()
    assert r.state == "in_progress" and r.game_state == '{"a":1}' and r.game_version == 1
    assert r.updated_at == 50.0
    assert r.created_at == 10.0  # created_at بعد از ساخت عوض نمی‌شه


# ---------- ResultStore ----------

def res(chat=1, msg=1, game="ttt", winner=1, at=100.0, players=None):
    players = players or [(1, "علی", winner == 1), (2, "رضا", winner == 2)]
    return ResultRow(
        chat_id=chat, message_id=msg, game_id=game,
        outcome="draw" if winner is None else "win", winner_id=winner,
        finished_at=at, players=players, settings={"target": 3}, details={"rounds": 4},
    )


def test_result_record_is_idempotent():
    store = ResultStore(mem())
    assert store.record(res()) is True
    assert store.record(res()) is False
    assert store.count() == 1
    assert len(store._db.query("SELECT * FROM result_players")) == 2


def test_result_same_message_in_other_chat_is_separate():
    store = ResultStore(mem())
    assert store.record(res(chat=1, msg=5))
    assert store.record(res(chat=2, msg=5))
    assert store.count() == 2


def test_leaderboard_counts_wins_draws_losses():
    store = ResultStore(mem())
    store.record(res(msg=1, winner=1, at=1))
    store.record(res(msg=2, winner=1, at=2))
    store.record(res(msg=3, winner=2, at=3))
    store.record(res(msg=4, winner=None, at=4))
    board = store.leaderboard("ttt")
    assert [b.user_id for b in board] == [1, 2]
    a, b = board
    assert (a.played, a.wins, a.draws, a.losses) == (4, 2, 1, 1)
    assert (b.played, b.wins, b.draws, b.losses) == (4, 1, 1, 2)
    assert a.name == "علی"


def test_leaderboard_is_per_game_and_per_chat():
    store = ResultStore(mem())
    store.record(res(chat=1, msg=1, game="ttt", winner=1))
    store.record(res(chat=1, msg=2, game="rps", winner=2))
    store.record(res(chat=2, msg=3, game="ttt", winner=2))
    assert [b.user_id for b in store.leaderboard("ttt", chat_id=1)] == [1, 2]
    assert store.leaderboard("ttt", chat_id=1)[0].wins == 1
    assert store.leaderboard("rps")[0].user_id == 2
    assert store.leaderboard("rps", chat_id=2) == []
    assert store.leaderboard("nope") == []


def test_leaderboard_uses_latest_name_and_limit():
    store = ResultStore(mem())
    store.record(res(msg=1, at=1, players=[(1, "قدیمی", True), (2, "x", False)]))
    store.record(res(msg=2, at=2, players=[(1, "جدید", True), (2, "x", False)]))
    top = store.leaderboard("ttt", limit=1)
    assert len(top) == 1
    assert top[0].name == "جدید" and top[0].wins == 2


def test_user_stats():
    store = ResultStore(mem())
    store.record(res(msg=1, game="ttt", winner=1))
    store.record(res(msg=2, game="rps", winner=2))
    store.record(res(msg=3, game="rps", winner=None))
    s = store.user_stats(1)
    assert (s.played, s.wins, s.draws, s.losses) == (3, 1, 1, 1)
    assert store.user_stats(1, "rps").draws == 1
    assert store.user_stats(999) is None


# ---------- آمار و جدول امتیاز (همه‌ی بازی‌ها، فیلتر گروه، رتبه) ----------

def seeded():
    store = ResultStore(mem())
    # گروه ۱: دوز
    store.record(res(chat=1, msg=1, game="ttt", winner=1, at=1))
    store.record(res(chat=1, msg=2, game="ttt", winner=1, at=2))
    store.record(res(chat=1, msg=3, game="ttt", winner=2, at=3))
    # گروه ۱: سنگ‌کاغذ‌قیچی
    store.record(res(chat=1, msg=4, game="rps", winner=2, at=4))
    store.record(res(chat=1, msg=5, game="rps", winner=None, at=5))
    # گروه ۲: دوز با بازیکن‌های دیگه
    store.record(res(chat=2, msg=1, game="ttt", winner=3, at=6,
                     players=[(3, "سارا", True), (4, "دانا", False)]))
    return store


def test_leaderboard_all_games_in_one_chat():
    store = seeded()
    board = store.leaderboard(None, chat_id=1)
    assert [b.user_id for b in board] == [1, 2]  # علی ۲ برد، رضا ۲ برد، ولی علی بازی کمتر نداره...
    a, b = board
    assert (a.played, b.played) == (5, 5)
    assert a.wins == 2 and b.wins == 2
    assert a.draws == 1 and b.draws == 1


def test_leaderboard_all_games_global_includes_other_chats():
    store = seeded()
    ids = [b.user_id for b in store.leaderboard(None)]
    assert set(ids) == {1, 2, 3, 4}


def test_count_with_game_and_chat_filters():
    store = seeded()
    assert store.count() == 6
    assert store.count("ttt") == 4
    assert store.count(None, chat_id=1) == 5
    assert store.count("rps", chat_id=1) == 2
    assert store.count("rps", chat_id=2) == 0


def test_user_stats_with_chat_filter():
    store = seeded()
    assert store.user_stats(1).played == 5
    only_g2 = store.user_stats(3, chat_id=2)
    assert only_g2.played == 1 and only_g2.wins == 1
    assert store.user_stats(1, chat_id=2) is None


def test_user_breakdown_per_game():
    store = seeded()
    b = store.user_breakdown(1)
    assert set(b) == {"ttt", "rps"}
    assert (b["ttt"].played, b["ttt"].wins, b["ttt"].losses) == (3, 2, 1)
    assert (b["rps"].played, b["rps"].wins, b["rps"].draws) == (2, 0, 1)
    assert b["ttt"].name == "علی"
    assert store.user_breakdown(1, chat_id=2) == {}
    assert store.user_breakdown(999) == {}


def test_user_rank_matches_leaderboard_order():
    store = ResultStore(mem())
    import random as _r
    rng = _r.Random(4)
    players = [(i, f"p{i}") for i in range(1, 9)]
    for msg in range(60):
        a, b = rng.sample(players, 2)
        winner = rng.choice([a[0], b[0], None])
        store.record(res(chat=1, msg=msg, game="ttt", winner=winner, at=msg,
                         players=[(a[0], a[1], winner == a[0]), (b[0], b[1], winner == b[0])]))
    board = store.leaderboard(None, chat_id=1, limit=100)
    for i, entry in enumerate(board):
        assert store.user_rank(entry.user_id, chat_id=1) == (i + 1, len(board))


def test_user_rank_none_for_unknown_user_and_filters():
    store = seeded()
    assert store.user_rank(999) is None
    assert store.user_rank(3, chat_id=1) is None  # توی گروه ۱ بازی نکرده
    assert store.user_rank(3, chat_id=2) == (1, 2)
    assert store.user_rank(1, "rps", chat_id=1)[1] == 2


def test_existing_phase6_database_upgrades_with_ycoin_tables():
    """دیتابیسی که فقط مهاجرت اول رو داشته (نسخه‌ی قبل از Y-Coin) با باز شدن ارتقا پیدا می‌کنه و داده‌ها سالم می‌مونن"""
    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "bot.db")
        db = Database(path)
        ResultStore(db).record(res(msg=1, winner=1))
        db.query("SELECT 1")
        with db.transaction() as c:  # شبیه‌سازی دیتابیس قدیمی
            c.execute("DROP TABLE coin_wallets")
            c.execute("DROP TABLE coin_ledger")
            c.execute("DROP TABLE coin_meta")
            c.execute("DELETE FROM _migrations WHERE name = 'core_0002_ycoin'")
            c.execute("DROP TABLE challenge_questions")
            c.execute("DROP TABLE challenge_suggestions")
            c.execute("DELETE FROM _migrations WHERE name = 'core_0003_challenges'")
        db.close()
        db = Database(path)
        assert {"coin_wallets", "coin_ledger", "coin_meta", "challenge_questions", "challenge_suggestions"} <= tables(db)
        assert db.applied_migrations() == CORE
        assert ResultStore(db).count() == 1
        db.close()
