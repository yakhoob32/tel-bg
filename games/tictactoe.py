"""منطق خالص بازی دوز ۳×۳. هیچ وابستگی به تلگرام نداره.

خونه‌ها از ۰ تا ۸ شماره‌گذاری می‌شن:

    0 | 1 | 2
    ---------
    3 | 4 | 5
    ---------
    6 | 7 | 8
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from games.base import (  # noqa: F401  (خطاها برای سازگاری با تست‌ها از همین ماژول هم import می‌شن)
    BaseGame,
    GameError,
    GameFinished,
    GameResult,
    InvalidMove,
    NotYourTurn,
)

X = "X"
O = "O"

WIN_LINES: tuple[tuple[int, int, int], ...] = (
    (0, 1, 2), (3, 4, 5), (6, 7, 8),  # سطرها
    (0, 3, 6), (1, 4, 7), (2, 5, 8),  # ستون‌ها
    (0, 4, 8), (2, 4, 6),             # قطرها
)


class Status(str, Enum):
    IN_PROGRESS = "in_progress"
    WON = "won"
    DRAW = "draw"


class TicTacToe(BaseGame):
    game_id = "ttt"

    def __init__(self, player_x: int, player_o: int, first: str = X) -> None:
        if player_x == player_o:
            raise ValueError("دو بازیکن باید متفاوت باشن")
        if first not in (X, O):
            raise ValueError("first باید 'X' یا 'O' باشه")
        self._player_x = player_x
        self._player_o = player_o
        self.board: list[str | None] = [None] * 9
        self.turn: str = first
        self.winner_mark: str | None = None
        self.winning_line: tuple[int, int, int] | None = None
        self.moves_count: int = 0

    # ---------- اطلاعات بازی ----------

    @property
    def players(self) -> tuple[int, int]:
        return (self._player_x, self._player_o)

    @property
    def player_x(self) -> int:
        return self._player_x

    @property
    def player_o(self) -> int:
        return self._player_o

    @property
    def status(self) -> Status:
        if self.winner_mark is not None:
            return Status.WON
        if all(c is not None for c in self.board):
            return Status.DRAW
        return Status.IN_PROGRESS

    @property
    def is_finished(self) -> bool:
        return self.status != Status.IN_PROGRESS

    @property
    def current_player(self) -> int | None:
        if self.is_finished:
            return None
        return self.player_of(self.turn)

    @property
    def winner(self) -> int | None:
        """آیدی برنده (None اگه برنده‌ای نیست)"""
        if self.winner_mark is None:
            return None
        return self.player_of(self.winner_mark)

    def player_of(self, mark: str) -> int:
        return self._player_x if mark == X else self._player_o

    def mark_of(self, player_id: int) -> str | None:
        if player_id == self._player_x:
            return X
        if player_id == self._player_o:
            return O
        return None

    # ---------- رابط مشترک بازی‌ها ----------

    @staticmethod
    def parse_action(raw: Any) -> int:
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise InvalidMove("خونه‌ی نامعتبر.") from None

    def play(self, player_id: int, action: Any) -> None:
        self.move(player_id, action)

    def result(self) -> GameResult | None:
        if not self.is_finished:
            return None
        return GameResult(
            game_id=self.game_id,
            players=self.players,
            winner=self.winner,
            details={"moves": self.moves_count},
        )

    # ---------- حرکت ----------

    def move(self, player_id: int, cell: int) -> Status:
        """حرکت بازیکن رو اعمال می‌کنه و وضعیت جدید بازی رو برمی‌گردونه.

        در صورت نامعتبر بودن، یکی از GameFinished / NotYourTurn / InvalidMove
        پرتاب می‌شه و وضعیت بازی دست‌نخورده می‌مونه.
        """
        if self.is_finished:
            raise GameFinished("بازی تموم شده.")

        mark = self.mark_of(player_id)
        if mark is None:
            raise NotYourTurn("تو بازیکن این بازی نیستی.")
        if mark != self.turn:
            raise NotYourTurn("نوبت تو نیست.")

        if isinstance(cell, bool) or not isinstance(cell, int) or not 0 <= cell <= 8:
            raise InvalidMove("خونه‌ی نامعتبر.")
        if self.board[cell] is not None:
            raise InvalidMove("این خونه قبلاً پر شده.")

        self.board[cell] = mark
        self.moves_count += 1

        line = self._find_winning_line(mark)
        if line is not None:
            self.winner_mark = mark
            self.winning_line = line
        else:
            self.turn = O if mark == X else X
        return self.status

    def _find_winning_line(self, mark: str) -> tuple[int, int, int] | None:
        for a, b, c in WIN_LINES:
            if self.board[a] == self.board[b] == self.board[c] == mark:
                return (a, b, c)
        return None

    # ---------- ذخیره و بازیابی ----------

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "tictactoe",
            "player_x": self._player_x,
            "player_o": self._player_o,
            "board": list(self.board),
            "turn": self.turn,
            "winner_mark": self.winner_mark,
            "winning_line": list(self.winning_line) if self.winning_line else None,
            "moves_count": self.moves_count,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TicTacToe:
        game = cls(data["player_x"], data["player_o"], first=data["turn"])
        board = data["board"]
        if len(board) != 9 or any(c not in (None, X, O) for c in board):
            raise ValueError("برد ذخیره‌شده نامعتبره")
        game.board = list(board)
        game.turn = data["turn"]
        game.winner_mark = data["winner_mark"]
        line = data["winning_line"]
        game.winning_line = tuple(line) if line else None  # type: ignore[assignment]
        game.moves_count = data["moves_count"]
        return game
