from aiogram import Router
from aiogram.types import CallbackQuery

from handlers.utils import STALE_BUTTON_TEXT, safe_answer

router = Router(name="fallback")


@router.callback_query()
async def cb_unknown(callback: CallbackQuery) -> None:
    """هر دکمه‌ای که هیچ هندلری نداره (مثلاً دکمه‌ی نسخه‌های قدیمی) حداقل جواب می‌گیره
    تا توی تلگرام لودینگ نمونه."""
    await safe_answer(callback, STALE_BUTTON_TEXT)
