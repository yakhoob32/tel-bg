import asyncio
import random

import pytest

from games.base import GameFinished, InvalidMove, NotYourTurn
from games.cards import Card, Suit, full_deck
from games.hokm import Hokm, Phase, PlayAction, TrumpAction
from handlers.hokm import parse_hk
from keyboards import hokm_hand_keyboard, hokm_table_keyboard, hokm_trump_keyboard, lobby_keyboard
from services import runtime
from services.game_manager import (
    AlreadyJoined,
    GameManager,
    NotWaiting,
    Player,
    SessionState,
    Ttl,
)
from services.hokm_dm import HokmDm
from services.persistence import Persistence, session_from_row, session_to_row
from storage.db import Database
from views import render
from views.common import lobby_text
from views.hokm import dm_closed_text, dm_view, hand_popup_text

PLAYERS = [Player(1, "Ali"), Player(2, "Reza"), Player(3, "Sara"), Player(4, "Mamad")]
CHAT, MSG = -1001234567890, 777


def lobby(seed=1, target=7, **kw):
    m = GameManager(rng=random.Random(seed), **kw)
    s = m.create(CHAT, MSG, "hokm", PLAYERS[0], settings={"target": target})
    s.chat_title = "گروه تست"
    return m, s


def started(seed=1, target=7):
    m, s = lobby(seed, target)
    for p in PLAYERS:
        m.join(s, p)
    return m, s


def flat(markup):
    return [b for row in markup.inline_keyboard for b in row]


def random_move(g, rng):
    p = g.current_player
    if g.phase is Phase.TRUMP:
        return p, TrumpAction(rng.choice(list(Suit)))
    return p, PlayAction(rng.choice(g.legal_cards(p)))


# ---------- لابی ۴ نفره ----------

def test_lobby_needs_four_players_to_start():
    m, s = lobby()
    for i, p in enumerate(PLAYERS[:3]):
        assert m.join(s, p) is False
        assert s.state == SessionState.WAITING and s.game is None
    assert m.join(s, PLAYERS[3]) is True
    assert s.state == SessionState.IN_PROGRESS
    assert isinstance(s.game, Hokm) and set(s.game.players) == {p.id for p in PLAYERS}
    assert s.game.target_points == 7


def test_fifth_player_and_duplicates_rejected():
    m, s = lobby()
    m.join(s, PLAYERS[0])
    with pytest.raises(AlreadyJoined):
        m.join(s, PLAYERS[0])
    for p in PLAYERS[1:]:
        m.join(s, p)
    with pytest.raises(NotWaiting):
        m.join(s, Player(5, "Late"))
    assert len(s.players) == 4


def test_creator_does_not_have_to_play():
    m, s = lobby()
    for p in PLAYERS[1:] + [Player(5, "Extra")]:
        m.join(s, p)
    assert PLAYERS[0].id not in s.game.players


def test_seating_and_teams_are_random():
    first_seats = set()
    team_pairs = set()
    for seed in range(40):
        m, s = started(seed)
        first_seats.add(s.game.players[0])
        team_pairs.add(frozenset(s.game.team_players(0)))
    assert first_seats == {1, 2, 3, 4}
    assert len(team_pairs) >= 3  # تیم‌ها هم قرعه‌کشی می‌شن


def test_cancel_before_start():
    m, s = lobby()
    m.join(s, PLAYERS[0])
    m.cancel(s, PLAYERS[0].id)
    assert m.get(CHAT, MSG) is None


def test_rematch_style_lobby_keeps_target_and_creator_first():
    m, s = lobby()
    new = m.create(CHAT, MSG + 1, "hokm", PLAYERS[1], join_creator=True, settings={"target": 3})
    assert new.players == [PLAYERS[1]]
    for p in (PLAYERS[0], PLAYERS[2], PLAYERS[3]):
        m.join(new, p)
    assert new.game.target_points == 3


def test_full_match_through_manager_finishes_and_blocks_more_moves():
    m, s = started(seed=5, target=1)
    rng = random.Random(1)
    steps = 0
    while s.state == SessionState.IN_PROGRESS:
        steps += 1
        assert steps < 400
        p, a = random_move(s.game, rng)
        m.play(s, p, a)
    assert s.state == SessionState.FINISHED and s.game.winner_team is not None
    with pytest.raises(GameFinished):
        m.play(s, PLAYERS[0].id, TrumpAction(Suit.SPADES))


