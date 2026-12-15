import random

import pytest

from games.base import GameFinished, InvalidMove, NotYourTurn
from games.rps import BEATS, Choice, AlreadyPicked, RockPaperScissors

P1, P2 = 111, 222
R, P, S = Choice.ROCK, Choice.PAPER, Choice.SCISSORS


def new_game(target: int = 3) -> RockPaperScissors:
    return RockPaperScissors(P1, P2, target_wins=target)


def rnd(g: RockPaperScissors, c1: Choice, c2: Choice) -> None:
    g.play(P1, c1)
    g.play(P2, c2)


# ---------- ساخت بازی ----------

def test_initial_state():
    g = new_game(5)
    assert g.scores == {P1: 0, P2: 0}
    assert g.round_no == 1
    assert g.rounds_played == 0
    assert g.picks == {}
    assert g.last_round is None
    assert g.winner is None
    assert not g.is_finished
    assert g.result() is None
    assert g.players == (P1, P2)


def test_same_players_rejected():
    with pytest.raises(ValueError):
        RockPaperScissors(1, 1)


def test_bad_target_rejected():
    with pytest.raises(ValueError):
        RockPaperScissors(1, 2, target_wins=0)


# ---------- قوانین هر دور (۹ حالت) ----------

@pytest.mark.parametrize("c1", list(Choice))
@pytest.mark.parametrize("c2", list(Choice))
def test_round_outcome_matrix(c1, c2):
    g = new_game(10)
    rnd(g, c1, c2)
    assert g.round_no == 2
    assert g.picks == {}
    assert g.last_round is not None
    if c1 == c2:
        assert g.last_round.winner is None
        assert g.scores == {P1: 0, P2: 0}
    elif BEATS[c1] == c2:
        assert g.last_round.winner == P1
        assert g.scores == {P1: 1, P2: 0}
    else:
        assert g.last_round.winner == P2
        assert g.scores == {P1: 0, P2: 1}


def test_known_rules():
    assert BEATS[R] == S and BEATS[S] == P and BEATS[P] == R


# ---------- انتخاب مخفی ----------

def test_first_pick_is_hidden_and_does_not_resolve():
    g = new_game()
    g.play(P1, R)
    assert g.has_picked(P1)
    assert not g.has_picked(P2)
    assert g.last_round is None
    assert g.scores == {P1: 0, P2: 0}
    assert g.round_no == 1


def test_second_pick_resolves_round():
    g = new_game()
    g.play(P2, S)
    g.play(P1, R)
    assert g.last_round.winner == P1
    assert not g.has_picked(P1) and not g.has_picked(P2)


def test_order_of_picking_does_not_matter():
    a, b = new_game(), new_game()
    a.play(P1, R); a.play(P2, S)
    b.play(P2, S); b.play(P1, R)
    assert a.scores == b.scores
    assert a.last_round.winner == b.last_round.winner == P1


def test_double_pick_rejected_and_keeps_first_choice():
    g = new_game()
    g.play(P1, R)
    with pytest.raises(AlreadyPicked):
        g.play(P1, P)
    assert g.picks == {P1: R}
    g.play(P2, S)
    assert g.last_round.winner == P1  # انتخاب اول (سنگ) حساب شده، نه کاغذ


def test_spectator_rejected():
    g = new_game()
    with pytest.raises(NotYourTurn):
        g.play(999, R)
    assert g.picks == {}


@pytest.mark.parametrize("bad", ["x", "", None, 5, "rock", "R"])
def test_invalid_action_rejected(bad):
    g = new_game()
    with pytest.raises(InvalidMove):
        g.play(P1, bad)
    assert g.picks == {}


def test_parse_action_accepts_enum_and_text():
    assert RockPaperScissors.parse_action("r") == R
    assert RockPaperScissors.parse_action("p") == P
    assert RockPaperScissors.parse_action("s") == S
    assert RockPaperScissors.parse_action(S) == S


# ---------- امتیاز و پایان ----------

def test_draw_gives_no_point_and_game_continues():
    g = new_game(3)
    for _ in range(5):
        rnd(g, R, R)
    assert g.scores == {P1: 0, P2: 0}
    assert g.rounds_played == 5
    assert not g.is_finished


def test_first_to_target_wins():
    g = new_game(3)
    rnd(g, R, S)      # P1: 1
    rnd(g, S, R)      # P2: 1
    rnd(g, P, R)      # P1: 2
    rnd(g, R, R)      # مساوی
    assert not g.is_finished
    rnd(g, S, P)      # P1: 3 ← برد
    assert g.is_finished
    assert g.winner == P1
    assert g.scores == {P1: 3, P2: 1}
    assert g.rounds_played == 5


def test_second_player_can_win():
    g = new_game(3)
    for _ in range(3):
        rnd(g, S, R)
    assert g.winner == P2


def test_target_one_ends_immediately():
    g = new_game(1)
    rnd(g, P, R)
    assert g.is_finished and g.winner == P1


def test_play_after_finish_rejected():
    g = new_game(1)
    rnd(g, P, R)
    with pytest.raises(GameFinished):
        g.play(P1, R)
    with pytest.raises(GameFinished):
        g.play(P2, R)


def test_result_for_scoring():
    g = new_game(3)
    rnd(g, R, R)
    for _ in range(3):
        rnd(g, R, S)
    r = g.result()
    assert r.game_id == "rps"
    assert r.winner == P1
    assert set(r.players) == {P1, P2}
    assert r.details["target"] == 3
    assert r.details["rounds"] == 4
    assert r.details["scores"] == {P1: 3, P2: 0}


def test_opponent_of():
    g = new_game()
    assert g.opponent_of(P1) == P2
    assert g.opponent_of(P2) == P1


# ---------- ذخیره و بازیابی ----------

def test_roundtrip_mid_round_keeps_hidden_pick():
    g = new_game(5)
    rnd(g, R, S)
    g.play(P2, P)
    g2 = RockPaperScissors.from_dict(g.to_dict())
    assert g2.scores == g.scores
    assert g2.round_no == g.round_no
    assert g2.picks == {P2: P}
    assert g2.last_round == g.last_round
    g2.play(P1, S)  # هنوز قابل ادامه‌ست
    assert g2.last_round.winner == P1


def test_roundtrip_finished():
    g = new_game(1)
    rnd(g, P, R)
    g2 = RockPaperScissors.from_dict(g.to_dict())
    assert g2.is_finished and g2.winner == P1
    assert g2.result() == g.result()


# ---------- تست تصادفی ----------

def test_random_games_always_consistent():
    rng = random.Random(7)
    for _ in range(500):
        target = rng.choice([3, 5, 10])
        g = new_game(target)
        draws = 0
        steps = 0
        while not g.is_finished and steps < 2000:
            steps += 1
            player = rng.choice([P1, P2, 999])
            action = rng.choice(["r", "p", "s", "x"])
            before = (dict(g.scores), dict(g.picks), g.round_no)
            try:
                g.play(player, action)
            except (InvalidMove, NotYourTurn, AlreadyPicked):
                assert (dict(g.scores), dict(g.picks), g.round_no) == before
                continue
            if g.last_round is not None and not g.picks and g.last_round.winner is None:
                pass
        assert g.is_finished
        assert max(g.scores.values()) == target
        assert g.scores[g.winner] == target
        assert g.scores[g.opponent_of(g.winner)] < target
        assert g.rounds_played >= target
        assert sum(g.scores.values()) <= g.rounds_played
