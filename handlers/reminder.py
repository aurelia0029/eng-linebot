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
