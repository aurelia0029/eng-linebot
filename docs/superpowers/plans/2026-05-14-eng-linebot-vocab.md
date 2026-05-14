# eng-linebot 英文單字學習 LINE Bot — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a LINE Bot for English vocabulary learning with word input (Groq-powered), date-based library queries, interactive web quiz sessions, user stats, and weekly push reminders.

**Architecture:** Flask app serves both the LINE webhook (`/eng-linebot/callback`) and quiz web routes (`/eng-linebot/quiz/...`). A service layer (`vocab_service`, `quiz_service`, `reminder_service`, `date_parser`) handles business logic; thin handlers parse LINE messages and return response specs. Firebase Firestore stores vocab entries, user state, quiz sessions, and reminder settings. A VPS cron job (`0 * * * *`) sends hourly push reminders.

**Tech Stack:** Python 3.12, Flask, firebase-admin, line-bot-sdk v3, groq (llama-3.3-70b-versatile), python-dotenv, pytest, pytest-mock

---

## File Map

| File | Role |
|------|------|
| `app.py` | Flask app, LINE webhook handler, quiz web routes, message routing |
| `firebase_client.py` | Firebase `db` singleton |
| `passenger_wsgi.py` | Apache/Passenger entry point |
| `handlers/vocab_input.py` | Parse "新增單字" messages → call vocab_service |
| `handlers/vocab_query.py` | "查詢單字庫" multi-step flow |
| `handlers/vocab_review.py` | "複習單字" state machine |
| `handlers/user_stats.py` | "我的統計" |
| `handlers/reminder.py` | "設定提醒" state machine |
| `services/date_parser.py` | Date string parsing + validation, raises typed exceptions |
| `services/vocab_service.py` | Vocab CRUD, Groq generation, dedup via Firestore `in` query |
| `services/quiz_service.py` | Quiz session CRUD, grading, blanked_example generation |
| `services/reminder_service.py` | Reminder settings CRUD, LINE push |
| `templates/quiz.html` | Vanilla JS quiz web interface |
| `scripts/send_reminders.py` | Cron script: find due reminders → push LINE messages |
| `tests/test_date_parser.py` | Unit tests for date_parser |
| `tests/test_vocab_service.py` | Unit tests for vocab_service |
| `tests/test_quiz_service.py` | Unit tests for quiz_service |
| `tests/test_reminder_service.py` | Unit tests for reminder_service |
| `tests/test_handlers.py` | Unit tests for handlers |

---

### Handler Response Convention

All handlers return one of:
- `str` → plain text reply
- `{"type": "quick_reply", "text": str, "quick_replies": [{"label": str, "text": str}]}`
- `{"type": "flex_button", "alt_text": str, "body_text": str, "button_label": str, "url": str}`
- `{"type": "multi", "messages": [str | dict, ...]}`

`app.py`'s `build_line_messages(result)` converts these to LINE SDK objects.

---

## Task 1: Project Scaffold

**Files:**
- Create: `app.py`
- Create: `firebase_client.py`
- Create: `passenger_wsgi.py`
- Create: `handlers/__init__.py`
- Create: `services/__init__.py`
- Create: `requirements.txt`
- Create: `pyproject.toml`
- Create: `.env.example`
- Create: `.gitignore`

- [ ] **Step 1: Create project directories**

```bash
cd /Users/user/Developer/eng-linebot
mkdir -p handlers services scripts templates tests
touch handlers/__init__.py services/__init__.py tests/__init__.py
```

- [ ] **Step 2: Create `requirements.txt`**

```
flask>=3.1.0
firebase-admin>=7.4.0
line-bot-sdk>=3.23.0
groq>=0.9.0
python-dotenv>=1.2.0
gunicorn>=21.0.0
pytest>=8.0.0
pytest-mock>=3.12.0
```

- [ ] **Step 3: Create `pyproject.toml`**

```toml
[project]
name = "eng-linebot"
version = "0.1.0"
description = "英文單字學習 LINE Bot"
requires-python = ">=3.12,<3.14"
dependencies = [
    "flask>=3.1.0",
    "firebase-admin>=7.4.0",
    "line-bot-sdk>=3.23.0",
    "groq>=0.9.0",
    "python-dotenv>=1.2.0",
    "gunicorn>=21.0.0",
]
```

- [ ] **Step 4: Create `.env.example`**

```
LINE_CHANNEL_TOKEN=
LINE_CHANNEL_SECRET=
FIREBASE_CREDENTIALS_PATH=serviceAccountKey.json
GROQ_API_KEY=
BASE_URL=https://yourdomain.com/eng-linebot
```

- [ ] **Step 5: Create `.gitignore`**

```
.env
serviceAccountKey.json
__pycache__/
*.pyc
.pytest_cache/
*.egg-info/
dist/
```

- [ ] **Step 6: Create `firebase_client.py`**

```python
import os
import firebase_admin
from firebase_admin import credentials, firestore
from dotenv import load_dotenv

load_dotenv()

cred = credentials.Certificate(os.getenv('FIREBASE_CREDENTIALS_PATH'))
firebase_admin.initialize_app(cred)
db = firestore.client()
```

- [ ] **Step 7: Create `passenger_wsgi.py`**

```python
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault('FLASK_ENV', 'production')

from app import app as application
```

- [ ] **Step 8: Create `app.py` skeleton**

```python
import os
import logging
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
)
logger = logging.getLogger(__name__)

from flask import Flask, request, abort, jsonify, render_template
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    Configuration, ApiClient, MessagingApi,
    ReplyMessageRequest, PushMessageRequest,
    TextMessage, QuickReply, QuickReplyItem, MessageAction,
    FlexMessage, FlexBubble, FlexBox, FlexButton, FlexText,
    URIAction,
)
from linebot.v3.webhooks import MessageEvent, TextMessageContent
from firebase_client import db
from google.cloud import firestore as fs

app = Flask(__name__)
configuration = Configuration(access_token=os.getenv('LINE_CHANNEL_TOKEN'))
handler = WebhookHandler(os.getenv('LINE_CHANNEL_SECRET'))
BASE_URL = os.getenv('BASE_URL', '')


def build_line_messages(result) -> list:
    if isinstance(result, str):
        return [TextMessage(text=result)]
    t = result.get("type")
    if t == "quick_reply":
        items = [
            QuickReplyItem(action=MessageAction(label=qr["label"], text=qr["text"]))
            for qr in result["quick_replies"]
        ]
        return [TextMessage(text=result["text"], quick_reply=QuickReply(items=items))]
    if t == "flex_button":
        bubble = FlexBubble(
            body=FlexBox(
                layout="vertical",
                contents=[FlexText(text=result["body_text"], wrap=True)],
            ),
            footer=FlexBox(
                layout="vertical",
                contents=[
                    FlexButton(
                        action=URIAction(label=result["button_label"], uri=result["url"]),
                        style="primary",
                    )
                ],
            ),
        )
        return [FlexMessage(alt_text=result["alt_text"], contents=bubble)]
    if t == "multi":
        msgs = []
        for m in result["messages"]:
            msgs.extend(build_line_messages(m))
        return msgs
    return [TextMessage(text=str(result))]


def get_welcome_text() -> str:
    return (
        "👋 歡迎使用英文單字學習 Bot！\n\n"
        "📝 新增單字\n• 輸入「新增單字」開頭，每行一個單字\n\n"
        "📚 查詢單字庫\n• 輸入「查詢單字庫」，依日期查詢\n\n"
        "🎯 複習單字\n• 輸入「複習單字」，開始測驗\n\n"
        "📊 我的統計\n• 輸入「我的統計」，查看單字庫概況\n\n"
        "⏰ 設定提醒\n• 輸入「設定提醒」，設定每週複習提醒"
    )


def get_help_text() -> str:
    return (
        "📖 功能說明\n\n"
        "新增單字\napple\nephemeral\n\n"
        "查詢單字庫　→ 依日期查詢\n"
        "複習單字　　→ 開始測驗\n"
        "我的統計　　→ 查看單字庫\n"
        "設定提醒　　→ 設定每週提醒\n"
        "關閉提醒　　→ 停止推播"
    )


def create_user(user_id: str) -> None:
    db.collection('users').document(user_id).set(
        {'created_at': fs.SERVER_TIMESTAMP, 'flow_state': None, 'reminder': None}
    )


def set_flow_state(user_id: str, state: dict) -> None:
    db.collection('users').document(user_id).update({'flow_state': state})


def clear_flow_state(user_id: str) -> None:
    db.collection('users').document(user_id).update({'flow_state': None})


@app.route('/eng-linebot/callback', methods=['POST'])
def callback():
    signature = request.headers['X-Line-Signature']
    body = request.get_data(as_text=True)
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        abort(400)
    return 'OK'


@app.route('/')
def index():
    return 'OK'


if __name__ == '__main__':
    port = int(os.getenv('PORT', 5001))
    app.run(host='0.0.0.0', port=port, debug=True)
```

