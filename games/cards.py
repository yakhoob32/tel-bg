"""ابزار مشترک بازی‌های ورق: خال، کارت و دسته‌ی ۵۲ تایی. هیچ وابستگی به تلگرام نداره."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Suit(str, Enum):
    SPADES = "S"    # پیک
    HEARTS = "H"    # دل
    DIAMONDS = "D"  # خشت
    CLUBS = "C"     # گشنیز


SUIT_ORDER = (Suit.SPADES, Suit.HEARTS, Suit.DIAMONDS, Suit.CLUBS)
SUIT_EMOJI = {Suit.SPADES: "♠️", Suit.HEARTS: "♥️", Suit.DIAMONDS: "♦️", Suit.CLUBS: "♣️"}
SUIT_NAME_FA = {Suit.SPADES: "پیک", Suit.HEARTS: "دل", Suit.DIAMONDS: "خشت", Suit.CLUBS: "گشنیز"}

RANK_LABELS = {11: "J", 12: "Q", 13: "K", 14: "A"}
_LABEL_TO_RANK = {label: rank for rank, label in RANK_LABELS.items()}
MIN_RANK, MAX_RANK = 2, 14  # ۲ تا آس (آس بالاترینه)


@dataclass(frozen=True)
class Card:
    suit: Suit
    rank: int

    def __post_init__(self) -> None:
        if not MIN_RANK <= self.rank <= MAX_RANK:
            raise ValueError(f"رتبه‌ی نامعتبر: {self.rank}")

    @property
    def code(self) -> str:
        """کد کوتاه و یکتا (برای callback_data و ذخیره)؛ مثل SA ، H10 ، D7"""
        return f"{self.suit.value}{RANK_LABELS.get(self.rank, self.rank)}"

    @property
    def label(self) -> str:
        """متن نمایشی؛ مثل A♠️"""
        return f"{RANK_LABELS.get(self.rank, self.rank)}{SUIT_EMOJI[self.suit]}"

    @classmethod
    def from_code(cls, code: str) -> Card:
        if len(code) < 2:
            raise ValueError(f"کد کارت نامعتبر: {code!r}")
        try:
            suit = Suit(code[0])
        except ValueError:
            raise ValueError(f"خال نامعتبر: {code!r}") from None
        body = code[1:]
        rank = _LABEL_TO_RANK.get(body)
        if rank is None:
            if not body.isdigit():
                raise ValueError(f"رتبه‌ی نامعتبر: {code!r}")
            rank = int(body)
        return cls(suit, rank)


def full_deck() -> list[Card]:
    return [Card(suit, rank) for suit in SUIT_ORDER for rank in range(MIN_RANK, MAX_RANK + 1)]


def sort_hand(cards: list[Card], first_suit: Suit | None = None) -> list[Card]:
    """مرتب‌سازی برای نمایش: خال‌ها به ترتیب (خال اول‌ویژه، مثلاً حکم، اول) و رتبه‌ها نزولی"""
    suits = list(SUIT_ORDER)
    if first_suit is not None:
        suits.remove(first_suit)
        suits.insert(0, first_suit)
    return sorted(cards, key=lambda c: (suits.index(c.suit), -c.rank))
