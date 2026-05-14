import pytest
from unittest.mock import MagicMock
from services.vocab_service import check_existing, generate_with_groq


def make_mock_entry(word, meaning, pos, example):
    doc = MagicMock()
    doc.id = f"{word}_1"
    doc.to_dict.return_value = {
        "word": word, "meaning": meaning,
        "part_of_speech": pos, "example": example,
        "added_date": "2026-05-10",
    }
    return doc


def test_check_existing_found(mocker):
    mock_docs = [make_mock_entry("apple", "蘋果", "N.", "She ate an apple.")]
    mock_db = mocker.patch("services.vocab_service.db")
    (mock_db.collection.return_value
     .document.return_value
     .collection.return_value
     .where.return_value
     .get.return_value) = mock_docs

    result = check_existing("user1", ["apple", "run"])
    assert "apple" in result
    assert result["apple"][0]["meaning"] == "蘋果"
    assert result["apple"][0]["entry_id"] == "apple_1"
    assert "run" not in result


def test_check_existing_empty(mocker):
    mock_db = mocker.patch("services.vocab_service.db")
    (mock_db.collection.return_value
     .document.return_value
     .collection.return_value
     .where.return_value
     .get.return_value) = []

    result = check_existing("user1", ["apple"])
    assert result == {}


def test_check_existing_chunks_at_30_boundary(mocker):
    mock_db = mocker.patch("services.vocab_service.db")
    mock_where = (mock_db.collection.return_value
                  .document.return_value
                  .collection.return_value
                  .where)
    mock_where.return_value.get.return_value = []

    words = [f"word{i}" for i in range(31)]
    check_existing("user1", words)

    assert mock_where.call_count == 2


def test_generate_with_groq(mocker):
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices[0].message.content = (
        '[{"word": "apple", "meanings": [{"meaning": "蘋果", "pos": "N.", "example": "She ate an apple."}]}]'
    )
    mocker.patch("services.vocab_service.Groq", return_value=mock_client)

    result = generate_with_groq(["apple"])
    assert result[0]["word"] == "apple"
    assert result[0]["meanings"][0]["meaning"] == "蘋果"
    assert result[0]["meanings"][0]["pos"] == "N."
