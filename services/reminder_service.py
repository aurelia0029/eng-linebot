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
    Raises ReminderFormatError on bad format, hour > 23, or non-zero minutes.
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
