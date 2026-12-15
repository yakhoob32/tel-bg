"""چند دور بازی پشت‌سرهم (اولین نفری که به target_wins برد برسه برنده‌ست).

یه پوشش عمومی دور هر «بازی تک‌دوری» (مثل دوز) که خودش چیزی از چند دوری نمی‌دونه.
قوانین:
- برنده‌ی هر دور یه امتیاز می‌گیره؛ دور مساوی امتیازی نداره و دوباره بازی می‌شه.
- استثنا: اگه target_wins برابر ۱ باشه، بازی یه دسته‌ست و هر نتیجه‌ای (حتی مساوی) بازی رو تموم می‌کنه.
- هر دور، ترتیب بازیکن‌ها عوض می‌شه (اولی که اول بازی می‌کرد، دور بعد دومیه) تا عادلانه باشه.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from games.base import BaseGame, GameFinished, GameResult

MakeRound = Callable[[tuple[int, int]], BaseGame]  # (ترتیب بازیکن‌ها) ← یه دور جدید
LoadRound = Callable[[dict[str, Any]], BaseGame]    # (داده‌ی ذخیره‌شده) ← یه دور


@dataclass(frozen=True)
class RoundRecord:
    """آخرین دور تموم‌شده (برای نمایش)"""
    state: dict[str, Any]  # to_dict همون دور
    winner: int | None     # None یعنی مساوی


class Series(BaseGame):
    def __init__(
        self,
        game_id: str,
        player_ids: tuple[int, int],
        target_wins: int,
        make_round: MakeRound,
        load_round: LoadRound,
    ) -> None:
        a, b = player_ids
        if a == b:
            raise ValueError("دو بازیکن باید متفاوت باشن")
        if target_wins < 1:
            raise ValueError("target_wins باید حداقل ۱ باشه")
        self.game_id = game_id  # type: ignore[misc]
        self._players = (a, b)
        self.target_wins = target_wins
        self._make_round = make_round
        self._load_round = load_round
        self.scores: dict[int, int] = {a: 0, b: 0}
        self.round_no = 1
        self.round: BaseGame = make_round(self._order_for(1))
        self.last_round: RoundRecord | None = None
        self.winner: int | None = None
        self._finished = False

    # ---------- اطلاعات ----------

    @property
    def players(self) -> tuple[int, int]:
        return self._players

    @property
    def is_finished(self) -> bool:
        return self._finished

    @property
    def rounds_played(self) -> int:
        """تعداد دورهای تموم‌شده"""
        return self.round_no if self._finished else self.round_no - 1

    @property
    def current_player(self) -> int | None:
        """نوبت کیه (اگه بازی دورها نوبتی باشه)"""
        if self._finished:
            return None
        return getattr(self.round, "current_player", None)

    def opponent_of(self, player_id: int) -> int:
        a, b = self._players
        return b if player_id == a else a

    def _order_for(self, round_no: int) -> tuple[int, int]:
        a, b = self._players
        return (a, b) if round_no % 2 == 1 else (b, a)

    # ---------- رابط مشترک بازی‌ها ----------

    def play(self, player_id: int, action: Any) -> None:
        if self._finished:
            raise GameFinished("بازی تموم شده.")
        self.round.play(player_id, action)  # خطاها همون‌طور بالا می‌رن و چیزی عوض نمی‌شه
        if self.round.is_finished:
            self._finish_round()

    def _finish_round(self) -> None:
        result = self.round.result()
        assert result is not None
        winner = result.winner
        self.last_round = RoundRecord(state=self.round.to_dict(), winner=winner)
        if winner is not None:
            self.scores[winner] += 1

        if winner is not None and self.scores[winner] >= self.target_wins:
            self.winner = winner
            self._finished = True
        elif self.target_wins == 1:  # بازی تک‌دسته: مساوی هم بازی رو تموم می‌کنه
            self._finished = True
        else:
            self.round_no += 1
            self.round = self._make_round(self._order_for(self.round_no))

    def result(self) -> GameResult | None:
        if not self._finished:
            return None
        return GameResult(
            game_id=self.game_id,
            players=self._players,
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
            last = {"state": self.last_round.state, "winner": self.last_round.winner}
        return {
            "type": "series",
            "game_id": self.game_id,
            "players": list(self._players),
            "target_wins": self.target_wins,
            "scores": {str(k): v for k, v in self.scores.items()},
            "round_no": self.round_no,
            "round": self.round.to_dict(),
            "last_round": last,
            "winner": self.winner,
            "finished": self._finished,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], make_round: MakeRound, load_round: LoadRound) -> Series:
        a, b = data["players"]
        series = cls(data["game_id"], (a, b), data["target_wins"], make_round, load_round)
        series.scores = {int(k): int(v) for k, v in data["scores"].items()}
        series.round_no = data["round_no"]
        series.round = load_round(data["round"])
        last = data["last_round"]
        series.last_round = None if last is None else RoundRecord(last["state"], last["winner"])
        series.winner = data["winner"]
        series._finished = data["finished"]
        return series

    @classmethod
    def from_single_round(
        cls,
        game_id: str,
        round_game: BaseGame,
        make_round: MakeRound,
        load_round: LoadRound,
    ) -> Series:
        """یه بازی تک‌دوری قدیمی (قبل از وجود Series) رو به بازی تک‌دسته (target=1) تبدیل می‌کنه."""
        a, b = round_game.players
        series = cls(game_id, (a, b), 1, make_round, load_round)
        series.round = round_game
        if round_game.is_finished:
            result = round_game.result()
            assert result is not None
            series._finished = True
            series.winner = result.winner
            if result.winner is not None:
                series.scores[result.winner] = 1
        return series
