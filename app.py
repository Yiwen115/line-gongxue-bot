import os
import random
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
HELP = "指令：分工、統整、潤詞、記帳、陪跑、抽運勢、聊天。用法：指令 + 內容，例如「記帳 午餐 120」"

def reply(reply_token, text):
    if not TOKEN or not reply_token:
        return
    requests.post("https://api.line.me/v2/bot/message/reply", headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"}, json={"replyToken": reply_token, "messages": [{"type": "text", "text": text[:5000]}]}, timeout=10)

def handle(text):
    t = text.strip()
    if t in ("help", "說明", "指令", "選單"):
        return HELP
    for cmd in ("分工", "統整", "潤詞", "記帳", "陪跑", "聊天"):
        if t == cmd:
            return f"請在「{cmd}」後加上內容，例如：{cmd} 你的內容"
        if t.startswith(cmd):
            body = t[len(cmd):].strip(" :：")
            if cmd == "分工":
                return "【分工】已收到：" + body + "\n請確認負責人與期限；可再輸入「分工 任務 負責人 期限」補充。"
            if cmd == "統整":
                return "【統整】\n" + body + "\n— 已整理如上，可再補充重點。"
            if cmd == "潤詞":
                return "【潤詞】建議版本：\n" + body
            if cmd == "記帳":
                return "【記帳】已記錄：" + body
            if cmd == "陪跑":
                return "【陪跑】陪你完成：" + body + "\n先做最小一步，完成後回報進度。"
            return "【聊天】" + body + "\n我收到了，繼續聊吧！"
    if "抽運勢" in t or "運勢" in t:
        return "今日運勢：" + random.choice(["大吉，適合開始新計畫", "中吉，穩穩推進", "小吉，先完成小任務", "平，適合整理與休息", "吉，適合與夥伴討論"])
    return HELP

@app.get("/")
def index():
    return "line-gongxue-bot OK"

@app.post("/webhook")
def webhook():
    data = request.get_json(silent=True) or {}
    for event in data.get("events", []):
        if event.get("type") == "message" and event.get("message", {}).get("type") == "text":
            reply(event.get("replyToken"), handle(event["message"].get("text", "")))
    return jsonify(ok=True)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
