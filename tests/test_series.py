import random

import pytest

from games.base import GameFinished, InvalidMove, NotYourTurn
from games.series import Series
from games.tictactoe import TicTacToe

A, B = 111, 222

# دنباله‌هایی که روی دور اول (نفر اول X) برنده‌ی X رو مشخص می‌کنن؛ X سطر بالا رو می‌گیره
X_WINS = [0, 3, 1, 4, 2]
DRAW = [0, 1, 2, 4, 3, 5, 7, 6, 8]


def make_round(order):
    return TicTacToe(order[0], order[1])


def new_series(target=3):
    return Series("ttt", (A, B), target, make_round, TicTacToe.from_dict)


def play_round(s: Series, cells):
    for c in cells:
        s.play(s.current_player, c)


# ---------- ساخت ----------

def test_initial_state():
    s = new_series(5)
    assert s.players == (A, B)
    assert s.scores == {A: 0, B: 0}
    assert s.round_no == 1
    assert s.rounds_played == 0
    assert s.last_round is None
    assert not s.is_finished and s.winner is None and s.result() is None
    assert s.current_player == A  # نفر اول دور اول شروع می‌کنه
    assert s.game_id == "ttt"


def test_bad_arguments():
    with pytest.raises(ValueError):
        Series("ttt", (1, 1), 3, make_round, TicTacToe.from_dict)
    with pytest.raises(ValueError):
        Series("ttt", (1, 2), 0, make_round, TicTacToe.from_dict)


# ---------- تک‌دست (target = 1) ----------

def test_single_game_win_finishes_match():
    s = new_series(1)
    play_round(s, X_WINS)
    assert s.is_finished and s.winner == A
    assert s.scores == {A: 1, B: 0}
    assert s.rounds_played == 1
    assert s.current_player is None


def test_single_game_draw_finishes_match_as_draw():
    s = new_series(1)
    play_round(s, DRAW)
    assert s.is_finished and s.winner is None
    r = s.result()
    assert r.winner is None and r.details["rounds"] == 1


def test_play_after_finish_rejected():
    s = new_series(1)
    play_round(s, X_WINS)
    with pytest.raises(GameFinished):
        s.play(A, 8)


# ---------- چنددوری ----------

def test_win_gives_point_and_starts_new_round():
    s = new_series(3)
    play_round(s, X_WINS)
    assert s.scores == {A: 1, B: 0}
    assert not s.is_finished
    assert s.round_no == 2 and s.rounds_played == 1
    assert s.round.board == [None] * 9  # صفحه‌ی تازه
    assert s.last_round.winner == A
    assert s.last_round.state["board"][0] == "X"  # صفحه‌ی دور قبل ذخیره شده


def test_starter_alternates_every_round():
    s = new_series(5)
    assert s.round.player_x == A and s.current_player == A
    play_round(s, X_WINS)           # A برد
    assert s.round.player_x == B and s.current_player == B  # دور ۲: B اول و ❌
    play_round(s, X_WINS)           # حالا B (X) برد
    assert s.round.player_x == A and s.current_player == A  # دور ۳ دوباره A


def test_draw_gives_no_point_and_round_is_replayed():
    s = new_series(3)
    play_round(s, DRAW)
    assert s.scores == {A: 0, B: 0}
    assert not s.is_finished
    assert s.round_no == 2
    assert s.last_round.winner is None


def test_first_to_target_wins_the_match():
    # شماره‌ی دور با دور مساوی هم جلو می‌ره؛ دورهای فرد A اول (❌) و دورهای زوج B اوله
    s = new_series(3)
    play_round(s, X_WINS)   # دور ۱: A=X می‌بره ← A:1
    play_round(s, DRAW)     # دور ۲: مساوی، بی‌امتیاز
    play_round(s, X_WINS)   # دور ۳: A=X می‌بره ← A:2
    play_round(s, X_WINS)   # دور ۴: B=X می‌بره ← B:1
    assert s.scores == {A: 2, B: 1} and not s.is_finished
    play_round(s, X_WINS)   # دور ۵: A=X می‌بره ← A:3 ← تموم
    assert s.is_finished and s.winner == A
    assert s.scores == {A: 3, B: 1}
    assert s.rounds_played == 5
    assert s.round.is_finished  # صفحه‌ی آخرین دور برای نمایش مونده


def test_result_for_scoring():
    s = new_series(3)
    while not s.is_finished:
        play_round(s, X_WINS)
    r = s.result()
    assert r is not None and r.game_id == "ttt"
    assert set(r.players) == {A, B}
    assert r.details["target"] == 3
    assert r.details["rounds"] == s.rounds_played
    assert r.details["scores"] == s.scores


# ---------- خطاها چیزی رو عوض نمی‌کنن ----------

def test_invalid_moves_propagate_and_change_nothing():
    s = new_series(3)
    s.play(A, 4)
    snapshot = s.to_dict()
    with pytest.raises(InvalidMove):
        s.play(B, 4)       # خونه‌ی پر
    with pytest.raises(NotYourTurn):
        s.play(A, 0)       # نوبت A نیست
    with pytest.raises(NotYourTurn):
        s.play(999, 0)     # تماشاچی
    assert s.to_dict() == snapshot


# ---------- ذخیره و بازیابی ----------

def load(data):
    return Series.from_dict(data, make_round, TicTacToe.from_dict)


def test_roundtrip_mid_series():
    s = new_series(5)
    play_round(s, X_WINS)
    s.play(s.current_player, 4)
    s2 = load(s.to_dict())
    assert s2.scores == s.scores and s2.round_no == s.round_no
    assert s2.round.board == s.round.board
    assert s2.last_round == s.last_round
    assert s2.current_player == s.current_player
    s2.play(s2.current_player, 0)  # بعد از بازیابی ادامه می‌ده


def test_roundtrip_finished():
    s = new_series(1)
    play_round(s, X_WINS)
    s2 = load(s.to_dict())
    assert s2.is_finished and s2.winner == A
    assert s2.result() == s.result()


def test_wrap_old_single_round_game_in_progress():
    old = TicTacToe(A, B)
    old.move(A, 4)
    s = Series.from_single_round("ttt", old, make_round, TicTacToe.from_dict)
    assert s.target_wins == 1 and not s.is_finished
    assert s.current_player == B
    s.play(B, 0)
    assert s.round.board[0] == "O"


def test_wrap_old_finished_games():
    won = TicTacToe(A, B)
    for c in X_WINS:
        won.move(won.current_player, c)
    s = Series.from_single_round("ttt", won, make_round, TicTacToe.from_dict)
    assert s.is_finished and s.winner == A and s.scores[A] == 1

    drawn = TicTacToe(A, B)
    for c in DRAW:
        drawn.move(drawn.current_player, c)
    s = Series.from_single_round("ttt", drawn, make_round, TicTacToe.from_dict)
    assert s.is_finished and s.winner is None


# ---------- تست تصادفی ----------

def test_random_series_always_consistent():
    rng = random.Random(3)
    for _ in range(300):
        target = rng.choice([1, 3, 5])
        s = new_series(target)
        for _ in range(400):
            if s.is_finished:
                break
            cell = rng.randrange(-1, 10)
            who = rng.choice([A, B, 999])
            try:
                s.play(who, cell)
            except (InvalidMove, NotYourTurn):
                pass
        if s.is_finished:
            if target == 1:
                assert s.rounds_played == 1
            if s.winner is not None:
                assert s.scores[s.winner] == target
                assert s.scores[s.opponent_of(s.winner)] < target
        assert max(s.scores.values()) <= target
        assert s.rounds_played >= sum(s.scores.values())
