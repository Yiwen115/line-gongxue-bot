import os
import random
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
HELP = (
    "【共學小幫手 使用說明】\n"
    "小組共學助手，陪你們分工、統整、潤詞、記帳與陪跑。\n\n"
    "指令範例（指令放訊息開頭）：\n"
    "分工 報告簡報 小明 週五\n"
    "統整 今天討論的重點...\n"
    "潤詞 想修改的句子（請私訊，不要在群組公開原句）\n"
    "記帳 午餐 120\n"
    "陪跑 每天讀英文20分鐘\n"
    "認識\n進度 報告完成一半\n"
    "投票 週六或週日開會？\n"
    "抽籤 小明 小華 小美\n"
    "抽運勢\n聊天 今天好累\n\n"
    "可把我邀請進群組使用；群組中我只回覆指令開頭的訊息，避免洗版。"
    "免費版回覆可能稍慢，請稍等。輸入「使用說明」隨時查看。"
)
WELCOME = "歡迎加入共學小幫手！\n" + HELP
CMDS = ("分工", "統整", "潤詞", "記帳", "陪跑", "認識", "進度", "投票", "抽籤", "抽運勢", "聊天")
HELP_WORDS = ("使用說明", "幫助", "指令", "開始", "選單", "help", "說明")

def reply(reply_token, text):
    if not TOKEN or not reply_token or not text:
        return
    try:
        requests.post("https://api.line.me/v2/bot/message/reply", headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"}, json={"replyToken": reply_token, "messages": [{"type": "text", "text": text[:5000]}]}, timeout=10)
    except Exception:
        pass

def handle(text, is_group=False):
    t = text.strip()
    low = t.lower()
    if low in HELP_WORDS or t in HELP_WORDS:
        return HELP
    for cmd in CMDS:
        if t == cmd or t.startswith(cmd + " ") or t.startswith(cmd + "：") or t.startswith(cmd + ":"):
            body = t[len(cmd):].strip(" :：")
            if cmd == "認識":
                return "【認識】我是共學小幫手，小組共學助手。輸入「使用說明」看全部指令。"
            if cmd == "抽運勢":
                return "今日運勢：" + random.choice(["大吉，適合開始新計畫", "中吉，穩穩推進", "小吉，先完成小任務", "平，適合整理與休息", "吉，適合與夥伴討論"])
            if not body:
                return f"請在「{cmd}」後加上內容，例如：{cmd} 你的內容"
            if cmd == "分工":
                return "【分工】已收到：" + body + "\n請確認負責人與期限。"
            if cmd == "統整":
                return "【統整】\n" + body
            if cmd == "潤詞":
                return "【潤詞】建議版本：\n" + body + "\n（提醒：潤詞請私訊，避免在群組公開原句）"
            if cmd == "記帳":
                return "【記帳】已記錄：" + body
            if cmd == "陪跑":
                return "【陪跑】陪你完成：" + body + "\n先做最小一步，完成後用「進度」回報。"
            if cmd == "進度":
                return "【進度】已更新：" + body + "\n繼續加油！"
            if cmd == "投票":
                return "【投票】" + body + "\n請大家回覆選項，我會協助統整。"
            if cmd == "抽籤":
                names = body.replace("、", " ").replace(",", " ").split()
                return "【抽籤】抽中：" + (random.choice(names) if names else body)
            return "【聊天】" + body + "\n我收到了，繼續聊吧！"
    if is_group:
        return None
    return "我收到了：「" + t + "」\n輸入「使用說明」查看指令，或用「聊天 」開頭跟我聊。"

@app.get("/")
def index():
    return "line-gongxue-bot OK"

@app.post("/webhook")
def webhook():
    data = request.get_json(silent=True) or {}
    for event in data.get("events", []):
        etype = event.get("type")
        source = event.get("source", {})
        is_group = source.get("type") in ("group", "room")
        if etype in ("follow", "join"):
            reply(event.get("replyToken"), WELCOME)
        elif etype == "message" and event.get("message", {}).get("type") == "text":
            reply(event.get("replyToken"), handle(event["message"].get("text", ""), is_group))
    return jsonify(ok=True)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
