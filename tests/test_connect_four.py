import random

import pytest

from games.base import GameFinished, InvalidMove, NotYourTurn
from games.connect_four import COLS, RED, ROWS, YELLOW, ConnectFour

P1, P2 = 111, 222  # P1 قرمز و اول؛ P2 زرد

# یه بازی مساوی واقعی (۴۲ حرکت، بدون چهارتایی) که با جستجوی تصادفی پیدا شده
DRAW_MOVES = [3, 3, 1, 6, 5, 0, 1, 1, 4, 2, 6, 6, 1, 4, 1, 2, 3, 1, 4, 3, 4,
              4, 5, 2, 3, 6, 3, 0, 6, 4, 2, 6, 0, 5, 5, 5, 5, 2, 0, 2, 0, 0]


def new_game(first=RED):
    return ConnectFour(P1, P2, first=first)


def play(g, cols):
    for c in cols:
        g.play(g.current_player, c)


# ---------- ساخت ----------

def test_initial_state():
    g = new_game()
    assert len(g.board) == ROWS and all(len(r) == COLS for r in g.board)
    assert all(c is None for r in g.board for c in r)
    assert g.current_player == P1 and g.turn == RED
    assert not g.is_finished and g.winner is None and g.result() is None
    assert g.game_id == "c4"


def test_bad_arguments():
    with pytest.raises(ValueError):
        ConnectFour(1, 1)
    with pytest.raises(ValueError):
        ConnectFour(1, 2, first="Z")


def test_yellow_can_start():
    g = new_game(first=YELLOW)
    assert g.current_player == P2


# ---------- جاذبه ----------

def test_discs_fall_to_bottom_and_stack():
    g = new_game()
    play(g, [3, 3, 3])
    assert g.board[ROWS - 1][3] == RED
    assert g.board[ROWS - 2][3] == YELLOW
    assert g.board[ROWS - 3][3] == RED
    assert g.board[ROWS - 4][3] is None
    assert g.last_move == (ROWS - 3, 3)


def test_turn_alternates():
    g = new_game()
    g.play(P1, 0)
    assert g.current_player == P2
    g.play(P2, 0)
    assert g.current_player == P1


# ---------- برد ----------

def test_horizontal_win():
    g = new_game()
    play(g, [0, 0, 1, 1, 2, 2, 3])  # قرمز: ۰،۱،۲،۳ در ردیف پایین
    assert g.is_finished and g.winner == P1 and g.winner_mark == RED
    assert set(g.winning_cells) == {(5, 0), (5, 1), (5, 2), (5, 3)}
    assert g.current_player is None


def test_vertical_win():
    g = new_game()
    play(g, [0, 1, 0, 1, 0, 1, 0])
    assert g.winner == P1
    assert set(g.winning_cells) == {(5, 0), (4, 0), (3, 0), (2, 0)}


def test_yellow_can_win():
    g = new_game()
    play(g, [0, 1, 0, 1, 0, 1, 6, 1])
    assert g.winner == P2 and g.winner_mark == YELLOW


def test_diagonal_up_right_win():
    g = new_game()
    # قرمز: (5,0) (4,1) (3,2) (2,3)
    play(g, [0, 1, 1, 2, 2, 3, 2, 3, 3, 6, 3])
    assert g.winner == P1
    assert set(g.winning_cells) == {(5, 0), (4, 1), (3, 2), (2, 3)}


def test_diagonal_up_left_win():
    g = new_game()
    # آینه‌ی حالت قبل: قرمز (5,6) (4,5) (3,4) (2,3)
    play(g, [6, 5, 5, 4, 4, 3, 4, 3, 3, 0, 3])
    assert g.winner == P1
    assert set(g.winning_cells) == {(5, 6), (4, 5), (3, 4), (2, 3)}


def test_five_in_a_row_highlights_all():
    g = new_game()
    # قرمز ستون‌های ۰،۱،۲،۴ رو می‌ذاره (۳ خالی) و بعد ستون ۳ همه رو به ۵ تا وصل می‌کنه
    play(g, [0, 0, 1, 1, 2, 2, 4, 4])
    assert not g.is_finished
    g.play(P1, 3)
    assert g.winner == P1
    assert set(g.winning_cells) == {(5, 0), (5, 1), (5, 2), (5, 3), (5, 4)}


def test_three_in_a_row_is_not_a_win():
    g = new_game()
    play(g, [0, 0, 1, 1, 2])
    assert not g.is_finished and g.winning_cells == ()


# ---------- مساوی ----------

