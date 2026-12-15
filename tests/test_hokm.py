import random

import pytest

from games.base import GameFinished, InvalidMove, NotYourTurn
from games.cards import SUIT_NAME_FA, Card, Suit, full_deck
from games.hokm import (
    SEATS,
    TOTAL_TRICKS,
    Hokm,
    Phase,
    PlayAction,
    TrumpAction,
    team_of,
)

P = [10, 20, 30, 40]  # صندلی‌های ۰ تا ۳
S, H, D, C = Suit.SPADES, Suit.HEARTS, Suit.DIAMONDS, Suit.CLUBS


def new_game(target=7, seed=1):
    return Hokm(P, target_points=target, rng=random.Random(seed))


def c(code):
    return Card.from_code(code)


def pick_trump(g, suit=S):
    g.play(g.current_player, TrumpAction(suit))


def custom(hands, trump=S, hakem=0, turn=None, target=7):
    """بازی با دست‌های دلخواه (برای تست دقیق قوانین)"""
    g = new_game(target)
    g.hands = {s: [c(x) for x in cards] for s, cards in hands.items()}
    g.trump = trump
    g.phase = Phase.PLAY
    g.hakem = hakem
    g.leader = g.turn = hakem if turn is None else turn
    g.trick = []
    g.tricks = [0, 0]
    return g


def play_code(g, seat, code):
    g.play(P[seat], PlayAction(c(code)))


# ---------- ساخت و پخش ----------

def test_needs_four_distinct_players():
    for bad in ([1, 2, 3], [1, 2, 3, 3], [1, 2, 3, 4, 5]):
        with pytest.raises(ValueError):
            Hokm(bad)
    with pytest.raises(ValueError):
        Hokm(P, target_points=0)


def test_deal_gives_13_unique_cards_each_covering_the_deck():
    for seed in range(30):
        g = new_game(seed=seed)
        assert all(len(h) == 13 for h in g.hands.values())
        every = [card for h in g.hands.values() for card in h]
        assert len(every) == 52 and set(every) == set(full_deck())


def test_initial_state():
    g = new_game()
    assert g.phase is Phase.TRUMP and g.trump is None
    assert g.points == [0, 0] and g.hand_no == 1 and g.tricks == [0, 0]
    assert g.trick == [] and g.last_trick is None and g.last_hand is None
    assert not g.is_finished and g.result() is None
    assert g.players == tuple(P) and g.game_id == "hokm"


def test_first_hakem_holds_an_ace_and_sees_five_of_his_cards():
    for seed in range(60):
        g = new_game(seed=seed)
        assert any(card.rank == 14 for card in g.hands[g.hakem])
        assert len(g.hakem_first5) == 5
        assert all(card in g.hands[g.hakem] for card in g.hakem_first5)
        assert g.current_player == P[g.hakem] == g.hakem_id


def test_hakem_choice_is_spread_over_all_seats():
    assert {new_game(seed=s).hakem for s in range(80)} == {0, 1, 2, 3}


def test_before_trump_only_hakem_sees_first_five():
    g = new_game()
    for seat in range(SEATS):
        visible = g.visible_hand_of(P[seat])
        if seat == g.hakem:
            assert len(visible) == 5
        else:
            assert visible == []


def test_after_trump_everyone_sees_all_13_cards_trump_first():
    g = new_game()
    pick_trump(g, H)
    for seat in range(SEATS):
        hand = g.visible_hand_of(P[seat])
        assert len(hand) == 13
        suits = [card.suit for card in hand]
        if H in suits:
            assert suits[0] == H


def test_teams_are_opposite_seats():
    g = new_game()
    assert g.team_players(0) == (P[0], P[2]) and g.team_players(1) == (P[1], P[3])
    assert g.partner_of(P[0]) == P[2] and g.partner_of(P[3]) == P[1]
    assert [team_of(s) for s in range(4)] == [0, 1, 0, 1]


# ---------- انتخاب حکم ----------

def test_only_hakem_can_choose_trump():
    g = new_game()
    for seat in range(SEATS):
        if seat != g.hakem:
            with pytest.raises(NotYourTurn):
                g.play(P[seat], TrumpAction(S))
    assert g.phase is Phase.TRUMP and g.trump is None


