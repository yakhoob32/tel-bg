"""متن‌های جرئت/حقیقت."""
from __future__ import annotations

import html

from keyboards import review_keyboard
from services.challenges import MAX_LEN, MAX_PENDING_PER_USER, MIN_LEN, SubmitStatus
from storage.challenges import DARE, TRUTH, Question, Suggestion
from views.common import LINE, fa, mention, rtl

KIND_LABEL = {TRUTH: "🤔 حقیقت", DARE: "🔥 جرئت"}


def question_text(q: Question, target=None) -> str:
    """پیام سوال توی گروه. target: کسی که سوال براش پرسیده شده (Player) یا None"""
    lines = [f"🎭 <b>چالش!</b> — {KIND_LABEL[q.kind]}", LINE]
    if target is not None:
        lines.append(f"🎯 {mention(target)}")
        lines.append("")
    lines += [html.escape(q.text), LINE]
    footer = f"#{fa(q.id)}"
    if q.author_name:
        footer = f"✍️ {html.escape(q.author_name)}  •  " + footer
    lines.append(footer)
    return rtl(lines)


NO_QUESTIONS = "هنوز سوال چالشی‌ای ندارم 😅\nتوی پیوی ربات «💡 پیشنهاد سوال چالشی» رو بزن و اولین سوال رو تو بفرست!"

SUGGEST_PROMPT = (
    "💡 <b>پیشنهاد سوال چالشی</b>\n\n"
    f"سوال جرئت یا حقیقتت رو همین‌جا بنویس و بفرست ({fa(MIN_LEN)} تا {fa(MAX_LEN)} کاراکتر).\n"
    "مدیر بات می‌خونه‌ش و اگه تایید بشه، توی لیست «چالش» میاد (اسمت هم کنارش نوشته می‌شه ✍️).\n\n"
    "برای انصراف /cancel رو بزن."
)

SUBMIT_MESSAGES = {
    SubmitStatus.OK: "✅ سوالت ثبت شد و برای بررسی به مدیر رفت. ممنون! 🙏\nاگه تایید بشه بهت خبر می‌دم.",
    SubmitStatus.TOO_SHORT: f"سوالت خیلی کوتاهه 😅 حداقل {fa(MIN_LEN)} کاراکتر بنویس.",
    SubmitStatus.TOO_LONG: f"سوالت خیلی طولانیه؛ حداکثر {fa(MAX_LEN)} کاراکتر.",
    SubmitStatus.DUPLICATE_QUESTION: "این سوال قبلاً توی لیست هست 😉 یه سوال جدید بفرست.",
    SubmitStatus.DUPLICATE_PENDING: "این سوال قبلاً پیشنهاد شده و منتظر بررسیه 😉",
    SubmitStatus.TOO_MANY_PENDING: (
        f"الان {fa(MAX_PENDING_PER_USER)} پیشنهاد بررسی‌نشده داری. "
        "صبر کن مدیر اون‌ها رو بررسی کنه، بعد دوباره بفرست."
    ),
}


def review_text(s: Suggestion, pending_total: int | None = None) -> str:
    """پیام بررسی پیشنهاد برای مدیر"""
    lines = [
        f"💡 <b>پیشنهاد سوال جدید</b> #{fa(s.id)}",
        LINE,
        html.escape(s.text),
        LINE,
        f"👤 از: {html.escape(s.user_name)} ({s.user_id})",
    ]
    if pending_total is not None:
        lines.append(f"📥 در انتظار بررسی: {fa(pending_total)}")
    return rtl(lines)


def decided_text(s: Suggestion, outcome: str) -> str:
    """پیام مدیر بعد از تصمیم (دکمه‌ها برداشته می‌شن)"""
    lines = [f"💡 <b>پیشنهاد</b> #{fa(s.id)}", LINE, html.escape(s.text), LINE, outcome]
    return rtl(lines)


def counts_text(truths: int, dares: int, pending: int) -> str:
    return rtl([
        "📊 <b>سوال‌های چالشی</b>",
        f"🤔 حقیقت: {fa(truths)}",
        f"🔥 جرئت: {fa(dares)}",
        f"📥 پیشنهاد در انتظار: {fa(pending)}",
    ])