- [ ] **Step 9: Install dependencies and verify import**

```bash
pip install -r requirements.txt
python -c "from app import app; print('OK')"
```

Expected: `OK`

- [ ] **Step 10: Commit**

```bash
git init
git add .
git commit -m "feat: project scaffold — Flask app, Firebase client, boilerplate"
```

---

## Task 2: date_parser Service

**Files:**
- Create: `services/date_parser.py`
- Create: `tests/test_date_parser.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_date_parser.py
import pytest
from datetime import date
from services.date_parser import parse_date_input, FormatError, CrossYearError, InvalidDateError


REF = date(2026, 5, 14)


def test_single_date():
    start, end = parse_date_input("5/12", REF)
    assert start == date(2026, 5, 12)
    assert end == date(2026, 5, 12)


def test_date_range():
    start, end = parse_date_input("5/10-5/14", REF)
    assert start == date(2026, 5, 10)
    assert end == date(2026, 5, 14)


def test_cross_year_without_explicit_year():
    with pytest.raises(CrossYearError):
        parse_date_input("11/17-1/5", REF)


def test_cross_year_with_explicit_year():
    start, end = parse_date_input("2026/11/17-2027/1/3", REF)
    assert start == date(2026, 11, 17)
    assert end == date(2027, 1, 3)


def test_invalid_date_feb30():
    with pytest.raises(InvalidDateError):
        parse_date_input("2/30", REF)


def test_invalid_month():
    with pytest.raises(InvalidDateError):
        parse_date_input("13/5", REF)


def test_bad_format():
    with pytest.raises(FormatError):
        parse_date_input("hello", REF)


def test_bad_format_partial():
    with pytest.raises(FormatError):
        parse_date_input("5/", REF)


def test_explicit_full_year_single():
    start, end = parse_date_input("2026/3/1", REF)
    assert start == date(2026, 3, 1)
    assert end == date(2026, 3, 1)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_date_parser.py -v
```

Expected: `ModuleNotFoundError` or `ImportError`

- [ ] **Step 3: Implement `services/date_parser.py`**

```python
import re
from datetime import date


class DateParseError(Exception):
    pass

class CrossYearError(DateParseError):
    pass

class InvalidDateError(DateParseError):
    pass

class FormatError(DateParseError):
    pass


def _parse_single(m_str: str, d_str: str, y_str: str | None, ref_year: int) -> date:
    try:
        m = int(m_str)
        d = int(d_str)
        y = int(y_str) if y_str else ref_year
        return date(y, m, d)
    except ValueError:
        raise InvalidDateError(f"無效日期：{y_str+'/'+m_str+'/'+d_str if y_str else m_str+'/'+d_str}")


# Patterns:
# "5/12" or "2026/5/12"
_SINGLE_RE = re.compile(r'^(?:(\d{4})/)?(\d{1,2})/(\d{1,2})$')
# "5/10-5/14" or "2026/5/10-2027/1/3"
_RANGE_RE = re.compile(
    r'^(?:(\d{4})/)?(\d{1,2})/(\d{1,2})-(?:(\d{4})/)?(\d{1,2})/(\d{1,2})$'
)


def parse_date_input(text: str, reference_date: date) -> tuple[date, date]:
    """
    Parses user date input into (start_date, end_date).
    Raises CrossYearError, InvalidDateError, or FormatError.
    """
    text = text.strip()
    ref_year = reference_date.year

    m = _RANGE_RE.match(text)
    if m:
        y1, mo1, d1, y2, mo2, d2 = m.groups()
        start = _parse_single(mo1, d1, y1, ref_year)
        end = _parse_single(mo2, d2, y2, ref_year)
        # Cross-year detection: end month < start month and no explicit years given
        if y1 is None and y2 is None and end < start:
            raise CrossYearError(
                "偵測到跨年區段，請輸入完整年份，例如：2026/11/17-2027/1/5"
            )
        return start, end

    m = _SINGLE_RE.match(text)
    if m:
        y, mo, d = m.groups()
        dt = _parse_single(mo, d, y, ref_year)
        return dt, dt

    raise FormatError("格式不正確，請輸入例如：5/10-5/14 或 5/12")
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_date_parser.py -v
```

Expected: all 9 tests PASS

- [ ] **Step 5: Commit**

```bash
git add services/date_parser.py tests/test_date_parser.py
git commit -m "feat: date_parser service with range/cross-year/invalid date handling"
```

---

## Task 3: vocab_service — Dedup Check + Groq Generation

**Files:**
- Create: `services/vocab_service.py`
- Create: `tests/test_vocab_service.py` (partial)

- [ ] **Step 1: Write failing tests for dedup check and Groq generation**

```python
# tests/test_vocab_service.py
import pytest
from unittest.mock import patch, MagicMock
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
    mocker.patch("services.vocab_service.db") \
          .collection.return_value.document.return_value \
          .collection.return_value.where.return_value.get.return_value = mock_docs

    result = check_existing("user1", ["apple", "run"])
    assert "apple" in result
    assert result["apple"][0]["meaning"] == "蘋果"
    assert "run" not in result


def test_check_existing_empty(mocker):
    mocker.patch("services.vocab_service.db") \
          .collection.return_value.document.return_value \
          .collection.return_value.where.return_value.get.return_value = []

    result = check_existing("user1", ["apple"])
    assert result == {}


def test_generate_with_groq(mocker):
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices[0].message.content = '''
    [{"word": "apple", "meanings": [{"meaning": "蘋果", "pos": "N.", "example": "She ate an apple."}]}]
    '''
    mocker.patch("services.vocab_service.Groq", return_value=mock_client)

    result = generate_with_groq(["apple"])
    assert result[0]["word"] == "apple"
    assert result[0]["meanings"][0]["meaning"] == "蘋果"
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_vocab_service.py -v
```

Expected: `ImportError`

- [ ] **Step 3: Implement `services/vocab_service.py` (dedup + groq)**

```python
import os
import json
import logging
from datetime import date
from groq import Groq
from firebase_client import db
from google.cloud import firestore as fs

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

    # Strip markdown code fences if present
    if content.startswith("```"):
        content = content.split("```")[1]
        if content.startswith("json"):
            content = content[4:]
    content = content.strip()

    return json.loads(content)
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_vocab_service.py -v
```

Expected: all 3 tests PASS

- [ ] **Step 5: Commit**

```bash
git add services/vocab_service.py tests/test_vocab_service.py
git commit -m "feat: vocab_service — Firestore dedup check and Groq generation"
```

---

## Task 4: vocab_service — Save, Format, Query, Stats

**Files:**
- Modify: `services/vocab_service.py`
- Modify: `tests/test_vocab_service.py`

- [ ] **Step 1: Write failing tests**

```python
# append to tests/test_vocab_service.py
from services.vocab_service import (
    save_new_entries, format_vocab_reply,
    get_vocab_by_date_range, get_vocab_stats,
)
from datetime import date


def test_save_new_entries(mocker):
    mock_db = mocker.patch("services.vocab_service.db")
    mock_col = mock_db.collection.return_value.document.return_value.collection.return_value
    mock_col.add.return_value = (None, MagicMock(id="entry_abc"))

    word_data = [{"word": "apple", "meanings": [
        {"meaning": "蘋果", "pos": "N.", "example": "She ate an apple."}
    ]}]
    entries = save_new_entries("user1", word_data, "2026-05-14")

    assert len(entries) == 1
    assert entries[0]["word"] == "apple"
    assert entries[0]["is_new"] is True
    mock_col.add.assert_called_once()


