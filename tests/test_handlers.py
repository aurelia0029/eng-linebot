from handlers.vocab_input import handle_vocab_input
from handlers.vocab_query import start_query_flow, handle_date_input, format_query_result
from datetime import date


def test_handle_vocab_input_with_new_and_existing(mocker):
    mocker.patch("handlers.vocab_input.check_existing", return_value={
        "ephemeral": [{"word": "ephemeral", "meaning": "短暫的", "part_of_speech": "Adj.",
                       "example": "Beauty is ephemeral.", "entry_id": "e1"}]
    })
    mocker.patch("handlers.vocab_input.generate_with_groq", return_value=[
        {"word": "apple", "meanings": [{"meaning": "蘋果", "pos": "N.", "example": "She ate an apple."}]}
    ])
    mocker.patch("handlers.vocab_input.save_new_entries", return_value=[
        {"word": "apple", "meaning": "蘋果", "part_of_speech": "N.",
         "example": "She ate an apple.", "is_new": True}
    ])

    text = "新增單字\napple\nephemeral"
    result = handle_vocab_input("user1", text)

    assert "apple 蘋果 (N.) 🆕" in result
    assert "ephemeral 短暫的 (Adj.)" in result


def test_handle_vocab_input_no_words(mocker):
    result = handle_vocab_input("user1", "新增單字\n")
    assert "請輸入至少一個單字" in result


def test_start_query_flow(mocker):
    mock_set = mocker.patch("handlers.vocab_query.set_flow_state")
    result = start_query_flow("user1")
    assert "日期" in result
    mock_set.assert_called_once_with("user1", {'type': 'query', 'step': 'waiting_date'})


def test_handle_date_input_valid(mocker):
    mocker.patch("handlers.vocab_query.parse_date_input",
                 return_value=(date(2026, 5, 10), date(2026, 5, 14)))
    mocker.patch("handlers.vocab_query.get_vocab_by_date_range", return_value={
        "2026-05-12": [{"word": "apple", "meaning": "蘋果", "part_of_speech": "N."}]
    })
    mocker.patch("handlers.vocab_query.clear_flow_state")

    result = handle_date_input("user1", "5/10-5/14")
    assert "apple" in result
    assert "5/12" in result


def test_handle_date_input_cross_year(mocker):
    from services.date_parser import CrossYearError
    mocker.patch("handlers.vocab_query.parse_date_input",
                 side_effect=CrossYearError("偵測到跨年區段，請輸入完整年份，例如：2026/11/17-2027/1/5"))
    result = handle_date_input("user1", "11/17-1/5")
    assert "跨年" in result


def test_handle_date_input_empty_single_day(mocker):
    mocker.patch("handlers.vocab_query.parse_date_input",
                 return_value=(date(2026, 5, 12), date(2026, 5, 12)))
    mocker.patch("handlers.vocab_query.get_vocab_by_date_range", return_value={})
    mocker.patch("handlers.vocab_query.clear_flow_state")

    result = handle_date_input("user1", "5/12")
    assert "5/12" in result
    assert "沒有記錄" in result


def test_handle_date_input_empty_range(mocker):
    mocker.patch("handlers.vocab_query.parse_date_input",
                 return_value=(date(2026, 5, 10), date(2026, 5, 14)))
    mocker.patch("handlers.vocab_query.get_vocab_by_date_range", return_value={})
    mocker.patch("handlers.vocab_query.clear_flow_state")

    result = handle_date_input("user1", "5/10-5/14")
    assert "5/10" in result
    assert "5/14" in result
    assert "沒有記錄" in result


def test_handle_date_input_invalid_date(mocker):
    from services.date_parser import InvalidDateError
    mocker.patch("handlers.vocab_query.parse_date_input",
                 side_effect=InvalidDateError("無效日期：2/30"))
    result = handle_date_input("user1", "2/30")
    assert "日期不存在" in result


def test_handle_date_input_format_error(mocker):
    from services.date_parser import FormatError
    mocker.patch("handlers.vocab_query.parse_date_input",
                 side_effect=FormatError("格式不正確，請輸入例如：5/10-5/14 或 5/12"))
    result = handle_date_input("user1", "abc")
    assert "格式不正確" in result


def test_format_query_result_groups_multi_meaning():
    grouped = {
        "2026-05-12": [
            {"word": "run", "meaning": "跑步", "part_of_speech": "V."},
            {"word": "run", "meaning": "經營", "part_of_speech": "V."},
            {"word": "apple", "meaning": "蘋果", "part_of_speech": "N."},
        ]
    }
    result = format_query_result(grouped, "2026-05-12", "2026-05-12")
    assert "run｜跑步 / 經營" in result
    assert "apple｜蘋果" in result


from handlers.user_stats import get_stats_message


def test_get_stats_message(mocker):
    mocker.patch("handlers.user_stats.get_vocab_stats", return_value={
        "total": 142, "this_week": 8,
        "week_start": "5/11", "week_end": "5/17",
    })
    result = get_stats_message("user1")
    assert "142" in result
    assert "8" in result
    assert "5/11" in result


from handlers.vocab_review import (
    start_review_flow, handle_mode_selection,
    handle_date_input as review_handle_date,
    handle_session_choice,
)


def test_start_review_flow(mocker):
    mocker.patch("handlers.vocab_review.set_flow_state")
    result = start_review_flow("user1")
    assert result["type"] == "quick_reply"
    assert any(qr["label"] == "中翻英" for qr in result["quick_replies"])


