import pytest

from games.base import BaseGame, InvalidMove
from games.registry import GAMES
from games.connect_four import ConnectFour
from games.rps import Choice, RockPaperScissors
from games.series import Series
from games.tictactoe import TicTacToe
from handlers.play import parse_move


def test_registry_has_all_games():
    assert set(GAMES) == {"rps", "ttt", "c4", "hokm"}
    for game_id, spec in GAMES.items():
        assert spec.id == game_id
        assert spec.title and spec.blurb


def test_every_factory_builds_a_working_game():
    for spec in GAMES.values():
        settings = {}
        if spec.has_options:
            settings = spec.settings_for(str(spec.options[0].value))
        ids = list(range(1, spec.players + 1))
        game = spec.factory(ids, settings)
        assert isinstance(game, BaseGame)
        assert game.game_id == spec.id
        assert set(game.players) == set(ids)
        assert not game.is_finished
        assert game.result() is None


def test_factories_build_right_types():
    ttt = GAMES["ttt"].factory([1, 2], {"target": 3})
    assert isinstance(ttt, Series) and isinstance(ttt.round, TicTacToe) and ttt.target_wins == 3
    assert GAMES["ttt"].factory([1, 2], {}).target_wins == 1  # بدون تنظیمات: تک‌دست
    assert isinstance(GAMES["c4"].factory([1, 2], {}), ConnectFour)
    g = GAMES["rps"].factory([1, 2], {"target": 5})
    assert isinstance(g, RockPaperScissors) and g.target_wins == 5


def test_rps_options_are_3_5_10():
    spec = GAMES["rps"]
    assert spec.has_options
    assert [o.value for o in spec.options] == [3, 5, 10]


def test_ttt_options_are_1_3_5():
    spec = GAMES["ttt"]
    assert spec.has_options
    assert [o.value for o in spec.options] == [1, 3, 5]


def test_ttt_old_again_button_without_option_means_single_game():
    assert GAMES["ttt"].settings_for(None) == {"target": 1}


@pytest.mark.parametrize("raw,expected", [("1", 1), ("3", 3), ("5", 5)])
def test_valid_ttt_options(raw, expected):
    assert GAMES["ttt"].settings_for(raw) == {"target": expected}


@pytest.mark.parametrize("raw", ["", "2", "4", "10", "0", "-1", "abc"])
def test_invalid_ttt_options_rejected(raw):
    assert GAMES["ttt"].settings_for(raw) is None


def test_c4_has_no_options():
    spec = GAMES["c4"]
    assert not spec.has_options
    assert spec.settings_for(None) == {}


@pytest.mark.parametrize("raw,expected", [("3", 3), ("5", 5), ("10", 10)])
def test_valid_rps_options(raw, expected):
    assert GAMES["rps"].settings_for(raw) == {"target": expected}


@pytest.mark.parametrize("raw", [None, "", "4", "0", "-3", "100", "abc", "3.5"])
def test_invalid_rps_options_rejected(raw):
    assert GAMES["rps"].settings_for(raw) is None


def test_parse_action_per_game():
    assert GAMES["ttt"].parse_action("4") == 4
    with pytest.raises(InvalidMove):
        GAMES["ttt"].parse_action("x")
    assert GAMES["c4"].parse_action("3") == 3
    with pytest.raises(InvalidMove):
        GAMES["c4"].parse_action("x")
    assert GAMES["rps"].parse_action("r") == Choice.ROCK
    with pytest.raises(InvalidMove):
        GAMES["rps"].parse_action("z")


def test_ack_messages():
    assert GAMES["ttt"].ack(4) is None
    assert GAMES["c4"].ack(3) is None
    text = GAMES["rps"].ack(Choice.ROCK)
    assert "🪨" in text and "سنگ" in text


def test_lobby_settings_line():
    assert "5" in GAMES["rps"].settings_line({"target": 5})
    assert GAMES["rps"].settings_line({}) is None
    assert "5" in GAMES["ttt"].settings_line({"target": 5})
    assert "تک‌دست" in GAMES["ttt"].settings_line({"target": 1})
    assert GAMES["c4"].settings_line({}) is None


def test_parse_move():
    assert parse_move("ttt:mv:4") == ("ttt", "4")
    assert parse_move("rps:mv:r") == ("rps", "r")
    assert parse_move("c4:mv:6") == ("c4", "6")
    assert parse_move("xyz:mv:1") is None
    assert parse_move("panel:game:ttt:1") is None
    assert parse_move("lobby:join") is None
    assert parse_move("again:rps:5") is None
    assert parse_move(None) is None


# ---------- حکم ----------

def test_hokm_spec():
    from games.hokm import Hokm

    spec = GAMES["hokm"]
    assert spec.players == 4 and spec.requires_dm
    assert [o.value for o in spec.options] == [1, 3, 7]
    assert spec.settings_for("7") == {"target": 7}
    assert spec.settings_for("5") is None and spec.settings_for(None) is None
    game = spec.factory([1, 2, 3, 4], {"target": 3})
    assert isinstance(game, Hokm) and game.target_points == 3
    assert "3" in spec.settings_line({"target": 3}) and "کوت" in spec.settings_line({"target": 3})


def test_only_hokm_needs_four_players_and_dm():
    for game_id, spec in GAMES.items():
        assert spec.players == (4 if game_id == "hokm" else 2)
        assert spec.requires_dm == (game_id == "hokm")


def test_hokm_actions_parse_through_the_spec():
    from games.hokm import PlayAction, TrumpAction

    assert GAMES["hokm"].parse_action("t:H").suit.value == "H"
    assert GAMES["hokm"].parse_action("c:SA").card.code == "SA"
    with pytest.raises(InvalidMove):
        GAMES["hokm"].parse_action("zzz")
