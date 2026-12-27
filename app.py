"""共學小幫手精簡版：只做統整、目錄、分工、AI問答、潤詞、安靜。

原則：分工直接@負責人定案，不跳確認循環；回覆短；安靜時完全不回不記錄。
"""
import os, re, json, random, base64
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
LINE_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
VERSION = "simple-v23-20261227"

# state[key] = {quiet, msgs:[(name,text)], outline:[], assignment:[]}
STATE = {}
NAMES = {}
LAST_ERR = ""

WELCOME = """嗨，我是共學小幫手
我可以協助討論統整、報告目錄、智慧分工、任務拆解、友善潤詞與AI問答
本系統設計依據ADHD學生在任務啟動、工作記憶與時間管理上可能遇到的困難，適用於小組協作情境，所有組員都能一起用
平常我安靜記錄討論，@我或打「使用說明」看操作方式
來源：衛生福利部心理健康司ADHD衛教懶人包、美國國家心理衛生研究院NIMH ADHD說明、共學網站https://yiwen115.github.io/ai-study-team/"""

HELP = """共學小幫手使用說明
平常我安靜記錄討論，@我或打指令我才回
・統整：整理剛剛討論的重點
・目錄：依討論排報告目錄
・分工：直接分好並@負責的人，打「抽籤分工」就隨機抽
・AI問答＋問題：詳細回答
・潤詞＋句子：給溫和、堅定、正式三版
・我的工作：看你負責什麼
・安靜：我完全不回也不記錄，打「結束安靜」我再回來"""

def clean(text):
    text = re.sub(r"\{[A-Za-z0-9_]+\}", "", text or "")
    text = text.replace("。", "，").replace("**", "").replace("##", "").replace("#", "").replace("* ", "・")
    lines = [l.rstrip() for l in text.splitlines()
             if not l.strip().startswith("下一步")]
    return "\n".join(lines).strip()[:1900]

def parse_gemini(r):
    try:
        data = r.json()
        cands = data.get("candidates") or []
        if not cands:
            globals()["LAST_ERR"] = (globals().get("LAST_ERR","") + f" | empty {str(data)[:200]}")[-900:]
            return ""
        parts = (cands[0].get("content") or {}).get("parts") or []
        return clean("".join(p.get("text", "") for p in parts if isinstance(p, dict)))
    except Exception as e:
        globals()["LAST_ERR"] = (globals().get("LAST_ERR","") + f" | parse {e} {r.text[:160]}")[-900:]
        return ""

def gemini_image(prompt, img_bytes, mime="image/jpeg"):
    if not GEMINI_KEY or not img_bytes:
        return ""
    for model in ("gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.8-flash"):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": GEMINI_KEY},
                json={"contents": [{"parts": [{"text": prompt},
                    {"inline_data": {"mime_type": mime, "data": base64.b64encode(img_bytes).decode()}}]}],
                      "generationConfig": {"maxOutputTokens": 700, "temperature": 0.3}},
                timeout=25)
            if r.ok:
                out = parse_gemini(r)
                if out:
                    return out
                continue
            globals()["LAST_ERR"] = (globals().get("LAST_ERR","") + f" | image {model} {r.status_code} {r.text[:160]}")[-900:]
        except Exception as e:
            globals()["LAST_ERR"] = f"image {model} {e}"
    return ""

def gemini(prompt, max_tokens=500):
    if not GEMINI_KEY:
        return ""
    for model in ("gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.8-flash"):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": GEMINI_KEY},
                json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.4}},
                timeout=20)
            if r.ok:
                out = parse_gemini(r)
                if out:
                    return out
                continue
            globals()["LAST_ERR"] = (globals().get("LAST_ERR","") + f" | text {model} {r.status_code} {r.text[:160]}")[-900:]
        except Exception as e:
            globals()["LAST_ERR"] = f"text {model} {e}"
    return ""

def profile_name(group_id, user_id):
    if user_id in NAMES:
        return NAMES[user_id]
    name = "成員"
    if LINE_TOKEN and user_id:
        url = (f"https://api.line.me/v2/bot/group/{group_id}/member/{user_id}"
               if group_id else f"https://api.line.me/v2/bot/profile/{user_id}")
        try:
            r = requests.get(url, headers={"Authorization": f"Bearer {LINE_TOKEN}"}, timeout=8)
            if r.ok:
                name = r.json().get("displayName") or name
        except Exception:
            pass
    NAMES[user_id] = name
    return name

