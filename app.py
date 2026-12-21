import os, re, random, requests
from flask import Flask, request, jsonify
app=Flask(__name__)
TOKEN=os.environ.get('LINE_CHANNEL_ACCESS_TOKEN','').strip()
print('TOKEN present',bool(TOKEN),'len',len(TOKEN),flush=True)
SITE='https://yiwen115.github.io/ai-study-team/'
HELP=('【共學小幫手 使用說明】\n共學網站：'+SITE+'\n分工 任務 組員優勢\n統整 思緒\n潤詞 句子（私訊）\n記帳 午餐120\n陪跑 目標\n認識\n拆解 任務\n情境練習 面試\n知識檢核 主題\n網站\n進度/投票/抽籤/抽運勢/聊天')
WELCOME='歡迎加入共學小幫手！\n'+HELP
CMDS=('分工','統整','潤詞','記帳','陪跑','認識','拆解','情境練習','知識檢核','進度','投票','抽籤','抽運勢','聊天')
def reply(tok,text):
    print('reply token present',bool(tok),'text',bool(text),flush=True)
    if not TOKEN or not tok or not text: return
    try:
        r=requests.post('https://api.line.me/v2/bot/message/reply',headers={'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},json={'replyToken':tok,'messages':[{'type':'text','text':text[:5000]}]},timeout=10)
        print('LINE reply status',r.status_code,r.text[:300],flush=True)
    except Exception as e: print('LINE reply error',repr(e),flush=True)
def handle(text,group=False):
    t=text.strip()
    if t.lower() in ('使用說明','幫助','指令','開始','選單','help','說明'): return HELP
    if t in ('網站','開網站','共學網站') or t.startswith(('網站 ','開網站','共學網站')): return '共學網站：\n'+SITE
    for cmd in CMDS:
        if t==cmd or t.startswith((cmd+' ',cmd+'：',cmd+':')):
            b=t[len(cmd):].strip(' :：')
            if cmd=='認識': return '【認識】請回：1優勢？2可用時間？3最怕什麼？'
            if cmd=='抽運勢': return '今日運勢：'+random.choice(['大吉','中吉','小吉','平','吉'])
            if not b: return f'請在「{cmd}」後加內容'
            if cmd=='分工': return '【分工建議】蒐集：細心者；統整：邏輯者；簡報：排版者；報告：表達者。今日清單：□確認主題 □負責人 □期限 □回報進度\n'+b
            if cmd=='統整': return '【統整】任務：'+b+'\n期限：請補\n情緒：先放鬆\n下一步：15分鐘小步'
            if cmd=='潤詞': return '【潤詞】溫和：想確認，'+b+'可以嗎？\n堅定：請今天回覆'+b+'\n正式：敬請確認'+b
            if cmd=='記帳':
                ns=[float(x) for x in re.findall(r'\d+(?:\.\d+)?',b)]; return f'【記帳】{b}\n總額：{sum(ns):g}元；代墊請註明人與人數'
            if cmd=='陪跑': return '【陪跑】'+b+'\n第一步5-15分鐘只做開頭，計時專注，完成回進度'
            if cmd=='拆解': return '【拆解】'+b+'\n1定義完成 2列材料 3切15分鐘 4先做一步 5回報'
            if cmd=='情境練習': return '【情境練習】'+b+'\n請用1分鐘開場，我給回饋'
            if cmd=='知識檢核': return '【知識檢核】'+b+'\n回答核心概念、例子、常見錯誤'
            if cmd=='進度': return '【進度】'+b
            if cmd=='投票': return '【投票】'+b+' 請回選項'
            if cmd=='抽籤':
                n=b.replace('、',' ').split(); return '【抽籤】'+(random.choice(n) if n else b)
            return '【聊天】'+b
    return None if group else '輸入「使用說明」或「網站」'+SITE
@app.get('/')
def index(): return 'line-gongxue-bot OK'
@app.post('/webhook')
def webhook():
    data=request.get_json(silent=True) or {}; print('webhook events',len(data.get('events',[])),flush=True)
    for e in data.get('events',[]):
        typ=e.get('type'); group=e.get('source',{}).get('type') in ('group','room')
        if typ in ('follow','join'): reply(e.get('replyToken'),WELCOME)
        elif typ=='message' and e.get('message',{}).get('type')=='text': reply(e.get('replyToken'),handle(e['message'].get('text',''),group))
    return jsonify(ok=True)
if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.environ.get('PORT','10000')))
