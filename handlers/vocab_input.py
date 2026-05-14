from datetime import date
from services.vocab_service import (
    check_existing, generate_with_groq,
    save_new_entries, format_vocab_reply,
)


def handle_vocab_input(user_id: str, text: str) -> str:
    lines = [line.strip() for line in text.strip().split('\n')]
    words = [line.lower() for line in lines[1:] if line]  # skip "新增單字" header

    if not words:
        return "⚠️ 請輸入至少一個單字，每行一個，例如：\n新增單字\napple\nephemeral"

    existing = check_existing(user_id, words)
    new_words = [w for w in words if w not in existing]

    new_entries = []
    if new_words:
        groq_data = generate_with_groq(new_words)
        today = date.today().isoformat()
        new_entries = save_new_entries(user_id, groq_data, today)

    return format_vocab_reply(new_entries, existing)