def reply(token, text, options=None):
    text = clean(text)
    if not text:
        return
    if not LINE_TOKEN:  # 本地測試
        app.config.setdefault("TEST_REPLIES", []).append(text)
        return
    try:
        requests.post("https://api.line.me/v2/bot/message/reply",
                      headers={"Authorization": f"Bearer {LINE_TOKEN}",
                               "Content-Type": "application/json"},
                      json={"replyToken": token,
                            "messages": [dict({"type": "text", "text": text},
                                **({"quickReply": {"items": [
                                    {"type": "action", "action": {"type": "message", "label": o, "text": o}}
                                    for o in options]}} if options else {}))]},
                      timeout=10)
    except Exception:
        pass

def discussion_text(st, limit=40):
    return "\n".join(f"{n}：{t}" for n, t in st["msgs"][-limit:])

def do_summary(st):
    if not st["msgs"]:
        return "這段還沒有討論，先聊幾句再打「統整」就好"
    meaningful = [(n,t) for n,t in st["msgs"] if len(t) >= 6 and "統整" not in t and "目錄" not in t]
    if not meaningful:
        return "這段還沒有實質討論內容，先聊報告要做什麼，再打「統整」"
    out = gemini("把下面群組討論整理成最多5點重點，每點一行、短句，只留跟報告或工作有關的內容，"
                 "忽略閒聊、表情、玩笑和指令本身，不要背景說明、不要下一步、不要問確認：\n"
                 + "\n".join(f"{n}：{t}" for n,t in meaningful[-40:]))
    return out or "討論重點：\n" + "\n".join(f"・{t}" for _, t in meaningful[-5:])

def do_outline(st):
    out = gemini("依下面討論排一份報告目錄，5到7項，每項一行只寫標題，"
                 "不要說明、不要問確認：\n" + discussion_text(st)) if st["msgs"] else ""
    items = [re.sub(r"^[\d一二三四五六七]+[、.．\s]*", "", l).strip("・- ")
             for l in out.splitlines() if l.strip()]
    if len(items) < 3:
        items = ["主題背景與動機", "核心內容", "實作過程", "成果展示", "結論與反思"]
    st["outline"] = items[:7]
    return "報告目錄：\n" + "\n".join(f"{i+1}、{t}" for i, t in enumerate(st["outline"]))

def group_member_names(group_id):
    names = []
    if not LINE_TOKEN or not group_id:
        return names
    try:
        r = requests.get(f"https://api.line.me/v2/bot/group/{group_id}/members/ids",
                         headers={"Authorization": f"Bearer {LINE_TOKEN}"}, timeout=8)
        if r.ok:
            for uid in r.json().get("memberIds", []):
                n = profile_name(group_id, uid)
                if n not in names and n != "成員":
                    names.append(n)
    except Exception:
        pass
    return names

def is_task_list(text):
    lines = [l.strip() for l in (text or '').splitlines() if l.strip()]
    if len(lines) >= 2 and any(l[:1] in '*・-•' for l in lines):
        return True
    return bool(re.search(r'(待辦|任務清單)', text or '')) and not re.search(r'[?？嗎呢]$', (text or '').strip())

def explicit_assign(text, mentioned=False):
    t = (text or '').strip()
    if is_task_list(t):
        return False
    t = re.sub(r'^(@[^ ]+ *)+', '', t).strip()
    t = re.sub(r'^(請|麻煩|幫我們|幫忙|來)[，, ]*', '', t)
    if re.match(r'^(智慧分工|抽籤分工|平均分配|隨機分配|分工|抽籤)([：: ，,。！!]|$)', t):
        return True
    if mentioned and re.search(r'(分工|抽籤|平均分配|隨機分配)', t) and re.search(r'(幫|請|麻煩|來|一下|吧|嗎|？|?)', t):
        return True
    return False

