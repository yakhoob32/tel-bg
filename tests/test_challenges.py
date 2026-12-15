import random

import pytest

import config
from handlers.challenges import (
    CHALLENGE_TRIGGERS,
    PENDING_TTL,
    SUGGEST_TRIGGERS,
    PendingInput,
    _REVIEW_RE,
)
from keyboards import review_keyboard
from services.challenge_seed import SEED_DARES, SEED_TRUTHS
from services.challenges import (
    CHAT_COOLDOWN,
    MAX_LEN,
    MAX_PENDING_PER_USER,
    MIN_LEN,
    RECENT_KEEP,
    ChallengeService,
    PickStatus,
    SubmitStatus,
)
from services.game_manager import Player
from services.text import normalize
from storage.challenges import DARE, TRUTH, ChallengeStore, Decision, Question, Suggestion
from storage.db import Database
from views.challenges import SUBMIT_MESSAGES, counts_text, decided_text, question_text, review_text
from views.common import RLM


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def make():
    store = ChallengeStore(Database(":memory:"))
    clock = Clock()
    return ChallengeService(store, clock=clock), store, clock


def q(store, text, kind=TRUTH, **kw):
    return store.add_question(kind, text, normalize(text), now=1.0, **kw)


# ---------- ذخیره‌ی سوال‌ها ----------

def test_add_question_and_duplicate_detection():
    svc, store, clock = make()
    qid = q(store, "آخرین دروغت چی بود؟")
    assert isinstance(qid, int)
    assert q(store, "آخرین دروغت چی بود؟") is None
    assert q(store, "  آخرین   دروغت چی بود؟  ") is None          # فاصله‌ی اضافه
    assert q(store, "اخرین دروغت چی بود؟") is None                # «آ» و «ا»
    assert store.count() == 1


def test_invalid_kind_rejected():
    svc, store, clock = make()
    with pytest.raises(ValueError):
        store.add_question("other", "متن سوال", "x", now=1.0)


def test_counts_by_kind():
    svc, store, clock = make()
    q(store, "سوال حقیقت شماره یک", TRUTH)
    q(store, "سوال حقیقت شماره دو", TRUTH)
    q(store, "چالش جرئت شماره یک", DARE)
    assert (store.count(), store.count(TRUTH), store.count(DARE)) == (3, 2, 1)


def test_deactivate_and_reactivate():
    svc, store, clock = make()
    qid = q(store, "سوال برای حذف شدن", TRUTH)
    assert store.deactivate(qid) is True
    assert store.deactivate(qid) is False             # دوباره حذف نمی‌شه
    assert store.count() == 0 and store.random_question() is None
    again = q(store, "سوال برای حذف شدن", DARE)       # دوباره اضافه: فعال می‌شه (با نوع جدید)
    assert again == qid
    assert store.count(DARE) == 1


def test_random_question_exclusions_and_kind():
    svc, store, clock = make()
    ids = {q(store, f"سوال شماره {i} حقیقت", TRUTH) for i in range(3)}
    dare = q(store, "یه چالش جرئت", DARE)
    assert store.random_question(kind=DARE).id == dare
    assert store.random_question(exclude_ids=list(ids), kind=TRUTH) is None
    seen = {store.random_question(kind=TRUTH).id for _ in range(80)}
    assert seen == ids                                  # همه‌شون می‌تونن بیان
    only = store.random_question(exclude_ids=[i for i in ids if i != min(ids)] + [dare])
    assert only.id == min(ids)


def test_random_question_fields():
    svc, store, clock = make()
    q(store, "سوال با نویسنده", TRUTH, author_id=7, author_name="Ali")
    r = store.random_question()
    assert isinstance(r, Question) and r.kind == TRUTH and r.author_name == "Ali"


# ---------- پیشنهادها و تصمیم مدیر ----------

def sug(store, text="یه سوال پیشنهادی خوب", user=5, name="Reza"):
    return store.add_suggestion(user, name, text, normalize(text), 1.0)


