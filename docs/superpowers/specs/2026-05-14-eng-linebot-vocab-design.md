# eng-linebot 英文單字學習 LINE Bot — 設計文件

**日期：** 2026-05-14  
**狀態：** 已確認，待實作

---

## 概述

一個獨立的 LINE Bot，幫助使用者背英文單字。具備五個功能：
1. **輸入單字** — 批次輸入，Groq 生成中文字義與例句，自動去重
2. **查詢單字庫** — 依日期或區段查詢已輸入的單字
3. **複習單字** — 在網頁上進行互動式測驗，支援斷點續答
4. **使用者統計** — 查看單字庫總數與本週（週日–週六）新增單字數
5. **複習提醒** — 設定每週特定星期幾與時間，bot 主動推播提醒

技術棧與 `diet-linebot` 相同：Flask + Firebase Firestore + LINE Bot SDK + Groq（`llama-3.3-70b-versatile`）。部署方式：Apache + Passenger WSGI，部署在使用者自有 VPS。

---

## 專案結構

```
eng-linebot/
├── app.py                  # Flask app：LINE webhook + quiz 路由
├── firebase_client.py      # Firebase 初始化
├── passenger_wsgi.py       # Apache 部署入口
├── handlers/
│   ├── __init__.py
│   ├── vocab_input.py      # 解析輸入單字訊息，呼叫 vocab_service
│   ├── vocab_query.py      # 解析查詢日期，呼叫 vocab_service
│   ├── vocab_review.py     # 複習模式多步驟流程（狀態機）
│   ├── user_stats.py       # 使用者統計（總單字數、本週新增）
│   └── reminder.py         # 提醒設定多步驟流程
├── services/
│   ├── __init__.py
│   ├── vocab_service.py    # 單字 CRUD、Firestore in query 去重、Groq 生成
│   ├── quiz_service.py     # Quiz session 建立/讀取/批改/完成
│   ├── reminder_service.py # 提醒設定 CRUD、推播邏輯
│   └── date_parser.py      # 日期格式解析與驗證
├── scripts/
│   └── send_reminders.py   # cron job 腳本：每分鐘執行，查詢到期提醒並推播
├── templates/
│   └── quiz.html           # 複習測驗網頁（vanilla JS + AJAX）
├── requirements.txt
├── pyproject.toml
├── .env.example
├── .gitignore              # 包含 serviceAccountKey.json
└── docs/
    └── superpowers/specs/
        └── 2026-05-14-eng-linebot-vocab-design.md
```

---

## Firebase 資料結構

### 單字庫

```
users/{user_id}/vocab/{entry_id}
  - word: string              # "ephemeral"（小寫）
  - meaning: string           # "短暫的；轉瞬即逝的"
  - part_of_speech: string    # "Adj." / "N." / "V." 等
  - example: string           # "The beauty of cherry blossoms is ephemeral."
  - added_date: string        # "2026-05-14"（YYYY-MM-DD）
  - created_at: timestamp
```

一個單字若有多個意思，拆成多筆 entry（相同 word，不同 meaning/example）。

### 使用者文件

```
users/{user_id}
  - created_at: timestamp               # 首次互動時建立
  - flow_state: {
      type: "query" | "review" | "reminder",
      step: "waiting_date" | "choosing_mode" | "waiting_reminder_time",
      mode: "cn_to_en" | "fill_blank"   # 僅 review 流程使用
    } | null
  - reminder: {
      day_of_week: string   # "週一" | "週二" | ... | "週日"
      time: string          # "21:00"（HH:MM 24hr）
      enabled: boolean
    } | null
```

首次傳訊息時，若 `users/{user_id}` 不存在，自動建立文件並回覆歡迎訊息與功能說明。

### Quiz Session（頂層 collection）

放在頂層方便網頁只憑 `session_id` 查詢，不需要 `user_id`。

```
quiz_sessions/{session_id}          # session_id = UUID4
  - user_id: string
  - mode: "cn_to_en" | "fill_blank"
  - date_start: string              # "2026-05-10"
  - date_end: string                # "2026-05-14"
  - questions: array [
      {
        entry_id: string,
        word: string,
        meaning: string,
        part_of_speech: string,
        example: string,
        blanked_example: string     # "She _____ five km every morning."
      }
    ]
  - answers: array [                # 隨答題逐步 append
      { entry_id, user_answer, is_correct, correct_answer }
    ]
  - current_index: number           # 已答題數（斷點續答用）
  - status: "in_progress" | "completed"
  - created_at: timestamp
  - updated_at: timestamp
```

---

## 功能一：輸入單字

### 觸發格式

```
新增單字
apple
ephemeral
run
```