def test_spectator_cannot_act():
    g = new_game()
    with pytest.raises(NotYourTurn):
        g.play(999, TrumpAction(S))


def test_choosing_trump_starts_play_with_hakem_leading():
    g = new_game()
    pick_trump(g, D)
    assert g.phase is Phase.PLAY and g.trump == D
    assert g.turn == g.leader == g.hakem and g.current_player == g.hakem_id


def test_cannot_choose_trump_twice_or_play_card_before_trump():
    g = new_game()
    card = g.hands[g.hakem][0]
    with pytest.raises(InvalidMove):
        g.play(g.hakem_id, PlayAction(card))
    pick_trump(g, S)
    with pytest.raises(InvalidMove):
        g.play(g.hakem_id, TrumpAction(H))
    assert g.trump == S


# ---------- بازی کردن کارت و قانون هم‌خال ----------

def test_wrong_turn_and_foreign_card_rejected_without_change():
    g = new_game()
    pick_trump(g)
    before = g.to_dict()
    other = (g.hakem + 1) % 4
    with pytest.raises(NotYourTurn):
        g.play(P[other], PlayAction(g.hands[other][0]))
    foreign = g.hands[other][0]
    with pytest.raises(InvalidMove):
        g.play(g.hakem_id, PlayAction(foreign))
    assert g.to_dict() == before


def test_must_follow_suit_when_able():
    g = custom({
        0: ["H5", "S3"], 1: ["H9", "D4"], 2: ["C2", "C3"], 3: ["D2", "D3"],
    })
    play_code(g, 0, "H5")
    before = g.to_dict()
    with pytest.raises(InvalidMove) as e:
        play_code(g, 1, "D4")          # H9 دارد ولی خال دیگه‌ای زد
    assert SUIT_NAME_FA[H] in str(e.value)
    assert g.to_dict() == before
    play_code(g, 1, "H9")


def test_may_play_anything_when_void_in_lead_suit():
    g = custom({
        0: ["H5", "S3"], 1: ["H9", "D4"], 2: ["C2", "C3"], 3: ["D2", "D3"],
    })
    play_code(g, 0, "H5")
    play_code(g, 1, "H9")
    play_code(g, 2, "C2")              # هیچ دلی ندارد؛ هر کارتی آزاده
    assert len(g.trick) == 3


def test_legal_cards():
    g = custom({
        0: ["H5", "S3", "C9"], 1: ["H9", "H2", "D4"], 2: ["C2"], 3: ["D2"],
    })
    assert set(card.code for card in g.legal_cards(P[0])) == {"H5", "S3", "C9"}  # شروع‌کننده آزاد
    assert g.legal_cards(P[1]) == []                                             # نوبتش نیست
    play_code(g, 0, "H5")
    assert set(card.code for card in g.legal_cards(P[1])) == {"H9", "H2"}        # باید هم‌خال
    assert g.legal_cards(P[0]) == []


def test_turn_rotates_by_seat():
    g = custom({0: ["H3"], 1: ["H4"], 2: ["H2"], 3: ["H5"]}, turn=2, hakem=2)
    play_code(g, 2, "H2")
    assert g.current_player == P[3]
    play_code(g, 3, "H5")
    assert g.current_player == P[0]       # بعد از ۳ دوباره ۰


# ---------- برنده‌ی هر دور ----------

@pytest.mark.parametrize("plays,trump,winner", [
    # بالاترین کارت هم‌خال می‌بره
    ([(0, "H5"), (1, "H9"), (2, "H7"), (3, "H2")], S, 1),
    # آس بالاترینه
    ([(0, "HK"), (1, "HA"), (2, "HQ"), (3, "HJ")], S, 1),
    # حکم روی هر خال دیگه‌ای می‌بره
    ([(0, "H5"), (1, "H9"), (2, "S2"), (3, "HA")], S, 2),
    # حکم بالاتر روی حکم پایین‌تر می‌بره
    ([(0, "H5"), (1, "S3"), (2, "S9"), (3, "S4")], S, 2),
    # کارت غیرهم‌خال و غیرحکم هرچقدر بالا باشه نمی‌بره
    ([(0, "H5"), (1, "DA"), (2, "CK"), (3, "H6")], S, 3),
    # اولین کارت اگه خودش حکم باشه
    ([(0, "S5"), (1, "SA"), (2, "H9"), (3, "S7")], S, 1),
    # وقتی حکم همخال با اولین کارت نیست و کسی حکم نزده
    ([(0, "D4"), (1, "H9"), (2, "D8"), (3, "C2")], S, 2),
])
def test_trick_winner(plays, trump, winner):
    trick = [(seat, c(code)) for seat, code in plays]
    assert Hokm._trick_winner(trick, trump) == winner


