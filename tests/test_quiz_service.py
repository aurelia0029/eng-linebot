import pytest
from unittest.mock import MagicMock, patch
from services.quiz_service import (
    blank_word, prepare_questions, grade_answer,
    create_session, get_session, get_incomplete_session,
    save_answer, complete_session, abandon_session,
)


def test_blank_word_basic():
    assert blank_word("run", "She runs every morning.") == "She _____ every morning."


def test_blank_word_case_insensitive():
    assert blank_word("apple", "She ate an Apple for breakfast.") == "She ate an _____ for breakfast."


def test_blank_word_not_found():
    result = blank_word("run", "She jogs every morning.")
    assert result == "She jogs every morning."


def test_prepare_questions_cn_to_en():
    entries = [{"entry_id": "e1", "word": "apple", "meaning": "蘋果",
                "part_of_speech": "N.", "example": "She ate an apple."}]
    qs = prepare_questions(entries, "cn_to_en")
    assert qs[0]["word"] == "apple"
    assert qs[0]["blanked_example"] == ""


def test_prepare_questions_fill_blank():
    entries = [{"entry_id": "e1", "word": "apple", "meaning": "蘋果",
                "part_of_speech": "N.", "example": "She ate an apple."}]
    qs = prepare_questions(entries, "fill_blank")
    assert "___" in qs[0]["blanked_example"]


def test_grade_answer_correct():
    result = grade_answer("apple", "Apple")
    assert result["is_correct"] is True
    assert result["correct_answer"] == "apple"


def test_grade_answer_wrong():
    result = grade_answer("apple", "orange")
    assert result["is_correct"] is False


def test_create_and_get_session(mocker):
    mock_ref = MagicMock()
    mock_ref.id = "sess-uuid"
    mock_db = mocker.patch("services.quiz_service.db")
    mock_db.collection.return_value.document.return_value = mock_ref

    session_id = create_session(
        "user1", "cn_to_en", "2026-05-10", "2026-05-14",
        [{"entry_id": "e1", "word": "apple", "meaning": "蘋果",
          "part_of_speech": "N.", "example": "...", "blanked_example": ""}]
    )
    assert session_id == "sess-uuid"
    mock_ref.set.assert_called_once()


def test_get_session_found(mocker):
    mock_doc = MagicMock()
    mock_doc.exists = True
    mock_doc.id = "sess-1"
    mock_doc.to_dict.return_value = {"user_id": "user1", "status": "in_progress"}
    mock_db = mocker.patch("services.quiz_service.db")
    mock_db.collection.return_value.document.return_value.get.return_value = mock_doc

    result = get_session("sess-1")
    assert result["session_id"] == "sess-1"
    assert result["status"] == "in_progress"


def test_get_session_not_found(mocker):
    mock_doc = MagicMock()
    mock_doc.exists = False
    mock_db = mocker.patch("services.quiz_service.db")
    mock_db.collection.return_value.document.return_value.get.return_value = mock_doc

    assert get_session("missing") is None


def test_get_incomplete_session_found(mocker):
    mock_doc = MagicMock()
    mock_doc.id = "sess-2"
    mock_doc.to_dict.return_value = {"user_id": "user1", "status": "in_progress"}
    mock_db = mocker.patch("services.quiz_service.db")
    (mock_db.collection.return_value
     .where.return_value.where.return_value
     .order_by.return_value.limit.return_value
     .get.return_value) = [mock_doc]

    result = get_incomplete_session("user1")
    assert result["session_id"] == "sess-2"


def test_get_incomplete_session_none(mocker):
    mock_db = mocker.patch("services.quiz_service.db")
    (mock_db.collection.return_value
     .where.return_value.where.return_value
     .order_by.return_value.limit.return_value
     .get.return_value) = []

    assert get_incomplete_session("user1") is None


def test_save_answer_correct(mocker):
    session = {
        "session_id": "s1",
        "questions": [{"entry_id": "e1", "word": "apple", "example": "She ate an apple."}],
        "answers": [],
        "current_index": 0,
    }
    mocker.patch("services.quiz_service.get_session", return_value=session)
    mock_db = mocker.patch("services.quiz_service.db")

    result = save_answer("s1", "e1", "Apple")
    assert result["is_correct"] is True
    assert result["current_index"] == 1
    assert result["completed"] is True  # 1 question total
    mock_db.collection.return_value.document.return_value.update.assert_called_once()


def test_save_answer_already_answered(mocker):
    session = {
        "session_id": "s1",
        "questions": [{"entry_id": "e1", "word": "apple", "example": "..."}],
        "answers": [{"entry_id": "e1", "user_answer": "apple", "is_correct": True}],
        "current_index": 1,
    }
    mocker.patch("services.quiz_service.get_session", return_value=session)

    with pytest.raises(ValueError, match="already been answered"):
        save_answer("s1", "e1", "apple")


def test_complete_session(mocker):
    mock_db = mocker.patch("services.quiz_service.db")
    complete_session("s1")
    call_kwargs = mock_db.collection.return_value.document.return_value.update.call_args[0][0]
    assert call_kwargs["status"] == "completed"


def test_abandon_session(mocker):
    mock_db = mocker.patch("services.quiz_service.db")
    abandon_session("s1")
    call_kwargs = mock_db.collection.return_value.document.return_value.update.call_args[0][0]
    assert call_kwargs["status"] == "abandoned"
