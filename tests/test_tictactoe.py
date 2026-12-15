import itertools
import random

import pytest

from games.tictactoe import (
    O,
    WIN_LINES,
    X,
    GameFinished,
    InvalidMove,
    NotYourTurn,
    Status,
    TicTacToe,
)

PX, PO = 111, 222


def new_game(first: str = X) -> TicTacToe:
    return TicTacToe(PX, PO, first=first)


def play(game: TicTacToe, cells: list[int]) -> None:
    """حرکت‌ها رو پشت‌هم اعمال می‌کنه (نوبت‌ها خودکار)"""
    for cell in cells:
        game.move(game.current_player, cell)


# ---------- ساخت بازی ----------

def test_initial_state():
    g = new_game()
    assert g.board == [None] * 9
    assert g.status == Status.IN_PROGRESS
    assert g.current_player == PX
    assert g.winner is None
    assert not g.is_finished


def test_same_players_rejected():
    with pytest.raises(ValueError):
        TicTacToe(1, 1)


def test_invalid_first_rejected():
    with pytest.raises(ValueError):
        TicTacToe(1, 2, first="Z")


def test_o_can_start():
    g = new_game(first=O)
    assert g.current_player == PO
    g.move(PO, 4)
    assert g.board[4] == O
    assert g.current_player == PX


# ---------- برد ----------

@pytest.mark.parametrize("line", WIN_LINES)
def test_x_wins_on_every_line(line):
    g = new_game()
    others = [c for c in range(9) if c not in line][:2]
    # X: خط برنده، O: دو خونه‌ی بی‌ربط (بدون اینکه O خودش ببره)
    sequence = [line[0], others[0], line[1], others[1], line[2]]
    play(g, sequence)
    assert g.status == Status.WON
    assert g.winner == PX
    assert g.winner_mark == X
    assert g.winning_line == line
    assert g.is_finished
    assert g.current_player is None


def _safe_cells_for_x(line):
    """سه خونه‌ی خارج از line که خودشون خط برنده نسازن (تا X زودتر از O نبره)"""
    free = [c for c in range(9) if c not in line]
    for combo in itertools.combinations(free, 3):
        if not any(set(wl) <= set(combo) for wl in WIN_LINES):
            return list(combo)
    raise AssertionError("ترکیب امنی پیدا نشد")


@pytest.mark.parametrize("line", WIN_LINES)
def test_o_wins_on_every_line(line):
    g = new_game()
    xs = _safe_cells_for_x(line)
    # ترتیب حرکت‌ها: X, O, X, O, X, O
    play(g, [xs[0], line[0], xs[1], line[1], xs[2], line[2]])
    assert g.status == Status.WON
    assert g.winner == PO
    assert g.winner_mark == O
    assert g.winning_line == line


def test_last_move_win_found_by_search():
    """بین همه‌ی بازی‌های ممکن، حالتی رو پیدا می‌کنه که نهمین حرکت برنده بسازه
    و مطمئن می‌شه وضعیت WON ـه، نه DRAW."""
    found = False

    def dfs(game_moves: list[int]) -> None:
        nonlocal found
        if found:
            return
        g = new_game()
        for m in game_moves:
            g.move(g.current_player, m)
        if g.is_finished:
            if g.moves_count == 9 and g.status == Status.WON:
                found = True
                assert g.winner == PX  # نهمین حرکت همیشه مال X ـه
            return
        for c in range(9):
            if g.board[c] is None:
                dfs(game_moves + [c])

    dfs([])
    assert found


# ---------- مساوی ----------

def test_draw():
    g = new_game()
    play(g, [0, 1, 2, 4, 3, 5, 7, 6, 8])
    assert g.status == Status.DRAW
    assert g.winner is None
    assert g.winning_line is None
    assert g.is_finished
    assert g.current_player is None


# ---------- حرکت‌های نامعتبر ----------

def test_cell_taken():
    g = new_game()
    g.move(PX, 4)
    with pytest.raises(InvalidMove):
        g.move(PO, 4)
    # حالت بازی تغییر نکرده: هنوز نوبت O ـه
    assert g.current_player == PO
    assert g.board.count(None) == 8


def test_wrong_turn():
    g = new_game()
    with pytest.raises(NotYourTurn):
        g.move(PO, 0)
    assert g.board == [None] * 9
    assert g.current_player == PX


def test_not_a_player():
    g = new_game()
    with pytest.raises(NotYourTurn):
        g.move(999, 0)
    assert g.board == [None] * 9


@pytest.mark.parametrize("bad", [-1, 9, 100, 1.5, "3", None, True])
def test_out_of_range_or_wrong_type(bad):
    g = new_game()
    with pytest.raises(InvalidMove):
        g.move(PX, bad)
    assert g.board == [None] * 9
    assert g.current_player == PX


def test_move_after_win_rejected():
    g = new_game()
    play(g, [0, 3, 1, 4, 2])  # X برد
    assert g.status == Status.WON
    with pytest.raises(GameFinished):
        g.move(PO, 8)
    assert g.board[8] is None


def test_move_after_draw_rejected():
    g = new_game()
    play(g, [0, 1, 2, 4, 3, 5, 7, 6, 8])
    with pytest.raises(GameFinished):
        g.move(PX, 0)


def test_turn_alternates():
    g = new_game()
    assert g.current_player == PX
    g.move(PX, 0)
    assert g.current_player == PO
    g.move(PO, 1)
    assert g.current_player == PX


def test_same_player_cannot_move_twice():
    g = new_game()
    g.move(PX, 0)
    with pytest.raises(NotYourTurn):
        g.move(PX, 1)


# ---------- ذخیره و بازیابی ----------

def test_serialization_roundtrip_in_progress():
    g = new_game(first=O)
    play(g, [4, 0, 8])
    g2 = TicTacToe.from_dict(g.to_dict())
    assert g2.board == g.board
    assert g2.turn == g.turn
    assert g2.status == g.status
    assert g2.players == g.players
    assert g2.moves_count == g.moves_count
    g2.move(g2.current_player, 2)  # هنوز قابل ادامه‌ست


def test_serialization_roundtrip_finished():
    g = new_game()
    play(g, [0, 3, 1, 4, 2])
    g2 = TicTacToe.from_dict(g.to_dict())
    assert g2.status == Status.WON
    assert g2.winner == PX
    assert g2.winning_line == (0, 1, 2)


def test_from_dict_rejects_bad_board():
    d = new_game().to_dict()
    d["board"] = ["Z"] * 9
    with pytest.raises(ValueError):
        TicTacToe.from_dict(d)


# ---------- تست تصادفی (fuzz) ----------

def test_random_games_always_consistent():
    rng = random.Random(12345)
    for _ in range(2000):
        g = new_game(first=rng.choice([X, O]))
        for _ in range(20):  # بیشتر از ۹ تلاش تا حرکت‌های اشتباه هم امتحان بشن
            if g.is_finished:
                break
            cell = rng.randrange(-1, 10)
            player = rng.choice([PX, PO, 999])
            before = list(g.board)
            try:
                g.move(player, cell)
            except (InvalidMove, NotYourTurn):
                assert g.board == before  # حرکت نامعتبر نباید چیزی رو عوض کنه
        # قوانین ثابت
        x_count = g.board.count(X)
        o_count = g.board.count(O)
        assert abs(x_count - o_count) <= 1
        assert x_count + o_count == g.moves_count
        if g.status == Status.WON:
            assert g.winning_line is not None
            assert all(g.board[i] == g.winner_mark for i in g.winning_line)
        if g.status == Status.DRAW:
            assert None not in g.board
            assert g.winner_mark is None
