from unittest.mock import patch, MagicMock
from handlers.vocab_input import handle_vocab_input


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
    assert "單字" in result