def test_format_vocab_reply_new_and_existing():
    new_entries = [
        {"word": "apple", "meaning": "蘋果", "part_of_speech": "N.", "example": "She ate an apple.", "is_new": True},
    ]
    existing = {
        "ephemeral": [
            {"word": "ephemeral", "meaning": "短暫的", "part_of_speech": "Adj.", "example": "Beauty is ephemeral."}
        ]
    }
    reply = format_vocab_reply(new_entries, existing)
    assert "apple 蘋果 (N.) 🆕" in reply
    assert "ephemeral 短暫的 (Adj.)" in reply
    assert "🆕" not in reply.split("ephemeral")[1].split("\n")[0]


def test_get_vocab_by_date_range(mocker):
    mock_doc = MagicMock()
    mock_doc.to_dict.return_value = {
        "word": "apple", "meaning": "蘋果", "part_of_speech": "N.",
        "example": "...", "added_date": "2026-05-12",
    }
    mock_db = mocker.patch("services.vocab_service.db")
    (mock_db.collection.return_value.document.return_value
     .collection.return_value.where.return_value.where.return_value
     .get.return_value) = [mock_doc]

    result = get_vocab_by_date_range("user1", "2026-05-10", "2026-05-14")
    assert "2026-05-12" in result
    assert result["2026-05-12"][0]["word"] == "apple"


def test_get_vocab_stats(mocker):
    docs = []
    for d, count in [("2026-05-10", 3), ("2026-05-13", 2)]:
        for _ in range(count):
            m = MagicMock()
            m.to_dict.return_value = {"word": "w", "added_date": d}
            docs.append(m)

    mock_db = mocker.patch("services.vocab_service.db")
    mock_db.collection.return_value.document.return_value.collection.return_value.get.return_value = docs

    stats = get_vocab_stats("user1", reference_date=date(2026, 5, 14))
    assert stats["total"] == 5
    # 2026-05-13 is Wednesday; week is Sun 5/10 – Sat 5/16
    assert stats["this_week"] == 5
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_vocab_service.py::test_save_new_entries -v
```

Expected: `ImportError`

- [ ] **Step 3: Add functions to `services/vocab_service.py`**

```python
# append to services/vocab_service.py
from datetime import date, timedelta


