import asyncio
import random

from services.game_manager import GameManager, Player, SessionState, Ttl
from services.janitor import sweep

A = Player(1, "علی")
B = Player(2, "رضا")


class FakeBot:
    def __init__(self):
        self.calls = []

    async def edit_message_text(self, text, chat_id=None, message_id=None, reply_markup=None):
        self.calls.append((chat_id, message_id, text, reply_markup))


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def make():
    clock = Clock()
    m = GameManager(rng=random.Random(1), clock=clock, ttl=Ttl(waiting=100, playing=200, finished=300))
    return clock, m


def test_sweep_updates_message_of_expired_lobby_and_removes_it():
    clock, m = make()
    s = m.create(5, 10, "ttt", A, join_creator=True)
    bot = FakeBot()
    clock.t = 100
    assert asyncio.run(sweep(bot, m)) == 1
    assert len(m) == 0
    assert s.state == SessionState.EXPIRED
    chat_id, message_id, text, markup = bot.calls[0]
    assert (chat_id, message_id) == (5, 10)
    assert "بی‌تحرکی" in text
    assert markup is not None  # دکمه‌ی لابی جدید


def test_sweep_expired_game_keeps_board():
    clock, m = make()
    s = m.create(5, 10, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    bot = FakeBot()
    clock.t = 200
    assert asyncio.run(sweep(bot, m)) == 1
    _, _, text, markup = bot.calls[0]
    assert "بی‌تحرکی" in text
    assert len([b for row in markup.inline_keyboard for b in row]) == 10  # ۹ خونه + بازی دوباره


def test_sweep_finished_is_dropped_silently():
    clock, m = make()
    s = m.create(5, 10, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    for c in [0, 3, 1, 4, 2]:
        m.play(s, s.game.current_player, c)
    bot = FakeBot()
    clock.t = 300
    assert asyncio.run(sweep(bot, m)) == 1
    assert bot.calls == []  # پیام نتیجه دست نمی‌خوره
    assert len(m) == 0


def test_sweep_ignores_active_sessions():
    clock, m = make()
    m.create(5, 10, "ttt", A, join_creator=True)
    bot = FakeBot()
    clock.t = 50
    assert asyncio.run(sweep(bot, m)) == 0
    assert bot.calls == []
    assert len(m) == 1


def test_sweep_survives_many_sessions():
    clock, m = make()
    for i in range(50):
        m.create(5, i, "ttt", Player(1000 + i, f"u{i}"))
    bot = FakeBot()
    clock.t = 1000
    assert asyncio.run(sweep(bot, m)) == 50
    assert len(m) == 0
    assert len(bot.calls) == 50