def do_assign(st, lottery, group_id=None):
    members = group_member_names(group_id)
    for n in st.get("members", []):
        if n not in members:
            members.append(n)
    for n, _ in st["msgs"]:
        if n not in members and n not in ("成員", "圖片"):
            members.append(n)
    if len(members) < 2:
        return "目前只取得一位成員，請其他組員先說一句或直接@組員名字後再分工" if members else "我還不知道群裡有誰，大家先各說一句話，再打「分工」"
    tasks = list(st["outline"]) if st["outline"] else ["製作簡報", "整理資料", "上台報告"]
    order = members[:]
    if lottery:
        random.shuffle(order)
    pairs = [(order[i % len(order)], t) for i, t in enumerate(tasks)]
    st["assignment"] = pairs
    st["members"] = members
    out = "分工好了：\n" + "\n".join(f"@{n} {t}" for n, t in pairs)
    if not any("報告" in t for _, t in pairs):
        out += "\n要新增報告人選嗎"
    return out

def handle(st, name, raw, group_id=None):
    """回傳要回覆的文字，None代表不回。"""
    text = raw.replace("@共學小幫手", "").strip()
    mentioned = "共學小幫手" in raw
    if st["quiet"]:
        if text in ("結束安靜", "討論模式", "回來"):
            st["quiet"] = False
            st["msgs"] = []
            return "好，我回來了，開始記錄新的討論"
        return None
    if text in ("安靜", "安靜模式"):
        st["quiet"] = True
        return None  # 完全不回
    if text in ("使用說明", "操作說明", "說明", "help", "怎麼用"):
        return HELP
    if text in ("認識ADHD", "創作理念", "理念"):
        return WELCOME
    core = re.sub(r"[!！?？。．\s]", "", text)
    if "統整" in core and len(core) <= 10:
        return do_summary(st)
    if "目錄" in core and len(core) <= 10:
        return do_outline(st)
    if explicit_assign(text, mentioned):
        return do_assign(st, lottery=("抽籤" in text or "隨機" in text), group_id=group_id)
    if text in ("友善潤詞", "潤詞"):
        return "打「潤詞＋你要改的句子」，例如潤詞 你這樣做很不負責"
    if text.startswith("潤詞"):
        sentence = text[2:].strip(" ：:")
        if not sentence:
            return "打「潤詞＋你要改的句子」就好"
        out = gemini("你是潤詞工具，使用者要把自己想說的話改得友善一點再傳給別人，"
                     "改寫後仍是使用者對別人說的話，保留原意與說話者立場，不要變成回覆使用者、不要教訓使用者、不要用您的言論這種說法，"
                     "改成三版，每版一行，格式「溫和：…」「堅定：…」「正式：…」，不要句號，不要其他說明，"
                     f"原句：{sentence}")
        out = out or f"溫和：{sentence}\n堅定：{sentence}\n正式：{sentence}"
        st["polish"] = {}
        for line in out.splitlines():
            for k in ("溫和", "堅定", "正式"):
                if line.startswith(k + "："):
                    st["polish"][k] = line[len(k) + 1:].strip()
        return out
    if text in ("新增報告人選", "要新增報告人選"):
        members = st.get("members") or []
        if len(members) < 2:
            return "先打「分工」，我才知道群裡有誰"
        counts = {m: sum(1 for n, _ in st["assignment"] if n == m) for m in members}
        reporter = min(members, key=lambda m: counts[m])
        st["assignment"] = st["assignment"] + [(reporter, "上台報告")]
        return f"報告人選：@{reporter} 上台報告"
    if text in ("不用新增報告人選", "不用"):
        return "好，照剛剛的分工定案"
    if text in ("選溫和", "選堅定", "選正式"):
        chosen = (st.get("polish") or {}).get(text[1:])
        return chosen or "先打「潤詞＋句子」，我給三版你再選"
    if text in ("任務進度", "進度"):
        if st["assignment"]:
            return "目前分工：\n" + "\n".join(f"@{n} {t}" for n, t in st["assignment"])
        return "還沒有分工，打「分工」我直接分好"
    if text in ("我的工作", "我負責什麼"):
        mine = [t for n, t in st["assignment"] if n == name]
        return f"@{name} 你負責：{'、'.join(mine)}" if mine else "還沒分工，打「分工」我直接分"
    if text in ("關閉AI問答", "結束AI問答", "討論模式"):
        st["qa"] = False
        return "好，回到討論模式，我安靜記錄"
    if re.match(r"(?i)^(ai問答|問答)", text):
        st["qa"] = True
        q = re.sub(r"(?i)^(ai問答|問答)", "", text).strip(" ：:")
        if not q:
            return "好，AI問答開了，直接打問題就好，不用每句加AI問答，打「關閉AI問答」就回討論模式"
        return gemini(f"用繁體中文回答，條理清楚但簡潔，不要重述背景：{q}", 900) \
            or "我現在連不上AI，稍後再問一次"
    if st.get("qa") and text:
        if "來源" in text:
            return ("上一題的來源：\n"
                    "・衛生福利部心理健康司ADHD衛教懶人包 https://dep.mohw.gov.tw/DOMHAOH/cp-4067-43337-107.html\n"
                    "・美國國家心理衛生研究院NIMH ADHD說明 https://www.nimh.nih.gov/health/topics/attention-deficit-hyperactivity-disorder-adhd\n"
                    "・共學網站 https://yiwen115.github.io/ai-study-team/")
        if is_task_list(text):            return None
        prev = st.get("last_qa", "")
        out = gemini("用繁體中文回答，條理清楚但簡潔，不要重述背景，"
                     f"上一題是「{prev}」，這一題是：{text}", 900)
        st["last_qa"] = text
        return out or "我現在連不上AI，稍後再問一次"
    if mentioned:
        if text in ("可以", "好", "同意", "確認", "1", "不行", "不要", "修改"):
            # 不再進入確認循環
            return "好，照剛剛的版本定案，要改直接跟我說改哪裡"
        ctx = discussion_text(st, 15)
        out = gemini("你是群組共學助手，直接回答當下這句，短、正常，"
                     "不要重述整段背景、不要下一步、不要問確認。"
                     f"\n討論脈絡：\n{ctx}\n{name}說：{text}")
        return out or "我現在連不上AI，稍後再@我一次"
    return None