def test_spectator_and_wrong_turn_through_manager():
    m, s = started()
    g = s.game
    with pytest.raises(NotYourTurn):
        m.play(s, 999, TrumpAction(Suit.SPADES))
    other = next(p for p in g.players if p != g.hakem_id)
    with pytest.raises(NotYourTurn):
        m.play(s, other, TrumpAction(Suit.SPADES))


def test_hokm_session_expires_like_the_others():
    clock = [0.0]
    m = GameManager(rng=random.Random(1), clock=lambda: clock[0], ttl=Ttl(playing=10))
    s = m.create(CHAT, MSG, "hokm", PLAYERS[0], settings={"target": 3})
    for p in PLAYERS:
        m.join(s, p)
    clock[0] = 10
    assert m.expire(s) == SessionState.IN_PROGRESS
    text, kb = render(s)
    assert "بی‌تحرکی" in text and [b.callback_data for b in flat(kb)] == ["again:hokm:3"]


# ---------- ذخیره‌سازی ----------

def test_hokm_roundtrip_through_session_rows_mid_game():
    m, s = started(seed=2)
    rng = random.Random(9)
    for _ in range(30):
        p, a = random_move(s.game, rng)
        m.play(s, p, a)
    s2 = session_from_row(session_to_row(s), m.clock_now(), m.wall_now())
    assert isinstance(s2.game, Hokm)
    assert s2.game.to_dict() == s.game.to_dict()
    assert session_to_row(s).game_version == 1
    m2 = GameManager(rng=random.Random(3))
    m2.restore(s2)
    p, a = random_move(s2.game, rng)
    m2.play(s2, p, a)   # بعد از بازیابی ادامه می‌ده


def test_finished_hokm_records_both_team_members_as_winners():
    db = Database(":memory:")
    m, s = started(seed=3, target=1)

    async def run():
        p = Persistence(db, m)
        p.attach()
        await p.start()
        rng = random.Random(4)
        while s.state == SessionState.IN_PROGRESS:
            pl, a = random_move(s.game, rng)
            m.play(s, pl, a)
        await p.stop()
        return p

    p = asyncio.run(run())
    assert p.results.count("hokm") == 1
    board = {b.user_id: b for b in p.results.leaderboard("hokm")}
    winners = set(s.game.result().winners)
    assert len(winners) == 2
    for uid in (1, 2, 3, 4):
        assert board[uid].played == 1
        assert board[uid].wins == (1 if uid in winners else 0)
    row = db.query("SELECT outcome, details FROM results")[0]
    assert row["outcome"] == "win" and '"teams"' in row["details"]


# ---------- متن لابی و دکمه‌ها ----------

def test_lobby_text_shows_four_slots_and_dm_notice():
    m, s = lobby()
    m.join(s, PLAYERS[0])
    text = lobby_text(s)
    for emoji in ("1️⃣", "2️⃣", "3️⃣", "4️⃣"):
        assert emoji in text
    assert "(1/4)" in text and "قرعه‌کشی" in text and "پیوی" in text
    assert "تا" in text and "7" in text  # تنظیمات امتیاز هدف


def test_two_player_lobby_text_is_unchanged():
    m = GameManager(rng=random.Random(1))
    s = m.create(1, 1, "ttt", PLAYERS[0])
    text = lobby_text(s)
    assert "(0/2)" in text and "3️⃣" not in text and "پیوی" not in text


def test_lobby_has_start_bot_button_only_with_username():
    m, s = lobby()
    runtime.set_bot_username(None)
    assert not [b for b in flat(render(s)[1]) if b.url]
    runtime.set_bot_username("my_game_bot")
    try:
        buttons = [b for b in flat(render(s)[1]) if b.url]
        assert [b.url for b in buttons] == ["https://t.me/my_game_bot?start=hokm"]
    finally:
        runtime.set_bot_username(None)


def test_plain_lobby_keyboard_has_no_url_button():
    assert not [b for b in flat(lobby_keyboard()) if b.url]


