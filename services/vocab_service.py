import os
import json
import logging
import re
from groq import Groq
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