第一行固定「新增單字」，之後每行一個英文字，大小寫不敏感（統一轉小寫後查詢與存入）。

### 流程

1. 解析訊息，提取單字列表
2. `vocab_service.check_existing(user_id, words)` — 用 Firestore `in` query 批次查詢（每批最多 30 字，超過自動分 chunk）
3. 未存在的字 → 組成單一 prompt 送 Groq，要求回傳 JSON：
   ```json
   [
     { "word": "apple", "meanings": [{ "meaning": "蘋果", "pos": "N.", "example": "..." }] },
     { "word": "run", "meanings": [
       { "meaning": "跑步", "pos": "V.", "example": "..." },
       { "meaning": "經營", "pos": "V.", "example": "..." },
       { "meaning": "奔跑", "pos": "N.", "example": "..." }
     ]}
   ]
   ```
4. 每個 meaning 拆成一筆 entry 存入 Firestore
5. 已存在的字 → 直接讀出原有 entries，不呼叫 Groq
6. 回覆使用者

### 回覆格式

```
✅ 已存入單字庫

apple 蘋果 (N.) 🆕
📝 She ate an apple for breakfast.

run 跑步 (V.) 🆕
📝 She runs five kilometers every morning.

run 經營 (V.) 🆕
📝 He runs a small café downtown.

ephemeral 短暫的 (Adj.)
📝 The beauty of cherry blossoms is ephemeral.
```

只有新單字標 🆕，已存在的字直接列出，不加任何標記。

---

## 功能二：查詢單字庫

### 觸發格式

使用者傳「查詢單字庫」→ bot 回覆提示，設定 `flow_state = {type: "query", step: "waiting_date"}`。  
使用者再傳日期字串 → `date_parser` 解析 → 查詢 Firebase。

### 日期格式解析規則（`date_parser.py`）

| 輸入 | 行為 |
|------|------|
| `5/12` | → 當年 2026-05-12 |
| `5/10-5/14` | → 2026-05-10 ~ 2026-05-14 |
| `11/17-1/5` | 偵測到跨年，回覆：「偵測到跨年區段，請輸入完整年份，例如：2026/11/17-2027/1/5」，保持 `flow_state` 等待重新輸入 |
| `2026/11/17-2027/1/3` | → 2026-11-17 ~ 2027-01-03 |
| `2/30`、`13/5` 等不存在日期 | 回覆：「日期不存在，請重新輸入」 |
| 無法解析的格式 | 回覆：「格式不正確，請輸入例如：5/10-5/14 或 5/12」 |

### 回覆格式

```
📚 單字庫 5/10 - 5/14

📅 5/10（3 個單字）
• ephemeral｜短暫的 (Adj.)
• meticulous｜一絲不苟的 (Adj.)
• benevolent｜仁慈的 (Adj.)

📅 5/12（2 個單字）
• run｜跑步 / 經營 / 奔跑 (V./V./N.)
• apple｜蘋果 (N.)

📅 5/14（1 個單字）
• serendipity｜意外發現美好事物的能力 (N.)
```

同一個 word 有多個 meanings 時，合併顯示在同一行（以 `/` 分隔）。  
查詢區段內沒有記錄的日期不顯示。

---

## 功能三：複習單字

### LINE 端觸發流程（狀態機）

```
步驟 1：使用者傳「複習單字」
  → bot 回覆：「請選擇複習模式」+ Quick Reply [中翻英] [填空題]
  → flow_state = { type: "review", step: "choosing_mode" }

步驟 2：使用者選模式
  → bot 回覆：「請輸入要複習的時間區段，例如：5/10-5/14 或 5/12」
  → flow_state = { type: "review", step: "waiting_date", mode: "cn_to_en" | "fill_blank" }

步驟 3：使用者輸入日期
  → date_parser 驗證
  → 查詢未完成的 session：
       quiz_sessions where user_id == X AND status == "in_progress" ORDER BY created_at DESC LIMIT 1

  有未完成 session → bot 回覆：
    「發現上次未完成的挑戰（5/10-5/14，中翻英，已答 3/10 題）
     要繼續還是重新開始？」+ Quick Reply [繼續] [重新開始]

  無未完成 session → 直接建立新 session

步驟 4（僅有未完成 session 時）：使用者選擇繼續/重新開始
  繼續 → 使用原 session_id
  重新開始 → 將舊 session status 設為 "completed"，建立新 session

步驟 5：建立 session 完成
  → bot 送 Flex Message：
    「題目已準備好，共 N 題！」+ [🚀 開始複習] 按鈕 → https://domain.com/quiz/{session_id}
  → 清除 flow_state
```

### Quiz 網頁路由（Flask）