def test_trick_resolution_updates_score_leader_and_record():
    g = custom({
        0: ["H5", "C2"], 1: ["H9", "C3"], 2: ["S2", "C4"], 3: ["HA", "C5"],
    })
    play_code(g, 0, "H5"); play_code(g, 1, "H9"); play_code(g, 2, "S2"); play_code(g, 3, "HA")
    assert g.trick == []
    assert g.tricks == [1, 0]                      # صندلی ۲ (تیم ۰) با حکم برد
    assert g.leader == g.turn == 2
    assert g.last_trick.winner == 2
    assert [(s, card.code) for s, card in g.last_trick.plays] == [(0, "H5"), (1, "H9"), (2, "S2"), (3, "HA")]
    assert g.current_player == P[2]


def test_winner_of_trick_leads_the_next_one_with_any_card():
    g = custom({
        0: ["H5", "C2"], 1: ["H9", "C3"], 2: ["H7", "C4"], 3: ["H2", "C5"],
    })
    for seat, code in [(0, "H5"), (1, "H9"), (2, "H7"), (3, "H2")]:
        play_code(g, seat, code)
    assert g.turn == 1                              # برنده‌ی دور (صندلی ۱) شروع می‌کنه
    assert {card.code for card in g.legal_cards(P[1])} == {"C3"}
    play_code(g, 1, "C3")


# ---------- پایان دست و امتیاز (آزمون مستقیم قوانین) ----------

def test_normal_hand_gives_one_point_and_hakem_stays_when_his_team_wins():
    g = new_game()
    g.trump, g.hakem, g.tricks = H, 0, [7, 4]
    g._finish_hand(0)
    assert g.points == [1, 0]
    assert g.last_hand.kind == "normal" and g.last_hand.points == 1
    assert g.last_hand.trump == H and g.last_hand.tricks == (7, 4) and g.last_hand.hakem == 0
    assert g.hakem == 0 and g.hand_no == 2


def test_kot_by_hakem_team_gives_two_points():
    g = new_game()
    g.trump, g.hakem, g.tricks = H, 2, [7, 0]
    g._finish_hand(0)
    assert g.points == [2, 0] and g.last_hand.kind == "kot"
    assert g.hakem == 2


def test_hakem_kot_gives_three_points_and_passes_hakem():
    g = new_game()
    g.trump, g.hakem, g.tricks = H, 0, [0, 7]
    g._finish_hand(1)
    assert g.points == [0, 3] and g.last_hand.kind == "hakem_kot"
    assert g.hakem == 1


def test_non_hakem_team_winning_normally_gets_one_point_and_takes_hakem():
    g = new_game()
    g.trump, g.hakem, g.tricks = S, 3, [7, 3]
    g._finish_hand(0)
    assert g.points == [1, 0] and g.last_hand.kind == "normal"
    assert g.hakem == 0           # بعد از ۳ می‌رسه به ۰ (حریف)


def test_hakem_passes_to_next_seat_wrapping_around():
    g = new_game()
    g.trump, g.hakem, g.tricks = S, 3, [7, 0]   # تیم ۰ حاکم نبوده و کوت کرده
    g._finish_hand(0)
    assert g.hakem == 0 and g.last_hand.kind == "hakem_kot"


