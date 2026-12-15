import random

from games.tictactoe import TicTacToe
from keyboards import (
    CB_LOBBY_CANCEL,
    CB_LOBBY_JOIN,
    CB_PANEL_CLOSE,
    CB_PANEL_GAME,
    CB_TTT_MOVE,
    again_callback,
    board_keyboard,
    panel_keyboard,
    settings_keyboard,
)
from games.registry import GAMES
from games.rps import Choice
from services.game_manager import GameManager, Player, Ttl
from views import lobby_text, panel_text, render

A = Player(1, "علی")
B = Player(2, "رضا")
BIG_ID = 9_999_999_999_999  # بزرگ‌ترین حالت واقعی آیدی تلگرام


def flat(markup):
    return [b for row in markup.inline_keyboard for b in row]


def test_callback_data_within_64_bytes():
    kb = panel_keyboard(BIG_ID)
    for b in flat(kb):
        assert len(b.callback_data.encode()) <= 64
    for const in (CB_LOBBY_JOIN, CB_LOBBY_CANCEL, again_callback("ttt")):
        assert len(const.encode()) <= 64
    assert len((CB_TTT_MOVE + "8").encode()) <= 64


def test_panel_buttons_carry_owner_id():
    kb = panel_keyboard(42)
    datas = [b.callback_data for b in flat(kb)]
    assert f"{CB_PANEL_GAME}ttt:42" in datas
    assert f"{CB_PANEL_CLOSE}42" in datas


def test_board_layout_and_callbacks():
    g = TicTacToe(1, 2)
    kb = board_keyboard(g, finished=False)
    assert len(kb.inline_keyboard) == 3
    assert all(len(r) == 3 for r in kb.inline_keyboard)
    assert [b.callback_data for b in flat(kb)] == [f"{CB_TTT_MOVE}{i}" for i in range(9)]
    assert all(b.text == "⬜" for b in flat(kb))


def test_board_shows_moves_and_hides_again_button_while_playing():
    g = TicTacToe(1, 2)
    g.move(1, 4)
    g.move(2, 0)
    kb = board_keyboard(g, finished=False)
    texts = [b.text for b in flat(kb)]
    assert texts[4] == "❌"
    assert texts[0] == "⭕"
    assert again_callback("ttt") not in [b.callback_data for b in flat(kb)]


def test_finished_board_highlights_win_and_has_again_button():
    g = TicTacToe(1, 2)
    for p, c in [(1, 0), (2, 3), (1, 1), (2, 4), (1, 2)]:
        g.move(p, c)
    kb = board_keyboard(g, finished=True)
    texts = [b.text for b in flat(kb)]
    assert texts[0:3] == ["❎", "❎", "❎"]
    assert texts[3] == "⭕"
    assert flat(kb)[-1].callback_data == "again:ttt"
    assert len(kb.inline_keyboard) == 4


def test_render_follows_session_state():
    m = GameManager(rng=random.Random(1))
    s = m.create(1, 1, "ttt", A)
    text, kb = render(s)
    assert "منتظر بازیکن" in text
    assert CB_LOBBY_JOIN in [b.callback_data for b in flat(kb)]

    m.join(s, A)
    m.join(s, B)
    text, kb = render(s)
    assert "نوبت" in text
    assert len(flat(kb)) == 9

    for c in [0, 3, 1, 4, 2]:
        m.play(s, s.game.current_player, c)
    text, kb = render(s)
    assert "برنده" in text
    assert flat(kb)[-1].callback_data == "again:ttt:1"  # تنظیم «تعداد برد» توی دکمه‌ی بازی دوباره می‌مونه


def test_render_cancelled_has_no_keyboard():
    m = GameManager(rng=random.Random(1))
    s = m.create(1, 1, "ttt", A)
    m.cancel(s, A.id)
    text, kb = render(s)
    assert "لغو" in text
    assert kb is None


