import re
import logging
from google.cloud import firestore as fs
from firebase_client import db

logger = logging.getLogger(__name__)

_COLLECTION = "quiz_sessions"


def blank_word(word: str, sentence: str) -> str:
    """Replace the first occurrence of word (with optional inflections) with _____."""
    pattern = re.compile(r'\b' + re.escape(word) + r'\w*', re.IGNORECASE)
    result, count = pattern.subn("_____", sentence, count=1)
    if count == 0:
        return sentence
    return result


def prepare_questions(entries: list[dict], mode: str) -> list[dict]:
    """Build question dicts from vocab entries for the given quiz mode."""
    questions = []
    for entry in entries:
        word = entry["word"]
        example = entry.get("example", "")
        if mode == "fill_blank":
            blanked = blank_word(word, example)
        else:
            blanked = ""
        questions.append({
            "entry_id": entry["entry_id"],
            "word": word,
            "meaning": entry.get("meaning", ""),
            "part_of_speech": entry.get("part_of_speech", ""),
            "example": example,
            "blanked_example": blanked,
        })
    return questions


def grade_answer(correct_word: str, user_answer: str) -> dict:
    """Compare user_answer to correct_word case-insensitively."""
    is_correct = correct_word.strip().lower() == user_answer.strip().lower()
    return {"is_correct": is_correct, "correct_answer": correct_word}


def create_session(
    user_id: str,
    mode: str,
    date_start: str,
    date_end: str,
    questions: list[dict],
) -> str:
    """Create a quiz session document and return its Firestore document ID."""
    doc_ref = db.collection(_COLLECTION).document()
    doc_ref.set({
        "user_id": user_id,
        "mode": mode,
        "date_start": date_start,
        "date_end": date_end,
        "questions": questions,
        "answers": [],
        "current_index": 0,
        "status": "in_progress",
        "created_at": fs.SERVER_TIMESTAMP,
        "updated_at": fs.SERVER_TIMESTAMP,
    })
    return doc_ref.id


def get_session(session_id: str) -> dict | None:
    """Fetch a quiz session by ID. Returns None if not found."""
    doc = db.collection(_COLLECTION).document(session_id).get()
    if not doc.exists:
        return None
    data = doc.to_dict()
    data["session_id"] = session_id
    return data


def get_incomplete_session(user_id: str) -> dict | None:
    """Return the most recent in-progress session for user_id, or None."""
    docs = (
        db.collection(_COLLECTION)
        .where("user_id", "==", user_id)
        .where("status", "==", "in_progress")
        .order_by("created_at", direction=fs.Query.DESCENDING)
        .limit(1)
        .get()
    )
    results = list(docs)
    if not results:
        return None
    doc = results[0]
    data = doc.to_dict()
    data["session_id"] = doc.id
    return data


def save_answer(session_id: str, entry_id: str, user_answer: str) -> dict:
    """
    Record user answer for a question in the session.
    Returns grading result plus updated index and completion status.
    """
    session = get_session(session_id)
    if session is None:
        raise ValueError(f"Session {session_id!r} not found")

    questions = session.get("questions", [])
    question = next((q for q in questions if q["entry_id"] == entry_id), None)
    if question is None:
        raise ValueError(f"Question with entry_id {entry_id!r} not found in session")

    graded = grade_answer(question["word"], user_answer)

    current_index = session.get("current_index", 0)
    new_index = current_index + 1
    is_completed = new_index >= len(questions)
    new_status = "completed" if is_completed else "in_progress"

    existing_answers = session.get("answers", [])
    if any(a["entry_id"] == entry_id for a in existing_answers):
        raise ValueError(f"entry_id {entry_id!r} has already been answered in this session")

    answer_record = {
        "entry_id": entry_id,
        "user_answer": user_answer,
        "is_correct": graded["is_correct"],
        "correct_answer": graded["correct_answer"],
    }

    db.collection(_COLLECTION).document(session_id).update({
        "answers": fs.ArrayUnion([answer_record]),
        "current_index": new_index,
        "status": new_status,
        "updated_at": fs.SERVER_TIMESTAMP,
    })

    return {**graded, "current_index": new_index, "completed": is_completed}


def complete_session(session_id: str) -> None:
    """Mark a session as completed."""
    db.collection(_COLLECTION).document(session_id).update({
        "status": "completed",
        "updated_at": fs.SERVER_TIMESTAMP,
    })


def abandon_session(session_id: str) -> None:
    """Mark a session as abandoned (distinct from legitimately completed)."""
    db.collection(_COLLECTION).document(session_id).update({
        "status": "abandoned",
        "updated_at": fs.SERVER_TIMESTAMP,
    })