@app.get("/")
def index():
    return f"line-gongxue-bot OK {VERSION}"

@app.get("/health")
def health():
    return jsonify(ok=True, version=VERSION, gemini_key=bool(GEMINI_KEY), last_err=LAST_ERR)

@app.get("/models")
def models():
    if not GEMINI_KEY:
        return jsonify(ok=False, err="no key")
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                         params={"key": GEMINI_KEY, "pageSize": 100}, timeout=15)
        if r.ok:
            names = [m.get("name","") for m in r.json().get("models", [])
                     if "generateContent" in m.get("supportedGenerationMethods", [])]
            return jsonify(ok=True, models=names)
        return jsonify(ok=False, status=r.status_code, err=r.text[:300])
    except Exception as e:
        return jsonify(ok=False, err=str(e))

@app.get("/selftest")
def selftest():
    globals()["LAST_ERR"] = ""
    saved = globals()["GEMINI_KEY"]
    globals()["GEMINI_KEY"] = ""
    def fresh(members=None):
        return {"quiet": False, "msgs": [], "outline": [], "assignment": [], "members": members or []}
    shot = chr(10).join(["*最終企劃書", "*簡報", "還需要封面/頁碼/小組分工（貢獻度）"])
    tests = {}
    st = fresh(["Nzz"])
    tests["screenshot_no_reply"] = handle(st, "Nzz", shot) is None and not st["assignment"]
    tests["todo_with_fengong_no_reply"] = handle(fresh(["甲"]), "甲", "待辦：做封面、整理小組分工表") is None
    tests["mid_sentence_no_assign"] = handle(fresh(["甲", "乙"]), "甲", "我們晚點再討論小組分工的事") is None
    st = fresh(["甲", "乙", "丙"])
    out_assign = handle(st, "甲", "@共學小幫手 分工") or ""
    counts = [sum(1 for n, _ in st["assignment"] if n == m) for m in ("甲", "乙", "丙")]
    tests["explicit_mention_balanced_3"] = out_assign.startswith("分工好了") and max(counts) - min(counts) <= 1 and all(c >= 1 for c in counts)
    tests["command_prefix_assign"] = (handle(fresh(["甲", "乙"]), "甲", "智慧分工") or "").startswith("分工好了")
    st = fresh(["Nzz"])
    out_one = handle(st, "Nzz", "@共學小幫手 分工") or ""
    tests["one_member_not_all_assigned"] = "只取得一位成員" in out_one and not st["assignment"]
    st = fresh(["甲"])
    st["quiet"] = True
    tests["quiet_no_reply"] = handle(st, "甲", "@共學小幫手 分工") is None
    st = fresh(["甲"])
    polish = handle(st, "甲", "潤詞 你這樣做很不負責") or ""
    tests["polish_options"] = all(k in polish for k in ("溫和：", "堅定：", "正式：")) and handle(st, "甲", "選溫和") == "你這樣做很不負責"
    st = fresh(["甲"])
    on = handle(st, "甲", "AI問答") or ""
    qa_on = bool(st.get("qa"))
    shot_qa = handle(st, "甲", shot)
    off = handle(st, "甲", "關閉AI問答") or ""
    tests["qa_toggle"] = qa_on and "AI問答開了" in on and shot_qa is None and not st.get("qa") and "討論模式" in off
    globals()["GEMINI_KEY"] = saved
    out = gemini("只回兩個字：正常", 50)
    return jsonify(ok=all(tests.values()), tests=tests, gemini_ok=bool(out), out=out, last_err=LAST_ERR, version=VERSION)

