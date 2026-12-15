"""منطق خالص بازی «حکم» (پاسور ۴ نفره‌ی دو تیمه). هیچ وابستگی به تلگرام نداره.

قوانین پیاده‌سازی‌شده:
- ۴ بازیکن؛ صندلی‌های ۰ و ۲ هم‌تیمی و ۱ و ۳ هم‌تیمی‌اند.
- هر دست: ورق‌ها یکی‌یکی پخش می‌شن (۱۳ تا برای هر نفر). حاکم، ۵ کارت اول خودش رو می‌بینه و حکم (خال برنده) رو می‌گه.
  دست اول: حاکم کسیه که اولین آس رو می‌گیره. دست‌های بعد: اگه تیم حاکم برده باشه حاکم همونه، وگرنه حاکم به نفر بعدی (حریف) می‌رسه.
- حاکم دست اول رو شروع می‌کنه؛ برنده‌ی هر دور (۴ کارت) دور بعد رو شروع می‌کنه.
- باید هم‌خال بازی کنی؛ فقط اگه خال اولین کارت رو نداشتی می‌تونی هر کارتی بازی کنی (حکم زدن هم آزاده).
- برنده‌ی هر دور: بالاترین حکم، و اگه حکمی نیومده بالاترین کارتِ هم‌خالِ اولین کارت. (آس بالاترینه)
- هر تیمی زودتر به ۷ دور برسه، دست رو می‌بره و ۱ امتیاز می‌گیره.
  کوت (حریف هیچ دوری نبره): ۲ امتیاز؛ اگه تیم حاکم کوت بشه («حاکم‌کوت»): ۳ امتیاز برای حریف.
- بازی تا رسیدن یه تیم به target_points امتیازه.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum
from typing import Any, Sequence

from games.base import (
    BaseGame,
    GameFinished,
    GameResult,
    InvalidMove,
    NotYourTurn,
)
from games.cards import SUIT_NAME_FA, Card, Suit, full_deck, sort_hand

TRICKS_TO_WIN_HAND = 7
TOTAL_TRICKS = 13
SEATS = 4


class Phase(str, Enum):
    TRUMP = "trump"        # حاکم باید حکم رو انتخاب کنه
    PLAY = "play"          # دورها در جریانه
    FINISHED = "finished"  # بازی تموم شده


@dataclass(frozen=True)
class TrumpAction:
    suit: Suit


@dataclass(frozen=True)
class PlayAction:
    card: Card


@dataclass(frozen=True)
class TrickRecord:
    """یه دور تموم‌شده"""
    plays: tuple[tuple[int, Card], ...]  # (صندلی، کارت) به ترتیب بازی
    winner: int                          # صندلی برنده


@dataclass(frozen=True)
class HandSummary:
    """نتیجه‌ی یه دست تموم‌شده"""
    hand_no: int
    hakem: int                 # صندلی حاکم
    trump: Suit
    tricks: tuple[int, int]    # دورهای هر تیم
    winner_team: int
    points: int
    kind: str                  # "normal" | "kot" | "hakem_kot"


def team_of(seat: int) -> int:
    return seat % 2


class Hokm(BaseGame):
    game_id = "hokm"

    def __init__(
        self,
        player_ids: Sequence[int],
        target_points: int = 7,
        rng: random.Random | None = None,
    ) -> None:
        if len(player_ids) != SEATS or len(set(player_ids)) != SEATS:
            raise ValueError("حکم دقیقاً ۴ بازیکن متفاوت می‌خواد")
        if target_points < 1:
            raise ValueError("target_points باید حداقل ۱ باشه")
        self._players = tuple(player_ids)
        self.target_points = target_points
        self._rng = rng or random.Random()

        self.points = [0, 0]                 # امتیاز تیم‌ها (کل بازی)
        self.hand_no = 1
        self.phase = Phase.TRUMP
        self.trump: Suit | None = None
        self.hands: dict[int, list[Card]] = {s: [] for s in range(SEATS)}
        self.hakem = 0
        self.hakem_first5: list[Card] = []   # ۵ کارت اولی که حاکم قبل از انتخاب حکم می‌بینه
        self.trick: list[tuple[int, Card]] = []
        self.leader = 0
        self.turn = 0
        self.tricks = [0, 0]                 # دورهای تیم‌ها توی این دست
        self.last_trick: TrickRecord | None = None
        self.last_hand: HandSummary | None = None
        self.winner_team: int | None = None

        self.hakem = self._deal(find_hakem_by_ace=True)

    # ---------- اطلاعات ----------

    @property
    def players(self) -> tuple[int, ...]:
        return self._players

    @property
    def is_finished(self) -> bool:
        return self.phase is Phase.FINISHED

    def seat_of(self, player_id: int) -> int | None:
        try:
            return self._players.index(player_id)
        except ValueError:
            return None

    def team_players(self, team: int) -> tuple[int, int]:
        return (self._players[team], self._players[team + 2])

    def partner_of(self, player_id: int) -> int:
        seat = self._seat(player_id)
        return self._players[(seat + 2) % SEATS]

    @property
    def hakem_id(self) -> int:
        return self._players[self.hakem]

    @property
    def current_player(self) -> int | None:
        if self.phase is Phase.FINISHED:
            return None
        if self.phase is Phase.TRUMP:
            return self._players[self.hakem]
        return self._players[self.turn]

    @property
    def lead_suit(self) -> Suit | None:
        return self.trick[0][1].suit if self.trick else None

    def hand_of(self, player_id: int) -> list[Card]:
        """کارت‌های یه بازیکن، مرتب برای نمایش (حکم اول)"""
        return sort_hand(self.hands[self._seat(player_id)], self.trump)

    def visible_hand_of(self, player_id: int) -> list[Card]:
        """چیزی که اون بازیکن الان حق دیدنش رو داره: قبل از حکم فقط حاکم ۵ کارت اولش رو می‌بینه."""
        seat = self._seat(player_id)
        if self.phase is Phase.TRUMP:
            return sort_hand(self.hakem_first5) if seat == self.hakem else []
        return self.hand_of(player_id)

    def legal_cards(self, player_id: int) -> list[Card]:
        """کارت‌هایی که این بازیکن الان می‌تونه بازی کنه (خالی اگه نوبتش نیست)"""
        if self.phase is not Phase.PLAY or self.current_player != player_id:
            return []
        hand = self.hand_of(player_id)
        lead = self.lead_suit
        if lead is not None:
            follow = [c for c in hand if c.suit == lead]
            if follow:
                return follow
        return hand

    # ---------- رابط مشترک بازی‌ها ----------

    @staticmethod
    def parse_action(raw: Any) -> TrumpAction | PlayAction:
        """'t:S' ← انتخاب حکم، 'c:H10' ← بازی کردن یه کارت"""
        try:
            kind, code = str(raw).split(":", 1)
            if kind == "t":
                return TrumpAction(Suit(code))
            if kind == "c":
                return PlayAction(Card.from_code(code))
        except (ValueError, TypeError):
            pass
        raise InvalidMove("حرکت نامعتبر.")

    def play(self, player_id: int, action: Any) -> None:
        if self.phase is Phase.FINISHED:
            raise GameFinished("بازی تموم شده.")
        seat = self.seat_of(player_id)
        if seat is None:
            raise NotYourTurn("تو بازیکن این بازی نیستی.")
        if isinstance(action, TrumpAction):
            self._choose_trump(seat, action.suit)
        elif isinstance(action, PlayAction):
            self._play_card(seat, action.card)
        else:
            raise InvalidMove("حرکت نامعتبر.")

    def result(self) -> GameResult | None:
        if self.winner_team is None:
            return None
        winners = self.team_players(self.winner_team)
        return GameResult(
            game_id=self.game_id,
            players=self._players,
            winner=winners[0],
            winners=winners,
            details={
                "target": self.target_points,
                "points": list(self.points),
                "hands": self.hand_no if self.last_hand is None else self.last_hand.hand_no,
                "teams": [list(self.team_players(0)), list(self.team_players(1))],
            },
        )

    # ---------- حرکت‌ها ----------

    def _seat(self, player_id: int) -> int:
        seat = self.seat_of(player_id)
        if seat is None:
            raise KeyError(player_id)
        return seat

    def _choose_trump(self, seat: int, suit: Suit) -> None:
        if self.phase is not Phase.TRUMP:
            raise InvalidMove("حکم قبلاً انتخاب شده.")
        if seat != self.hakem:
            raise NotYourTurn("فقط حاکم می‌تونه حکم رو انتخاب کنه.")
        self.trump = suit
        self.phase = Phase.PLAY
        self.leader = self.turn = self.hakem

    def _play_card(self, seat: int, card: Card) -> None:
        if self.phase is not Phase.PLAY:
            raise InvalidMove("هنوز حکم انتخاب نشده؛ صبر کن.")
        if seat != self.turn:
            raise NotYourTurn("نوبت تو نیست.")
        hand = self.hands[seat]
        if card not in hand:
            raise InvalidMove("این کارت دست تو نیست.")
        lead = self.lead_suit
        if lead is not None and card.suit != lead and any(c.suit == lead for c in hand):
            raise InvalidMove(f"باید از خال {SUIT_NAME_FA[lead]} بازی کنی.")

        hand.remove(card)
        self.trick.append((seat, card))
        if len(self.trick) < SEATS:
            self.turn = (seat + 1) % SEATS
            return
        self._finish_trick()

    def _finish_trick(self) -> None:
        assert self.trump is not None
        winner = self._trick_winner(self.trick, self.trump)
        self.last_trick = TrickRecord(plays=tuple(self.trick), winner=winner)
        self.trick = []
        self.leader = self.turn = winner
        team = team_of(winner)
        self.tricks[team] += 1
        if self.tricks[team] >= TRICKS_TO_WIN_HAND:
            self._finish_hand(team)

    @staticmethod
    def _trick_winner(trick: list[tuple[int, Card]], trump: Suit) -> int:
        best_seat, best = trick[0]
        for seat, card in trick[1:]:
            if card.suit == best.suit:
                if card.rank > best.rank:
                    best_seat, best = seat, card
            elif card.suit == trump:  # حکم روی هر خال دیگه‌ای می‌بره
                best_seat, best = seat, card
        return best_seat

    def _finish_hand(self, team: int) -> None:
        assert self.trump is not None
        other = 1 - team
        kot = self.tricks[other] == 0
        hakem_team = team_of(self.hakem)
        if kot and team != hakem_team:
            kind, pts = "hakem_kot", 3
        elif kot:
            kind, pts = "kot", 2
        else:
            kind, pts = "normal", 1
        self.points[team] += pts
        self.last_hand = HandSummary(
            hand_no=self.hand_no,
            hakem=self.hakem,
            trump=self.trump,
            tricks=(self.tricks[0], self.tricks[1]),
            winner_team=team,
            points=pts,
            kind=kind,
        )
        if self.points[team] >= self.target_points:
            self.winner_team = team
            self.phase = Phase.FINISHED
            return
        # دست بعد: اگه تیم حاکم برده حاکم همونه، وگرنه حاکم به نفر بعدی (حریف) می‌رسه
        next_hakem = self.hakem if team == hakem_team else (self.hakem + 1) % SEATS
        self.hand_no += 1
        self.hakem = self._deal(find_hakem_by_ace=False, hakem=next_hakem)

    # ---------- پخش ورق ----------

    def _deal(self, find_hakem_by_ace: bool, hakem: int = 0) -> int:
        """ورق‌ها رو یکی‌یکی بین ۴ نفر پخش می‌کنه و حاکم رو برمی‌گردونه."""
        deck = full_deck()
        self._rng.shuffle(deck)
        hands: dict[int, list[Card]] = {s: [] for s in range(SEATS)}
        for i, card in enumerate(deck):
            hands[i % SEATS].append(card)
        if find_hakem_by_ace:
            # حاکم: کسی که اولین آس رو می‌گیره
            hakem = next(i % SEATS for i, c in enumerate(deck) if c.rank == 14)
        self.hands = hands
        self.hakem_first5 = list(hands[hakem][:5])  # ۵ کارت اول به ترتیب پخش
        self.phase = Phase.TRUMP
        self.trump = None
        self.trick = []
        self.tricks = [0, 0]
        self.leader = self.turn = hakem
        return hakem

    # ---------- ذخیره و بازیابی ----------

    def to_dict(self) -> dict[str, Any]:
        def trick_dict(t: TrickRecord | None):
            return None if t is None else {
                "plays": [[s, c.code] for s, c in t.plays], "winner": t.winner,
            }

        last_hand = None
        if self.last_hand is not None:
            h = self.last_hand
            last_hand = {
                "hand_no": h.hand_no, "hakem": h.hakem, "trump": h.trump.value,
                "tricks": list(h.tricks), "winner_team": h.winner_team,
                "points": h.points, "kind": h.kind,
            }
        return {
            "type": "hokm",
            "players": list(self._players),
            "target_points": self.target_points,
            "points": list(self.points),
            "hand_no": self.hand_no,
            "phase": self.phase.value,
            "trump": self.trump.value if self.trump else None,
            "hands": {str(s): [c.code for c in cards] for s, cards in self.hands.items()},
            "hakem": self.hakem,
            "hakem_first5": [c.code for c in self.hakem_first5],
            "trick": [[s, c.code] for s, c in self.trick],
            "leader": self.leader,
            "turn": self.turn,
            "tricks": list(self.tricks),
            "last_trick": trick_dict(self.last_trick),
            "last_hand": last_hand,
            "winner_team": self.winner_team,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], rng: random.Random | None = None) -> Hokm:
        game = cls(data["players"], data["target_points"], rng=rng)
        game.points = [int(x) for x in data["points"]]
        game.hand_no = data["hand_no"]
        game.phase = Phase(data["phase"])
        game.trump = Suit(data["trump"]) if data["trump"] else None
        game.hands = {int(s): [Card.from_code(c) for c in cards] for s, cards in data["hands"].items()}
        if set(game.hands) != set(range(SEATS)):
            raise ValueError("دست‌های ذخیره‌شده نامعتبره")
        game.hakem = data["hakem"]
        game.hakem_first5 = [Card.from_code(c) for c in data["hakem_first5"]]
        game.trick = [(int(s), Card.from_code(c)) for s, c in data["trick"]]
        game.leader = data["leader"]
        game.turn = data["turn"]
        game.tricks = [int(x) for x in data["tricks"]]
        lt = data["last_trick"]
        game.last_trick = None if lt is None else TrickRecord(
            plays=tuple((int(s), Card.from_code(c)) for s, c in lt["plays"]), winner=lt["winner"],
        )
        lh = data["last_hand"]
        game.last_hand = None if lh is None else HandSummary(
            hand_no=lh["hand_no"], hakem=lh["hakem"], trump=Suit(lh["trump"]),
            tricks=(lh["tricks"][0], lh["tricks"][1]), winner_team=lh["winner_team"],
            points=lh["points"], kind=lh["kind"],
        )
        game.winner_team = data["winner_team"]
        return game
