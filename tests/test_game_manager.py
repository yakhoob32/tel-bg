import random

import pytest

from games.tictactoe import TicTacToe
from services.game_manager import (
    AlreadyJoined,
    GameManager,
    NotCreator,
    NotPlaying,
    NotWaiting,
    OpenLobbyExists,
    Player,
    SessionExists,
    SessionState,
    Ttl,
)

A = Player(1, "علی")
B = Player(2, "رضا")
C = Player(3, "سارا")


def mgr(seed: int = 1) -> GameManager:
    return GameManager(rng=random.Random(seed))


def test_create_and_get():
    m = mgr()
    s = m.create(100, 5, "ttt", A)
    assert m.get(100, 5) is s
    assert s.state == SessionState.WAITING
    assert s.players == []
    assert s.creator == A
    assert m.get(100, 6) is None


def test_duplicate_session_rejected():
    m = mgr()
    m.create(100, 5, "ttt", A)
    with pytest.raises(SessionExists):
        m.create(100, 5, "ttt", B)
    assert len(m) == 1


def test_same_message_id_in_different_chats_are_separate():
    m = mgr()
    s1 = m.create(100, 5, "ttt", A)
    s2 = m.create(200, 5, "ttt", B)
    assert s1 is not s2
    assert len(m) == 2


def test_multiple_sessions_in_one_chat():
    m = mgr()
    m.create(100, 5, "ttt", A)
    m.create(100, 6, "ttt", B)
    assert len(m) == 2


def test_join_flow_starts_game_on_second_player():
    m = mgr()
    s = m.create(100, 5, "ttt", A)
    assert m.join(s, A) is False
    assert s.state == SessionState.WAITING
    assert s.game is None
    assert m.join(s, B) is True
    assert s.state == SessionState.IN_PROGRESS
    assert isinstance(s.game.round, TicTacToe)
    assert set(s.game.players) == {A.id, B.id}


def test_duplicate_join_rejected():
    m = mgr()
    s = m.create(100, 5, "ttt", A)
    m.join(s, A)
    with pytest.raises(AlreadyJoined):
        m.join(s, A)
    assert len(s.players) == 1
    assert s.state == SessionState.WAITING


