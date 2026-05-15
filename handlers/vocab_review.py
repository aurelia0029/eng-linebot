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
    return "請輸入要複習的日期區段，例如：\n5/10-5/14（區段）\n5/12（單天）"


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
    if not date_start or not date_end:
        clear_flow_state(user_id)
        return "⚠️ 無法取得日期資料，請重新輸入「複習單字」開始"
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


def _fmt_date(iso) -> str:
    dt = date.fromisoformat(str(iso))
    return f"{dt.month}/{dt.day}"  # portable, no zero-padding
