import os
import logging
import traceback
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
)
logger = logging.getLogger(__name__)

from flask import Flask, request, abort, jsonify, render_template  # jsonify/render_template used by quiz routes (Task 9)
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
from handlers import vocab_input as vocab_input_handler
from handlers import vocab_query as vocab_query_handler
from handlers import vocab_review as vocab_review_handler
from handlers import user_stats as user_stats_handler
from handlers import reminder as reminder_handler

app = Flask(__name__)
configuration = Configuration(access_token=os.getenv('LINE_CHANNEL_TOKEN'))
handler = WebhookHandler(os.getenv('LINE_CHANNEL_SECRET'))
BASE_URL = os.getenv('BASE_URL', '')


def build_line_messages(result) -> list:
    if result is None:
        logger.warning("build_line_messages received None — returning empty list")
        return []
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
    logger.warning(f"build_line_messages: unrecognised result type: {result!r}")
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
        logger.error("Invalid signature — check LINE_CHANNEL_SECRET")
        abort(400)
    except Exception as e:
        logger.error(f"Webhook error: {e}")
        logger.error(traceback.format_exc())
        abort(500)
    return 'OK'


@app.route('/')
def index():
    return 'OK'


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
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Invalid JSON body"}), 400
    entry_id = data.get("entry_id")
    user_answer = data.get("user_answer", "").strip()

    session = get_session(session_id)
    if session is None:
        return jsonify({"error": "Session not found"}), 404
    if session["status"] == "completed":
        return jsonify({"error": "Session already completed"}), 400

    try:
        result = save_answer(session_id, entry_id, user_answer)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(result)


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

    # Flow state routing — each branch sets handled=True; unrecognised states fall through
    handled_by_flow = False
    if flow_state and not is_new_user:
        ftype = flow_state.get('type')
        fstep = flow_state.get('step')
        if ftype == 'query' and fstep == 'waiting_date':
            result = vocab_query_handler.handle_date_input(user_id, text)
            reply_messages.extend(build_line_messages(result))
            handled_by_flow = True
        elif ftype == 'review':
            if fstep == 'choosing_mode' and text in ['中翻英', '填空題']:
                result = vocab_review_handler.handle_mode_selection(user_id, text)
            elif fstep == 'waiting_date':
                result = vocab_review_handler.handle_date_input(user_id, text, flow_state)
            elif fstep == 'waiting_session_choice' and text in ['繼續', '重新開始']:
                result = vocab_review_handler.handle_session_choice(user_id, text, flow_state)
            elif fstep == 'choosing_mode':
                result = vocab_review_handler.start_review_flow(user_id)
            elif fstep == 'waiting_session_choice':
                result = "請回覆「繼續」或「重新開始」"
            else:
                clear_flow_state(user_id)
                result = get_help_text()
            reply_messages.extend(build_line_messages(result))
            handled_by_flow = True
        elif ftype == 'reminder' and fstep == 'waiting_reminder_time':
            if text == '取消設定':
                result = reminder_handler.handle_cancel_setup(user_id)
            else:
                result = reminder_handler.handle_time_input(user_id, text)
            reply_messages.extend(build_line_messages(result))
            handled_by_flow = True
        else:
            clear_flow_state(user_id)

    # Command routing
    if not handled_by_flow:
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
            ReplyMessageRequest(reply_token=event.reply_token, messages=reply_messages)
        )


if __name__ == '__main__':
    port = int(os.getenv('PORT', 5001))
    app.run(host='0.0.0.0', port=port, debug=True)
