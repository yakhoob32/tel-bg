import pytest

from handlers.panel import PANEL_TRIGGERS, normalize
from handlers.stats import COIN_TRIGGERS, ME_TRIGGERS, TOP_TRIGGERS


def matches(text, triggers):
    return normalize(text) in triggers


# ---------- نرمال‌سازی ----------

@pytest.mark.parametrize("raw,expected", [
    ("آمار من", "امار من"),
    ("امار من", "امار من"),
    ("  آمار   من  ", "امار من"),
    ("آمار من!", "امار من"),
    ("آمار من؟", "امار من"),
    ("پنل‌بازی", "پنلبازی"),          # نیم‌فاصله
    ("پنل بازي", "پنل بازی"),         # ي عربی
    ("كتاب", "کتاب"),                 # ك عربی
    ("إمتیاز", "امتیاز"),
    ("", ""),
])
def test_normalize(raw, expected):
    assert normalize(raw) == expected


def test_normalize_is_idempotent():
    for t in ["آمار من!", "پنل‌بازی", "جدول امتیازات", "رتبه‌بندی"]:
        assert normalize(normalize(t)) == normalize(t)


# ---------- جدول امتیاز ----------

@pytest.mark.parametrize("text", [
    "جدول امتیاز", "جدول امتیازات", "جدول امتیازها", "جدول امتیاز ها", "جدول‌ امتیازات",
    "جدول امتیازات!", "  جدول   امتیازات  ", "رتبه بندی", "رتبه‌بندی",
])
def test_top_triggers_match(text):
    assert matches(text, TOP_TRIGGERS)


@pytest.mark.parametrize("text", ["جدول", "امتیاز", "جدول امتیاز من", "سلام جدول امتیازات", "جدول بازی"])
def test_top_triggers_ignore_normal_chat(text):
    assert not matches(text, TOP_TRIGGERS)


# ---------- آمار من ----------

@pytest.mark.parametrize("text", [
    "آمار من", "امار من", "آمارم", "امارم", "آمار خودم", "آمار من!", "آمار‌من", "آمار  من",
])
def test_me_triggers_match(text):
    assert matches(text, ME_TRIGGERS)


@pytest.mark.parametrize("text", ["آمار", "آمار علی", "آمار من چند شد", "من"])
def test_me_triggers_ignore_normal_chat(text):
    assert not matches(text, ME_TRIGGERS)


# ---------- پنل (نباید خراب شده باشه) ----------

@pytest.mark.parametrize("text", ["پنل بازی", "پنل‌بازی", "پنل بازي", "پنل", "پنل بازی‌ها", "پنل بازی!"])
def test_panel_triggers_still_match(text):
    assert matches(text, PANEL_TRIGGERS)


def test_triggers_do_not_overlap():
    assert not (PANEL_TRIGGERS & TOP_TRIGGERS)
    assert not (PANEL_TRIGGERS & ME_TRIGGERS)
    assert not (TOP_TRIGGERS & ME_TRIGGERS)


# ---------- کیف پول Y-Coin ----------

@pytest.mark.parametrize("text", ["وای کوین", "کیف پول", "موجودی من", "سکه من", "Y-Coin", "y-coin", "YCOIN", "y coin", "کیف پول!"])
def test_coin_triggers_match(text):
    assert matches(text, COIN_TRIGGERS)


@pytest.mark.parametrize("text", ["موجودی", "کوین", "وای", "کیف پول من چقدره", "coin"])
def test_coin_triggers_ignore_normal_chat(text):
    assert not matches(text, COIN_TRIGGERS)


def test_coin_triggers_do_not_overlap_others():
    for other in (PANEL_TRIGGERS, TOP_TRIGGERS, ME_TRIGGERS):
        assert not (COIN_TRIGGERS & other)


# ---------- جرئت یا حقیقت ----------

def test_challenge_triggers_do_not_overlap_other_commands():
    from handlers.challenges import CHALLENGE_TRIGGERS, SUGGEST_TRIGGERS

    for other in (PANEL_TRIGGERS, TOP_TRIGGERS, ME_TRIGGERS, COIN_TRIGGERS):
        assert not (CHALLENGE_TRIGGERS & other)
        assert not (SUGGEST_TRIGGERS & other)


# ---------- پیام‌های بدون متن (استیکر، عکس، ورود عضو، ...) ----------

def test_normalize_handles_messages_without_text():
    """message.text برای استیکر و عکس None ـه؛ نباید خطا بده و نباید چیزی رو فعال کنه"""
    assert normalize(None) == ""
    assert normalize("") == ""
    from handlers.challenges import CHALLENGE_TRIGGERS, SUGGEST_TRIGGERS

    for triggers in (PANEL_TRIGGERS, TOP_TRIGGERS, ME_TRIGGERS, COIN_TRIGGERS, CHALLENGE_TRIGGERS, SUGGEST_TRIGGERS):
        assert normalize(None) not in triggers
        assert "" not in triggers