def test_new_hand_is_dealt_fresh():
    g = new_game()
    pick_trump(g)
    g.tricks = [7, 2]
    g.trump = S
    g._finish_hand(0)
    assert g.phase is Phase.TRUMP and g.trump is None
    assert g.tricks == [0, 0] and g.trick == []
    assert all(len(h) == 13 for h in g.hands.values())
    assert len({card for h in g.hands.values() for card in h}) == 52
    assert len(g.hakem_first5) == 5 and g.current_player == g.hakem_id


def test_match_ends_when_target_reached():
    g = new_game(target=3)
    g.trump, g.hakem, g.tricks = S, 0, [7, 0]
    g._finish_hand(0)                 # کوت: ۲ امتیاز
    assert not g.is_finished and g.points == [2, 0]
    g.trump, g.tricks = S, [7, 5]
    g._finish_hand(0)                 # +۱ ← ۳ امتیاز
    assert g.is_finished and g.winner_team == 0 and g.phase is Phase.FINISHED
    assert g.current_player is None


def test_target_one_ends_after_first_hand():
    g = new_game(target=1)
    g.trump, g.hakem, g.tricks = S, 1, [3, 7]
    g._finish_hand(1)
    assert g.is_finished and g.winner_team == 1


def test_points_can_exceed_target_with_kot():
    g = new_game(target=7)
    g.points = [6, 0]
    g.trump, g.hakem, g.tricks = S, 0, [0, 7]  # کوت علیه حاکم: ۳ امتیاز
    g._finish_hand(1)
    assert g.points == [6, 3] and not g.is_finished
    g.points = [0, 6]
    g.trump, g.hakem, g.tricks = S, 1, [0, 7]
    g._finish_hand(1)
    assert g.points == [0, 8] and g.is_finished


def test_play_after_finish_rejected():
    g = new_game(target=1)
    g.trump, g.hakem, g.tricks = S, 0, [7, 0]
    g._finish_hand(0)
    with pytest.raises(GameFinished):
        g.play(P[0], TrumpAction(S))
    with pytest.raises(GameFinished):
        g.play(P[0], PlayAction(c("SA")))


def test_result_lists_winning_team():
    g = new_game(target=1)
    g.trump, g.hakem, g.tricks = S, 0, [3, 7]
    g._finish_hand(1)
    r = g.result()
    assert r.game_id == "hokm"
    assert set(r.winners) == {P[1], P[3]} and r.winner in (P[1], P[3])
    assert set(r.winner_ids) == {P[1], P[3]}
    assert set(r.players) == set(P)
    assert r.details["target"] == 1 and r.details["points"] == [0, 1]
    assert r.details["teams"] == [[P[0], P[2]], [P[1], P[3]]]


# ---------- ورودی callback ----------

def test_parse_action():
    assert Hokm.parse_action("t:S") == TrumpAction(S)
    assert Hokm.parse_action("c:H10") == PlayAction(Card(H, 10))
    assert Hokm.parse_action("c:SA") == PlayAction(Card(S, 14))


@pytest.mark.parametrize("bad", ["", "x:1", "t:Z", "t:", "c:", "c:H15", "c:XA", "S", None, 5, "c:H0"])
def test_parse_action_rejects_garbage(bad):
    with pytest.raises(InvalidMove):
        Hokm.parse_action(bad)


def test_play_rejects_non_action_objects():
    g = new_game()
    with pytest.raises(InvalidMove):
        g.play(g.hakem_id, "S")


# ---------- ذخیره و بازیابی ----------

def assert_roundtrip(g):
    g2 = Hokm.from_dict(g.to_dict())
    assert g2.to_dict() == g.to_dict()
    assert g2.current_player == g.current_player
    assert g2.phase == g.phase and g2.trump == g.trump


def test_roundtrip_in_every_phase():
    g = new_game(target=2, seed=4)
    assert_roundtrip(g)                       # انتخاب حکم
    pick_trump(g, H)
    assert_roundtrip(g)                       # شروع دست
    p = g.current_player
    g.play(p, PlayAction(g.legal_cards(p)[0]))
    assert_roundtrip(g)                       # وسط یه دور
    g.tricks, g.hakem = [7, 0], 0
    g.trump = H
    g._finish_hand(0)
    assert_roundtrip(g)                       # بعد از پایان یه دست (last_hand و last_trick)
    g.trump, g.tricks, g.hakem = S, [7, 1], g.hakem
    g._finish_hand(team_of(g.hakem))
    assert g.is_finished
    assert_roundtrip(g)                       # بازی تموم‌شده


