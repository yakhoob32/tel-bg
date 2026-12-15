from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from games.cards import SUIT_EMOJI, SUIT_NAME_FA, SUIT_ORDER, Card, Suit
from games.connect_four import COLS, ConnectFour
from games.registry import GAMES, GameSpec
from games.rps import CHOICE_LABELS
from games.tictactoe import X, TicTacToe

# قرارداد callback_data (حداکثر ۶۴ بایت):
#   panel:game:<game_id>:<owner_id>              انتخاب بازی (فقط صاحب پنل)
#   panel:opt:<game_id>:<value>:<owner_id>       انتخاب تنظیمات بازی (فقط صاحب پنل)
#   panel:back:<owner_id>                        برگشت به پنل (فقط صاحب پنل)
#   panel:close:<owner_id>                       بستن پنل (فقط صاحب پنل)
#   lobby:join / lobby:cancel                    لابی
#   <game_id>:mv:<action>                        حرکت (مثلاً ttt:mv:4 یا rps:mv:r)
#   again:<game_id>[:<option>]                   بازی دوباره / لابی جدید
CB_PANEL_GAME = "panel:game:"
CB_PANEL_OPT = "panel:opt:"
CB_PANEL_BACK = "panel:back:"
CB_PANEL_CLOSE = "panel:close:"
CB_LOBBY_JOIN = "lobby:join"
CB_LOBBY_CANCEL = "lobby:cancel"
CB_TTT_MOVE = "ttt:mv:"
CB_AGAIN = "again:"
CB_TOP = "top:"  # top:<game_id|all>:<owner_id>
CB_HOKM_HAND = "hk:hand"  # پاپ‌آپ «دست من» توی پیام گروه
CB_SUGGEST = "chal:suggest"  # شروع پیشنهاد سوال چالشی (توی پیوی)
CB_REVIEW = "chal:"          # chal:ok:<id>:<t|d> یا chal:no:<id> (فقط مدیر)
CB_BEST = "best:"  # best:<game_id|all> ← پاپ‌آپ برترین‌ها (برای هر کسی)

EMPTY_CELL = "⬜"


def move_callback(game_id: str, action: str) -> str:
    return f"{game_id}:mv:{action}"


def again_callback(game_id: str, option: int | str | None = None) -> str:
    return f"{CB_AGAIN}{game_id}" if option is None else f"{CB_AGAIN}{game_id}:{option}"


def again_keyboard(
    game_id: str, label: str = "🔄 بازی دوباره", option: int | str | None = None
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=label, callback_data=again_callback(game_id, option))]]
    )