def test_handle_mode_selection(mocker):
    mocker.patch("handlers.vocab_review.set_flow_state")
    result = handle_mode_selection("user1", "中翻英")
    assert isinstance(result, str)
    assert "日期" in result


def test_review_handle_date_no_incomplete_session(mocker):
    from datetime import date as d
    mocker.patch("handlers.vocab_review.parse_date_input",
                 return_value=(d(2026, 5, 10), d(2026, 5, 14)))
    mocker.patch("handlers.vocab_review.get_incomplete_session", return_value=None)
    mocker.patch("handlers.vocab_review.get_vocab_by_date_range", return_value={
        "2026-05-10": [{"entry_id": "e1", "word": "apple", "meaning": "蘋果",
                        "part_of_speech": "N.", "example": "She ate an apple."}]
    })
    mocker.patch("handlers.vocab_review.prepare_questions", return_value=[{
        "entry_id": "e1", "word": "apple", "meaning": "蘋果",
        "part_of_speech": "N.", "example": "...", "blanked_example": "",
    }])
    mocker.patch("handlers.vocab_review.create_session", return_value="sess-123")
    mocker.patch("handlers.vocab_review.clear_flow_state")

    flow_state = {"type": "review", "step": "waiting_date", "mode": "cn_to_en"}
    result = review_handle_date("user1", "5/10-5/14", flow_state)
    assert result["type"] == "flex_button"
    assert "sess-123" in result["url"]


def test_handle_session_choice_continue(mocker):
    mocker.patch("handlers.vocab_review.clear_flow_state")
    flow_state = {
        'mode': 'cn_to_en',
        'pending_date_start': '2026-05-10',
        'pending_date_end': '2026-05-14',
        'incomplete_session_id': 'old-sess',
    }
    result = handle_session_choice("user1", "繼續", flow_state)
    assert result["type"] == "flex_button"
    assert "old-sess" in result["url"]


def test_handle_session_choice_restart(mocker):
    mocker.patch("handlers.vocab_review.abandon_session")
    mocker.patch("handlers.vocab_review.get_vocab_by_date_range", return_value={
        "2026-05-10": [{"entry_id": "e1", "word": "apple", "meaning": "蘋果",
                        "part_of_speech": "N.", "example": "..."}]
    })
    mocker.patch("handlers.vocab_review.prepare_questions", return_value=[{
        "entry_id": "e1", "word": "apple", "meaning": "蘋果",
        "part_of_speech": "N.", "example": "...", "blanked_example": "",
    }])
    mocker.patch("handlers.vocab_review.create_session", return_value="new-sess")
    mocker.patch("handlers.vocab_review.clear_flow_state")

    flow_state = {
        'mode': 'cn_to_en',
        'pending_date_start': '2026-05-10',
        'pending_date_end': '2026-05-14',
        'incomplete_session_id': 'old-sess',
    }
    result = handle_session_choice("user1", "重新開始", flow_state)
    assert result["type"] == "flex_button"
    assert "new-sess" in result["url"]


def test_handle_session_choice_missing_dates(mocker):
    mocker.patch("handlers.vocab_review.clear_flow_state")
    flow_state = {'mode': 'cn_to_en'}  # missing pending_date_start/end
    result = handle_session_choice("user1", "重新開始", flow_state)
    assert isinstance(result, str)
    assert "重新" in result


def test_review_handle_date_has_incomplete_session(mocker):
    from datetime import date as d
    mocker.patch("handlers.vocab_review.parse_date_input",
                 return_value=(d(2026, 5, 10), d(2026, 5, 14)))
    mocker.patch("handlers.vocab_review.get_incomplete_session", return_value={
        "session_id": "old-sess", "mode": "cn_to_en",
        "date_start": "2026-05-10", "date_end": "2026-05-14",
        "current_index": 3, "questions": [{} for _ in range(10)],
    })
    mocker.patch("handlers.vocab_review.set_flow_state")

    flow_state = {"type": "review", "step": "waiting_date", "mode": "cn_to_en"}
    result = review_handle_date("user1", "5/10-5/14", flow_state)
    assert result["type"] == "quick_reply"
    assert any(qr["label"] == "繼續" for qr in result["quick_replies"])


from handlers.reminder import (
    start_reminder_flow, handle_time_input, handle_disable_reminder
)


def test_start_reminder_flow(mocker):
    mocker.patch("handlers.reminder.set_flow_state")
    result = start_reminder_flow("user1")
    assert result["type"] == "quick_reply"
    assert any(qr["label"] == "取消設定" for qr in result["quick_replies"])


def test_handle_time_input_valid(mocker):
    mocker.patch("handlers.reminder.parse_reminder_input", return_value=("週五", "21:00"))
    mocker.patch("handlers.reminder.save_reminder")
    mocker.patch("handlers.reminder.clear_flow_state")
    result = handle_time_input("user1", "週五 21:00")
    assert "週五" in result
    assert "21:00" in result


def test_handle_time_input_non_integer_minutes(mocker):
    from services.reminder_service import ReminderFormatError
    mocker.patch("handlers.reminder.parse_reminder_input",
                 side_effect=ReminderFormatError("目前僅支援整點提醒，例如：週五 21:00"))
    result = handle_time_input("user1", "週五 21:30")
    assert "整點" in result


def test_handle_disable_reminder(mocker):
    mocker.patch("handlers.reminder.disable_reminder_svc")
    result = handle_disable_reminder("user1")
    assert "關閉" in result