# ---------- حریم خصوصی: میز توی گروه هیچ کارت مخفی‌ای نشون نمی‌ده ----------

def public_cards(g):
    cards = {c for _, c in g.trick}
    if g.last_trick:
        cards |= {c for _, c in g.last_trick.plays}
    return cards


def test_group_message_never_leaks_cards_in_hands():
    m, s = started(seed=6)
    g = s.game
    rng = random.Random(8)
    for step in range(60):
        text, _ = render(s)
        hidden = {c for h in g.hands.values() for c in h} - public_cards(g)
        for card in hidden:
            assert card.label not in text, f"{card.label} توی پیام گروه لو رفت"
        if g.is_finished:
            break
        p, a = random_move(g, rng)
        m.play(s, p, a)


def test_group_message_trump_phase():
    m, s = started()
    text, kb = render(s)
    assert "حاکم" in text and "حکم" in text
    assert [b.callback_data for b in flat(kb)] == ["hk:hand"]


def test_group_message_play_phase_shows_trump_table_and_turn():
    m, s = started()
    g = s.game
    m.play(s, g.hakem_id, TrumpAction(Suit.HEARTS))
    first = g.legal_cards(g.current_player)[0]
    m.play(s, g.current_player, PlayAction(first))
    text, _ = render(s)
    assert "♥️ دل" in text and "روی میز" in text and first.label in text and "نوبت" in text


def test_group_message_after_a_trick_shows_last_trick_and_winner():
    m, s = started()
    g = s.game
    m.play(s, g.hakem_id, TrumpAction(Suit.CLUBS))
    for _ in range(4):
        p = g.current_player
        m.play(s, p, PlayAction(g.legal_cards(p)[0]))
    text, _ = render(s)
    assert "دور قبل" in text and "برد" in text


def test_group_message_finished_shows_winning_team_and_rematch_button():
    m, s = started(seed=3, target=1)
    rng = random.Random(4)
    while s.state == SessionState.IN_PROGRESS:
        p, a = random_move(s.game, rng)
        m.play(s, p, a)
    text, kb = render(s)
    assert "برنده شد" in text
    assert [b.callback_data for b in flat(kb)] == ["again:hokm:1"]


# ---------- پاپ‌آپ «دست من» ----------

def rank_tokens(text):
    body = "\n".join(l for l in text.splitlines() if l and l[0] in "♠♥♦♣")
    return [t for t in body.replace("♠️", " ").replace("♥️", " ").replace("♦️", " ").replace("♣️", " ").split()]


def test_popup_for_spectator_and_for_waiting_players():
    m, s = started()
    g = s.game
    assert "بازیکن این بازی نیستی" in hand_popup_text(s, 999)
    non_hakem = next(p for p in g.players if p != g.hakem_id)
    assert "حاکم داره" in hand_popup_text(s, non_hakem)
    assert rank_tokens(hand_popup_text(s, non_hakem)) == []


def test_popup_hakem_sees_five_cards_before_trump_then_everyone_sees_thirteen():
    m, s = started()
    g = s.game
    assert len(rank_tokens(hand_popup_text(s, g.hakem_id))) == 5
    m.play(s, g.hakem_id, TrumpAction(Suit.SPADES))
    for uid in g.players:
        assert len(rank_tokens(hand_popup_text(s, uid))) == 13


def test_popup_never_exceeds_telegram_limit_or_shows_others_cards():
    for seed in range(40):
        m, s = started(seed)
        g = s.game
        m.play(s, g.hakem_id, TrumpAction(random.Random(seed).choice(list(Suit))))
        for uid in g.players:
            text = hand_popup_text(s, uid)
            assert len(text) <= 200
            for other in g.players:
                if other != uid:
                    for card in g.hands[g.seat_of(other)]:
                        assert card.label not in text


# ---------- پیام خصوصی هر بازیکن ----------

def test_dm_for_hakem_in_trump_phase_has_four_suit_buttons_only():
    m, s = started()
    g = s.game
    text, kb = dm_view(s, g.hakem_id)
    assert "تو حاکمی" in text and "گروه تست" in text
    buttons = flat(kb)
    assert [b.callback_data.split(":")[-2:] for b in buttons] == [["t", "S"], ["t", "H"], ["t", "D"], ["t", "C"]]
    assert all(b.callback_data.startswith(f"hk:{CHAT}:{MSG}:") for b in buttons)