def test_suggestion_lifecycle_approve():
    svc, store, clock = make()
    sid = sug(store)
    assert store.pending_count() == 1 and store.pending_count(5) == 1 and store.pending_count(6) == 0
    s = store.get_suggestion(sid)
    assert isinstance(s, Suggestion) and s.status == "pending" and s.user_name == "Reza"
    decision, got = store.decide(sid, approve=True, kind=DARE, now=2.0)
    assert decision is Decision.APPROVED and got.id == sid
    assert store.count(DARE) == 1
    question = store.random_question()
    assert question.text == "یه سوال پیشنهادی خوب" and question.author_name == "Reza"
    assert store.get_suggestion(sid).status == "approved" and store.get_suggestion(sid).kind == DARE
    assert store.pending_count() == 0


def test_decide_is_final():
    svc, store, clock = make()
    sid = sug(store)
    assert store.decide(sid, approve=False, kind=None, now=2.0)[0] is Decision.REJECTED
    assert store.decide(sid, approve=True, kind=TRUTH, now=3.0)[0] is Decision.ALREADY_DECIDED
    assert store.count() == 0                                  # رد شده‌ها وارد لیست نمی‌شن
    assert store.decide(999, approve=False, kind=None, now=3.0) == (Decision.NOT_FOUND, None)


def test_approving_a_duplicate_is_marked_duplicate():
    svc, store, clock = make()
    q(store, "یه سوال پیشنهادی خوب")
    sid = sug(store)
    assert store.decide(sid, approve=True, kind=TRUTH, now=2.0)[0] is Decision.DUPLICATE
    assert store.get_suggestion(sid).status == "duplicate"
    assert store.count() == 1


def test_approve_needs_a_kind():
    svc, store, clock = make()
    sid = sug(store)
    with pytest.raises(ValueError):
        store.decide(sid, approve=True, kind=None, now=2.0)
    assert store.get_suggestion(sid).status == "pending"


def test_pending_list_is_oldest_first_and_limited():
    svc, store, clock = make()
    ids = [sug(store, f"پیشنهاد شماره {i} برای تست") for i in range(5)]
    assert [s.id for s in store.pending(3)] == ids[:3]
    store.decide(ids[0], approve=False, kind=None, now=2.0)
    assert [s.id for s in store.pending(10)] == ids[1:]


# ---------- سرویس: ثبت پیشنهاد ----------

def test_submit_validation_limits():
    svc, store, clock = make()
    assert svc.submit(1, "A", "x" * (MIN_LEN - 1)).status is SubmitStatus.TOO_SHORT
    assert svc.submit(1, "A", "   " + "x" * (MIN_LEN - 1) + "   ").status is SubmitStatus.TOO_SHORT  # فاصله حساب نمی‌شه
    assert svc.submit(1, "A", "x" * (MAX_LEN + 1)).status is SubmitStatus.TOO_LONG
    assert svc.submit(1, "A", "a" * MIN_LEN).status is SubmitStatus.OK
    assert svc.submit(2, "B", "b" * MAX_LEN).status is SubmitStatus.OK


def test_submit_returns_id_and_stores_clean_text():
    svc, store, clock = make()
    r = svc.submit(1, "Ali", "  یه   سوال\n\nبا فاصله‌های   اضافه  ")
    assert r.status is SubmitStatus.OK and r.suggestion_id is not None
    assert store.get_suggestion(r.suggestion_id).text == "یه سوال با فاصله‌های اضافه"


def test_submit_rejects_existing_questions_and_pending_duplicates():
    svc, store, clock = make()
    q(store, "آخرین دروغت چی بود؟")
    assert svc.submit(1, "A", "اخرین دروغت چی بود").status is SubmitStatus.DUPLICATE_QUESTION
    assert svc.submit(1, "A", "یه سوال کاملاً تازه").status is SubmitStatus.OK
    assert svc.submit(2, "B", "یه  سوال کاملاً   تازه!").status is SubmitStatus.DUPLICATE_PENDING


def test_pending_limit_per_user_and_release_after_decision():
    svc, store, clock = make()
    ids = []
    for i in range(MAX_PENDING_PER_USER):
        r = svc.submit(1, "A", f"پیشنهاد معتبر شماره {i}")
        assert r.status is SubmitStatus.OK
        ids.append(r.suggestion_id)
    assert svc.submit(1, "A", "پیشنهاد چهارم نباید قبول بشه").status is SubmitStatus.TOO_MANY_PENDING
    assert svc.submit(2, "B", "ولی کاربر دیگه می‌تونه بفرسته").status is SubmitStatus.OK
    svc.decide(ids[0], approve=False, kind=None)
    assert svc.submit(1, "A", "حالا پیشنهاد چهارم قبول می‌شه").status is SubmitStatus.OK


