"""مقدارهایی که فقط موقع اجرا معلوم می‌شن (مثلاً یوزرنیم بات)."""
from __future__ import annotations

bot_username: str | None = None


def set_bot_username(username: str | None) -> None:
    global bot_username
    bot_username = username


def start_url(payload: str = "hokm") -> str | None:
    """لینک استارت بات توی پیوی (برای بازی‌هایی که کارت مخفی دارن)"""
    if not bot_username:
        return None
    return f"https://t.me/{bot_username}?start={payload}"
