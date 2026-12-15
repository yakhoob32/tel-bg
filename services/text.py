"""یکسان‌سازی متن فارسی برای تطبیق دستورهای متنی (بدون وابستگی به تلگرام)."""
from __future__ import annotations

# حروف مشابه فارسی/عربی (آ و ا یکی حساب می‌شن)
_FOLD = str.maketrans({"ي": "ی", "ك": "ک", "آ": "ا", "أ": "ا", "إ": "ا", "ة": "ه"})
_INVISIBLE = ("\u200c", "\u200f", "\u200e")  # نیم‌فاصله و علامت‌های جهت
_EDGE_PUNCTUATION = " .!؟?،,:;…"


def normalize(text: str | None) -> str:
    """یکسان‌سازی متن فارسی: ی/ک عربی، آ/ا، نیم‌فاصله، فاصله‌های اضافه و علامت‌های ابتدا/انتهای جمله.
    پیام‌های بدون متن (استیکر، عکس، ورود عضو جدید، ...) متن None دارن؛ برای اون‌ها رشته‌ی خالی برمی‌گردونه."""
    if not text:
        return ""
    text = text.translate(_FOLD).lower()
    for ch in _INVISIBLE:
        text = text.replace(ch, "")
    return " ".join(text.split()).strip(_EDGE_PUNCTUATION)


def trigger_set(*phrases: str) -> frozenset[str]:
    """عبارت‌های فعال‌کننده‌ی یه دستور متنی؛ خودشون هم نرمال می‌شن تا با ورودی کاربر هم‌شکل بشن."""
    return frozenset(normalize(p) for p in phrases)