def test_dm_for_other_players_in_trump_phase_has_no_buttons():
    m, s = started()
    g = s.game
    for uid in g.players:
        if uid != g.hakem_id:
            text, kb = dm_view(s, uid)
            assert kb is None and "حاکم" in text


def test_dm_in_play_phase_has_one_button_per_card():
    m, s = started()
    g = s.game
    m.play(s, g.hakem_id, TrumpAction(Suit.DIAMONDS))
    for uid in g.players:
        text, kb = dm_view(s, uid)
        buttons = flat(kb)
        assert len(buttons) == 13
        assert {b.callback_data.split(":")[-1] for b in buttons} == {c.code for c in g.hand_of(uid)}
        assert all(b.callback_data.startswith("hk:") and ":c:" in b.callback_data for b in buttons)
        assert all(len(row) <= 6 for row in kb.inline_keyboard)
        assert "هم‌تیمی" in text and "♦️ خشت" in text


def test_dm_marks_turn_and_waiting():
    m, s = started()
    g = s.game
    m.play(s, g.hakem_id, TrumpAction(Suit.SPADES))
    turn_text, _ = dm_view(s, g.current_player)
    assert "نوبت توئه" in turn_text and "تو شروع می‌کنی" in turn_text
    other = next(p for p in g.players if p != g.current_player)
    wait_text, _ = dm_view(s, other)
    assert "منتظر بقیه" in wait_text and "نوبت توئه" not in wait_text


def test_dm_marks_illegal_cards_when_following_suit_is_required():
    m, s = started(seed=4)
    g = s.game
    m.play(s, g.hakem_id, TrumpAction(Suit.SPADES))
    leader = g.current_player
    m.play(s, leader, PlayAction(g.legal_cards(leader)[0]))
    uid = g.current_player
    lead = g.lead_suit
    hand = g.hand_of(uid)
    text, kb = dm_view(s, uid)
    assert "روی میز" in text
    marks = {b.callback_data.split(":")[-1]: b.text.startswith("▫️") for b in flat(kb)}
    if any(c.suit == lead for c in hand):
        assert "باید از خال" in text
        for c in hand:
            assert marks[c.code] == (c.suit != lead)
    else:
        assert "آزاده" in text and not any(marks.values())


def test_dm_for_player_who_is_not_on_turn_has_no_marks():
    m, s = started()
    g = s.game
    m.play(s, g.hakem_id, TrumpAction(Suit.SPADES))
    other = next(p for p in g.players if p != g.current_player)
    _, kb = dm_view(s, other)
    assert not any(b.text.startswith("▫️") for b in flat(kb))


def test_callback_data_fits_telegram_limit_with_huge_ids():
    big_chat, big_msg = -1009999999999999, 2147483647
    for kb in (
        hokm_trump_keyboard(big_chat, big_msg),
        hokm_hand_keyboard(big_chat, big_msg, full_deck()[:13]),
        hokm_hand_keyboard(big_chat, big_msg, full_deck()),   # بدترین حالت: همه‌ی ۵۲ کارت
    ):
        assert all(len(b.callback_data.encode()) <= 64 for b in flat(kb))


def test_table_keyboard():
    assert [b.callback_data for b in flat(hokm_table_keyboard(False, 7))] == ["hk:hand"]
    assert [b.callback_data for b in flat(hokm_table_keyboard(True, 7))] == ["again:hokm:7"]


def test_dm_closed_text():
    m, s = started(seed=3, target=1)
    assert "بسته شد" in dm_closed_text(s)
    rng = random.Random(4)
    while s.state == SessionState.IN_PROGRESS:
        p, a = random_move(s.game, rng)
        m.play(s, p, a)
    assert "برنده شد" in dm_closed_text(s)


