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
from zoneinfo import ZoneInfo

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
    now = datetime.now(ZoneInfo("Asia/Taipei"))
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