def save_new_entries(user_id: str, word_data: list[dict], added_date: str) -> list[dict]:
    """
    Saves each meaning as a separate Firestore entry.
    Returns list of entry dicts with is_new=True.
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
    """Formats the reply message for vocab input."""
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
    """Returns {YYYY-MM-DD: [entry_dict, ...]} for the given date range."""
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
    """Returns total word count and this-week count (Sun–Sat)."""
    if reference_date is None:
        reference_date = date.today()
    docs = (
        db.collection('users').document(user_id).collection('vocab').get()
    )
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
        "week_start": week_start.strftime("%-m/%-d"),
        "week_end": week_end.strftime("%-m/%-d"),
    }
```

- [ ] **Step 4: Run all vocab_service tests**

```bash
pytest tests/test_vocab_service.py -v
```

Expected: all tests PASS

- [ ] **Step 5: Commit**

```bash
git add services/vocab_service.py tests/test_vocab_service.py
git commit -m "feat: vocab_service — save entries, format reply, date range query, stats"
```

---

## Task 5: vocab_input Handler + app.py Wiring

**Files:**
- Create: `handlers/vocab_input.py`
- Modify: `app.py`
- Modify: `tests/test_handlers.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_handlers.py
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
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_handlers.py::test_handle_vocab_input_with_new_and_existing -v
```

Expected: `ImportError`

- [ ] **Step 3: Create `handlers/vocab_input.py`**

```python
from datetime import date
from services.vocab_service import (
    check_existing, generate_with_groq,
    save_new_entries, format_vocab_reply,
)


def handle_vocab_input(user_id: str, text: str) -> str:
    lines = [l.strip() for l in text.strip().split('\n')]
    words = [l.lower() for l in lines[1:] if l]  # skip "新增單字" header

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
```

- [ ] **Step 4: Wire into `app.py`** — add handler import and routing inside `handle_text_message`:

```python
# In app.py, add after existing imports:
from handlers import vocab_input as vocab_input_handler

# Add the message event handler:
@handler.add(MessageEvent, message=TextMessageContent)
def handle_text_message(event):
    user_id = event.source.user_id
    text = event.message.text.strip()

    # Read user document
    user_doc = db.collection('users').document(user_id).get()
    is_new_user = not user_doc.exists
    user_data = user_doc.to_dict() if user_doc.exists else {}
    flow_state = user_data.get('flow_state')

    reply_messages = []

    if is_new_user:
        create_user(user_id)
        reply_messages.append(TextMessage(text=get_welcome_text()))

    # Flow state routing (populated in later tasks)

    # Command routing
    if not reply_messages or is_new_user:
        first_line = text.split('\n')[0].strip()
        if first_line == '新增單字':
            result = vocab_input_handler.handle_vocab_input(user_id, text)
            reply_messages.extend(build_line_messages(result))
        else:
            reply_messages.extend(build_line_messages(get_help_text()))

    with ApiClient(configuration) as api_client:
        MessagingApi(api_client).reply_message_with_http_info(
            ReplyMessageRequest(reply_token=event.reply_token, messages=reply_messages)
        )
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/test_handlers.py -v
```

Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add handlers/vocab_input.py app.py tests/test_handlers.py
git commit -m "feat: vocab_input handler and app.py wiring for 新增單字"
```

---

## Task 6: vocab_query Handler + app.py Routing

**Files:**
- Create: `handlers/vocab_query.py`
- Modify: `app.py`
- Modify: `tests/test_handlers.py`

- [ ] **Step 1: Write failing tests**

```python
# append to tests/test_handlers.py
from handlers.vocab_query import start_query_flow, handle_date_input, format_query_result
from datetime import date


def test_start_query_flow(mocker):
    mocker.patch("handlers.vocab_query.set_flow_state")
    result = start_query_flow("user1")
    assert isinstance(result, str)
    assert "日期" in result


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
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_handlers.py::test_start_query_flow -v
```

Expected: `ImportError`

- [ ] **Step 3: Create `handlers/vocab_query.py`**

```python
from datetime import date
from services.date_parser import parse_date_input, DateParseError, CrossYearError, InvalidDateError, FormatError
from services.vocab_service import get_vocab_by_date_range


def set_flow_state(user_id: str, state: dict) -> None:
    from firebase_client import db
    db.collection('users').document(user_id).update({'flow_state': state})


def clear_flow_state(user_id: str) -> None:
    from firebase_client import db
    db.collection('users').document(user_id).update({'flow_state': None})


def start_query_flow(user_id: str) -> str:
    set_flow_state(user_id, {'type': 'query', 'step': 'waiting_date'})
    return "請輸入日期，例如：\n5/10-5/14（區段）\n5/12（單天）"


def handle_date_input(user_id: str, text: str) -> str:
    try:
        start, end = parse_date_input(text, date.today())
    except CrossYearError as e:
        return str(e)
    except InvalidDateError:
        return "⚠️ 日期不存在，請重新輸入"
    except FormatError:
        return "⚠️ 格式不正確，請輸入例如：5/10-5/14 或 5/12"

    grouped = get_vocab_by_date_range(user_id, start.isoformat(), end.isoformat())
    clear_flow_state(user_id)

    if not grouped:
        label = start.strftime("%-m/%-d") if start == end else f"{start.strftime('%-m/%-d')} - {end.strftime('%-m/%-d')}"
        return f"📚 {label} 沒有記錄的單字"

    return format_query_result(grouped, start.isoformat(), end.isoformat())


def format_query_result(grouped: dict, date_start: str, date_end: str) -> str:
    start = date.fromisoformat(date_start)
    end = date.fromisoformat(date_end)
    label = start.strftime("%-m/%-d") if start == end else f"{start.strftime('%-m/%-d')} - {end.strftime('%-m/%-d')}"
    lines = [f"📚 單字庫 {label}"]

    for d in sorted(grouped.keys()):
        entries = grouped[d]
        dt = date.fromisoformat(d)
        lines.append(f"\n📅 {dt.strftime('%-m/%-d')}（{len(_unique_words(entries))} 個單字）")

        # Group entries by word to merge multiple meanings
        by_word: dict[str, list[dict]] = {}
        for e in entries:
            by_word.setdefault(e['word'], []).append(e)

        for word, word_entries in by_word.items():
            meanings = " / ".join(e['meaning'] for e in word_entries)
            poses = "/".join(e['part_of_speech'] for e in word_entries)
            lines.append(f"• {word}｜{meanings} ({poses})")

    return "\n".join(lines)


def _unique_words(entries: list[dict]) -> set:
    return {e['word'] for e in entries}
```

- [ ] **Step 4: Wire into `app.py`**

```python
# Add import
from handlers import vocab_query as vocab_query_handler

# In handle_text_message, expand the flow_state routing block and command block:
# (Replace the placeholder comment "# Flow state routing" with:)

    if flow_state:
        ftype = flow_state.get('type')
        fstep = flow_state.get('step')
        if ftype == 'query' and fstep == 'waiting_date':
            result = vocab_query_handler.handle_date_input(user_id, text)
            reply_messages.extend(build_line_messages(result))

# In the command routing block, add:
        elif text == '查詢單字庫':
            result = vocab_query_handler.start_query_flow(user_id)
            reply_messages.extend(build_line_messages(result))
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/test_handlers.py -v
```

Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add handlers/vocab_query.py app.py tests/test_handlers.py
git commit -m "feat: vocab_query handler with date parsing, grouping, and multi-meaning display"
```

---

## Task 7: quiz_service

**Files:**
- Create: `services/quiz_service.py`
- Create: `tests/test_quiz_service.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_quiz_service.py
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
    # If word not found, return sentence unchanged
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
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_quiz_service.py -v
```

Expected: `ImportError`

- [ ] **Step 3: Create `services/quiz_service.py`**

```python
import re
import uuid
import logging
from datetime import datetime, timezone
from google.cloud import firestore as fs
from firebase_client import db

logger = logging.getLogger(__name__)


def blank_word(word: str, sentence: str) -> str:
    """Replaces the word (or its inflections) in the sentence with _____."""
    pattern = re.compile(r'\b' + re.escape(word) + r'\w*', re.IGNORECASE)
    result, count = pattern.subn('_____', sentence, count=1)
    return result if count > 0 else sentence


def prepare_questions(entries: list[dict], mode: str) -> list[dict]:
    """Converts vocab entries to question dicts for a quiz session."""
    questions = []
    for e in entries:
        q = {
            "entry_id": e["entry_id"],
            "word": e["word"],
            "meaning": e["meaning"],
            "part_of_speech": e["part_of_speech"],
            "example": e["example"],
            "blanked_example": blank_word(e["word"], e["example"]) if mode == "fill_blank" else "",
        }
        questions.append(q)
    return questions


def grade_answer(correct_word: str, user_answer: str) -> dict:
    """Compares user answer to correct word (case-insensitive, stripped)."""
    is_correct = correct_word.strip().lower() == user_answer.strip().lower()
    return {"is_correct": is_correct, "correct_answer": correct_word}


def create_session(
    user_id: str, mode: str, date_start: str, date_end: str, questions: list[dict]
) -> str:
    """Creates a quiz session in Firestore, returns session_id."""
    session_id = str(uuid.uuid4())
    doc_ref = db.collection('quiz_sessions').document(session_id)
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
    return session_id


def get_session(session_id: str) -> dict | None:
    doc = db.collection('quiz_sessions').document(session_id).get()
    if not doc.exists:
        return None
    data = doc.to_dict()
    data['session_id'] = doc.id
    return data


def get_incomplete_session(user_id: str) -> dict | None:
    """Returns the most recent in_progress session for this user, or None."""
    docs = (
        db.collection('quiz_sessions')
        .where('user_id', '==', user_id)
        .where('status', '==', 'in_progress')
        .order_by('created_at', direction=fs.Query.DESCENDING)
        .limit(1)
        .get()
    )
    for doc in docs:
        data = doc.to_dict()
        data['session_id'] = doc.id
        return data
    return None


def save_answer(session_id: str, entry_id: str, user_answer: str) -> dict:
    """Grades the answer, appends to session.answers, increments current_index."""
    session = get_session(session_id)
    if session is None:
        raise ValueError(f"Session {session_id} not found")

    question = next((q for q in session['questions'] if q['entry_id'] == entry_id), None)
    if question is None:
        raise ValueError(f"Question {entry_id} not in session")

    graded = grade_answer(question['word'], user_answer)
    answer_record = {
        "entry_id": entry_id,
        "user_answer": user_answer,
        "is_correct": graded["is_correct"],
        "correct_answer": graded["correct_answer"],
    }

    new_index = session['current_index'] + 1
    is_completed = new_index >= len(session['questions'])

    db.collection('quiz_sessions').document(session_id).update({
        "answers": fs.ArrayUnion([answer_record]),
        "current_index": new_index,
        "status": "completed" if is_completed else "in_progress",
        "updated_at": fs.SERVER_TIMESTAMP,
    })

    return {**graded, "current_index": new_index, "completed": is_completed}


def complete_session(session_id: str) -> None:
    db.collection('quiz_sessions').document(session_id).update({
        "status": "completed", "updated_at": fs.SERVER_TIMESTAMP,
    })


def abandon_session(session_id: str) -> None:
    complete_session(session_id)
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_quiz_service.py -v
```

Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add services/quiz_service.py tests/test_quiz_service.py
git commit -m "feat: quiz_service — session CRUD, grading, blanked example generation"
```

---

## Task 8: vocab_review Handler + app.py Routing

**Files:**
- Create: `handlers/vocab_review.py`
- Modify: `app.py`
- Modify: `tests/test_handlers.py`

- [ ] **Step 1: Write failing tests**

```python
# append to tests/test_handlers.py
from handlers.vocab_review import (
    start_review_flow, handle_mode_selection,
    handle_date_input as review_handle_date,
    handle_session_choice,
)


def test_start_review_flow(mocker):
    mocker.patch("handlers.vocab_review.set_flow_state")
    result = start_review_flow("user1")
    assert result["type"] == "quick_reply"
    assert any(qr["label"] == "中翻英" for qr in result["quick_replies"])


def test_handle_mode_selection(mocker):
    mocker.patch("handlers.vocab_review.set_flow_state")
    result = handle_mode_selection("user1", "中翻英")
    assert isinstance(result, str)
    assert "日期" in result


def test_review_handle_date_no_incomplete_session(mocker):
    from datetime import date as d
    mocker.patch("handlers.vocab_review.parse_date_input",
                 return_value=(d(2026, 5, 10), d(2026, 5, 14)))
    mocker.patch("handlers.vocab_review.get_incomplete_session", return_value=None)
    mocker.patch("handlers.vocab_review.get_vocab_by_date_range", return_value={
        "2026-05-10": [{"entry_id": "e1", "word": "apple", "meaning": "蘋果",
                        "part_of_speech": "N.", "example": "She ate an apple."}]
    })
    mocker.patch("handlers.vocab_review.prepare_questions", return_value=[{
        "entry_id": "e1", "word": "apple", "meaning": "蘋果",
        "part_of_speech": "N.", "example": "...", "blanked_example": "",
    }])
    mocker.patch("handlers.vocab_review.create_session", return_value="sess-123")
    mocker.patch("handlers.vocab_review.clear_flow_state")

    flow_state = {"type": "review", "step": "waiting_date", "mode": "cn_to_en"}
    result = review_handle_date("user1", "5/10-5/14", flow_state)
    assert result["type"] == "flex_button"
    assert "sess-123" in result["url"]


def test_review_handle_date_has_incomplete_session(mocker):
    from datetime import date as d
    mocker.patch("handlers.vocab_review.parse_date_input",
                 return_value=(d(2026, 5, 10), d(2026, 5, 14)))
    mocker.patch("handlers.vocab_review.get_incomplete_session", return_value={
        "session_id": "old-sess", "mode": "cn_to_en",
        "date_start": "2026-05-10", "date_end": "2026-05-14",
        "current_index": 3, "questions": [{} for _ in range(10)],
    })
    mocker.patch("handlers.vocab_review.set_flow_state")

    flow_state = {"type": "review", "step": "waiting_date", "mode": "cn_to_en"}
    result = review_handle_date("user1", "5/10-5/14", flow_state)
    assert result["type"] == "quick_reply"
    assert any(qr["label"] == "繼續" for qr in result["quick_replies"])
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_handlers.py::test_start_review_flow -v
```

Expected: `ImportError`

- [ ] **Step 3: Create `handlers/vocab_review.py`**

```python
import os
from datetime import date
from services.date_parser import parse_date_input, CrossYearError, InvalidDateError, FormatError
from services.vocab_service import get_vocab_by_date_range
from services.quiz_service import (
    get_incomplete_session, prepare_questions, create_session,
    abandon_session,
)


def set_flow_state(user_id: str, state: dict) -> None:
    from firebase_client import db
    db.collection('users').document(user_id).update({'flow_state': state})


def clear_flow_state(user_id: str) -> None:
    from firebase_client import db
    db.collection('users').document(user_id).update({'flow_state': None})


def start_review_flow(user_id: str) -> dict:
    set_flow_state(user_id, {'type': 'review', 'step': 'choosing_mode'})
    return {
        "type": "quick_reply",
        "text": "請選擇複習模式：",
        "quick_replies": [
            {"label": "中翻英", "text": "中翻英"},
            {"label": "填空題", "text": "填空題"},
        ],
    }


def handle_mode_selection(user_id: str, mode_text: str) -> str:
    mode = "cn_to_en" if mode_text == "中翻英" else "fill_blank"
    set_flow_state(user_id, {'type': 'review', 'step': 'waiting_date', 'mode': mode})
    return "請輸入要複習的時間區段，例如：\n5/10-5/14（區段）\n5/12（單天）"


def handle_date_input(user_id: str, text: str, flow_state: dict) -> dict | str:
    try:
        start, end = parse_date_input(text, date.today())
    except CrossYearError as e:
        return str(e)
    except InvalidDateError:
        return "⚠️ 日期不存在，請重新輸入"
    except FormatError:
        return "⚠️ 格式不正確，請輸入例如：5/10-5/14 或 5/12"

    mode = flow_state.get('mode', 'cn_to_en')
    incomplete = get_incomplete_session(user_id)

    if incomplete:
        inc_mode = "中翻英" if incomplete['mode'] == 'cn_to_en' else "填空題"
        inc_start = _fmt_date(incomplete['date_start'])
        inc_end = _fmt_date(incomplete['date_end'])
        answered = incomplete['current_index']
        total = len(incomplete['questions'])
        set_flow_state(user_id, {
            'type': 'review', 'step': 'waiting_session_choice',
            'mode': mode,
            'pending_date_start': start.isoformat(),
            'pending_date_end': end.isoformat(),
            'incomplete_session_id': incomplete['session_id'],
        })
        return {
            "type": "quick_reply",
            "text": (
                f"發現上次未完成的挑戰！\n"
                f"（{inc_start}-{inc_end}，{inc_mode}，已答 {answered}/{total} 題）\n\n"
                "要繼續還是重新開始？"
            ),
            "quick_replies": [
                {"label": "繼續", "text": "繼續"},
                {"label": "重新開始", "text": "重新開始"},
            ],
        }

    return _build_session_and_reply(user_id, mode, start.isoformat(), end.isoformat())


def handle_session_choice(user_id: str, choice: str, flow_state: dict) -> dict | str:
    mode = flow_state.get('mode', 'cn_to_en')
    date_start = flow_state.get('pending_date_start')
    date_end = flow_state.get('pending_date_end')
    old_session_id = flow_state.get('incomplete_session_id')

    if choice == "繼續":
        clear_flow_state(user_id)
        base_url = os.getenv('BASE_URL', '')
        return {
            "type": "flex_button",
            "alt_text": "繼續上次複習",
            "body_text": "繼續上次未完成的挑戰！",
            "button_label": "🚀 繼續複習",
            "url": f"{base_url}/quiz/{old_session_id}",
        }

    # "重新開始"
    if old_session_id:
        abandon_session(old_session_id)
    return _build_session_and_reply(user_id, mode, date_start, date_end)


def _build_session_and_reply(user_id: str, mode: str, date_start: str, date_end: str) -> dict | str:
    grouped = get_vocab_by_date_range(user_id, date_start, date_end)
    all_entries = [e for entries in grouped.values() for e in entries]

    if not all_entries:
        clear_flow_state(user_id)
        return f"⚠️ {_fmt_date(date_start)}-{_fmt_date(date_end)} 沒有單字可以複習"

    questions = prepare_questions(all_entries, mode)
    session_id = create_session(user_id, mode, date_start, date_end, questions)
    clear_flow_state(user_id)

    base_url = os.getenv('BASE_URL', '')
    mode_label = "中翻英" if mode == "cn_to_en" else "填空題"
    return {
        "type": "flex_button",
        "alt_text": "開始複習單字",
        "body_text": f"題目已準備好，共 {len(questions)} 題！\n模式：{mode_label}",
        "button_label": "🚀 開始複習",
        "url": f"{base_url}/quiz/{session_id}",
    }


def _fmt_date(iso: str) -> str:
    from datetime import date as d
    dt = d.fromisoformat(iso)
    return dt.strftime("%-m/%-d")
```

- [ ] **Step 4: Wire into `app.py`**

```python
# Add import
from handlers import vocab_review as vocab_review_handler

# In handle_text_message, expand flow_state routing:
        elif ftype == 'review':
            if fstep == 'choosing_mode' and text in ['中翻英', '填空題']:
                result = vocab_review_handler.handle_mode_selection(user_id, text)
                reply_messages.extend(build_line_messages(result))
            elif fstep == 'waiting_date':
                result = vocab_review_handler.handle_date_input(user_id, text, flow_state)
                reply_messages.extend(build_line_messages(result))
            elif fstep == 'waiting_session_choice' and text in ['繼續', '重新開始']:
                result = vocab_review_handler.handle_session_choice(user_id, text, flow_state)
                reply_messages.extend(build_line_messages(result))
            else:
                clear_flow_state(user_id)
                reply_messages.extend(build_line_messages(get_help_text()))

# In command routing:
        elif text == '複習單字':
            result = vocab_review_handler.start_review_flow(user_id)
            reply_messages.extend(build_line_messages(result))
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/test_handlers.py -v
```

Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add handlers/vocab_review.py app.py tests/test_handlers.py
git commit -m "feat: vocab_review handler — mode selection, date input, session choice state machine"
```

---

## Task 9: Quiz Web Routes + quiz.html

**Files:**
- Modify: `app.py`
- Create: `templates/quiz.html`

- [ ] **Step 1: Add quiz routes to `app.py`**

```python
# Add these routes to app.py (after existing routes):
from flask import jsonify

@app.route('/eng-linebot/quiz/<session_id>')
def quiz_page(session_id):
    return render_template('quiz.html', session_id=session_id)


@app.route('/eng-linebot/quiz/<session_id>/data')
def quiz_data(session_id):
    from services.quiz_service import get_session
    session = get_session(session_id)
    if session is None:
        return jsonify({"error": "Session not found"}), 404
    return jsonify({
        "session_id": session_id,
        "mode": session["mode"],
        "status": session["status"],
        "current_index": session["current_index"],
        "total": len(session["questions"]),
        "questions": session["questions"],
        "answers": session["answers"],
    })


@app.route('/eng-linebot/quiz/<session_id>/answer', methods=['POST'])
def quiz_answer(session_id):
    from services.quiz_service import save_answer, get_session
    data = request.get_json()
    entry_id = data.get("entry_id")
    user_answer = data.get("user_answer", "").strip()

    session = get_session(session_id)
    if session is None:
        return jsonify({"error": "Session not found"}), 404
    if session["status"] == "completed":
        return jsonify({"error": "Session already completed"}), 400

    result = save_answer(session_id, entry_id, user_answer)
    return jsonify(result)
```

- [ ] **Step 2: Create `templates/quiz.html`**

```html
<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>英文單字複習</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, sans-serif; background: #f5f5f5;
         display: flex; justify-content: center; padding: 20px; }
  .card { background: #fff; border-radius: 16px; padding: 28px;
          max-width: 480px; width: 100%; box-shadow: 0 2px 12px rgba(0,0,0,.1); }
  h1 { font-size: 1.1rem; color: #555; margin-bottom: 4px; }
  .progress { font-size: .85rem; color: #999; margin-bottom: 20px; }
  .progress-bar { height: 6px; background: #eee; border-radius: 3px; margin-bottom: 20px; }
  .progress-bar-fill { height: 100%; background: #4CAF50; border-radius: 3px;
                       transition: width .3s; }
  .question-label { font-size: .85rem; color: #888; margin-bottom: 8px; }
  .question-text { font-size: 1.4rem; font-weight: 600; color: #222;
                   margin-bottom: 24px; line-height: 1.5; }
  input[type=text] { width: 100%; padding: 12px 16px; font-size: 1.1rem;
                     border: 2px solid #ddd; border-radius: 10px; outline: none;
                     transition: border-color .2s; }
  input[type=text]:focus { border-color: #4CAF50; }
  button { width: 100%; padding: 14px; margin-top: 12px; background: #4CAF50;
           color: #fff; border: none; border-radius: 10px; font-size: 1.05rem;
           cursor: pointer; transition: background .2s; }
  button:hover { background: #43a047; }
  button:disabled { background: #aaa; cursor: default; }
  .feedback { margin-top: 20px; padding: 16px; border-radius: 10px;
              font-size: 1rem; line-height: 1.6; display: none; }
  .feedback.correct { background: #e8f5e9; border-left: 4px solid #4CAF50; }
  .feedback.wrong { background: #fdecea; border-left: 4px solid #e53935; }
  .result-section { display: none; }
  .result-section h2 { font-size: 1.5rem; margin-bottom: 16px; }
  .result-item { padding: 10px 0; border-bottom: 1px solid #eee; font-size: .95rem; }
  .result-item .correct-mark { color: #4CAF50; font-weight: bold; }
  .result-item .wrong-mark { color: #e53935; font-weight: bold; }
</style>
</head>
<body>
<div class="card">
  <div id="quiz-section">
    <h1 id="mode-label"></h1>
    <div class="progress" id="progress-text"></div>
    <div class="progress-bar"><div class="progress-bar-fill" id="progress-fill"></div></div>
    <div class="question-label" id="question-label"></div>
    <div class="question-text" id="question-text"></div>
    <input type="text" id="answer-input" placeholder="輸入英文單字..." autocomplete="off"
           autocorrect="off" autocapitalize="off" spellcheck="false">
    <button id="submit-btn" onclick="submitAnswer()">送出</button>
    <div class="feedback" id="feedback"></div>
  </div>
  <div class="result-section" id="result-section">
    <h2 id="result-title"></h2>
    <div id="result-list"></div>
  </div>
</div>

<script>
const SESSION_ID = "{{ session_id }}";
let sessionData = null;
let currentIndex = 0;

async function loadSession() {
  const res = await fetch(`/eng-linebot/quiz/${SESSION_ID}/data`);
  sessionData = await res.json();
  if (sessionData.status === 'completed') {
    showResults(sessionData);
    return;
  }
  currentIndex = sessionData.current_index;
  document.getElementById('mode-label').textContent =
    sessionData.mode === 'cn_to_en' ? '中翻英模式' : '填空模式';
  renderQuestion();
}

function renderQuestion() {
  const q = sessionData.questions[currentIndex];
  const total = sessionData.total;
  document.getElementById('progress-text').textContent =
    `第 ${currentIndex + 1} / ${total} 題`;
  document.getElementById('progress-fill').style.width =
    `${(currentIndex / total) * 100}%`;

  if (sessionData.mode === 'cn_to_en') {
    document.getElementById('question-label').textContent = '請翻譯成英文';
    document.getElementById('question-text').textContent =
      `${q.meaning} (${q.part_of_speech})`;
  } else {
    document.getElementById('question-label').textContent = '請填入空格';
    document.getElementById('question-text').textContent = q.blanked_example || q.example;
  }

  const input = document.getElementById('answer-input');
  input.value = '';
  input.focus();
  document.getElementById('feedback').style.display = 'none';
  document.getElementById('submit-btn').disabled = false;
}

async function submitAnswer() {
  const input = document.getElementById('answer-input');
  const userAnswer = input.value.trim();
  if (!userAnswer) return;

  const q = sessionData.questions[currentIndex];
  document.getElementById('submit-btn').disabled = true;

  const res = await fetch(`/eng-linebot/quiz/${SESSION_ID}/answer`, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({entry_id: q.entry_id, user_answer: userAnswer}),
  });
  const result = await res.json();

  const fb = document.getElementById('feedback');
  fb.style.display = 'block';
  if (result.is_correct) {
    fb.className = 'feedback correct';
    fb.innerHTML = `✅ 正確！`;
  } else {
    fb.className = 'feedback wrong';
    fb.innerHTML = `❌ 你的答案：<strong>${userAnswer}</strong><br>正確答案：<strong>${result.correct_answer}</strong>`;
  }

  // Update local state
  sessionData.answers.push({
    entry_id: q.entry_id,
    user_answer: userAnswer,
    is_correct: result.is_correct,
    correct_answer: result.correct_answer,
  });
  currentIndex = result.current_index;

  if (result.completed) {
    setTimeout(() => showResults(sessionData), 1500);
  } else {
    setTimeout(() => { renderQuestion(); }, 1500);
  }
}

function showResults(data) {
  document.getElementById('quiz-section').style.display = 'none';
  const rs = document.getElementById('result-section');
  rs.style.display = 'block';

  const correct = data.answers.filter(a => a.is_correct).length;
  const total = data.answers.length;
  document.getElementById('result-title').textContent =
    `🎉 複習完成！得分：${correct} / ${total}`;

  const list = document.getElementById('result-list');
  data.answers.forEach((a, i) => {
    const div = document.createElement('div');
    div.className = 'result-item';
    if (a.is_correct) {
      div.innerHTML = `${i+1}. ${a.correct_answer} → ${a.user_answer} <span class="correct-mark">○</span>`;
    } else {
      div.innerHTML = `${i+1}. ${a.correct_answer} → ${a.user_answer} <span class="wrong-mark">✗</span>（正確：${a.correct_answer}）`;
    }
    list.appendChild(div);
  });
}

document.getElementById('answer-input').addEventListener('keydown', function(e) {
  if (e.key === 'Enter') submitAnswer();
});

loadSession();
</script>
</body>
</html>
```

- [ ] **Step 3: Manually test the quiz page**

Start a local Flask server:
```bash
python app.py
```

Create a test session in Python console:
```python
from services.quiz_service import create_session
sid = create_session("test_user", "cn_to_en", "2026-05-10", "2026-05-14", [
    {"entry_id": "e1", "word": "apple", "meaning": "蘋果",
     "part_of_speech": "N.", "example": "She ate an apple.", "blanked_example": ""},
    {"entry_id": "e2", "word": "run", "meaning": "跑步",
     "part_of_speech": "V.", "example": "She runs every day.", "blanked_example": ""},
])
print(sid)
```

Open `http://localhost:5001/eng-linebot/quiz/<sid>` and verify:
- Questions render correctly
- Submit answer shows ✅/❌ feedback for 1.5s
- Next question loads automatically
- Completion shows results page

- [ ] **Step 4: Commit**

```bash
git add app.py templates/quiz.html
git commit -m "feat: quiz web routes and interactive HTML quiz page"
```

---

## Task 10: user_stats Handler

**Files:**
- Create: `handlers/user_stats.py`
- Modify: `app.py`
- Modify: `tests/test_handlers.py`

- [ ] **Step 1: Write failing test**

```python
# append to tests/test_handlers.py
from handlers.user_stats import get_stats_message


def test_get_stats_message(mocker):
    mocker.patch("handlers.user_stats.get_vocab_stats", return_value={
        "total": 142, "this_week": 8,
        "week_start": "5/11", "week_end": "5/17",
    })
    result = get_stats_message("user1")
    assert "142" in result
    assert "8" in result
    assert "5/11" in result
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_handlers.py::test_get_stats_message -v
```

- [ ] **Step 3: Create `handlers/user_stats.py`**

```python
from services.vocab_service import get_vocab_stats


def get_stats_message(user_id: str) -> str:
    stats = get_vocab_stats(user_id)
    return (
        "📊 我的單字庫\n\n"
        f"📚 總單字數：{stats['total']} 個\n"
        f"🗓️ 本週新增（{stats['week_start']}-{stats['week_end']}）：{stats['this_week']} 個"
    )
```

- [ ] **Step 4: Wire into `app.py`**

```python
# Add import
from handlers import user_stats as user_stats_handler

# In command routing block:
        elif text == '我的統計':
            result = user_stats_handler.get_stats_message(user_id)
            reply_messages.extend(build_line_messages(result))
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/test_handlers.py -v
```

Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add handlers/user_stats.py app.py tests/test_handlers.py
git commit -m "feat: user_stats handler — total vocab count and weekly new words"
```

---

## Task 11: reminder_service

**Files:**
- Create: `services/reminder_service.py`
- Create: `tests/test_reminder_service.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_reminder_service.py
import pytest
from services.reminder_service import parse_reminder_input, ReminderFormatError


def test_parse_valid():
    day, time = parse_reminder_input("週五 21:00")
    assert day == "週五"
    assert time == "21:00"


def test_parse_all_days():
    for day in ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]:
        d, t = parse_reminder_input(f"{day} 09:00")
        assert d == day


def test_parse_non_integer_hour():
    with pytest.raises(ReminderFormatError):
        parse_reminder_input("週五 25:00")


def test_parse_non_zero_minutes():
    with pytest.raises(ReminderFormatError, match="整點"):
        parse_reminder_input("週五 21:30")


def test_parse_bad_format():
    with pytest.raises(ReminderFormatError):
        parse_reminder_input("Friday 21:00")


def test_parse_zero_padded_hour():
    day, time = parse_reminder_input("週三 09:00")
    assert time == "09:00"
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_reminder_service.py -v
```

- [ ] **Step 3: Create `services/reminder_service.py`**

```python
import os
import re
import logging
from google.cloud import firestore as fs
from firebase_client import db

logger = logging.getLogger(__name__)

VALID_DAYS = {"週一", "週二", "週三", "週四", "週五", "週六", "週日"}
_REMINDER_RE = re.compile(r'^(週[一二三四五六日])\s+(\d{1,2}):(\d{2})$')


class ReminderFormatError(Exception):
    pass


def parse_reminder_input(text: str) -> tuple[str, str]:
    """
    Parses "週五 21:00" → ("週五", "21:00").
    Raises ReminderFormatError on bad format or non-zero minutes.
    """
    m = _REMINDER_RE.match(text.strip())
    if not m:
        raise ReminderFormatError("格式不正確，請重新輸入，例如：週五 21:00")

    day, hour_str, minute_str = m.groups()
    hour = int(hour_str)
    minute = int(minute_str)

    if hour > 23:
        raise ReminderFormatError("格式不正確，請重新輸入，例如：週五 21:00")
    if minute != 0:
        raise ReminderFormatError("目前僅支援整點提醒，例如：週五 21:00")

    time_str = f"{hour:02d}:00"
    return day, time_str


def save_reminder(user_id: str, day_of_week: str, time: str) -> None:
    db.collection('users').document(user_id).update({
        'reminder': {'day_of_week': day_of_week, 'time': time, 'enabled': True}
    })


def disable_reminder(user_id: str) -> None:
    db.collection('users').document(user_id).update({'reminder.enabled': False})


def get_due_reminders(day_of_week: str, time: str) -> list[str]:
    """Returns list of user_ids with enabled reminders matching day_of_week and time."""
    docs = (
        db.collection('users')
        .where('reminder.enabled', '==', True)
        .where('reminder.day_of_week', '==', day_of_week)
        .where('reminder.time', '==', time)
        .get()
    )
    return [doc.id for doc in docs]


def send_push_message(user_id: str, message: str) -> None:
    from linebot.v3.messaging import (
        Configuration, ApiClient, MessagingApi,
        PushMessageRequest, TextMessage,
    )
    config = Configuration(access_token=os.getenv('LINE_CHANNEL_TOKEN'))
    with ApiClient(config) as client:
        MessagingApi(client).push_message(
            PushMessageRequest(to=user_id, messages=[TextMessage(text=message)])
        )
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_reminder_service.py -v
```

Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add services/reminder_service.py tests/test_reminder_service.py
git commit -m "feat: reminder_service — parse input, save/disable reminder, push message"
```

---

## Task 12: reminder Handler + app.py Routing

**Files:**
- Create: `handlers/reminder.py`
- Modify: `app.py`
- Modify: `tests/test_handlers.py`

- [ ] **Step 1: Write failing tests**

```python
# append to tests/test_handlers.py
from handlers.reminder import (
    start_reminder_flow, handle_time_input, handle_disable_reminder
)


def test_start_reminder_flow(mocker):
    mocker.patch("handlers.reminder.set_flow_state")
    result = start_reminder_flow("user1")
    assert result["type"] == "quick_reply"
    assert any(qr["label"] == "取消設定" for qr in result["quick_replies"])


def test_handle_time_input_valid(mocker):
    mocker.patch("handlers.reminder.parse_reminder_input", return_value=("週五", "21:00"))
    mocker.patch("handlers.reminder.save_reminder")
    mocker.patch("handlers.reminder.clear_flow_state")
    result = handle_time_input("user1", "週五 21:00")
    assert "週五" in result
    assert "21:00" in result


def test_handle_time_input_non_integer_minutes(mocker):
    from services.reminder_service import ReminderFormatError
    mocker.patch("handlers.reminder.parse_reminder_input",
                 side_effect=ReminderFormatError("目前僅支援整點提醒，例如：週五 21:00"))
    result = handle_time_input("user1", "週五 21:30")
    assert "整點" in result


def test_handle_disable_reminder(mocker):
    mocker.patch("handlers.reminder.disable_reminder_svc")
    result = handle_disable_reminder("user1")
    assert "關閉" in result
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_handlers.py::test_start_reminder_flow -v
```

- [ ] **Step 3: Create `handlers/reminder.py`**

```python
from services.reminder_service import (
    parse_reminder_input, save_reminder,
    disable_reminder as disable_reminder_svc,
    ReminderFormatError,
)


def set_flow_state(user_id: str, state: dict) -> None:
    from firebase_client import db
    db.collection('users').document(user_id).update({'flow_state': state})


def clear_flow_state(user_id: str) -> None:
    from firebase_client import db
    db.collection('users').document(user_id).update({'flow_state': None})


def start_reminder_flow(user_id: str) -> dict:
    set_flow_state(user_id, {'type': 'reminder', 'step': 'waiting_reminder_time'})
    return {
        "type": "quick_reply",
        "text": "請輸入提醒時間，格式：週五 21:00\n每週到時間我會提醒你複習單字！",
        "quick_replies": [{"label": "取消設定", "text": "取消設定"}],
    }


def handle_time_input(user_id: str, text: str) -> str:
    try:
        day, time = parse_reminder_input(text)
    except ReminderFormatError as e:
        return f"⚠️ {e}"

    save_reminder(user_id, day, time)
    clear_flow_state(user_id)
    return (
        f"✅ 提醒已設定！\n\n"
        f"每{day} {time} 我會提醒你複習單字 📖\n\n"
        "輸入「關閉提醒」可停止推播"
    )


def handle_cancel_setup(user_id: str) -> str:
    clear_flow_state(user_id)
    return "已取消提醒設定"


def handle_disable_reminder(user_id: str) -> str:
    disable_reminder_svc(user_id)
    return "🔕 提醒已關閉"
```

- [ ] **Step 4: Wire into `app.py`**

```python
# Add import
from handlers import reminder as reminder_handler

# In flow_state routing:
        elif ftype == 'reminder' and fstep == 'waiting_reminder_time':
            if text == '取消設定':
                result = reminder_handler.handle_cancel_setup(user_id)
            else:
                result = reminder_handler.handle_time_input(user_id, text)
            reply_messages.extend(build_line_messages(result))

# In command routing:
        elif text == '設定提醒':
            result = reminder_handler.start_reminder_flow(user_id)
            reply_messages.extend(build_line_messages(result))
        elif text == '關閉提醒':
            result = reminder_handler.handle_disable_reminder(user_id)
            reply_messages.extend(build_line_messages(result))
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/test_handlers.py -v
```

Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add handlers/reminder.py app.py tests/test_handlers.py
git commit -m "feat: reminder handler — setup flow, time validation, disable"
```

---

## Task 13: send_reminders.py Cron Script

**Files:**
- Create: `scripts/send_reminders.py`

- [ ] **Step 1: Create `scripts/send_reminders.py`**

```python
#!/usr/bin/env python3
"""
Cron job: runs every hour on the hour (0 * * * *)
Queries Firebase for users with a matching reminder and sends LINE push messages.

