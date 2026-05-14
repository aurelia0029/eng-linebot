import os
import json
import logging
import re
from datetime import date, timedelta
from groq import Groq
from google.cloud import firestore as fs
from firebase_client import db

logger = logging.getLogger(__name__)

GROQ_MODEL = "llama-3.3-70b-versatile"


def check_existing(user_id: str, words: list[str]) -> dict[str, list[dict]]:
    """
    Returns {word: [entry_dict, ...]} for words already in the user's vocab.
    Splits into chunks of 30 for Firestore 'in' query limit.
    """
    result: dict[str, list[dict]] = {}
    lower_words = [w.lower() for w in words]

    for i in range(0, len(lower_words), 30):
        chunk = lower_words[i:i + 30]
        docs = (
            db.collection('users').document(user_id)
            .collection('vocab')
            .where('word', 'in', chunk)
            .get()
        )
        for doc in docs:
            data = doc.to_dict()
            data['entry_id'] = doc.id
            w = data['word']
            result.setdefault(w, []).append(data)

    return result


def generate_with_groq(words: list[str]) -> list[dict]:
    """
    Calls Groq to generate meanings and example sentences for the given words.
    Returns list of {"word": str, "meanings": [{"meaning": str, "pos": str, "example": str}]}.
    """
    words_list = ', '.join(words)
    prompt = (
        "You are a vocabulary assistant. For each English word provided, generate all distinct meanings.\n"
        "For each meaning provide: Chinese translation, part of speech (N./V./Adj./Adv./Prep./Conj./Phr.), "
        "and one natural English example sentence that uses the word.\n\n"
        "Return ONLY a valid JSON array in this exact format:\n"
        '[{"word": "run", "meanings": ['
        '{"meaning": "跑步", "pos": "V.", "example": "She runs five km every morning."},'
        '{"meaning": "經營", "pos": "V.", "example": "He runs a small café."}'
        "]}]\n\n"
        f"Words to process: {words_list}"
    )

    client = Groq(api_key=os.getenv('GROQ_API_KEY'))
    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
    )
    content = response.choices[0].message.content.strip()

    # Strip markdown code fences (handles leading prose + opening/closing fences)
    fence_match = re.search(r"```(?:json)?\s*\n([\s\S]*?)```", content)
    if fence_match:
        content = fence_match.group(1).strip()
    else:
        content = content.strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        logger.error("Groq returned invalid JSON: %s\nRaw content: %r", e, content)
        raise ValueError(f"Groq returned unparseable JSON: {e}") from e


def save_new_entries(user_id: str, word_data: list[dict], added_date: str) -> list[dict]:
    """
    Saves each meaning as a separate Firestore entry.
    Returns list of entry dicts with is_new=True.
    word_data format: [{"word": str, "meanings": [{"meaning": str, "pos": str, "example": str}]}]
    """
    saved = []
    col = db.collection('users').document(user_id).collection('vocab')
    for item in word_data:
        for m in item['meanings']:
            doc_data = {
                'word': item['word'].lower(),
                'meaning': m['meaning'],
                'part_of_speech': m['pos'],
                'example': m['example'],
                'added_date': added_date,
                'created_at': fs.SERVER_TIMESTAMP,
            }
            _, ref = col.add(doc_data)
            entry = dict(doc_data)
            entry['entry_id'] = ref.id
            entry['is_new'] = True
            saved.append(entry)
    return saved


def format_vocab_reply(new_entries: list[dict], existing: dict[str, list[dict]]) -> str:
    """
    Formats the reply message for vocab input.
    new_entries: entries just saved (have is_new=True)
    existing: {word: [entry_dict, ...]} for words already in DB
    Reply format:
      ✅ 已存入單字庫

      apple 蘋果 (N.) 🆕
      📝 She ate an apple for breakfast.

      ephemeral 短暫的 (Adj.)
      📝 The beauty of cherry blossoms is ephemeral.
    Only new entries get 🆕. Existing entries have no badge.
    """
    lines = ["✅ 已存入單字庫"]
    for entry in new_entries:
        badge = " 🆕" if entry.get("is_new") else ""
        lines.append("")
        lines.append(f"{entry['word']} {entry['meaning']} ({entry['part_of_speech']}){badge}")
        lines.append(f"📝 {entry['example']}")
    for word, entries in existing.items():
        for entry in entries:
            lines.append("")
            lines.append(f"{entry['word']} {entry['meaning']} ({entry['part_of_speech']})")
            lines.append(f"📝 {entry['example']}")
    return "\n".join(lines)


def get_vocab_by_date_range(
    user_id: str, date_start: str, date_end: str
) -> dict[str, list[dict]]:
    """
    Returns {YYYY-MM-DD: [entry_dict, ...]} for the given date range.
    Queries Firestore: added_date >= date_start AND added_date <= date_end
    """
    docs = (
        db.collection('users').document(user_id).collection('vocab')
        .where('added_date', '>=', date_start)
        .where('added_date', '<=', date_end)
        .get()
    )
    grouped: dict[str, list[dict]] = {}
    for doc in docs:
        data = doc.to_dict()
        data['entry_id'] = doc.id
        grouped.setdefault(data['added_date'], []).append(data)
    return grouped


def get_vocab_stats(user_id: str, reference_date: date | None = None) -> dict:
    """
    Returns {total: int, this_week: int, week_start: str, week_end: str}.
    Week is Sunday to Saturday containing reference_date.
    week_start/week_end are formatted as "%-m/%-d" (e.g. "5/11").
    """
    if reference_date is None:
        reference_date = date.today()
    docs = db.collection('users').document(user_id).collection('vocab').get()
    all_entries = [doc.to_dict() for doc in docs]
    total = len(all_entries)

    # Week: Sunday to Saturday containing reference_date
    weekday = reference_date.weekday()  # Mon=0, Sun=6
    days_since_sunday = (weekday + 1) % 7
    week_start = reference_date - timedelta(days=days_since_sunday)
    week_end = week_start + timedelta(days=6)

    this_week = sum(
        1 for e in all_entries
        if week_start.isoformat() <= e.get('added_date', '') <= week_end.isoformat()
    )
    return {
        "total": total,
        "this_week": this_week,
        "week_start": f"{week_start.month}/{week_start.day}",
        "week_end": f"{week_end.month}/{week_end.day}",
    }
