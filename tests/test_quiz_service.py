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
