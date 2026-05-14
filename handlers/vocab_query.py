from datetime import date

from services.date_parser import parse_date_input, CrossYearError, InvalidDateError, FormatError
from services.vocab_service import get_vocab_by_date_range


def set_flow_state(user_id: str, state: dict) -> None:
    from firebase_client import db
    db.collection('users').document(user_id).update({'flow_state': state})


def clear_flow_state(user_id: str) -> None:
    from firebase_client import db
    db.collection('users').document(user_id).update({'flow_state': None})


def start_query_flow(user_id: str) -> str:
    set_flow_state(user_id, {'type': 'query', 'step': 'waiting_date'})
    return (
        "📅 請輸入查詢日期或日期範圍\n\n"
        "格式範例：\n"
        "• 單日：5/12\n"
        "• 範圍：5/10-5/14\n"
        "• 含年份：2026/5/10-2026/5/14"
    )


def handle_date_input(user_id: str, text: str) -> str:
    try:
        start, end = parse_date_input(text, date.today())
    except CrossYearError as e:
        return f"⚠️ {e}"
    except InvalidDateError:
        return "⚠️ 日期不存在，請重新輸入"
    except FormatError as e:
        return f"⚠️ {e}"

    date_start = start.isoformat()
    date_end = end.isoformat()

    grouped = get_vocab_by_date_range(user_id, date_start, date_end)
    clear_flow_state(user_id)  # always end the flow after a successful query; user retypes 查詢單字庫 to retry

    if not grouped:
        if start == end:
            label = f"{start.month}/{start.day}"
        else:
            label = f"{start.month}/{start.day} - {end.month}/{end.day}"
        return f"📭 {label} 沒有記錄"

    return format_query_result(grouped, date_start, date_end)


def format_query_result(grouped: dict, date_start: str, date_end: str) -> str:
    lines = ["📚 單字查詢結果\n"]
    for date_key in sorted(grouped.keys()):
        entries = grouped[date_key]
        d = date.fromisoformat(date_key)
        date_label = f"{d.month}/{d.day}"
        lines.append(f"【{date_label}】")
        for word in _unique_words(entries):
            word_entries = [e for e in entries if e['word'] == word]
            meanings = [e['meaning'] for e in word_entries]
            pos_list = [e['part_of_speech'] for e in word_entries]
            unique_pos = list(dict.fromkeys(pos_list))
            pos_str = "/".join(unique_pos)
            meaning_str = " / ".join(meanings)
            lines.append(f"• {word}｜{meaning_str} ({pos_str})")
        lines.append("")
    return "\n".join(lines).rstrip()


def _unique_words(entries: list[dict]) -> list[str]:
    seen = set()
    result = []
    for e in entries:
        w = e['word']
        if w not in seen:
            seen.add(w)
            result.append(w)
    return result