```
GET  /eng-linebot/quiz/<session_id>         # 回傳 quiz.html
GET  /eng-linebot/quiz/<session_id>/data    # 回傳 session JSON（題目、current_index、status）
POST /eng-linebot/quiz/<session_id>/answer  # 接收 { entry_id, user_answer }，批改並存 Firebase
```

### 批改邏輯

- 使用者答案與正確答案比較時 strip + 小寫後比對
- 填空模式：正確答案為 `word`（挖掉的那個字）
- 中翻英模式：正確答案為 `word`

### 網頁答題 UX

每題送出後，畫面顯示批改結果（原題 + 你的答案 + ○✗ + 正確答案），停留約 1.5 秒後自動載入下一題。  
全部完成後跳至結果頁，顯示每題的批改明細與得分。

### 結果頁格式

```
🎉 複習完成！得分：7 / 10

1. apple → apple  ○
2. ephemeral → ephemerall  ✗（正確：ephemeral）
3. run → run  ○
...
```

---

## 環境變數（`.env`）

```
LINE_CHANNEL_TOKEN=
LINE_CHANNEL_SECRET=
FIREBASE_CREDENTIALS_PATH=serviceAccountKey.json
GROQ_API_KEY=
BASE_URL=https://yourdomain.com/eng-linebot
```

`serviceAccountKey.json` 加入 `.gitignore`，不進版控。

---

## 部署

與 diet-linebot 相同，`passenger_wsgi.py` 作為 Apache 入口：

```python
from app import app as application
```

LINE Webhook URL：`https://yourdomain.com/eng-linebot/callback`  
Quiz 網頁：`https://yourdomain.com/eng-linebot/quiz/<session_id>`

---

## 功能四：使用者統計

### 觸發

使用者傳「我的統計」。

### 回覆格式

```
📊 我的單字庫

📚 總單字數：142 個
🗓️ 本週新增（5/11-5/17）：8 個
```

本週範圍為週日至週六，以當天所在週計算。

---

## 功能五：複習提醒設定

### 觸發流程（狀態機）

```
使用者傳「設定提醒」
  → bot 回覆：
    「請輸入提醒時間，格式：週五 21:00
     每週到時間我會提醒你複習單字！」
    + Quick Reply [取消設定]
  → flow_state = { type: "reminder", step: "waiting_reminder_time" }

使用者輸入「週五 21:00」
  → 驗證格式：
    - 星期：週一/週二/週三/週四/週五/週六/週日
    - 時間：HH:00，僅支援整點（0–23 時，分鐘必須為 00）
    - 非整點（如 21:30）→ 回覆「目前僅支援整點提醒，例如：週五 21:00」，保持 flow_state
    - 格式錯誤 → 回覆「格式不正確，請重新輸入，例如：週五 21:00」，保持 flow_state
    - 格式正確 → 存入 users/{user_id}.reminder，清除 flow_state

使用者點「取消設定」
  → 清除 flow_state，回覆「已取消」

```

### 成功設定後的回覆

```
✅ 提醒已設定！

每週五 21:00 我會提醒你複習單字 📖

輸入「關閉提醒」可停止推播
```

### 關閉提醒

使用者傳「關閉提醒」→ 將 `reminder.enabled` 設為 `false`，回覆「🔕 提醒已關閉」。

### 推播機制

VPS 上設定 **系統 cron job，每小時整點執行**（`0 * * * *`）`scripts/send_reminders.py`：

1. 取得現在的星期幾與 HH:00
2. 查詢 `users` collection，找出所有 `reminder.enabled == true AND reminder.day_of_week == 今天 AND reminder.time == 現在整點` 的使用者
3. 對每個符合的 user_id 用 LINE Push Message API 送出提醒訊息

僅支援整點提醒，大幅減少 cron 執行次數（每天 24 次 vs 1440 次）。

### 推播訊息格式

```
📖 複習提醒

今天有空的話，來複習一下單字吧！

輸入「複習單字」開始測驗 ✨
```

---

## 使用者首次互動

第一次傳任何訊息時，若 `users/{user_id}` 不存在：
1. 建立使用者文件（`created_at`，其餘欄位 null）
2. 在正常回覆前先送出歡迎訊息：

```
👋 歡迎使用英文單字學習 Bot！

📝 新增單字
• 輸入「新增單字」開頭，每行一個單字

📚 查詢單字庫
• 輸入「查詢單字庫」，依日期查詢

🎯 複習單字
• 輸入「複習單字」，開始測驗

📊 我的統計
• 輸入「我的統計」，查看單字庫概況

⏰ 設定提醒
• 輸入「設定提醒」，設定每週複習提醒
```

---

## 不在範圍內

- 單字刪除功能
- 多語言支援
