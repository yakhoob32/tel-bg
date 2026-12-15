"""فهرست بازی‌ها. هر بازی با یه GameSpec ثبت می‌شه؛ GameManager، پنل و هندلرها
فقط از همین‌جا بازی‌ها رو می‌شناسن، پس اضافه کردن بازی جدید یعنی یه GameSpec جدید."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from games.base import BaseGame
from games.connect_four import ConnectFour
from games.hokm import Hokm
from games.rps import CHOICE_LABELS, RockPaperScissors
from games.series import Series
from games.tictactoe import TicTacToe


@dataclass(frozen=True)
class Option:
    """یه گزینه‌ی تنظیمات که صاحب پنل قبل از لابی انتخاب می‌کنه"""
    label: str
    value: int


def _dump_default(game: BaseGame) -> dict[str, Any]:
    return game.to_dict()


def _no_ack(action: Any) -> str | None:
    return None


def _no_line(settings: dict[str, Any]) -> str | None:
    return None


@dataclass(frozen=True)
class GameSpec:
    id: str
    title: str
    blurb: str  # یه خط توضیح برای پنل
    factory: Callable[[list[int], dict[str, Any]], BaseGame]  # (آیدی بازیکن‌ها، تنظیمات) ← بازی
    parse_action: Callable[[str], Any]                        # متن callback ← حرکت
    # ذخیره‌سازی: هر بازی خودش وضعیتش رو می‌نویسه و می‌خونه (JSON) و نسخه‌ی خودش رو داره
    load_game: Callable[[dict[str, Any], int], BaseGame] = None  # type: ignore[assignment]  # (داده، نسخه) ← بازی
    dump_game: Callable[[BaseGame], dict[str, Any]] = _dump_default
    state_version: int = 1
    # مهاجرت‌های دیتابیس مخصوص این بازی: (اسم، sql)؛ اسم باید با "<id>_" شروع بشه
    migrations: tuple[tuple[str, str], ...] = ()
    ack: Callable[[Any], str | None] = _no_ack                # پیام کوتاه بعد از حرکت
    # تنظیمات اختیاری (مثلاً امتیاز هدف)
    option_key: str | None = None
    option_prompt: str = ""
    options: tuple[Option, ...] = ()
    default_option: int | None = None  # وقتی دکمه‌ی قدیمی بدون گزینه باشه (سازگاری با پیام‌های قبلی)
    players: int = 2                   # تعداد بازیکن لازم برای شروع
    requires_dm: bool = False          # بازی کارت مخفی داره؛ بازیکن‌ها باید بات رو توی پیوی استارت کرده باشن
    settings_line: Callable[[dict[str, Any]], str | None] = _no_line  # خطی که توی لابی نشون داده می‌شه

    @property
    def has_options(self) -> bool:
        return self.option_key is not None and bool(self.options)

    def settings_for(self, raw: str | None) -> dict[str, Any] | None:
        """متن گزینه (از callback) رو به تنظیمات تبدیل می‌کنه؛ اگه نامعتبر باشه None."""
        if self.option_key is None:
            return {}
        if raw is None and self.default_option is not None:
            raw = str(self.default_option)
        try:
            value = int(raw)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        if value not in {o.value for o in self.options}:
            return None
        return {self.option_key: value}


def _ttt_round(order: tuple[int, int]) -> TicTacToe:
    return TicTacToe(order[0], order[1])  # نفر اول ❌ و شروع‌کننده‌ست


def _ttt_series(ids: list[int], settings: dict[str, Any]) -> Series:
    return Series(
        "ttt", (ids[0], ids[1]), settings.get("target", 1), make_round=_ttt_round, load_round=TicTacToe.from_dict
    )


def _ttt_load(data: dict[str, Any], version: int) -> BaseGame:
    if version == 1:  # قبل از حالت چنددوری، فقط یه TicTacToe ساده ذخیره می‌شد
        return Series.from_single_round(
            "ttt", TicTacToe.from_dict(data), make_round=_ttt_round, load_round=TicTacToe.from_dict
        )
    return Series.from_dict(data, make_round=_ttt_round, load_round=TicTacToe.from_dict)


def _ttt_line(settings: dict[str, Any]) -> str | None:
    target = settings.get("target", 1)
    if target == 1:
        return "🎯 تک‌دست؛ یه بازی و تمام!"
    return f"🎯 اولین نفری که به <b>{target}</b> برد برسه برنده‌ست! (دور مساوی امتیازی نداره)"


def _hokm_line(settings: dict[str, Any]) -> str | None:
    target = settings.get("target")
    if target is None:
        return None
    return (
        f"🎯 اولین تیمی که به <b>{target}</b> امتیاز برسه برنده‌ست!\n"
        "هر دست ۱ امتیاز · کوت ۲ امتیاز · حاکم‌کوت ۳ امتیاز"
    )


def _rps_ack(choice: Any) -> str | None:
    emoji, name = CHOICE_LABELS[choice]
    return f"{emoji} {name} ثبت شد! حریف نمی‌بینه 🤫"


def _rps_line(settings: dict[str, Any]) -> str | None:
    target = settings.get("target")
    if target is None:
        return None
    return f"🎯 اولین نفری که به <b>{target}</b> امتیاز برسه برنده‌ست!"


GAMES: dict[str, GameSpec] = {
    "hokm": GameSpec(
        id="hokm",
        title="🃏 حکم",
        blurb="پاسور ۴ نفره‌ی دو تیمه؛ حاکم، حکم و کوت! 👑",
        factory=lambda ids, s: Hokm(ids, target_points=s["target"]),
        parse_action=Hokm.parse_action,
        load_game=lambda data, version: Hokm.from_dict(data),
        option_key="target",
        option_prompt="تا چند امتیاز بازی کنید؟",
        options=(
            Option("1️⃣ یک امتیاز (تک‌دست)", 1),
            Option("🥈 تا ۳ امتیاز", 3),
            Option("🏆 تا ۷ امتیاز (کلاسیک)", 7),
        ),
        settings_line=_hokm_line,
        players=4,
        requires_dm=True,
    ),
    "rps": GameSpec(
        id="rps",
        title="🪨📄✂️ سنگ‌کاغذ‌قیچی",
        blurb="دوئل سریع و هیجانی؛ تا ۳ یا ۵ یا ۱۰ امتیاز! ⚡",
        factory=lambda ids, s: RockPaperScissors(ids[0], ids[1], target_wins=s["target"]),
        parse_action=RockPaperScissors.parse_action,
        load_game=lambda data, version: RockPaperScissors.from_dict(data),
        ack=_rps_ack,
        option_key="target",
        option_prompt="تا چند امتیاز بازی کنید؟",
        options=(
            Option("🥉 تا ۳ امتیاز", 3),
            Option("🥈 تا ۵ امتیاز", 5),
            Option("🏆 تا ۱۰ امتیاز", 10),
        ),
        settings_line=_rps_line,
    ),
    "ttt": GameSpec(
        id="ttt",
        title="❌⭕ دوز",
        blurb="کلاسیک ۳×۳؛ تک‌دست یا تا ۳ و ۵ برد! 🎯",
        factory=_ttt_series,
        parse_action=TicTacToe.parse_action,
        load_game=_ttt_load,
        state_version=2,
        option_key="target",
        option_prompt="تا چند برد بازی کنید؟",
        options=(
            Option("1️⃣ یک برد (تک‌دست)", 1),
            Option("🥈 تا ۳ برد", 3),
            Option("🏆 تا ۵ برد", 5),
        ),
        default_option=1,
        settings_line=_ttt_line,
    ),
    "c4": GameSpec(
        id="c4",
        title="🔴🟡 دوز چهارتایی",
        blurb="چهار مهره‌ی هم‌رنگ رو توی یه ردیف بچین! 🧠",
        factory=lambda ids, s: ConnectFour(ids[0], ids[1]),
        parse_action=ConnectFour.parse_action,
        load_game=lambda data, version: ConnectFour.from_dict(data),
    ),
}


def game_migrations(games: dict[str, GameSpec] | None = None) -> list[tuple[str, str]]:
    """مهاجرت‌های دیتابیس همه‌ی بازی‌ها. هر بازی فقط می‌تونه جدول‌ها/مهاجرت‌هایی با پیشوند آیدی خودش بسازه."""
    result: list[tuple[str, str]] = []
    for spec in (games or GAMES).values():
        for name, sql in spec.migrations:
            if not name.startswith(f"{spec.id}_"):
                raise ValueError(f"اسم مهاجرت {name!r} باید با {spec.id}_ شروع بشه")
            result.append((name, sql))
    return result
