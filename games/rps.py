"""منطق خالص سنگ‌کاغذ‌قیچی (چند دوری). هیچ وابستگی به تلگرام نداره.

هر دور، هر دو بازیکن مخفیانه انتخاب می‌کنن. وقتی هر دو انتخاب کردن دور حساب می‌شه:
برنده‌ی دور یه امتیاز می‌گیره و مساوی امتیازی نداره. اولین نفری که به
target_wins امتیاز برسه برنده‌ی بازیه.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from games.base import (
    BaseGame,
    GameError,
    GameFinished,
    GameResult,
    InvalidMove,
    NotYourTurn,
)


class Choice(str, Enum):
    ROCK = "r"
    PAPER = "p"
    SCISSORS = "s"


# هر انتخاب، کدوم رو می‌بره
BEATS: dict[Choice, Choice] = {
    Choice.ROCK: Choice.SCISSORS,
    Choice.PAPER: Choice.ROCK,
    Choice.SCISSORS: Choice.PAPER,
}

# (ایموجی، اسم فارسی)
CHOICE_LABELS: dict[Choice, tuple[str, str]] = {
    Choice.ROCK: ("🪨", "سنگ"),
    Choice.PAPER: ("📄", "کاغذ"),
    Choice.SCISSORS: ("✂️", "قیچی"),
}


class AlreadyPicked(GameError):
    """بازیکن توی این دور قبلاً انتخاب کرده"""


@dataclass(frozen=True)
class RoundSummary:
    """نتیجه‌ی آخرین دور (برای نمایش)"""
    choices: tuple[tuple[int, Choice], tuple[int, Choice]]
    winner: int | None  # None یعنی مساوی


class RockPaperScissors(BaseGame):
    game_id = "rps"

    def __init__(self, player_a: int, player_b: int, target_wins: int = 3) -> None:
        if player_a == player_b:
            raise ValueError("دو بازیکن باید متفاوت باشن")
        if target_wins < 1:
            raise ValueError("target_wins باید حداقل ۱ باشه")
        self._players = (player_a, player_b)
        self.target_wins = target_wins
        self.scores: dict[int, int] = {player_a: 0, player_b: 0}
        self.round_no = 1                      # شماره‌ی دور فعلی
        self.picks: dict[int, Choice] = {}     # انتخاب‌های مخفی دور فعلی
        self.last_round: RoundSummary | None = None
        self.winner: int | None = None

    # ---------- اطلاعات ----------

    @property
    def players(self) -> tuple[int, int]:
        return self._players

    @property
    def is_finished(self) -> bool:
        return self.winner is not None

    @property
    def rounds_played(self) -> int:
        return self.round_no - 1

    def has_picked(self, player_id: int) -> bool:
        return player_id in self.picks

    def opponent_of(self, player_id: int) -> int:
        a, b = self._players
        return b if player_id == a else a

    # ---------- رابط مشترک بازی‌ها ----------

    @staticmethod
    def parse_action(raw: Any) -> Choice:
        if isinstance(raw, Choice):
            return raw
        try:
            return Choice(raw)
        except ValueError:
            raise InvalidMove("انتخاب نامعتبر.") from None

    def play(self, player_id: int, action: Any) -> None:
        """انتخاب یه بازیکن. وقتی نفر دوم هم انتخاب کنه، دور خودکار حساب می‌شه."""
        if self.is_finished:
            raise GameFinished("بازی تموم شده.")
        if player_id not in self._players:
            raise NotYourTurn("تو بازیکن این بازی نیستی.")
        choice = self.parse_action(action)
        if player_id in self.picks:
            raise AlreadyPicked("انتخابت ثبت شده 😉 منتظر حریف باش.")

        self.picks[player_id] = choice
        if len(self.picks) == 2:
            self._resolve_round()

    def _resolve_round(self) -> None:
        a, b = self._players
        ca, cb = self.picks[a], self.picks[b]
        if ca == cb:
            round_winner = None
        elif BEATS[ca] == cb:
            round_winner = a
        else:
            round_winner = b

        self.last_round = RoundSummary(choices=((a, ca), (b, cb)), winner=round_winner)
        self.picks = {}
        self.round_no += 1
        if round_winner is not None:
            self.scores[round_winner] += 1
            if self.scores[round_winner] >= self.target_wins:
                self.winner = round_winner

    def result(self) -> GameResult | None:
        if not self.is_finished:
            return None
        return GameResult(
            game_id=self.game_id,
            players=self.players,
            winner=self.winner,
            details={
                "target": self.target_wins,
                "rounds": self.rounds_played,
                "scores": dict(self.scores),
            },
        )

    # ---------- ذخیره و بازیابی ----------

    def to_dict(self) -> dict[str, Any]:
        last = None
        if self.last_round is not None:
            last = {
                "choices": [[pid, ch.value] for pid, ch in self.last_round.choices],
                "winner": self.last_round.winner,
            }
        return {
            "type": "rps",
            "players": list(self._players),
            "target_wins": self.target_wins,
            "scores": {str(k): v for k, v in self.scores.items()},
            "round_no": self.round_no,
            "picks": {str(k): v.value for k, v in self.picks.items()},
            "last_round": last,
            "winner": self.winner,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RockPaperScissors:
        a, b = data["players"]
        game = cls(a, b, target_wins=data["target_wins"])
        game.scores = {int(k): int(v) for k, v in data["scores"].items()}
        game.round_no = data["round_no"]
        game.picks = {int(k): Choice(v) for k, v in data["picks"].items()}
        last = data["last_round"]
        if last is not None:
            (p1, c1), (p2, c2) = last["choices"]
            game.last_round = RoundSummary(
                choices=((p1, Choice(c1)), (p2, Choice(c2))), winner=last["winner"]
            )
        game.winner = data["winner"]
        return game