def test_render_draw():
    m = GameManager(rng=random.Random(1))
    s = m.create(1, 1, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    for c in [0, 1, 2, 4, 3, 5, 7, 6, 8]:
        m.play(s, s.game.current_player, c)
    text, kb = render(s)
    assert "مساوی" in text


def test_names_are_html_escaped():
    evil = Player(9, "<b>x</b>&")
    m = GameManager(rng=random.Random(1))
    s = m.create(1, 1, "ttt", evil)
    text, _ = render(s)
    assert "<b>x</b>" not in text
    assert "&lt;b&gt;x&lt;/b&gt;&amp;" in text


def test_render_expired_lobby_offers_new_lobby():
    clock = [0.0]
    m = GameManager(rng=random.Random(1), clock=lambda: clock[0], ttl=Ttl(waiting=10))
    s = m.create(1, 1, "ttt", A, join_creator=True)
    clock[0] = 10
    m.expire(s)
    text, kb = render(s)
    assert "بی‌تحرکی" in text
    assert [b.callback_data for b in flat(kb)] == ["again:ttt"]


def test_render_expired_game_keeps_board_and_offers_rematch():
    clock = [0.0]
    m = GameManager(rng=random.Random(1), clock=lambda: clock[0], ttl=Ttl(playing=10))
    s = m.create(1, 1, "ttt", A)
    m.join(s, A)
    m.join(s, B)
    m.play(s, s.game.current_player, 4)
    clock[0] = 10
    m.expire(s)
    text, kb = render(s)
    assert "بی‌تحرکی" in text
    texts = [b.text for b in flat(kb)]
    assert "❌" in texts[4]  # خونه‌ی بازی‌شده هنوز دیده می‌شه
    assert flat(kb)[-1].callback_data == "again:ttt:1"


# ---------- سنگ‌کاغذ‌قیچی ----------

def rps_session(target=5):
    m = GameManager(rng=random.Random(1))
    s = m.create(1, 1, "rps", A, settings={"target": target})
    return m, s


def test_panel_lists_both_games_and_is_lively():
    text = panel_text(A)
    for spec in GAMES.values():
        assert spec.title in text
    assert "🎮" in text
    datas = [b.callback_data for b in flat(panel_keyboard(42))]
    assert "panel:game:rps:42" in datas and "panel:game:ttt:42" in datas


def test_settings_keyboard_options_and_back():
    kb = settings_keyboard(GAMES["rps"], BIG_ID)
    datas = [b.callback_data for b in flat(kb)]
    assert datas == [
        f"panel:opt:rps:3:{BIG_ID}",
        f"panel:opt:rps:5:{BIG_ID}",
        f"panel:opt:rps:10:{BIG_ID}",
        f"panel:back:{BIG_ID}",
    ]
    assert all(len(d.encode()) <= 64 for d in datas)
    assert len(kb.inline_keyboard[0]) == 3  # سه گزینه توی یه ردیف


def test_rps_lobby_shows_target():
    _, s = rps_session(10)
    text, kb = render(s)
    assert "10" in text and "امتیاز" in text
    assert "lobby:join" in [b.callback_data for b in flat(kb)]


def test_rps_in_progress_has_three_choice_buttons():
    m, s = rps_session(5)
    m.join(s, A)
    m.join(s, B)
    text, kb = render(s)
    assert [b.callback_data for b in flat(kb)] == ["rps:mv:r", "rps:mv:p", "rps:mv:s"]
    assert "تا 5 امتیاز" in text
    assert "علی" in text and "رضا" in text
    assert "⚔️" not in text  # هنوز دوری حساب نشده


def test_rps_pick_is_visible_as_done_but_choice_is_hidden():
    m, s = rps_session(5)
    m.join(s, A)
    m.join(s, B)
    m.play(s, A.id, Choice.ROCK)
    text, _ = render(s)
    assert "✅" in text and "⏳" in text
    assert "⚔️" not in text  # انتخاب‌ها هنوز فاش نشدن


def test_rps_round_result_is_shown_after_both_pick():
    m, s = rps_session(5)
    m.join(s, A)
    m.join(s, B)
    m.play(s, A.id, Choice.ROCK)
    m.play(s, B.id, Choice.SCISSORS)
    text, kb = render(s)
    assert "⚔️" in text
    assert "این دور رو برد" in text
    assert "🟩" in text
    assert len(flat(kb)) == 3  # بازی ادامه داره


def test_rps_draw_round_text():
    m, s = rps_session(5)
    m.join(s, A)
    m.join(s, B)
    m.play(s, A.id, Choice.PAPER)
    m.play(s, B.id, Choice.PAPER)
    text, _ = render(s)
    assert "مساوی" in text


def test_rps_finished_keeps_target_in_again_button():
    m, s = rps_session(3)
    m.join(s, A)
    m.join(s, B)
    for _ in range(3):
        m.play(s, A.id, Choice.ROCK)
        m.play(s, B.id, Choice.SCISSORS)
    text, kb = render(s)
    assert "برنده‌ی نهایی" in text
    assert [b.callback_data for b in flat(kb)] == ["again:rps:3"]


def test_rps_expired_lobby_again_button_keeps_target():
    clock = [0.0]
    m = GameManager(rng=random.Random(1), clock=lambda: clock[0], ttl=Ttl(waiting=10))
    s = m.create(1, 1, "rps", A, join_creator=True, settings={"target": 5})
    clock[0] = 10
    m.expire(s)
    text, kb = render(s)
    assert "بی‌تحرکی" in text
    assert [b.callback_data for b in flat(kb)] == ["again:rps:5"]


def test_rps_expired_game_keeps_scores_and_offers_rematch():
    clock = [0.0]
    m = GameManager(rng=random.Random(1), clock=lambda: clock[0], ttl=Ttl(playing=10))
    s = m.create(1, 1, "rps", A, settings={"target": 5})
    m.join(s, A)
    m.join(s, B)
    m.play(s, A.id, Choice.ROCK)
    m.play(s, B.id, Choice.SCISSORS)
    clock[0] = 10
    m.expire(s)
    text, kb = render(s)
    assert "بی‌تحرکی" in text
    assert [b.callback_data for b in flat(kb)] == ["again:rps:5"]


def test_lobby_text_for_ttt_has_no_target_line():
    m = GameManager(rng=random.Random(1))
    s = m.create(1, 1, "ttt", A)
    assert "امتیاز" not in lobby_text(s)


# ---------- دوز چنددوری ----------

def ttt_session(target=3, finish_round=False):
    m = GameManager(rng=random.Random(1))
    s = m.create(1, 1, "ttt", A, settings={"target": target})
    m.join(s, A)
    m.join(s, B)
    if finish_round:
        for c in [0, 3, 1, 4, 2]:
            m.play(s, s.game.current_player, c)
    return m, s


def test_ttt_settings_keyboard_has_1_3_5():
    kb = settings_keyboard(GAMES["ttt"], 42)
    datas = [b.callback_data for b in flat(kb)]
    assert datas == ["panel:opt:ttt:1:42", "panel:opt:ttt:3:42", "panel:opt:ttt:5:42", "panel:back:42"]
    assert len(kb.inline_keyboard[0]) == 3


def test_ttt_lobby_shows_target_line():
    m = GameManager(rng=random.Random(1))
    s = m.create(1, 1, "ttt", A, settings={"target": 5})
    assert "5" in lobby_text(s) and "برد" in lobby_text(s)
    s1 = m.create(1, 2, "ttt", B, settings={"target": 1})
    assert "تک‌دست" in lobby_text(s1)


def test_ttt_single_game_view_has_no_scoreboard():
    _, s = ttt_session(target=1)
    text, kb = render(s)
    assert "🎯 تا" not in text and "🟩" not in text
    assert "نوبت" in text
    assert len(flat(kb)) == 9


def test_ttt_series_view_shows_target_scores_and_round():
    _, s = ttt_session(target=3)
    text, kb = render(s)
    assert "تا 3 برد" in text
    assert "⬜⬜⬜" in text  # نوار امتیاز خالی
    assert "دور 1" in text
    assert len(flat(kb)) == 9


def test_ttt_series_after_round_win_shows_last_round_and_fresh_board():
    m, s = ttt_session(target=3, finish_round=True)
    text, kb = render(s)
    assert "🎬" in text and "این دور رو برد" in text
    assert "🟩" in text            # امتیاز اضافه شد
    assert "❎❎❎" in text          # صفحه‌ی دور قبل با خط برنده
    assert "دور 2" in text         # دور بعدی شروع شده
    assert all(b.text == "⬜" for b in flat(kb))  # صفحه‌ی تازه و خالی
    assert len(flat(kb)) == 9      # هنوز دکمه‌ی بازی دوباره نیست


def test_ttt_series_final_win_shows_winner_and_again_with_target():
    m, s = ttt_session(target=3)
    while not s.game.is_finished:
        for c in [0, 3, 1, 4, 2]:
            if s.game.is_finished:
                break
            m.play(s, s.game.current_player, c)
    text, kb = render(s)
    assert "برنده‌ی نهایی" in text
    assert flat(kb)[-1].callback_data == "again:ttt:3"


def test_ttt_series_draw_round_text():
    m, s = ttt_session(target=3)
    for c in [0, 1, 2, 4, 3, 5, 7, 6, 8]:
        m.play(s, s.game.current_player, c)
    text, _ = render(s)
    assert "مساوی" in text and "دور 2" in text


# ---------- دوز چهارتایی ----------

from games.connect_four import COLS, ROWS  # noqa: E402


def c4_session():
    m = GameManager(rng=random.Random(1))
    s = m.create(1, 1, "c4", A)
    m.join(s, A)
    m.join(s, B)
    return m, s


def test_c4_render_board_and_column_buttons():
    _, s = c4_session()
    text, kb = render(s)
    assert "1️⃣2️⃣3️⃣4️⃣5️⃣6️⃣7️⃣" in text
    assert text.count("⚪" * COLS) == ROWS
    lines = text.splitlines()
    numbers = lines.index("1️⃣2️⃣3️⃣4️⃣5️⃣6️⃣7️⃣")
    assert all(line == "⚪" * COLS for line in lines[numbers - ROWS:numbers])  # شماره‌ها زیر ردیف آخره
    assert "نوبت" in text
    assert [b.callback_data for b in flat(kb)] == [f"c4:mv:{c}" for c in range(COLS)]
    assert [b.text for b in flat(kb)] == ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣"]


def test_c4_discs_and_full_column_marker():
    m, s = c4_session()
    for _ in range(ROWS):
        m.play(s, s.game.current_player, 0)
    text, kb = render(s)
    assert text.count("🔴") >= 3 and text.count("🟡") >= 3
    assert flat(kb)[0].text == "🚫"  # ستون پر
    assert flat(kb)[1].text == "2️⃣"


def test_c4_win_highlights_four_and_offers_rematch():
    m, s = c4_session()
    for c in [0, 0, 1, 1, 2, 2, 3]:
        m.play(s, s.game.current_player, c)
    text, kb = render(s)
    assert "برنده" in text
    first_is_red = s.game.player_red == s.game.winner
    assert ("❤️" if first_is_red else "💛") * 4 in text
    assert [b.callback_data for b in flat(kb)] == ["again:c4"]


def test_c4_draw_text():
    m, s = c4_session()
    for c in [3, 3, 1, 6, 5, 0, 1, 1, 4, 2, 6, 6, 1, 4, 1, 2, 3, 1, 4, 3, 4,
              4, 5, 2, 3, 6, 3, 0, 6, 4, 2, 6, 0, 5, 5, 5, 5, 2, 0, 2, 0, 0]:
        m.play(s, s.game.current_player, c)
    text, kb = render(s)
    assert "مساوی" in text
    assert [b.callback_data for b in flat(kb)] == ["again:c4"]


def test_c4_expired_keeps_board_and_offers_rematch():
    clock = [0.0]
    m = GameManager(rng=random.Random(1), clock=lambda: clock[0], ttl=Ttl(playing=10))
    s = m.create(1, 1, "c4", A)
    m.join(s, A)
    m.join(s, B)
    m.play(s, s.game.current_player, 3)
    clock[0] = 10
    m.expire(s)
    text, kb = render(s)
    assert "بی‌تحرکی" in text and "🔴" in text
    assert [b.callback_data for b in flat(kb)] == ["again:c4"]


def test_panel_lists_c4():
    assert GAMES["c4"].title in panel_text(A)
    assert "panel:game:c4:42" in [b.callback_data for b in flat(panel_keyboard(42))]