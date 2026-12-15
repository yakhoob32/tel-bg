import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

# مسیر فایل دیتابیس (پوشه‌ش خودکار ساخته می‌شه)
DB_PATH: str = os.getenv("DB_PATH", "").strip() or "data/bot.db"

def _parse_ids(raw: str) -> frozenset[int]:
    ids = set()
    for part in raw.replace("،", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            ids.add(int(part))
    return frozenset(ids)


# مدیر(های) بات: فقط اون‌ها پیشنهاد سوال‌ها رو تایید می‌کنن. آیدی عددی تلگرام؛ با /id می‌گیریش.
OWNER_IDS: frozenset[int] = _parse_ids(os.getenv("OWNER_ID", ""))

# منطقه‌ی زمانی برای «نیمه‌شب» (ریست روزانه‌ی جدول و جایزه‌ی Y-Coin)
TIMEZONE: str = os.getenv("BOT_TZ", "").strip() or "Asia/Tehran"

# استیکرهای اختیاری (file_id از خود تلگرام): اگه پر باشن، آخر بازی فرستاده می‌شن.
# برای گرفتن file_id، هر استیکری رو توی پیوی بات بفرست؛ بات file_id رو بهت می‌گه.
STICKERS: dict[str, str] = {
    event: os.getenv(f"STICKER_{event.upper()}", "").strip()
    for event in ("win", "draw")
    if os.getenv(f"STICKER_{event.upper()}", "").strip()
}


@dataclass(frozen=True)
class Settings:
    bot_token: str
    proxy_url: str | None


def load_settings() -> Settings:
    token = os.getenv("BOT_TOKEN", "").strip().strip('"').strip("'")
    if not token or ":" not in token or token.startswith("123456789:AAxxxx"):
        raise SystemExit(
            "❌ توکن بات پیدا نشد.\n"
            "فایل .env.example رو کپی کن با اسم .env و توکن واقعی رو توش بذار."
        )
    proxy = os.getenv("PROXY_URL", "").strip() or None
    return Settings(bot_token=token, proxy_url=proxy)