Crontab entry:
  0 * * * * /path/to/venv/bin/python /path/to/eng-linebot/scripts/send_reminders.py
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), '.env'))

import logging
from datetime import datetime

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

WEEKDAY_MAP = {0: "週一", 1: "週二", 2: "週三", 3: "週四",
               4: "週五", 5: "週六", 6: "週日"}

REMINDER_TEXT = (
    "📖 複習提醒\n\n"
    "今天有空的話，來複習一下單字吧！\n\n"
    "輸入「複習單字」開始測驗 ✨"
)


def main():
    now = datetime.now()
    day_of_week = WEEKDAY_MAP[now.weekday()]
    current_time = now.strftime("%H:00")

    logger.info(f"Checking reminders for {day_of_week} {current_time}")

    from services.reminder_service import get_due_reminders, send_push_message

    user_ids = get_due_reminders(day_of_week, current_time)
    logger.info(f"Found {len(user_ids)} users to notify")

    for user_id in user_ids:
        try:
            send_push_message(user_id, REMINDER_TEXT)
            logger.info(f"Sent reminder to {user_id}")
        except Exception as e:
            logger.error(f"Failed to send to {user_id}: {e}")


if __name__ == '__main__':
    main()
```

- [ ] **Step 2: Make executable and test dry-run**

```bash
chmod +x scripts/send_reminders.py
python scripts/send_reminders.py
```

Expected: log output like `Checking reminders for 週三 15:00` and `Found 0 users to notify` (no errors)

- [ ] **Step 3: Note crontab setup**

On the VPS, add via `crontab -e`:
```
0 * * * * /path/to/venv/bin/python /path/to/eng-linebot/scripts/send_reminders.py >> /var/log/eng-linebot-reminders.log 2>&1
```

- [ ] **Step 4: Commit**

```bash
git add scripts/send_reminders.py
git commit -m "feat: send_reminders cron script for hourly push notifications"
```

---

## Task 14: Complete app.py — Full Routing + Onboarding + Help Text

**Files:**
- Modify: `app.py`

- [ ] **Step 1: Replace `app.py` `handle_text_message` with the complete version**

```python
@handler.add(MessageEvent, message=TextMessageContent)
def handle_text_message(event):
    user_id = event.source.user_id
    text = event.message.text.strip()

    user_doc = db.collection('users').document(user_id).get()
    is_new_user = not user_doc.exists
    user_data = user_doc.to_dict() if user_doc.exists else {}
    flow_state = user_data.get('flow_state')

    reply_messages = []

    if is_new_user:
        create_user(user_id)
        reply_messages.append(TextMessage(text=get_welcome_text()))

    # ── Flow state routing ─────────────────────────────────────
    if flow_state and not is_new_user:
        ftype = flow_state.get('type')
        fstep = flow_state.get('step')

        if ftype == 'query' and fstep == 'waiting_date':
            result = vocab_query_handler.handle_date_input(user_id, text)
            reply_messages.extend(build_line_messages(result))

        elif ftype == 'review':
            if fstep == 'choosing_mode' and text in ['中翻英', '填空題']:
                result = vocab_review_handler.handle_mode_selection(user_id, text)
                reply_messages.extend(build_line_messages(result))
            elif fstep == 'waiting_date':
                result = vocab_review_handler.handle_date_input(user_id, text, flow_state)
                reply_messages.extend(build_line_messages(result))
            elif fstep == 'waiting_session_choice' and text in ['繼續', '重新開始']:
                result = vocab_review_handler.handle_session_choice(user_id, text, flow_state)
                reply_messages.extend(build_line_messages(result))
            else:
                clear_flow_state(user_id)

        elif ftype == 'reminder' and fstep == 'waiting_reminder_time':
            if text == '取消設定':
                result = reminder_handler.handle_cancel_setup(user_id)
            else:
                result = reminder_handler.handle_time_input(user_id, text)
            reply_messages.extend(build_line_messages(result))

    # ── Command routing ────────────────────────────────────────
    if not reply_messages or is_new_user:
        first_line = text.split('\n')[0].strip()

        if first_line == '新增單字':
            result = vocab_input_handler.handle_vocab_input(user_id, text)
            reply_messages.extend(build_line_messages(result))
        elif text == '查詢單字庫':
            result = vocab_query_handler.start_query_flow(user_id)
            reply_messages.extend(build_line_messages(result))
        elif text == '複習單字':
            result = vocab_review_handler.start_review_flow(user_id)
            reply_messages.extend(build_line_messages(result))
        elif text == '我的統計':
            result = user_stats_handler.get_stats_message(user_id)
            reply_messages.extend(build_line_messages(result))
        elif text == '設定提醒':
            result = reminder_handler.start_reminder_flow(user_id)
            reply_messages.extend(build_line_messages(result))
        elif text == '關閉提醒':
            result = reminder_handler.handle_disable_reminder(user_id)
            reply_messages.extend(build_line_messages(result))
        elif not is_new_user:
            reply_messages.extend(build_line_messages(get_help_text()))

    with ApiClient(configuration) as api_client:
        MessagingApi(api_client).reply_message_with_http_info(
            ReplyMessageRequest(
                reply_token=event.reply_token,
                messages=reply_messages[:5],  # LINE limit: max 5 messages per reply
            )
        )
