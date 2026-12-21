import os, re, random, requests
from flask import Flask, request, jsonify
app=Flask(__name__)
TOKEN=os.environ.get('LINE_CHANNEL_ACCESS_TOKEN','').strip()
SITE='https://yiwen115.github.io/ai-study-team/'
HELP=('【共學小幫手 使用說明】\n共學網站：'+SITE+'\n指令放開頭：\n分工 任務 組員優勢\n統整 雜亂思緒\n潤詞 句子（私訊）\n記帳 午餐120 飲料50 代墊小明200\n陪跑 目標\n認識\n拆解 大任務\n情境練習 面試/報告/溝通\n知識檢核 主題\n網站（開網站/共學網站）\n進度 完成一半\n投票 週六或週日\n抽籤 小明 小華\n抽運勢\n聊天 今天好累\n群組只回指令開頭，免費版可能稍慢。')
WELCOME='歡迎加入共學小幫手！\n'+HELP
CMDS=('分工','統整','潤詞','記帳','陪跑','認識','拆解','情境練習','知識檢核','進度','投票','抽籤','抽運勢','聊天')
def reply(tok,text):
    if TOKEN and tok and text:
        try: requests.post('https://api.line.me/v2/bot/message/reply',headers={'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},json={'replyToken':tok,'messages':[{'type':'text','text':text[:5000]}]},timeout=10)
        except Exception: pass
def nums(s): return [float(x) for x in re.findall(r'\d+(?:\.\d+)?',s)]
def handle(text,group=False):
    t=text.strip()
    if t.lower() in ('使用說明','幫助','指令','開始','選單','help','說明'): return HELP
    if t in ('網站','開網站','共學網站') or t.startswith(('網站 ','開網站','共學網站')): return '共學網站點這裡：\n'+SITE+'\n分工、統整、潤詞、記帳、陪跑等區塊都在網站裡。'
    for cmd in CMDS:
        if t==cmd or t.startswith((cmd+' ',cmd+'：',cmd+':')):
            b=t[len(cmd):].strip(' :：')
            if cmd=='認識': return '【認識】想更懂你，請回：1你的優勢？2可用時間？3最怕什麼？例：認識 整理強 晚上1小時 怕拖延。我會依此建議分工。'
            if cmd=='抽運勢': return '今日運勢：'+random.choice(['大吉，適合開始新計畫','中吉，穩穩推進','小吉，先完成小任務','平，適合整理休息','吉，適合與夥伴討論'])
            if not b: return f'請在「{cmd}」後加內容，例：{cmd} 你的內容'
            if cmd=='分工': return '【分工建議】依任務與優勢：\n1蒐集資料：細心/找資料強的人\n2整理統整：邏輯清楚的人\n3製作簡報：美感/排版強的人\n4報告與潤詞：表達清楚的人\n今日清單：□確認主題 □分派負責人 □訂期限 □今晚回報進度\n你的內容：'+b
            if cmd=='統整': return '【統整】\n任務：'+b+'\n期限：請補最晚完成時間\n情緒：先承認壓力，不用一次做完\n下一步：挑最小一步，15分鐘內完成並回報「進度」'
            if cmd=='潤詞': return '【潤詞】\n溫和版：想跟你確認一下，'+b+'，這樣可以嗎？\n堅定版：我需要明確回覆：'+b+'，請今天給我答案。\n正式版：敬請協助確認以下事項：'+b+'，謝謝。\n提醒：潤詞請私訊。'
            if cmd=='記帳':
                ns=nums(b); total=sum(ns)
                return f'【記帳】{b}\n總額：{total:g} 元\n若有人代墊，請註明代墊者與分攤人數，我再幫算每人應付；例：記帳 午餐360 代墊小明 3人'
            if cmd=='陪跑': return '【陪跑】目標：'+b+'\n第一步（5-15分鐘）：只做開頭，開檔案/寫標題/做一題。\n專注提醒：手機放遠，計時15分鐘，結束回「進度 完成...」。我陪你。'
            if cmd=='拆解': return '【拆解】'+b+'\n1定義完成樣子 2列材料 3切成15分鐘小步 4先做最容易一步 5檢查並回報進度'
            if cmd=='情境練習': return '【情境練習】情境：'+b+'\n我先出題：請用1分鐘說出你的開場。回覆後我給回饋：清楚度、禮貌、重點。'
            if cmd=='知識檢核': return '【知識檢核】主題：'+b+'\n請回答：1核心概念是什麼？2舉一個例子 3常見錯誤是什麼？回完我幫你檢查。'
            if cmd=='進度': return '【進度】已更新：'+b+'\n下一步只做一件小事，完成再回報。'
            if cmd=='投票': return '【投票】'+b+'\n請大家回覆選項，我協助統整結果。'
            if cmd=='抽籤':
                names=b.replace('、',' ').replace(',',' ').split(); return '【抽籤】抽中：'+(random.choice(names) if names else b)
            return '【聊天】'+b+'\n我懂，先陪你聊聊；想整理思緒可用「統整」。'
    return None if group else '我收到了。輸入「使用說明」看指令，或「網站」開共學網站：'+SITE
@app.get('/')
def index(): return 'line-gongxue-bot OK'
@app.post('/webhook')
def webhook():
    data=request.get_json(silent=True) or {}
    for e in data.get('events',[]):
        typ=e.get('type'); group=e.get('source',{}).get('type') in ('group','room')
        if typ in ('follow','join'): reply(e.get('replyToken'),WELCOME)
        elif typ=='message' and e.get('message',{}).get('type')=='text': reply(e.get('replyToken'),handle(e['message'].get('text',''),group))
    return jsonify(ok=True)
if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.environ.get('PORT','10000')))
