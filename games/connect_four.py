"""منطق خالص «دوز چهارتایی» (Connect Four) ۷×۶. هیچ وابستگی به تلگرام نداره.

ستون‌ها از ۰ تا ۶ شماره‌گذاری می‌شن. ردیف ۰ بالای صفحه‌ست و مهره از پایین (ردیف ۵) پر می‌شه.
اولین نفری که چهار مهره‌ی هم‌رنگ توی یه ردیف (افقی، عمودی یا مورب) بچینه برنده‌ست.
"""
from __future__ import annotations

from typing import Any

from games.base import (
    BaseGame,
    GameFinished,
    GameResult,
    InvalidMove,
    NotYourTurn,
)

ROWS = 6
COLS = 7
RED = "R"
YELLOW = "Y"

_DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))


class ConnectFour(BaseGame):
    game_id = "c4"

    def __init__(self, player_red: int, player_yellow: int, first: str = RED) -> None:
        if player_red == player_yellow:
            raise ValueError("دو بازیکن باید متفاوت باشن")
        if first not in (RED, YELLOW):
            raise ValueError("first باید 'R' یا 'Y' باشه")
        self._player_red = player_red
        self._player_yellow = player_yellow
        self.board: list[list[str | None]] = [[None] * COLS for _ in range(ROWS)]
        self.turn: str = first
        self.winner_mark: str | None = None
        self.winning_cells: tuple[tuple[int, int], ...] = ()
        self.moves_count = 0
        self.last_move: tuple[int, int] | None = None

    # ---------- اطلاعات ----------

    @property
    def players(self) -> tuple[int, int]:
        return (self._player_red, self._player_yellow)

    @property
    def player_red(self) -> int:
        return self._player_red

    @property
    def player_yellow(self) -> int:
        return self._player_yellow

    @property
    def is_draw(self) -> bool:
        return self.winner_mark is None and self.moves_count == ROWS * COLS

    @property
    def is_finished(self) -> bool:
        return self.winner_mark is not None or self.is_draw

    @property
    def current_player(self) -> int | None:
        if self.is_finished:
            return None
        return self.player_of(self.turn)

    @property
    def winner(self) -> int | None:
        return None if self.winner_mark is None else self.player_of(self.winner_mark)

    def player_of(self, mark: str) -> int:
        return self._player_red if mark == RED else self._player_yellow

    def mark_of(self, player_id: int) -> str | None:
        if player_id == self._player_red:
            return RED
        if player_id == self._player_yellow:
            return YELLOW
        return None

    def column_is_full(self, col: int) -> bool:
        return self.board[0][col] is not None

    # ---------- رابط مشترک بازی‌ها ----------

    @staticmethod
    def parse_action(raw: Any) -> int:
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise InvalidMove("ستون نامعتبر.") from None

    def play(self, player_id: int, action: Any) -> None:
        """انداختن مهره توی ستون action. در صورت نامعتبر بودن چیزی عوض نمی‌شه."""
        if self.is_finished:
            raise GameFinished("بازی تموم شده.")
        mark = self.mark_of(player_id)
        if mark is None:
            raise NotYourTurn("تو بازیکن این بازی نیستی.")
        if mark != self.turn:
            raise NotYourTurn("نوبت تو نیست.")
        col = action
        if isinstance(col, bool) or not isinstance(col, int) or not 0 <= col < COLS:
            raise InvalidMove("ستون نامعتبر.")

        row = next((r for r in range(ROWS - 1, -1, -1) if self.board[r][col] is None), None)
        if row is None:
            raise InvalidMove("این ستون پره؛ یه ستون دیگه رو امتحان کن.")

        self.board[row][col] = mark
        self.moves_count += 1
        self.last_move = (row, col)

        cells = self._winning_cells(row, col, mark)
        if cells:
            self.winner_mark = mark
            self.winning_cells = tuple(cells)
        else:
            self.turn = YELLOW if mark == RED else RED

    def _winning_cells(self, row: int, col: int, mark: str) -> list[tuple[int, int]]:
        """همه‌ی مهره‌هایی که با مهره‌ی تازه چهارتایی (یا بیشتر) ساختن"""
        result: set[tuple[int, int]] = set()
        for dr, dc in _DIRECTIONS:
            line = [(row, col)]
            for sign in (1, -1):
                r, c = row + sign * dr, col + sign * dc
                while 0 <= r < ROWS and 0 <= c < COLS and self.board[r][c] == mark:
                    line.append((r, c))
                    r, c = r + sign * dr, c + sign * dc
            if len(line) >= 4:
                result.update(line)
        return sorted(result)

    def result(self) -> GameResult | None:
        if not self.is_finished:
            return None
        return GameResult(
            game_id=self.game_id,
            players=self.players,
            winner=self.winner,
            details={"moves": self.moves_count},
        )

    # ---------- ذخیره و بازیابی ----------

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "c4",
            "player_red": self._player_red,
            "player_yellow": self._player_yellow,
            "board": ["".join(c or "." for c in row) for row in self.board],
            "turn": self.turn,
            "winner_mark": self.winner_mark,
            "winning_cells": [list(c) for c in self.winning_cells],
            "moves_count": self.moves_count,
            "last_move": list(self.last_move) if self.last_move else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ConnectFour:
        game = cls(data["player_red"], data["player_yellow"], first=data["turn"])
        rows = data["board"]
        if len(rows) != ROWS or any(len(r) != COLS or set(r) - {".", RED, YELLOW} for r in rows):
            raise ValueError("برد ذخیره‌شده نامعتبره")
        game.board = [[None if ch == "." else ch for ch in r] for r in rows]
        game.winner_mark = data["winner_mark"]
        game.winning_cells = tuple((r, c) for r, c in data["winning_cells"])
        game.moves_count = data["moves_count"]
        game.last_move = tuple(data["last_move"]) if data["last_move"] else None  # type: ignore[assignment]
        return game