```

- [ ] **Step 2: Run the full test suite**

```bash
pytest tests/ -v
```

Expected: all tests PASS

- [ ] **Step 3: Verify imports at top of `app.py` include all handlers**

```python
from handlers import vocab_input as vocab_input_handler
from handlers import vocab_query as vocab_query_handler
from handlers import vocab_review as vocab_review_handler
from handlers import user_stats as user_stats_handler
from handlers import reminder as reminder_handler
```

- [ ] **Step 4: Commit**

```bash
git add app.py
git commit -m "feat: complete app.py routing — all commands, flow states, onboarding, help text"
```

---

## Self-Review

**Spec coverage check:**
- ✅ 功能一 輸入單字 → Tasks 3, 4, 5
- ✅ 功能二 查詢單字庫 → Tasks 2, 4, 6
- ✅ 功能三 複習單字 (LINE flow) → Tasks 7, 8
- ✅ 功能三 Quiz 網頁 → Task 9
- ✅ 功能四 使用者統計 → Task 10
- ✅ 功能五 複習提醒設定 → Tasks 11, 12
- ✅ 推播 cron → Task 13
- ✅ 首次互動 onboarding → Task 14 (`is_new_user` branch)
- ✅ 跨年日期提示 → Task 2 (`CrossYearError`)
- ✅ Firestore in query dedup → Task 3
- ✅ Multiple meanings → Tasks 4 (save), 6 (format_query_result groups by word)
- ✅ 斷點續答 (incomplete session) → Tasks 7, 8
- ✅ 整點提醒 validation → Task 11

**Placeholder scan:** No TBD/TODO found. All code blocks are complete.

**Type consistency:**
- `check_existing` returns `dict[str, list[dict]]` — used consistently in `vocab_input.py`
- `get_vocab_by_date_range` returns `dict[str, list[dict]]` — used consistently in `vocab_query.py` and `vocab_review.py`
- `create_session` returns `str` (session_id) — used consistently in `vocab_review.py`
- `parse_date_input` raises `CrossYearError | InvalidDateError | FormatError` — all caught in both `vocab_query.py` and `vocab_review.py`
- Handler response convention (`str | dict`) used consistently throughout `app.py`'s `build_line_messages`