@pytest.mark.parametrize("data,expected", [
    ("hk:-1001234567890:777:c:H10", (-1001234567890, 777, "c", "H10")),
    ("hk:-5:1:t:S", (-5, 1, "t", "S")),
    ("hk:12:3:c:SA", (12, 3, "c", "SA")),
])
def test_parse_hk_valid(data, expected):
    assert parse_hk(data) == expected


@pytest.mark.parametrize("bad", ["hk:hand", "hk:1:2:x:S", "hk:a:2:c:SA", "hk:1:2:c:", "hk:1:2:c:sa",
                                 "ttt:mv:4", "again:hokm:7", "", None, "hk:1:2:c:SA:extra"])
def test_parse_hk_invalid(bad):
    assert parse_hk(bad) is None


# ---------- ارسال پیام‌های خصوصی ----------

class Sent:
    def __init__(self, message_id):
        self.message_id = message_id


class FakeBot:
    def __init__(self):
        self.sent, self.edits, self.deleted, self._next = [], [], [], 1000

    async def send_message(self, chat_id, text, reply_markup=None):
        self._next += 1
        self.sent.append((chat_id, self._next, text, reply_markup))
        return Sent(self._next)

    async def edit_message_text(self, text, chat_id=None, message_id=None, reply_markup=None):
        self.edits.append((chat_id, message_id, text, reply_markup))

    async def delete_message(self, chat_id, message_id):
        self.deleted.append((chat_id, message_id))


def test_on_deal_sends_one_private_message_to_each_player_and_replaces_old_ones():
    m, s = started()
    bot, dm = FakeBot(), HokmDm()
    assert asyncio.run(dm.on_deal(bot, s)) == []
    assert sorted(c for c, *_ in bot.sent) == [1, 2, 3, 4]
    first_ids = {c: mid for c, mid, *_ in bot.sent}
    assert asyncio.run(dm.on_deal(bot, s)) == []
    assert len(bot.sent) == 8
    assert {(c, mid) for c, mid in bot.deleted} == set(first_ids.items())  # پیام‌های قبلی پاک شدن


def test_on_move_notifies_next_player_and_updates_the_mover():
    m, s = started()
    g = s.game
    bot, dm = FakeBot(), HokmDm()
    asyncio.run(dm.on_deal(bot, s))
    m.play(s, g.hakem_id, TrumpAction(Suit.SPADES))
    asyncio.run(dm.on_deal(bot, s))
    bot.sent.clear(); bot.edits.clear(); bot.deleted.clear()

    mover = g.current_player
    m.play(s, mover, PlayAction(g.legal_cards(mover)[0]))
    assert asyncio.run(dm.on_move(bot, s, mover)) == []
    assert [c for c, *_ in bot.sent] == [g.current_player]        # نفر بعدی پیام تازه گرفت
    assert "نوبت توئه" in bot.sent[0][2]
    assert [c for c, *_ in bot.edits] == [mover]                   # پیام خودِ بازیکن ویرایش شد
    assert len(flat(bot.edits[0][3])) == 12                        # یه کارت کم شد
    assert "منتظر بقیه" in bot.edits[0][2]


def test_close_edits_every_message_without_buttons_and_forgets():
    m, s = started()
    bot, dm = FakeBot(), HokmDm()
    asyncio.run(dm.on_deal(bot, s))
    asyncio.run(dm.close(bot, s))
    assert sorted(c for c, *_ in bot.edits) == [1, 2, 3, 4]
    assert all(markup is None for *_, markup in bot.edits)
    assert dm.known(s, 1) is None


def test_edit_without_known_message_sends_a_new_one():
    m, s = started()
    bot, dm = FakeBot(), HokmDm()
    assert asyncio.run(dm.edit(bot, s, 1))
    assert len(bot.sent) == 1 and bot.edits == []


def test_warning_in_group_is_sent_once_per_player():
    m, s = started()
    bot, dm = FakeBot(), HokmDm()
    asyncio.run(dm.warn_unreachable(bot, s, [2]))
    asyncio.run(dm.warn_unreachable(bot, s, [2]))
    asyncio.run(dm.warn_unreachable(bot, s, [2, 3]))
    texts = [t for c, _, t, _ in bot.sent if c == CHAT]
    assert len(texts) == 2 and "Reza" in texts[0] and "Sara" in texts[1] and "Reza" not in texts[1]