@app.post("/webhook")
def webhook():
    for ev in request.get_json(silent=True, force=True).get("events", []):
        src = ev.get("source", {})
        key = src.get("groupId") or src.get("roomId") or src.get("userId") or "x"
        st = STATE.setdefault(key, {"quiet": False, "msgs": [], "outline": [], "assignment": []})
        if ev.get("type") in ("join", "follow"):
            reply(ev.get("replyToken"), WELCOME)
            continue
        if ev.get("type") == "postback":
            data = ev.get("postback", {}).get("data", "")
            m = re.search(r"text=([^&]+)", data)
            from urllib.parse import unquote
            text = unquote(m.group(1)) if m else data
            name = profile_name(src.get("groupId"), src.get("userId"))
            out = handle(st, name, text, src.get("groupId"))
            if out:
                reply(ev.get("replyToken"), out)
            continue
        if ev.get("type") == "message" and ev.get("message", {}).get("type") == "image":
            if st["quiet"]:
                continue
            mid = ev["message"].get("id")
            img, mime = b"", "image/jpeg"
            if LINE_TOKEN and mid:
                try:
                    r = requests.get(f"https://api-data.line.me/v2/bot/message/{mid}/content",
                                     headers={"Authorization": f"Bearer {LINE_TOKEN}"}, timeout=15)
                    if r.ok:
                        img, mime = r.content, r.headers.get("Content-Type", mime)
                except Exception:
                    pass
            out = gemini_image("看這張圖片，用繁體中文統整裡面的文字內容，條列重點，短句，不要說明、不要下一步", img, mime)
            if out:
                st["msgs"].append(("圖片", out))
                st["msgs"] = st["msgs"][-80:]
                reply(ev.get("replyToken"), "圖片內容統整：\n" + out)
            else:
                reply(ev.get("replyToken"), "這張圖我讀不到內容，換一張清楚一點的再傳一次")
            continue
        if ev.get("type") != "message" or ev.get("message", {}).get("type") != "text":
            continue
        raw = ev["message"].get("text", "")
        mentionees = ev["message"].get("mention", {}).get("mentionees", [])
        if any(m.get("isSelf") for m in mentionees) and "共學小幫手" not in raw:
            raw = "@共學小幫手 " + raw
        name = profile_name(src.get("groupId"), src.get("userId"))
        st.setdefault("members", [])
        for cand in [name] + [profile_name(src.get("groupId"), m.get("userId"))
                              for m in mentionees if not m.get("isSelf") and m.get("userId")]:
            if cand not in st["members"] and cand != "成員":
                st["members"].append(cand)
        if not st["quiet"]:
            plain = raw.replace("@共學小幫手", "").strip()
            cmds = ("安靜", "安靜模式", "統整", "討論統整", "目錄", "報告目錄",
                    "分工", "智慧分工", "抽籤分工", "使用說明", "我的工作")
            if (plain and plain not in cmds and len(plain) >= 4
                    and not plain.startswith(("潤詞", "AI問答"))
                    and not explicit_assign(plain, "共學小幫手" in raw)                    and not (len(re.sub(r"[!！?？。．\s]", "", plain)) <= 10 and any(k in plain for k in ("統整", "目錄")))
                    and "共學小幫手" not in plain):
                st["msgs"].append((name, plain))
                st["msgs"] = st["msgs"][-80:]
        out = handle(st, name, raw, src.get("groupId"))
        if out:
            opts = (["選溫和", "選堅定", "選正式"] if out.startswith("溫和：")
                    else ["新增報告人選", "不用新增報告人選"] if out.endswith("要新增報告人選嗎")
                    else None)
            reply(ev.get("replyToken"), out, opts)
    return "OK"

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
