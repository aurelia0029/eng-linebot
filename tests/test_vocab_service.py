import pytest
from unittest.mock import MagicMock
from services.vocab_service import check_existing, generate_with_groq
from services.vocab_service import (
    save_new_entries, format_vocab_reply,
    get_vocab_by_date_range, get_vocab_stats,
)
from datetime import date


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


def test_save_new_entries(mocker):
    mock_db = mocker.patch("services.vocab_service.db")
    mock_ref = MagicMock()
    mock_ref.id = "entry_abc"
    mock_db.collection.return_value.document.return_value.collection.return_value.add.return_value = (None, mock_ref)

    word_data = [{"word": "Apple", "meanings": [
        {"meaning": "蘋果", "pos": "N.", "example": "She ate an apple."}
    ]}]
    entries = save_new_entries("user1", word_data, "2026-05-14")

    assert len(entries) == 1
    assert entries[0]["word"] == "apple"   # lowercased
    assert entries[0]["is_new"] is True
    assert entries[0]["entry_id"] == "entry_abc"
    assert entries[0]["meaning"] == "蘋果"
    mock_db.collection.return_value.document.return_value.collection.return_value.add.assert_called_once()


def test_save_new_entries_multiple_meanings(mocker):
    mock_db = mocker.patch("services.vocab_service.db")
    mock_ref = MagicMock()
    mock_ref.id = "entry_x"
    mock_db.collection.return_value.document.return_value.collection.return_value.add.return_value = (None, mock_ref)

    word_data = [{"word": "run", "meanings": [
        {"meaning": "跑步", "pos": "V.", "example": "She runs."},
        {"meaning": "經營", "pos": "V.", "example": "He runs a café."},
    ]}]
    entries = save_new_entries("user1", word_data, "2026-05-14")
    assert len(entries) == 2
    assert entries[0]["meaning"] == "跑步"
    assert entries[1]["meaning"] == "經營"


def test_format_vocab_reply_new_and_existing():
    new_entries = [
        {"word": "apple", "meaning": "蘋果", "part_of_speech": "N.",
         "example": "She ate an apple.", "is_new": True},
    ]
    existing = {
        "ephemeral": [
            {"word": "ephemeral", "meaning": "短暫的", "part_of_speech": "Adj.",
             "example": "Beauty is ephemeral."}
        ]
    }
    reply = format_vocab_reply(new_entries, existing)
    assert "✅ 已存入單字庫" in reply
    assert "apple 蘋果 (N.) 🆕" in reply
    assert "📝 She ate an apple." in reply
    assert "ephemeral 短暫的 (Adj.)" in reply
    assert "🆕" not in reply.split("ephemeral")[1].split("\n")[0]


def test_format_vocab_reply_no_badge_on_existing():
    new_entries = []
    existing = {
        "run": [{"word": "run", "meaning": "跑步", "part_of_speech": "V.", "example": "She runs."}]
    }
    reply = format_vocab_reply(new_entries, existing)
    assert "🆕" not in reply


def test_get_vocab_by_date_range(mocker):
    mock_doc = MagicMock()
    mock_doc.id = "e1"
    mock_doc.to_dict.return_value = {
        "word": "apple", "meaning": "蘋果", "part_of_speech": "N.",
        "example": "...", "added_date": "2026-05-12",
    }
    mock_db = mocker.patch("services.vocab_service.db")
    (mock_db.collection.return_value
     .document.return_value
     .collection.return_value
     .where.return_value
     .where.return_value
     .get.return_value) = [mock_doc]

    result = get_vocab_by_date_range("user1", "2026-05-10", "2026-05-14")
    assert "2026-05-12" in result
    assert result["2026-05-12"][0]["word"] == "apple"
    assert result["2026-05-12"][0]["entry_id"] == "e1"


def test_get_vocab_stats(mocker):
    docs = []
    for added_date, count in [("2026-05-10", 3), ("2026-05-13", 2)]:
        for _ in range(count):
            m = MagicMock()
            m.to_dict.return_value = {"word": "w", "added_date": added_date}
            docs.append(m)

    mock_db = mocker.patch("services.vocab_service.db")
    mock_db.collection.return_value.document.return_value.collection.return_value.get.return_value = docs

    # Reference date: 2026-05-14 (Thursday, weekday=3)
    # Week Sun=5/10 to Sat=5/16 — both dates fall in this week
    stats = get_vocab_stats("user1", reference_date=date(2026, 5, 14))
    assert stats["total"] == 5
    assert stats["this_week"] == 5
    assert stats["week_start"] == "5/10"
    assert stats["week_end"] == "5/16"


def test_get_vocab_stats_week_boundary(mocker):
    docs = []
    # 2026-05-09 is Saturday (previous week), 2026-05-10 is Sunday (this week)
    for added_date in ["2026-05-09", "2026-05-10"]:
        m = MagicMock()
        m.to_dict.return_value = {"word": "w", "added_date": added_date}
        docs.append(m)

    mock_db = mocker.patch("services.vocab_service.db")
    mock_db.collection.return_value.document.return_value.collection.return_value.get.return_value = docs

    stats = get_vocab_stats("user1", reference_date=date(2026, 5, 14))
    assert stats["total"] == 2
    assert stats["this_week"] == 1   # only 5/10 is in this week