def panel_keyboard(owner_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=spec.title, callback_data=f"{CB_PANEL_GAME}{spec.id}:{owner_id}")]
        for spec in GAMES.values()
    ]
    rows.append([InlineKeyboardButton(text="✖️ بستن پنل", callback_data=f"{CB_PANEL_CLOSE}{owner_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def settings_keyboard(spec: GameSpec, owner_id: int) -> InlineKeyboardMarkup:
    """گزینه‌های تنظیمات یه بازی (مثلاً ۳ / ۵ / ۱۰ امتیاز)"""
    options = [
        InlineKeyboardButton(
            text=o.label, callback_data=f"{CB_PANEL_OPT}{spec.id}:{o.value}:{owner_id}"
        )
        for o in spec.options
    ]
    return InlineKeyboardMarkup(
        inline_keyboard=[options, [InlineKeyboardButton(text="◀️ برگشت", callback_data=f"{CB_PANEL_BACK}{owner_id}")]]
    )


def lobby_keyboard(dm_url: str | None = None) -> InlineKeyboardMarkup:
    """dm_url: برای بازی‌های کارت مخفی، لینک استارت بات توی پیوی"""
    rows = [[InlineKeyboardButton(text="✋ شرکت می‌کنم", callback_data=CB_LOBBY_JOIN)]]
    if dm_url:
        rows.append([InlineKeyboardButton(text="🤖 استارت ربات (برای دیدن کارت‌ها)", url=dm_url)])
    rows.append([InlineKeyboardButton(text="🚫 لغو (فقط سازنده)", callback_data=CB_LOBBY_CANCEL)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def board_keyboard(
    game: TicTacToe, finished: bool, game_id: str = "ttt", option: int | str | None = None
) -> InlineKeyboardMarkup:
    """صفحه‌ی ۳×۳ دوز. خونه‌های خط برنده با ❎ (برد ❌) یا 🟢 (برد ⭕) مشخص می‌شن."""
    win = set(game.winning_line or ())
    rows: list[list[InlineKeyboardButton]] = []
    for r in range(3):
        row = []
        for c in range(3):
            i = r * 3 + c
            mark = game.board[i]
            if mark is None:
                text = EMPTY_CELL
            elif i in win:
                text = "❎" if mark == X else "🟢"
            else:
                text = "❌" if mark == X else "⭕"
            row.append(InlineKeyboardButton(text=text, callback_data=f"{CB_TTT_MOVE}{i}"))
        rows.append(row)
    if finished:
        rows.append([InlineKeyboardButton(text="🔄 بازی دوباره", callback_data=again_callback(game_id, option))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


COLUMN_LABELS = ("1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣")


def c4_keyboard(game: ConnectFour, finished: bool) -> InlineKeyboardMarkup:
    """هفت دکمه‌ی ستون (ستون پر با 🚫)؛ بعد از پایان به‌جاش «بازی دوباره». خود صفحه توی متن پیامه."""
    if finished:
        return again_keyboard("c4")
    row = [
        InlineKeyboardButton(
            text="🚫" if game.column_is_full(c) else COLUMN_LABELS[c],
            callback_data=move_callback("c4", str(c)),
        )
        for c in range(COLS)
    ]
    return InlineKeyboardMarkup(inline_keyboard=[row])


def rps_keyboard(finished: bool, target: int) -> InlineKeyboardMarkup:
    """دکمه‌های سنگ/کاغذ/قیچی؛ بعد از پایان به‌جاش «بازی دوباره» میاد (با همون امتیاز هدف)."""
    if finished:
        return again_keyboard("rps", option=target)
    row = [
        InlineKeyboardButton(text=f"{emoji} {name}", callback_data=move_callback("rps", choice.value))
        for choice, (emoji, name) in CHOICE_LABELS.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=[row])


def top_keyboard(selected: str, owner_id: int) -> InlineKeyboardMarkup:
    """فیلتر بازی‌ها برای جدول امتیاز؛ گزینه‌ی انتخاب‌شده با ✅ مشخص می‌شه."""
    def button(game_id: str, label: str) -> InlineKeyboardButton:
        mark = "✅ " if game_id == selected else ""
        return InlineKeyboardButton(text=f"{mark}{label}", callback_data=f"{CB_TOP}{game_id}:{owner_id}")

    rows = [[button("all", "🎮 همه‌ی بازی‌ها")]]
    games = [button(spec.id, spec.title) for spec in GAMES.values()]
    rows += [games[i:i + 2] for i in range(0, len(games), 2)]
    rows.append([InlineKeyboardButton(text="🏅 برترین‌ها", callback_data=f"{CB_BEST}{selected}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------- حکم ----------

def hokm_data(chat_id: int, message_id: int, kind: str, code: str) -> str:
    """callback_data دکمه‌های پیوی حکم؛ نشست رو با (گروه، پیام) پیدا می‌کنیم"""
    return f"hk:{chat_id}:{message_id}:{kind}:{code}"


def hokm_table_keyboard(finished: bool, target: int) -> InlineKeyboardMarkup:
    """دکمه‌ی پیام گروه: «دست من» (پاپ‌آپ خصوصی)؛ بعد از پایان «بازی دوباره»"""
    if finished:
        return again_keyboard("hokm", option=target)
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🃏 دست من", callback_data=CB_HOKM_HAND)]]
    )


def hokm_trump_keyboard(chat_id: int, message_id: int) -> InlineKeyboardMarkup:
    row = [
        InlineKeyboardButton(
            text=f"{SUIT_EMOJI[suit]} {SUIT_NAME_FA[suit]}",
            callback_data=hokm_data(chat_id, message_id, "t", suit.value),
        )
        for suit in SUIT_ORDER
    ]
    return InlineKeyboardMarkup(inline_keyboard=[row[:2], row[2:]])


def hokm_hand_keyboard(
    chat_id: int, message_id: int, hand: list[Card], playable: set[Card] | None = None, per_row: int = 6
) -> InlineKeyboardMarkup:
    """کارت‌های بازیکن (هر خال چند ردیف). کارت‌های غیرمجاز نوبتِ تو با ▫️ مشخص می‌شن."""
    rows: list[list[InlineKeyboardButton]] = []
    for suit in SUIT_ORDER:
        cards = [c for c in hand if c.suit == suit]
        buttons = [
            InlineKeyboardButton(
                text=("▫️" if playable is not None and c not in playable else "") + c.label,
                callback_data=hokm_data(chat_id, message_id, "c", c.code),
            )
            for c in cards
        ]
        rows += [buttons[i:i + per_row] for i in range(0, len(buttons), per_row)]
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------- جرئت یا حقیقت ----------

def suggest_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="💡 پیشنهاد سوال چالشی", callback_data=CB_SUGGEST)]]
    )


def suggest_link_keyboard(url: str) -> InlineKeyboardMarkup:
    """توی گروه (که پیشنهاد باید توی پیوی باشه): دکمه‌ی لینک به پیوی بات"""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="💡 پیشنهاد سوال چالشی", url=url)]]
    )


def review_keyboard(suggestion_id: int) -> InlineKeyboardMarkup:
    """دکمه‌های مدیر: تایید به‌عنوان حقیقت یا جرئت، یا رد"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🤔 تایید: حقیقت", callback_data=f"{CB_REVIEW}ok:{suggestion_id}:t"),
                InlineKeyboardButton(text="🔥 تایید: جرئت", callback_data=f"{CB_REVIEW}ok:{suggestion_id}:d"),
            ],
            [InlineKeyboardButton(text="❌ رد", callback_data=f"{CB_REVIEW}no:{suggestion_id}")],
        ]
    )