def test_draw_when_board_full():
    g = new_game()
    play(g, DRAW_MOVES)
    assert g.is_draw and g.is_finished and g.winner is None
    assert g.moves_count == ROWS * COLS
    assert g.winning_cells == ()
    r = g.result()
    assert r.winner is None and r.details["moves"] == 42


def test_winning_last_move_on_full_board_is_a_win_not_draw():
    """بین بازی‌های تصادفی، حالتی که حرکت ۴۲ام برنده می‌سازه مساوی حساب نمی‌شه"""
    rng = random.Random(11)
    seen = False
    for _ in range(40000):
        g = new_game()
        while not g.is_finished:
            g.play(g.current_player, rng.choice([c for c in range(COLS) if not g.column_is_full(c)]))
        if g.moves_count == ROWS * COLS and g.winner is not None:
            assert not g.is_draw
            seen = True
            break
    assert seen


# ---------- حرکت‌های نامعتبر ----------

def test_full_column_rejected_and_state_unchanged():
    g = new_game()
    play(g, [0, 0, 0, 0, 0, 0])  # ستون ۰ پر شد، بدون برد (ترتیب رنگ‌ها عوض می‌شه)
    assert g.column_is_full(0) and not g.is_finished
    snapshot = g.to_dict()
    with pytest.raises(InvalidMove):
        g.play(g.current_player, 0)
    assert g.to_dict() == snapshot


@pytest.mark.parametrize("bad", [-1, 7, 100, 1.5, "3", None, True])
def test_bad_column_rejected(bad):
    g = new_game()
    with pytest.raises(InvalidMove):
        g.play(P1, bad)
    assert g.moves_count == 0 and g.current_player == P1


def test_wrong_turn_and_spectator():
    g = new_game()
    with pytest.raises(NotYourTurn):
        g.play(P2, 0)
    with pytest.raises(NotYourTurn):
        g.play(999, 0)
    assert g.moves_count == 0


def test_play_after_finish_rejected():
    g = new_game()
    play(g, [0, 0, 1, 1, 2, 2, 3])
    with pytest.raises(GameFinished):
        g.play(P2, 4)


def test_parse_action():
    assert ConnectFour.parse_action("3") == 3
    assert ConnectFour.parse_action(0) == 0
    for bad in ("x", "", None):
        with pytest.raises(InvalidMove):
            ConnectFour.parse_action(bad)


# ---------- ذخیره و بازیابی ----------

def test_roundtrip_mid_game():
    g = new_game()
    play(g, [3, 3, 4, 2])
    g2 = ConnectFour.from_dict(g.to_dict())
    assert g2.board == g.board and g2.turn == g.turn
    assert g2.moves_count == g.moves_count and g2.last_move == g.last_move
    g2.play(g2.current_player, 0)  # ادامه می‌ده


def test_roundtrip_finished():
    g = new_game()
    play(g, [0, 0, 1, 1, 2, 2, 3])
    g2 = ConnectFour.from_dict(g.to_dict())
    assert g2.winner == P1 and set(g2.winning_cells) == set(g.winning_cells)
    assert g2.result() == g.result()


def test_from_dict_rejects_bad_board():
    d = new_game().to_dict()
    d["board"] = ["x" * COLS] * ROWS
    with pytest.raises(ValueError):
        ConnectFour.from_dict(d)
    d = new_game().to_dict()
    d["board"] = d["board"][:-1]
    with pytest.raises(ValueError):
        ConnectFour.from_dict(d)


# ---------- تست تصادفی ----------

def test_random_games_always_consistent():
    rng = random.Random(21)
    for _ in range(1500):
        g = new_game(first=rng.choice([RED, YELLOW]))
        for _ in range(60):
            if g.is_finished:
                break
            col = rng.randrange(-1, COLS + 1)
            who = rng.choice([P1, P2, 999])
            before = g.to_dict()
            try:
                g.play(who, col)
            except (InvalidMove, NotYourTurn):
                assert g.to_dict() == before
        # جاذبه: توی هر ستون زیر هر مهره‌ی پر، خالی نیست
        for c in range(COLS):
            col_cells = [g.board[r][c] for r in range(ROWS)]
            first_filled = next((i for i, v in enumerate(col_cells) if v is not None), ROWS)
            assert all(v is not None for v in col_cells[first_filled:])
        reds = sum(v == RED for row in g.board for v in row)
        yellows = sum(v == YELLOW for row in g.board for v in row)
        assert reds + yellows == g.moves_count
        assert abs(reds - yellows) <= 1
        if g.winner_mark:
            assert len(g.winning_cells) >= 4
            assert all(g.board[r][c] == g.winner_mark for r, c in g.winning_cells)
