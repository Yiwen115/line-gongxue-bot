import os, re, random, requests
from flask import Flask, request, jsonify
app=Flask(__name__)
TOKEN=os.environ.get('LINE_CHANNEL_ACCESS_TOKEN','').strip()
print('TOKEN present',bool(TOKEN),'len',len(TOKEN),flush=True)
SITE='https://yiwen115.github.io/ai-study-team/'
HELP='''˖⁺‧₊˚ ♡ 共學小幫手 ♡ ˚₊‧⁺˖
小組一起做事用的 ･ﾟ✿

✧ 網站 ✧
'''+SITE+'''

⋆｡°✩ 常用指令 ✩°｡⋆
指令放最前面就好

♡ 分工
例 分工 報告 小明整理 小華簡報

✿ 統整
例 統整 腦袋很亂 還沒做簡報

˖⁺‧₊˚ 潤詞
例 潤詞 你到底好了沒
潤詞私訊我 不要在群組貼原句

✧ 記帳
例 記帳 午餐120 飲料50

⋆｡°✩ 陪跑
例 陪跑 讀英文20分鐘

♡ 認識
打認識 我會問你三件事

✿ 拆解
例 拆解 做期末報告

˖⁺‧₊˚ 情境練習
例 情境練習 上台報告

✧ 知識檢核
例 知識檢核 光合作用

⋆｡°✩ 其他
進度 投票 抽籤 抽運勢 聊天 網站

群組裡我只回指令開頭 ･ﾟ✿
私訊可以慢慢聊 ♡'''
WELCOME='˖⁺‧₊˚ ♡ 嗨 我是共學小幫手 ♡ ˚₊‧⁺˖\n\n'+HELP
CMDS=('分工','統整','潤詞','記帳','陪跑','認識','拆解','情境練習','知識檢核','進度','投票','抽籤','抽運勢','聊天')
def reply(tok,text):
    if not TOKEN or not tok or not text: return
    try:
        r=requests.post('https://api.line.me/v2/bot/message/reply',headers={'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'},json={'replyToken':tok,'messages':[{'type':'text','text':text[:5000]}]},timeout=10)
        print('LINE reply status',r.status_code,flush=True)
    except Exception as e: print('LINE reply error',repr(e),flush=True)
def handle(text,group=False):
    t=text.strip()
    if t.lower() in ('使用說明','幫助','指令','開始','選單','help','說明'): return HELP
    if t in ('網站','開網站','共學網站') or t.startswith(('網站 ','開網站','共學網站')): return '˖⁺‧₊˚ ♡ 共學網站 ♡ ˚₊‧⁺˖\n\n'+SITE+'\n\n點開就能用 ･ﾟ✿'
    for cmd in CMDS:
        if t==cmd or t.startswith((cmd+' ',cmd+'：',cmd+':')):
            b=t[len(cmd):].strip(' :：')
            if cmd=='認識': return '♡ 認識一下 ♡\n\n回我這三個就好\n\n1 你擅長什麼\n2 通常什麼時候有空\n3 最怕遇到什麼\n\n例 認識 整理強 晚上有空 怕拖延'
            if cmd=='抽運勢': return '⋆｡°✩ 今日運勢 ✩°｡⋆\n\n'+random.choice(['大吉 適合開始','中吉 穩穩來','小吉 先做小事','平 整理一下','吉 找夥伴聊聊'])
            if not b: return '✧ '+cmd+' ✧\n\n後面加一點內容\n例 '+cmd+' 你的內容'
            if cmd=='分工': return '♡ 分工建議 ♡\n\n'+b+'\n\n可以這樣分\n找資料 細心的人\n整理內容 邏輯清楚的人\n做簡報 排版好看的人\n上台說話 表達順的人\n\n˖⁺‧₊˚ 今天先做\n□ 確認主題\n□ 誰負責什麼\n□ 什麼時候交\n□ 晚上回進度'
            if cmd=='統整': return '✿ 幫你整理好了 ✿\n\n要做的事\n'+b+'\n\n期限\n還沒說 再補我\n\n現在的感覺\n有點亂很正常\n\n下一步\n先挑最小的一步\n15分鐘做完就好'
            if cmd=='潤詞': return '˖⁺‧₊˚ 潤詞 ˚₊‧⁺˖\n\n溫和一點\n想跟你確認一下 '+b+' 可以嗎\n\n堅定一點\n我需要你今天回我 '+b+'\n\n正式一點\n想確認以下事項 '+b+' 謝謝你'
            if cmd=='記帳':
                ns=[float(x) for x in re.findall(r'\d+(?:\.\d+)?',b)]
                return '✧ 記帳 ✧\n\n'+b+'\n\n總共 '+format(sum(ns),'g')+' 元\n\n有人先墊的話\n告訴我誰墊 幾個人分\n我幫你算 ♡'
            if cmd=='陪跑': return '⋆｡°✩ 陪跑 ✩°｡⋆\n\n目標\n'+b+'\n\n先做5到15分鐘\n只做開頭就好\n開檔案 寫標題 做第一題\n\n手機放遠一點\n做完回我進度 ♡'
            if cmd=='拆解': return '✿ 拆解 ✿\n\n'+b+'\n\n1 先想完成長怎樣\n2 需要什麼材料\n3 切成15分鐘小步\n4 先做最容易的\n5 做完回進度'
            if cmd=='情境練習': return '˖⁺‧₊˚ 情境練習 ˚₊‧⁺˖\n\n'+b+'\n\n你先說1分鐘開場\n我聽完給你回饋\n看哪裡卡 哪裡可以更順'
            if cmd=='知識檢核': return '✧ 知識檢核 ✧\n\n'+b+'\n\n回答我三題\n1 核心概念是什麼\n2 舉一個例子\n3 最容易錯在哪'
            if cmd=='進度': return '♡ 收到進度 ♡\n\n'+b+'\n\n很好 繼續下一步就好'
            if cmd=='投票': return '⋆｡°✩ 投票 ✩°｡⋆\n\n'+b+'\n\n大家直接回選項\n我幫忙看結果'
            if cmd=='抽籤':
                n=b.replace('、',' ').split(); return '✿ 抽籤結果 ✿\n\n'+(random.choice(n) if n else b)
            return '♡ 聊天 ♡\n\n'+b+'\n\n我在 聽你說'
    return None if group else '♡ 我在 ♡\n\n打使用說明看指令\n打網站開共學網站\n'+SITE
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
