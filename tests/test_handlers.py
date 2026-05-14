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