def test_roundtrip_keeps_hidden_state():
    g = new_game(seed=9)
    g2 = Hokm.from_dict(g.to_dict())
    assert g2.hands == g.hands and g2.hakem_first5 == g.hakem_first5


def test_from_dict_rejects_broken_data():
    d = new_game().to_dict()
    d["hands"].pop("3")
    with pytest.raises(ValueError):
        Hokm.from_dict(d)
    d = new_game().to_dict()
    d["hands"]["0"][0] = "ZZ"
    with pytest.raises(ValueError):
        Hokm.from_dict(d)


# ---------- بازی‌های کامل تصادفی (fuzz) ----------

def random_move(g, rng):
    p = g.current_player
    if g.phase is Phase.TRUMP:
        return p, TrumpAction(rng.choice(list(Suit)))
    return p, PlayAction(rng.choice(g.legal_cards(p)))


def check_invariants(g):
    if g.phase is Phase.FINISHED:
        return
    played = 4 * sum(g.tricks)
    in_hands = sum(len(h) for h in g.hands.values())
    assert in_hands + len(g.trick) + played == 52
    in_trick = {seat for seat, _ in g.trick}
    for seat, hand in g.hands.items():
        assert len(hand) == TOTAL_TRICKS - sum(g.tricks) - (1 if seat in in_trick else 0)
        assert len(set(hand)) == len(hand)
    assert max(g.tricks) <= 7
    # کارتی دو جا نیست
    on_table = [card for _, card in g.trick]
    assert not (set(on_table) & {card for h in g.hands.values() for card in h})
    # ترتیب نوبت درسته
    if g.trick:
        assert g.turn == (g.trick[-1][0] + 1) % 4
        assert g.trick[0][0] == g.leader


def test_random_full_matches_stay_consistent():
    rng = random.Random(2026)
    for game_no in range(120):
        target = rng.choice([1, 3, 7])
        g = new_game(target=target, seed=rng.randrange(10**6))
        steps, last_hand_no, hakem_before = 0, g.hand_no, g.hakem
        while not g.is_finished:
            steps += 1
            assert steps < 5000
            check_invariants(g)
            player, action = random_move(g, rng)
            g.play(player, action)
            if g.hand_no != last_hand_no:   # دست تموم شد؛ قانون حاکم رو چک کن
                lh = g.last_hand
                if lh.winner_team == team_of(hakem_before):
                    assert g.hakem == hakem_before
                else:
                    assert g.hakem == (hakem_before + 1) % 4
                assert 1 <= lh.points <= 3
                assert max(lh.tricks) == 7
                last_hand_no, hakem_before = g.hand_no, g.hakem
        win, lose = g.winner_team, 1 - g.winner_team
        assert g.points[win] >= target and g.points[lose] < target
        assert set(g.result().winners) == set(g.team_players(win))


def test_illegal_attempts_never_change_state():
    rng = random.Random(5)
    g = new_game(target=3, seed=11)
    for _ in range(600):
        if g.is_finished:
            break
        before = g.to_dict()
        who = rng.choice(P + [999])
        card = rng.choice(full_deck())
        action = rng.choice([PlayAction(card), TrumpAction(rng.choice(list(Suit)))])
        try:
            g.play(who, action)
        except (InvalidMove, NotYourTurn):
            assert g.to_dict() == before
        else:
            check_invariants(g)
        # بعد از هر تلاش یه حرکت قانونی هم می‌زنیم تا بازی جلو بره
        if not g.is_finished:
            p, a = random_move(g, rng)
            g.play(p, a)


def test_roundtrip_at_every_step_of_a_full_match():
    rng = random.Random(77)
    g = new_game(target=3, seed=3)
    while not g.is_finished:
        g = Hokm.from_dict(g.to_dict(), rng=random.Random(rng.randrange(10**6)))
        p, a = random_move(g, rng)
        g.play(p, a)
    assert g.winner_team is not None