def test_every_submit_status_has_a_user_message():
    assert set(SUBMIT_MESSAGES) == set(SubmitStatus)
    assert all(SUBMIT_MESSAGES[s] for s in SubmitStatus)


# ---------- سرویس: «چالش» توی گروه ----------

def test_pick_on_empty_pool():
    svc, store, clock = make()
    assert svc.pick(1).status is PickStatus.EMPTY


def test_cooldown_per_chat_only():
    svc, store, clock = make()
    q(store, "اولین سوال برای تست")
    q(store, "دومین سوال برای تست")
    assert svc.pick(1).status is PickStatus.OK
    assert svc.pick(1).status is PickStatus.COOLDOWN
    assert svc.pick(2).status is PickStatus.OK            # گروه دیگه آزاده
    clock.t += CHAT_COOLDOWN
    assert svc.pick(1).status is PickStatus.OK


def test_empty_pick_does_not_start_cooldown():
    svc, store, clock = make()
    assert svc.pick(1).status is PickStatus.EMPTY
    q(store, "سوالی که تازه اضافه شد")
    assert svc.pick(1).status is PickStatus.OK


def test_recent_questions_are_not_repeated_in_a_chat():
    svc, store, clock = make()
    ids = {q(store, f"سوال تست شماره {i}") for i in range(5)}
    got = []
    for _ in range(5):
        clock.t += CHAT_COOLDOWN
        r = svc.pick(1)
        got.append(r.question.id)
    assert set(got) == ids and len(got) == len(set(got))       # ۵ بار، ۵ سوال متفاوت
    clock.t += CHAT_COOLDOWN
    assert svc.pick(1).question.id in ids                       # بعد از تموم شدن، از اول


def test_recent_memory_is_per_chat():
    svc, store, clock = make()
    only = q(store, "تنها سوال موجود")
    assert svc.pick(1).question.id == only
    assert svc.pick(2).question.id == only       # گروه ۲ قبلاً چیزی نپرسیده


def test_recent_window_is_bounded():
    assert RECENT_KEEP >= 10


# ---------- مدیر: افزودن مستقیم، حذف، سوال‌های شروع ----------

def test_add_direct():
    svc, store, clock = make()
    assert svc.add_direct(TRUTH, "کوتاه") == "short"
    assert svc.add_direct(TRUTH, "x" * (MAX_LEN + 1)) == "long"
    qid = svc.add_direct(DARE, "یه چالش جرئت تازه")
    assert isinstance(qid, int) and store.count(DARE) == 1
    assert svc.add_direct(DARE, "یه چالش جرئت تازه") is None


def test_remove():
    svc, store, clock = make()
    qid = svc.add_direct(TRUTH, "سوالی که حذف می‌شه")
    assert svc.remove(qid) is True and svc.remove(qid) is False
    assert svc.pick(1).status is PickStatus.EMPTY


def test_seed_questions_are_valid_unique_and_idempotent():
    svc, store, clock = make()
    for text in SEED_TRUTHS + SEED_DARES:
        assert MIN_LEN <= len(text) <= MAX_LEN
    norms = [normalize(t) for t in SEED_TRUTHS + SEED_DARES]
    assert len(norms) == len(set(norms)) == len(SEED_TRUTHS) + len(SEED_DARES)
    assert svc.seed() == (20, 0)
    assert (store.count(TRUTH), store.count(DARE)) == (10, 10)
    assert svc.seed() == (0, 20)
    assert store.count() == 20


def test_unbound_service():
    svc = ChallengeService()
    assert not svc.available
    with pytest.raises(RuntimeError):
        svc.pick(1)


# ---------- متن‌ها و دکمه‌ها ----------

def test_question_text_truth_and_dare_labels():
    assert "حقیقت" in question_text(Question(1, TRUTH, "سوال؟", None)).splitlines()[0]
    assert "جرئت" in question_text(Question(1, DARE, "کار؟", None)).splitlines()[0]


