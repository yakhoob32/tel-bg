import pytest

from games.cards import (
    MAX_RANK,
    MIN_RANK,
    SUIT_EMOJI,
    SUIT_ORDER,
    Card,
    Suit,
    full_deck,
    sort_hand,
)


def test_full_deck_has_52_unique_cards():
    deck = full_deck()
    assert len(deck) == 52 and len(set(deck)) == 52
    for suit in SUIT_ORDER:
        assert sum(c.suit == suit for c in deck) == 13
    assert {c.rank for c in deck} == set(range(MIN_RANK, MAX_RANK + 1))


def test_every_card_code_roundtrips_and_is_unique():
    codes = set()
    for card in full_deck():
        assert Card.from_code(card.code) == card
        codes.add(card.code)
    assert len(codes) == 52


@pytest.mark.parametrize("code,suit,rank", [
    ("SA", Suit.SPADES, 14), ("HK", Suit.HEARTS, 13), ("DQ", Suit.DIAMONDS, 12),
    ("CJ", Suit.CLUBS, 11), ("H10", Suit.HEARTS, 10), ("S2", Suit.SPADES, 2),
])
def test_known_codes(code, suit, rank):
    card = Card.from_code(code)
    assert (card.suit, card.rank) == (suit, rank)
    assert card.code == code


@pytest.mark.parametrize("bad", ["", "S", "XA", "S1", "S15", "SZ", "S0", "10S", "s14", "SAA"])
def test_invalid_codes_rejected(bad):
    with pytest.raises(ValueError):
        Card.from_code(bad)


def test_rank_range_validated():
    with pytest.raises(ValueError):
        Card(Suit.SPADES, 1)
    with pytest.raises(ValueError):
        Card(Suit.SPADES, 15)


def test_label_uses_suit_emoji():
    assert Card(Suit.SPADES, 14).label == "A♠️"
    assert Card(Suit.HEARTS, 10).label == "10♥️"
    assert Card(Suit.CLUBS, 7).label == "7♣️"
    assert all(e in c.label for s, e in SUIT_EMOJI.items() for c in [Card(s, 5)])


def test_callback_data_for_cards_is_short():
    assert max(len(c.code) for c in full_deck()) <= 3


def test_sort_hand_groups_suits_and_orders_ranks_descending():
    hand = [Card(Suit.CLUBS, 3), Card(Suit.SPADES, 5), Card(Suit.SPADES, 14), Card(Suit.HEARTS, 9)]
    ordered = sort_hand(hand)
    assert [c.code for c in ordered] == ["SA", "S5", "H9", "C3"]


def test_sort_hand_puts_requested_suit_first():
    hand = [Card(Suit.CLUBS, 3), Card(Suit.SPADES, 5), Card(Suit.HEARTS, 9), Card(Suit.CLUBS, 12)]
    ordered = sort_hand(hand, first_suit=Suit.CLUBS)
    assert [c.code for c in ordered] == ["CQ", "C3", "S5", "H9"]