def test_third_player_rejected_after_start():
    m = mgr()
    s = m.create(100, 5, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    with pytest.raises(NotWaiting):
        m.join(s, C)
    assert len(s.players) == 2


def test_creator_does_not_have_to_play():
    m = mgr()
    s = m.create(100, 5, "ttt", A)
    m.join(s, B)
    m.join(s, C)
    assert set(s.game.players) == {B.id, C.id}


def test_x_and_o_assignment_is_random_but_valid():
    first_players = set()
    for seed in range(50):
        m = mgr(seed)
        s = m.create(1, 1, "ttt", A)
        m.join(s, A)
        m.join(s, B)
        assert s.game.current_player in (A.id, B.id)
        first_players.add(s.game.round.player_x)
    assert first_players == {A.id, B.id}  # هر دو حالت دیده می‌شه


def test_first_move_belongs_to_x():
    m = mgr()
    s = m.create(1, 1, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    assert s.game.current_player == s.game.round.player_x


def test_cancel_by_creator():
    m = mgr()
    s = m.create(100, 5, "ttt", A)
    m.join(s, B)
    m.cancel(s, A.id)
    assert s.state == SessionState.CANCELLED
    assert m.get(100, 5) is None
    with pytest.raises(NotWaiting):
        m.join(s, C)


def test_cancel_by_non_creator_rejected():
    m = mgr()
    s = m.create(100, 5, "ttt", A)
    with pytest.raises(NotCreator):
        m.cancel(s, B.id)
    assert s.state == SessionState.WAITING
    assert m.get(100, 5) is s


def test_cancel_after_start_rejected():
    m = mgr()
    s = m.create(100, 5, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    with pytest.raises(NotWaiting):
        m.cancel(s, A.id)
    assert s.state == SessionState.IN_PROGRESS


def test_remove():
    m = mgr()
    s = m.create(100, 5, "ttt", A)
    m.remove(s)
    assert m.get(100, 5) is None
    m.remove(s)  # حذف دوباره خطا نمی‌ده
    assert len(m) == 0


# ---------- حرکت ----------

from games.tictactoe import GameFinished, InvalidMove, NotYourTurn, Status  # noqa: E402


def started(seed: int = 1):
    m = mgr(seed)
    s = m.create(100, 5, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    return m, s


def play_cells(m, s, cells):
    for c in cells:
        m.play(s, s.game.current_player, c)


def test_play_before_start_rejected():
    m = mgr()
    s = m.create(100, 5, "ttt", A)
    with pytest.raises(NotPlaying):
        m.play(s, A.id, 0)


def test_play_wrong_turn_and_spectator():
    m, s = started()
    other = B.id if s.game.current_player == A.id else A.id
    with pytest.raises(NotYourTurn):
        m.play(s, other, 0)
    with pytest.raises(NotYourTurn):
        m.play(s, C.id, 0)
    assert s.game.round.board == [None] * 9


def test_play_taken_cell():
    m, s = started()
    m.play(s, s.game.current_player, 4)
    with pytest.raises(InvalidMove):
        m.play(s, s.game.current_player, 4)


def test_full_game_win_sets_finished():
    m, s = started()
    play_cells(m, s, [0, 3, 1, 4, 2])
    assert s.state == SessionState.FINISHED
    assert s.game.round.status == Status.WON
    assert s.game.winner == s.game.round.player_x


def test_draw_sets_finished():
    m, s = started()
    play_cells(m, s, [0, 1, 2, 4, 3, 5, 7, 6, 8])
    assert s.state == SessionState.FINISHED
    assert s.game.round.status == Status.DRAW


def test_play_after_finish_rejected():
    m, s = started()
    play_cells(m, s, [0, 3, 1, 4, 2])
    with pytest.raises(GameFinished):
        m.play(s, s.game.round.player_o, 8)


# ---------- لابی جدید (بازی دوباره) و محدودیت لابی باز ----------

def test_create_with_join_creator_makes_creator_first_player():
    m = mgr()
    s = m.create(100, 9, "ttt", B, join_creator=True)
    assert s.players == [B]
    assert s.creator == B
    assert s.state == SessionState.WAITING
    assert m.join(s, A) is True  # نفر دوم که بیاد بازی شروع می‌شه
    assert set(s.game.players) == {A.id, B.id}


def test_creator_cannot_join_twice_after_join_creator():
    m = mgr()
    s = m.create(100, 9, "ttt", B, join_creator=True)
    with pytest.raises(AlreadyJoined):
        m.join(s, B)


def test_rematch_does_not_touch_old_finished_session():
    m, old = started()
    play_cells(m, old, [0, 3, 1, 4, 2])
    new = m.create(100, 77, "ttt", C, join_creator=True)  # هر کسی (حتی تماشاچی) می‌تونه بسازه
    assert old.state == SessionState.FINISHED
    assert old.game.round.status == Status.WON
    assert m.get(100, 5) is old
    assert m.get(100, 77) is new
    assert len(m) == 2


def test_several_rematch_lobbies_from_same_old_result():
    m, old = started()
    play_cells(m, old, [0, 3, 1, 4, 2])
    s1 = m.create(100, 71, "ttt", A, join_creator=True)
    s2 = m.create(100, 72, "ttt", C, join_creator=True)
    d = Player(4, "دوم")
    e = Player(5, "پنجم")
    m.join(s1, B)
    m.join(s2, d)
    assert s1.state == SessionState.IN_PROGRESS and s2.state == SessionState.IN_PROGRESS
    assert m.create(100, 73, "ttt", e, join_creator=True).state == SessionState.WAITING


def test_open_lobby_limit_per_user_per_chat():
    m = mgr()
    m.create(100, 1, "ttt", A, join_creator=True)
    with pytest.raises(OpenLobbyExists):
        m.create(100, 2, "ttt", A, join_creator=True)
    with pytest.raises(OpenLobbyExists):
        m.ensure_can_create(100, A.id)
    # چت دیگه یا کاربر دیگه آزاده
    m.create(200, 1, "ttt", A, join_creator=True)
    m.create(100, 3, "ttt", B, join_creator=True)


def test_open_lobby_limit_released_after_start_or_cancel():
    m = mgr()
    s = m.create(100, 1, "ttt", A, join_creator=True)
    m.join(s, B)  # شروع شد
    m.create(100, 2, "ttt", A, join_creator=True)  # آزاده
    s3 = m.create(100, 3, "ttt", B, join_creator=True)
    m.cancel(s3, B.id)
    m.create(100, 4, "ttt", B, join_creator=True)


# ---------- پاکسازی بازی‌های رها شده ----------

class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def timed(clock):
    return GameManager(rng=random.Random(1), clock=clock, ttl=Ttl(waiting=100, playing=200, finished=300))


def test_waiting_lobby_expires_after_ttl():
    clock = Clock()
    m = timed(clock)
    s = m.create(1, 1, "ttt", A, join_creator=True)
    clock.t = 99
    assert m.expired_candidates() == []
    clock.t = 100
    assert m.expired_candidates() == [s]
    assert m.expire(s) == SessionState.WAITING
    assert s.state == SessionState.EXPIRED
    assert m.get(1, 1) is None
    assert len(m) == 0


def test_activity_resets_timer():
    clock = Clock()
    m = timed(clock)
    s = m.create(1, 1, "ttt", A)
    clock.t = 90
    m.join(s, A)
    clock.t = 150
    assert m.expired_candidates() == []
    clock.t = 190
    assert m.expired_candidates() == [s]


def test_in_progress_expires_and_moves_reset_timer():
    clock = Clock()
    m = timed(clock)
    s = m.create(1, 1, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    clock.t = 150
    m.play(s, s.game.current_player, 0)
    clock.t = 349
    assert m.expired_candidates() == []
    clock.t = 350
    assert m.expire(s) == SessionState.IN_PROGRESS
    assert s.state == SessionState.EXPIRED
    assert s.game is not None  # صفحه برای نمایش نهایی می‌مونه


def test_finished_session_is_dropped_but_state_kept():
    clock = Clock()
    m = timed(clock)
    s = m.create(1, 1, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    play_cells(m, s, [0, 3, 1, 4, 2])
    clock.t = 299
    assert m.expired_candidates() == []
    clock.t = 300
    assert m.expire(s) == SessionState.FINISHED
    assert s.state == SessionState.FINISHED
    assert len(m) == 0


def test_expire_rechecks_before_acting():
    clock = Clock()
    m = timed(clock)
    s = m.create(1, 1, "ttt", A)
    clock.t = 100
    candidates = m.expired_candidates()
    assert candidates == [s]
    m.join(s, A)  # کسی درست قبل از پاکسازی فعالیت کرد
    assert m.expire(s) is None
    assert s.state == SessionState.WAITING
    assert m.get(1, 1) is s


def test_expire_twice_or_unknown_returns_none():
    clock = Clock()
    m = timed(clock)
    s = m.create(1, 1, "ttt", A)
    clock.t = 500
    assert m.expire(s) == SessionState.WAITING
    assert m.expire(s) is None


def test_join_and_play_after_expiry_rejected():
    clock = Clock()
    m = timed(clock)
    s = m.create(1, 1, "ttt", A)
    clock.t = 100
    m.expire(s)
    with pytest.raises(NotWaiting):
        m.join(s, B)
    with pytest.raises(NotPlaying):
        m.play(s, A.id, 0)


def test_expired_lobby_frees_open_lobby_limit():
    clock = Clock()
    m = timed(clock)
    s = m.create(1, 1, "ttt", A, join_creator=True)
    with pytest.raises(OpenLobbyExists):
        m.create(1, 2, "ttt", A, join_creator=True)
    clock.t = 100
    m.expire(s)
    m.create(1, 2, "ttt", A, join_creator=True)


# ---------- سنگ‌کاغذ‌قیچی از طریق GameManager ----------

from games.rps import Choice, RockPaperScissors  # noqa: E402


def rps_started(target=5):
    m = mgr()
    s = m.create(100, 5, "rps", A, settings={"target": target})
    m.join(s, A)
    m.join(s, B)
    return m, s


def test_rps_lobby_keeps_settings_and_builds_game_with_target():
    m, s = rps_started(5)
    assert s.settings == {"target": 5}
    assert isinstance(s.game, RockPaperScissors)
    assert s.game.target_wins == 5
    assert set(s.game.players) == {A.id, B.id}
    assert s.state == SessionState.IN_PROGRESS


def test_rps_settings_are_copied():
    settings = {"target": 3}
    m = mgr()
    s = m.create(100, 5, "rps", A, settings=settings)
    settings["target"] = 10
    m.join(s, A)
    m.join(s, B)
    assert s.game.target_wins == 3


def test_rps_play_through_manager_until_finished():
    m, s = rps_started(3)
    for _ in range(3):
        m.play(s, A.id, Choice.ROCK)
        m.play(s, B.id, Choice.SCISSORS)
    assert s.state == SessionState.FINISHED
    assert s.game.winner == A.id
    assert s.game.result().winner == A.id
    with pytest.raises(GameFinished):
        m.play(s, A.id, Choice.ROCK)


def test_rps_hidden_pick_does_not_change_state():
    m, s = rps_started(3)
    m.play(s, A.id, Choice.PAPER)
    assert s.state == SessionState.IN_PROGRESS
    assert s.game.has_picked(A.id)


def test_rps_spectator_rejected():
    m, s = rps_started(3)
    with pytest.raises(NotYourTurn):
        m.play(s, C.id, Choice.ROCK)


def test_rps_rematch_style_lobby_keeps_target():
    m, old = rps_started(10)
    new = m.create(100, 77, "rps", C, join_creator=True, settings={"target": old.settings["target"]})
    m.join(new, B)
    assert new.game.target_wins == 10


def test_rps_session_expires_like_ttt():
    clock = Clock()
    m = timed(clock)
    s = m.create(1, 1, "rps", A, settings={"target": 3})
    m.join(s, A)
    m.join(s, B)
    clock.t = 200
    assert m.expire(s) == SessionState.IN_PROGRESS
    assert s.game is not None


# ---------- دوز چنددوری و دوز چهارتایی از طریق GameManager ----------

from games.connect_four import ConnectFour  # noqa: E402
from games.series import Series  # noqa: E402


def test_ttt_series_stays_in_progress_after_round_win():
    m = mgr()
    s = m.create(100, 5, "ttt", A, settings={"target": 3})
    m.join(s, A)
    m.join(s, B)
    assert isinstance(s.game, Series) and s.game.target_wins == 3
    play_cells(m, s, [0, 3, 1, 4, 2])  # یه دور برده شد
    assert s.state == SessionState.IN_PROGRESS
    assert max(s.game.scores.values()) == 1
    assert s.game.round.board == [None] * 9


def test_ttt_series_finishes_session_when_target_reached():
    m = mgr()
    s = m.create(100, 5, "ttt", A, settings={"target": 3})
    m.join(s, A)
    m.join(s, B)
    while s.state == SessionState.IN_PROGRESS:
        for c in [0, 3, 1, 4, 2]:
            if s.state != SessionState.IN_PROGRESS:
                break
            m.play(s, s.game.current_player, c)
    assert s.state == SessionState.FINISHED
    assert s.game.winner is not None and s.game.result().winner == s.game.winner


def test_ttt_series_settings_are_copied():
    settings = {"target": 5}
    m = mgr()
    s = m.create(100, 5, "ttt", A, settings=settings)
    settings["target"] = 1
    m.join(s, A)
    m.join(s, B)
    assert s.game.target_wins == 5


def test_c4_game_through_manager():
    m = mgr()
    s = m.create(100, 5, "c4", A)
    m.join(s, A)
    m.join(s, B)
    assert isinstance(s.game, ConnectFour)
    for c in [0, 0, 1, 1, 2, 2, 3]:
        m.play(s, s.game.current_player, c)
    assert s.state == SessionState.FINISHED and s.game.winner == s.game.player_red
    with pytest.raises(GameFinished):
        m.play(s, A.id, 4)


def test_c4_invalid_moves_via_manager():
    m = mgr()
    s = m.create(100, 5, "c4", A)
    m.join(s, A)
    m.join(s, B)
    other = B.id if s.game.current_player == A.id else A.id
    with pytest.raises(NotYourTurn):
        m.play(s, other, 0)
    with pytest.raises(NotYourTurn):
        m.play(s, C.id, 0)
    with pytest.raises(InvalidMove):
        m.play(s, s.game.current_player, 9)