def test_question_text_has_author_id_and_target():
    text = question_text(Question(12, TRUTH, "سوال من؟", "Ali"), target=Player(9, "Sara"))
    assert "✍️ Ali" in text and "#۱۲" in text
    assert 'tg://user?id=9' in text and "Sara" in text


def test_question_text_without_author_or_target():
    text = question_text(Question(3, TRUTH, "سوال من؟", None))
    assert "✍️" not in text and "🎯" not in text and "#۳" in text


def test_question_text_escapes_html_and_is_rtl():
    text = question_text(Question(1, TRUTH, "<b>x</b> & y", "<i>n</i>"))
    assert "<b>x</b>" not in text and "&lt;b&gt;x&lt;/b&gt; &amp; y" in text
    assert "&lt;i&gt;n&lt;/i&gt;" in text
    for line in text.splitlines():
        assert line == "" or line.startswith(RLM)


def test_review_text_and_keyboard():
    s = Suggestion(12, 555, "Reza <x>", "متن <b>پیشنهاد</b>", "pending", None)
    text = review_text(s, pending_total=4)
    assert "#۱۲" in text and "555" in text and "۴" in text
    assert "<b>پیشنهاد</b>" not in text and "&lt;b&gt;" in text and "Reza &lt;x&gt;" in text
    kb = review_keyboard(12)
    datas = [b.callback_data for row in kb.inline_keyboard for b in row]
    assert datas == ["chal:ok:12:t", "chal:ok:12:d", "chal:no:12"]
    assert all(_REVIEW_RE.match(d) for d in datas)
    assert all(len(d.encode()) <= 64 for d in datas)


def test_decided_text_and_counts_text():
    s = Suggestion(3, 1, "Ali", "متن", "approved", TRUTH)
    assert "✅" in decided_text(s, "✅ تایید شد") and "#۳" in decided_text(s, "x")
    text = counts_text(10, 7, 2)
    assert "۱۰" in text and "۷" in text and "۲" in text


def test_review_callback_regex():
    assert _REVIEW_RE.match("chal:ok:5:t").groups() == ("ok", "5", "t")
    assert _REVIEW_RE.match("chal:no:5").groups() == ("no", "5", None)
    for bad in ("chal:suggest", "chal:ok:x:t", "chal:ok:5:z", "chal:yes:5", "chal:ok:5:t:extra", ""):
        assert _REVIEW_RE.match(bad) is None


# ---------- مهلت نوشتن پیشنهاد ----------

def test_pending_input_expires():
    clock = Clock(0.0)
    p = PendingInput(clock=clock)
    assert not p.active(1)
    p.start(1)
    assert p.active(1) and not p.active(2)
    clock.t = PENDING_TTL - 1
    assert p.active(1)
    clock.t = PENDING_TTL + 1
    assert not p.active(1)


def test_pending_input_clear():
    p = PendingInput(clock=Clock(0.0))
    p.start(1)
    assert p.clear(1) is True and p.clear(1) is False and not p.active(1)


# ---------- دستورهای متنی و پیکربندی ----------

@pytest.mark.parametrize("text", ["چالش", "چالش!", " چالش ", "جرئت حقیقت", "جرات حقیقت", "جرأت حقیقت",
                                  "جرات یا حقیقت", "حقیقت یا جرئت"])
def test_challenge_triggers_match(text):
    assert normalize(text) in CHALLENGE_TRIGGERS


@pytest.mark.parametrize("text", ["چالش جدید", "سلام چالش", "یه چالش بده", "حقیقت", "جرئت", ""])
def test_challenge_triggers_ignore_normal_chat(text):
    assert normalize(text) not in CHALLENGE_TRIGGERS


def test_suggest_triggers():
    assert normalize("پیشنهاد سوال چالشی") in SUGGEST_TRIGGERS
    assert normalize("پیشنهاد سوال") in SUGGEST_TRIGGERS
    assert not (SUGGEST_TRIGGERS & CHALLENGE_TRIGGERS)


def test_parse_owner_ids():
    assert config._parse_ids("") == frozenset()
    assert config._parse_ids("123") == {123}
    assert config._parse_ids("1, 2 ،3 , x, 4.5, ,-7") == {1, 2, 3, -7}
