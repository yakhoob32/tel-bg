from handlers.diag import build_report


def test_admin_report():
    text = build_report("administrator", False)
    assert "ادمین" in text and "پنل بازی" in text
    assert "⚠️" not in text


def test_creator_counts_as_admin():
    assert "⚠️" not in build_report("creator", None)


def test_member_with_privacy_off():
    text = build_report("member", True)
    assert "Privacy Mode خاموشه" in text
    assert "⚠️" not in text


def test_member_with_privacy_on_warns_and_explains_fix():
    text = build_report("member", False)
    assert "⚠️" in text
    assert "/setprivacy" in text
    assert "ادمین" in text


def test_unknown_privacy_is_treated_as_on():
    assert "⚠️" in build_report("member", None)


def test_kicked_bot():
    text = build_report("kicked", None)
    assert "❌" in text
    assert "⚠️" not in text


def test_report_always_mentions_games_work_without_admin():
    assert "بدون ادمین" in build_report("member", False)
