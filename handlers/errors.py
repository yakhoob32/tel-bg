import logging

from aiogram import Router
from aiogram.types import ErrorEvent

log = logging.getLogger("ttt_bot.errors")
router = Router(name="errors")


@router.error()
async def on_error(event: ErrorEvent) -> bool:
    """هر خطای پیش‌بینی‌نشده‌ی داخل هندلرها اینجا لاگ می‌شه و بات نمی‌خوابه."""
    log.error("خطا در پردازش آپدیت: %r", event.exception, exc_info=event.exception)
    return True
