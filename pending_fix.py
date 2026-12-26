# -*- coding: utf-8 -*-
"""Fix stuck pending assignment confirmation (2026-12-24 screenshot flow).
Installed from app.py top; wraps handle() lazily on first request so it
sits above every later layer. Discussion state stays in proj; AI Q&A
memory is untouched here and only enters discussion via existing flow.
"""
import re
import requests
from flask import jsonify

BOT_NAMES = ('共學小幫手', '小幫手')
PLACEHOLDER = '整理目前討論內容'

def install(app, G):
    def clean(t):
        f = G.get('_sm_clean_text')
        try:
            return f(t or '') if f else (t or '').strip()
        except Exception:
            return (t or '').strip()

    def ctx(key):
        st, proj = G['_sm_ensure'](key)
        a = str(proj.get('assignments') or '')
        if PLACEHOLDER in a or a.strip() in ('智慧分工（待確認）', '待確認'):
            proj['assignments'] = ''
            proj['pending_assignment'] = False
            if proj.get('pending_action') == 'modify':
                proj['pending_action'] = ''
            if not (proj.get('dx2') or {}).get('awaiting'):
                proj['dx2'] = {}
        if not isinstance(proj.get('dx2'), dict):
            proj['dx2'] = {}
        return st, proj

    def save(st, proj, user_text=None, reply=None):
        try:
            ap = G.get('_sm_append')
            if ap and user_text:
                ap(proj, 'user', user_text)
            if ap and reply:
                ap(proj, 'assistant', reply)
        except Exception:
            pass
        try:
            G['_sm_sync'](st, proj)
        except Exception:
            pass
        try:
            G['_save_state']()
        except Exception:
            pass

    def parse_assignments(text, sender):
        t = text or ''
        for b in BOT_NAMES:
            t = t.replace('@' + b, ' ')
        pat = re.compile(r'(@([A-Za-z0-9_\-\u4e00-\u9fff]+)|我(?=\s*(?:負責|來做|做|處理)))\s*(?:負責|來做|做|處理)?\s*')
        ms = list(pat.finditer(t))
        out = []
        for i, m in enumerate(ms):
            name = m.group(2) or (sender or '我')
            if name in BOT_NAMES:
                continue
            end = ms[i + 1].start() if i + 1 < len(ms) else len(t)
            task = t[m.end():end].strip(' \t\r\n，。,；;、：:')
            task = re.sub(r'(就好|謝謝|喔|哦)+$', '', task).strip()
            if not task or len(task) > 60:
                continue
            out = [x for x in out if x[0] != name]
            out.append([name, task])
        return out

    def fmt(items):
        return '\n'.join('@%s 負責%s' % (n, t) for n, t in items)

    def current_items(proj):
        items = (proj.get('dx2') or {}).get('items') or []
        if items:
            return items
        a = str(proj.get('assignments') or '').strip()
        return parse_assignments(a, None) if a else []

    def status_reply(proj, asked_change=False):
        dx = proj.get('dx2') or {}
        items = current_items(proj)
        a = str(proj.get('assignments') or '').strip()
        dx['status_n'] = int(dx.get('status_n') or 0) + 1
        proj['dx2'] = dx
        if dx.get('awaiting') == 'edit':
            head = '還沒改，我正在等你的修改內容。' if asked_change else '我在等修改內容，直接打就好。'
            cur = ('目前分工是：\n' + fmt(items)) if items else ('目前還沒有明確分工。' if not a else '目前是：\n' + a)
            return head + '\n' + cur + '\n例如直接打：@MILLI 負責海報製作 我負責影片製作，我收到就直接套用。'
        if items or a:
            body = fmt(items) if items else a
            if dx.get('confirmed'):
                return '目前狀態：分工已確認。\n' + body + '\n下一步可以打「拆任務」看任務，或直接打新的分工我會更新；回2也可以再改。'
            head = '改了，目前改到這裡：' if (asked_change and dx.get('edited')) else ('還沒改，目前待你確認的是：' if asked_change else '目前狀態：有一份分工等你確認。')
            return head + '\n' + body + '\n回1確認並拆下一步任務，回2後直接打修改內容。'
        if asked_change:
            return '還沒改，因為目前沒有明確的分工內容可以改（卡住的舊待確認我已清掉）。直接打誰負責什麼，例如 @MILLI 負責海報製作 我負責影片製作，我就照這個更新。'
        return '目前狀態：沒有待確認的分工，也沒有卡住的流程。下一步可以直接打分工（例如 @MILLI 負責海報製作 我負責影片製作），或 @我 加上問題，我會查證後回答。'

    def apply_items(st, proj, items, user_text):
        proj['assignments'] = fmt(items)
        proj['pending_assignment'] = True
        proj['pending_action'] = ''
        proj['dx2'] = {'items': items, 'awaiting': 'confirm', 'edited': True, 'confirmed': False}
        reply = '已更新分工：\n' + fmt(items) + '\n回1確認，我就拆下一步任務；要再改回2，然後直接打修改內容。'
        save(st, proj, user_text, reply)
        return reply

    def confirm(st, proj, user_text):
        items = current_items(proj)
        a = str(proj.get('assignments') or '').strip()
        if not items and not a:
            reply = status_reply(proj)
            save(st, proj, user_text, reply)
            return reply
        proj['pending_assignment'] = False
        proj['pending_action'] = ''
        proj['confirmed'] = True
        dx = dict(proj.get('dx2') or {})
        dx.update({'awaiting': '', 'confirmed': True, 'items': items})
        proj['dx2'] = dx
        if items:
            lines = []
            for name, task in items:
                lines.append('@%s %s：先列出需要的素材與規格，完成第一版後貼回群組確認，再依回饋修到定版。' % (name, task))
            proj['tasks'] = '\n'.join(lines)
            reply = '已確認分工（以最新修改為準）：\n' + fmt(items) + '\n下一步任務：\n' + proj['tasks']
        else:
            reply = '已確認：\n' + a + '\n下一步：請負責人先完成第一版，貼回群組確認後再修到定版。'
        save(st, proj, user_text, reply)
        return reply

    def verified_sources(query):
        out = []
        try:
            raw = G['_search_web'](query, 5) or ''
        except Exception:
            raw = ''
        for line in str(raw).splitlines():
            m = re.search(r'https?://[^\s）)]+', line)
            if not m:
                continue
            url = m.group(0).rstrip('。.,')
            try:
                r = requests.get(url, timeout=5, headers={'User-Agent': 'Mozilla/5.0'}, allow_redirects=True)
                if r.status_code >= 400:
                    continue
            except Exception:
                continue
            title = re.sub(r'https?://\S+', '', line).replace('【來源】', '').strip(' -：:')
            out.append((title[:60] or url, url))
            if len(out) >= 3:
                break
        return out

    def fix_factual(reply, query, proj):
        if not isinstance(reply, str) or not reply.strip():
            return reply
        parts = re.split(r'(?<=[。！？\n])', reply)
        parts = [p for p in parts if not ('Google' in p and re.search(r'搜尋|自己|去查|查一下', p))]
        reply = ''.join(parts).strip()
        factual = bool(re.match(r'^(搜尋|查詢|查|研究|找資料)', query or '')) or '定義' in (query or '') or '是什麼' in (query or '')
        if not factual:
            try:
                factual = G['_sm_classify'](query, proj) == 'rigorous'
            except Exception:
                factual = False
        try:
            if G.get('_pf_verify_urls'):
                reply = G['_pf_verify_urls'](reply)
        except Exception:
            pass
        if factual and 'http' not in reply:
            src = verified_sources(query)
            if src:
                reply += '\n\n來源（已驗證可開啟）：\n' + '\n'.join('- %s %s' % s for s in src)
            else:
                reply += '\n\n（我目前查不到可驗證的來源，所以不附未驗證連結；上面內容請先當未確認。）'
        return reply

    def wrap():
        if G.get('_dx2_wrapped') or 'handle' not in G:
            return
        prev = G['handle']
        G['_dx2_wrapped'] = True

        def handle(text, group=False, sender=None, mentioned=None):
            raw = text or ''
            cur = G.get('CURRENT') or {}
            key = cur.get('key') or 'default'
            sender_name = sender or cur.get('name')
            try:
                st, proj = ctx(key)
            except Exception:
                return prev(text, group=group, sender=sender, mentioned=mentioned)
            if str(st.get('reply_policy') or '') == 'quiet':
                return prev(text, group=group, sender=sender, mentioned=mentioned)
            c = clean(raw)
            dx = proj.get('dx2') or {}
            awaiting = dx.get('awaiting')
            has_pending = bool(awaiting or proj.get('pending_assignment') or dx.get('items'))
            mention_only = (not c) and any(('@' + b) in raw for b in BOT_NAMES)
            if mention_only:
                reply = status_reply(proj)
                save(st, proj, raw, reply)
                return reply
            asked_change = bool(re.search(r'(你)?改(了|好|完)?(了)?嗎|改好了沒|有改嗎', c))
            if asked_change or c in ('?', '？', '??', '？？'):
                if asked_change or has_pending or mentioned or not group:
                    reply = status_reply(proj, asked_change=asked_change)
                    save(st, proj, raw, reply)
                    return reply
            if c in ('1', '１', '確認', '確認分工', '1確認') and has_pending:
                return confirm(st, proj, raw)
            if c in ('2', '２', '修改', '修改分工', '2修改') and (has_pending or mentioned or not group):
                dx = dict(dx)
                dx['awaiting'] = 'edit'
                dx['confirmed'] = False
                if not dx.get('items'):
                    dx['items'] = current_items(proj)
                proj['dx2'] = dx
                proj['pending_assignment'] = True
                proj['pending_action'] = 'modify'
                reply = '好，請直接打修改內容，我收到就直接套用，不會再問一次。例如：@MILLI 負責海報製作 我負責影片製作'
                save(st, proj, raw, reply)
                return reply
            items = parse_assignments(c, sender_name)
            explicit = bool(items) and '負責' in c and (awaiting == 'edit' or has_pending or len(items) >= 2 or c.startswith('@') or c.startswith('我負責'))
            if explicit:
                return apply_items(st, proj, items, raw)
            if awaiting == 'edit' and c:
                if re.search(r'什麼|嗎[？?]?$|為什麼|怎麼', c) and len(c) < 40:
                    reply = status_reply(proj)
                    save(st, proj, raw, reply)
                    return reply
                old = str(proj.get('assignments') or '').strip()
                proj['assignments'] = (old + '\n修改：' + c).strip() if old else c
                proj['pending_assignment'] = True
                proj['pending_action'] = ''
                proj['dx2'] = {'items': current_items(proj), 'awaiting': 'confirm', 'edited': True, 'confirmed': False}
                reply = '已套用你的修改：\n' + proj['assignments'] + '\n回1確認，我就拆下一步任務；要再改回2。'
                save(st, proj, raw, reply)
                return reply
            result = prev(text, group=group, sender=sender, mentioned=mentioned)
            if isinstance(result, tuple) and result:
                fixed = fix_factual(result[0], c, proj)
                return (fixed,) + tuple(result[1:])
            return fix_factual(result, c, proj) if isinstance(result, str) else result

        G['handle'] = handle

    app.before_request(wrap)

    @app.route('/selftest-pending')
    def selftest_pending():
        wrap()
        key = '__dx2_selftest__'
        cur = G.setdefault('CURRENT', {})
        old = dict(cur)
        steps = []
        try:
            G.get('STATES', {}).pop(key, None)
            cur['key'] = key
            cur['name'] = '使用者'
            st, proj = G['_sm_ensure'](key)
            proj['mode'] = 'discussion'
            proj['assignments'] = '智慧分工（待確認）待確認：整理目前討論內容，確認後我再拆任務'
            proj['pending_assignment'] = True
            proj['memory'] = [{'role': 'user', 'content': '剩食的定義是什麼'}]
            proj['ai_memory'] = [{'role': 'assistant', 'content': '剩食定義舊主題'}]
            msgs = ['你改了嗎', '？', '2', '@MILLI 負責海報製作 我負責影片製作', '1', '@共學小幫手']
            for m in msgs:
                r = G['handle'](m, group=True, sender='使用者', mentioned=('共學小幫手' in m))
                if isinstance(r, tuple):
                    r = r[0]
                steps.append({'input': m, 'reply': r})
            replies = [s['reply'] or '' for s in steps]
            checks = {
                'no_old_topic': all('剩食' not in r for r in replies),
                'no_google': all('Google' not in r for r in replies),
                'no_placeholder': all(PLACEHOLDER not in r for r in replies),
                'asked_change_answered': '還沒改' in replies[0],
                'question_status': '等' in replies[1] or '目前' in replies[1],
                'edit_prompt': '直接打修改內容' in replies[2],
                'edit_applied': 'MILLI' in replies[3] and '海報製作' in replies[3] and '使用者' in replies[3] and '影片製作' in replies[3],
                'confirm_latest': '已確認' in replies[4] and 'MILLI' in replies[4] and '影片製作' in replies[4] and '下一步任務' in replies[4],
                'mention_status': '目前狀態' in replies[5] and 'MILLI' in replies[5],
                'not_repeated': len(set(replies)) == len(replies),
            }
            return jsonify({'pass': all(checks.values()), 'checks': checks, 'steps': steps})
        finally:
            G.get('STATES', {}).pop(key, None)
            cur.clear()
            cur.update(old)
            try:
                G['_save_state']()
            except Exception:
                pass

# _sm_ensure returns st only; proj lives in st['project_state'].
_orig_install = install
class _G(dict):
    def __init__(s, real):
        object.__setattr__(s, '_real', real)
    def __getitem__(s, k):
        if k == '_sm_ensure':
            orig = s._real[k]
            return lambda key: (lambda st: (st, st.setdefault('project_state', {})))(orig(key))
        return s._real[k]
    def __setitem__(s, k, v):
        s._real[k] = v
    def get(s, k, d=None):
        return s[k] if k in s._real else d
    def setdefault(s, k, d=None):
        return s._real.setdefault(k, d)
    def __contains__(s, k):
        return k in s._real
def install(app, G):
    _orig_install(app, _G(G))


# Keep @names and question marks intact: only strip bot mention.
class _G2(_G):
    def __getitem__(s, k):
        if k == '_sm_clean_text':
            return lambda t: re.sub(r'@(?:共學小幫手|小幫手)', '', t or '').strip()
        return super().__getitem__(k)
    def get(s, k, d=None):
        if k == '_sm_clean_text':
            return s[k]
        return super().get(k, d)
def install(app, G):
    _orig_install(app, _G2(G))


# Bare question mark always gets current status; never crash to old layer.
_prev_install = install
def install(app, G):
    _prev_install(app, G)
    def wrap2():
        if G.get('_dx3_wrapped') or not G.get('_dx2_wrapped'):
            return
        G['_dx3_wrapped'] = True
        orig = G['handle']
        def handle(text, group=False, sender=None, mentioned=None):
            if (text or '').strip() in ('？', '?', '？？', '??'):
                return orig('@共學小幫手', group=group, sender=sender, mentioned=True)
            try:
                return orig(text, group=group, sender=sender, mentioned=mentioned)
            except Exception:
                import traceback; traceback.print_exc()
                return orig('@共學小幫手', group=group, sender=sender, mentioned=True)
        G['handle'] = handle
    app.before_request(wrap2)


# Bare 2 also enters edit mode even if stale pending was cleared.
_prev_install2 = install
def install(app, G):
    _prev_install2(app, G)
    def wrap3():
        if G.get('_dx4_wrapped') or not G.get('_dx3_wrapped'):
            return
        G['_dx4_wrapped'] = True
        orig = G['handle']
        def handle(text, group=False, sender=None, mentioned=None):
            if (text or '').strip() in ('2', '２', '修改', '修改分工', '2修改'):
                return orig('@共學小幫手 ' + text.strip(), group=group, sender=sender, mentioned=True)
            return orig(text, group=group, sender=sender, mentioned=mentioned)
        G['handle'] = handle
    app.before_request(wrap3)
# v2 marker
import random as _random
_V2_OUTLINE_B=[('確認目錄','確認目錄'),('修改目錄','修改目錄')]
_V2_ASSIGN_B=[('確認分工','確認分工'),('修改分工','修改分工')]
_V2_DONE_B=[('任務進度','任務進度'),('修改分工','修改分工')]
_V2_METHOD_B=[('按照目錄分','按照目錄分'),('自動抽籤','分工抽籤'),('依討論內容分','依討論分工'),('自己指定','自己指定分工')]
_V2_LOTTERY_B=[('確認分工','確認分工'),('重新抽籤','分工抽籤'),('修改分工','修改分工')]
_V2_SPLIT_B=[('兩人平分','分帳平分'),('不用分，我自己出','分帳不用分'),('指定分攤','分帳指定')]
_V2_EXPENSE_B=[('查看結算','結算'),('再記一筆','記帳')]
_V2_DECISION={'確認目錄','修改目錄','確認分工','修改分工','按照目錄分','自動抽籤','依討論內容分','自己指定','重新抽籤','兩人平分','不用分，我自己出','指定分攤','繼續目前分工','重新分工','重新開始討論','確定重新開始','取消'}
def _v2_flex(text,buttons):
 btns=[{'type':'button','style':'primary' if i==0 else 'secondary','action':{'type':'message','label':str(l)[:20],'text':str(t)[:300]}} for i,(l,t) in enumerate(buttons or []) if l and t]
 if not btns: raise ValueError('no buttons')
 alt=(str(text or '請點選項').strip().splitlines() or ['請點選項'])[0][:400]
 return {'type':'flex','altText':alt,'contents':{'type':'bubble','body':{'type':'box','layout':'vertical','contents':[{'type':'text','text':'點下方按鈕就好','weight':'bold','wrap':True}]},'footer':{'type':'box','layout':'vertical','spacing':'sm','contents':btns}}}
def _v2_install(app,G):
 def clean(t):
  f=G.get('_sm_clean_text')
  try: return f(t or '') if f else (t or '').strip()
  except Exception: return (t or '').strip()
 def ctx(key): return G['_sm_ensure'](key)
 def save(st):
  try: G['_sm_save_state'](st)
  except Exception: pass
 def strip_bad(text,sender=''):
  out=[];seen=set()
  for ln in str(text or '').splitlines():
   s=ln.strip()
   if re.search(r'回\s*[12１２]|請回\s*[12]',s): continue
   if '確認後我再拆任務' in s and ('已確認' in str(text) or '分工完成' in str(text)): continue
   s=s.replace('@使用者',('@'+sender) if sender else '你')
   if '午餐120' in s or '午餐 120' in s: s='記帳範例：記帳 海報影印 300 我先付'
   if s and s in seen: continue
   seen.add(s);out.append(s)
  return '\n'.join(out).strip()
 def parse_items(raw):
  items=[]
  for ln in str(raw or '').splitlines():
   s=ln.strip().lstrip('-•* ')
   m=re.match(r'@?([^：:\s]{1,30})\s*[:：]\s*(.+)$',s) or re.match(r'@?([^\s]{1,30})\s*負責\s*(.+)$',s)
   if m and m.group(1) not in ('智慧分工','分工','待確認分工','已確認分工','抽籤結果','目錄','主題'): items.append((m.group(1).strip(),m.group(2).strip()))
  return items
 def names(proj,sender=''):
  res=[];seen=set()
  def add(n):
   n=str(n or '').strip().lstrip('@')
   if n and n.lower() not in seen and n not in BOT_NAMES and n not in ('待確認','使用者','我','你') and len(n)<=30: seen.add(n.lower());res.append(n)
  for m in proj.get('members') or []: add(m.get('name') if isinstance(m,dict) else m)
  dx=proj.get('dx2') or {}
  for it in dx.get('items') or []:
   if isinstance(it,(list,tuple)) and it: add(it[0])
   elif isinstance(it,dict): add(it.get('name') or it.get('owner'))
  for n,_t in parse_items(proj.get('assignments')): add(n)
  blob=str(proj.get('assignments') or '')+'\n'+str(proj.get('outline') or '')+'\n'+str(dx.get('outline') or '')
  for a,b in re.findall(r'([A-Za-z][A-Za-z0-9_-]{0,20})\s*(?:與|和|、|/|,)\s*([A-Za-z][A-Za-z0-9_-]{0,20})',blob): add(a);add(b)
  for n in re.findall(r'@([A-Za-z][A-Za-z0-9_-]{0,20})',blob): add(n)
  add(sender);return res
 def outline_items(proj):
  dx=proj.get('dx2') or {};raw=str(proj.get('outline') or dx.get('outline') or '');items=[]
  for ln in raw.splitlines():
   s=re.sub(r'^[\s\-•*]*(?:\d+[.、)]\s*)?','',ln).strip();s=re.sub(r'^(目錄|大綱|主題)[:：]\s*','',s)
   if s and s not in ('目錄','大綱') and '待確認' not in s: items.append(s)
  if len(items)==1 and '、' in items[0] and '：' not in items[0]: items=[x.strip() for x in items[0].split('、') if x.strip()]
  return items
 def valid_items(proj): return [(n,t) for n,t in parse_items(proj.get('assignments')) if n!='待確認' and not t.startswith('待確認')]
 def fmt(items): return '\n'.join('%s：%s'%(n,t) for n,t in items)
 def set_pending(proj,items):
  proj['assignments']=fmt(items);proj['pending_assignment']=True;proj['confirmed']=False;proj['pending_action']=''
  dx=proj.get('dx2') if isinstance(proj.get('dx2'),dict) else {};dx['items']=[[n,t] for n,t in items];proj['dx2']=dx
 def ledger(proj):
  v=proj.get('ledger')
  if not isinstance(v,list): v=[];proj['ledger']=v
  return v
 def debts(proj):
  rows=[]
  for e in ledger(proj):
   if isinstance(e,dict) and e.get('status') in ('split','custom') and not e.get('settled'):
    for n,amt in (e.get('shares') or {}).items():
     if n!=e.get('payer') and int(amt)>0: rows.append((e,n,int(amt)))
  return rows
 def equal_shares(total,people):
  base=total//len(people);rem=total-base*len(people)
  return {p:base+(1 if i<rem else 0) for i,p in enumerate(people)},base,rem
 def expense_reply(e):
  lines=['已記錄：%s %d 元，%s 先付'%(e['item'],e['amount'],e['payer'])]
  if e.get('status')=='pending_split': lines.append('要怎麼分？點下方按鈕就好')
  elif e.get('status')=='no_split': lines.append('不用分，%s 自己出，不產生欠款'%e['payer'])
  else:
   sh=e.get('shares') or {};vals=list(sh.values())
   if vals and max(vals)-min(vals)<=1: lines.append('每人應付 %d 元%s'%(vals[0],'（奇數差額 1 元由前 %d 人多付 1 元）'%sum(1 for v in vals if v==max(vals)) if max(vals)!=min(vals) else ''))
   else: lines.append('分攤：'+'、'.join('%s %d 元'%(k,v) for k,v in sh.items()))
   for n,amt in sh.items():
    if n!=e['payer'] and amt: lines.append('%s 給 %s %d 元'%(n,e['payer'],amt))
  return '\n'.join(lines)
 def apply_split(proj,st,e,mode,people=None,shares=None):
  if mode=='no': e['status']='no_split';e['shares']={e['payer']:e['amount']}
  elif mode=='custom': e['status']='custom';e['shares']=shares
  else: e['status']='split';e['shares'],_b,_r=equal_shares(e['amount'],people)
  proj['pending_action']='';save(st)
  return expense_reply(e),(_V2_EXPENSE_B if mode!='no' else [('查看結算','結算'),('再記一筆','記帳')])
 def parse_shares(text,sender,known):
  shares={}
  for name,amt in re.findall(r'(@?[A-Za-z][A-Za-z0-9_-]{0,20}|我)\s*(\d+)\s*元?',text):
   n=sender if name=='我' else name.lstrip('@')
   canon=next((k for k in known if k.lower()==n.lower()),n);shares[canon]=int(amt)
  return shares
 def handle4(orig,text,group=False,sender=None,mentioned=None,*a,**kw):
  cur=G.get('CURRENT') or {};key=cur.get('key') or 'default';sender=str(sender or cur.get('name') or '').strip()
  if sender in ('使用者',''): sender=cur.get('name') or sender
  st,proj=ctx(key);t=clean(text);core=re.sub(r'^@?(共學小幫手|小幫手)\s*','',t).strip()
  if proj.get('quiet') or proj.get('quiet_mode') or proj.get('silent'):
   return orig(text,group,sender,mentioned,*a,**kw)
  known=names(proj,sender)
  def ask_method(prefix=''):
   proj['pending_action']='choose_assign_method';save(st)
   return ((prefix+'\n') if prefix else '')+'想怎麼分工？點下方按鈕就好',_V2_METHOD_B
  # rescue / restart
  if core in ('卡住了','重置','重新開始','卡住'):
   items=valid_items(proj);status='目前已確認分工：\n'+fmt(items) if proj.get('confirmed') and items else ('目前待確認分工：\n'+fmt(items) if proj.get('pending_assignment') and items else '目前還沒有確認好的分工')
   return status+'\n想怎麼繼續？點下方按鈕就好',[('繼續目前分工','分工'),('重新分工','重新分工'),('重新開始討論','重新開始討論')]
  if core=='重新開始討論':
   proj['pending_action']='confirm_restart';save(st)
   return '確定要重新開始討論嗎？目前目錄與分工會清掉，成員和記帳保留。點下方按鈕就好',[('確定重新開始','確定重新開始討論'),('取消','分工')]
  if core=='確定重新開始討論':
   for k in ('outline','assignments','topic'): proj[k]=''
   for k in ('pending_outline','outline_confirmed','pending_assignment','confirmed'): proj[k]=False
   proj['tasks']=[];proj['dx2']={};proj['pending_action']='';save(st)
   return '好，重新開始。先講這次要做的主題，或點下方按鈕就好',[('智慧分工','分工'),('討論統整','討論統整'),('使用說明','使用說明')]
  if core in ('使用說明','說明','功能','幫助','help','Help'):
   return '我可以幫忙：分工（可按照目錄分或自動抽籤）、共同支出記帳分帳、潤詞、AI問答、討論統整。\n範例：記帳 海報影印 300 我先付\n點下方按鈕就好',[('智慧分工','分工'),('記帳','記帳'),('討論統整','討論統整'),('AI問答','AI問答')]
  # expense split choices / custom
  pend=next((e for e in reversed(ledger(proj)) if isinstance(e,dict) and e.get('status')=='pending_split'),None)
  if core in ('分帳平分','兩人平分') and pend:
   people=known[:]
   if pend['payer'] not in people: people=[pend['payer']]+people
   if len(people)<2: return '還不知道要跟誰平分，請打名字，例如：我和MILLI平分',_V2_SPLIT_B
   return apply_split(proj,st,pend,'equal',people=people)
  if core in ('分帳不用分','不用分，我自己出') and pend: return apply_split(proj,st,pend,'no')
  if core in ('分帳指定','指定分攤') and pend:
   proj['pending_action']='expense_custom';save(st)
   return '請打誰分多少，例如：我200、MILLI100（總額 %d 元）'%pend['amount'],[('兩人平分','分帳平分'),('不用分，我自己出','分帳不用分')]
  if proj.get('pending_action')=='expense_custom' and pend and re.search(r'\d',core):
   shares=parse_shares(core,sender,known);tot=sum(shares.values())
   if not shares or tot!=pend['amount']:
    return '分攤加總 %d 元，跟總額 %d 元差 %d 元，我先不硬算。請再打一次誰分多少。'%(tot,pend['amount'],pend['amount']-tot),_V2_SPLIT_B
   return apply_split(proj,st,pend,'custom',shares=shares)
  if core in ('結算','查帳','查看結算'):
   rows=debts(proj);lines=[]
   if rows:
    lines.append('未結清：')
    for e,n,amt in rows: lines.append('%s（%d 元，%s 先付）：%s 給 %s %d 元'%(e['item'],e['amount'],e['payer'],n,e['payer'],amt))
   else: lines.append('目前沒有未結清欠款')
   if core=='查帳':
    others=[e for e in ledger(proj) if isinstance(e,dict) and e.get('status') in ('no_split','pending_split')]
    if others: lines.append('已記錄（不用分／待確認分攤）：'+'、'.join('%s %d 元'%(e['item'],e['amount']) for e in others))
   return '\n'.join(lines),[('已結清','已結清'),('再記一筆','記帳')] if rows else _V2_EXPENSE_B
  if core in ('已結清','已還','結清'):
   rows=debts(proj)
   for e,_n,_amt in rows: e['settled']=True;e['status']='settled'
   save(st)
   return ('已標記結清，目前已無未結清欠款' if rows else '目前已無未結清欠款'),_V2_EXPENSE_B
  if core=='記帳':
   return '記共同支出這樣打：記帳 海報影印 300 我先付\n也可以：記帳 影印費 180 @MILLI 先付',_V2_EXPENSE_B
  is_exp=core.startswith('記帳') or (mentioned and '先付' in core and re.search(r'\d',core)) or bool(re.match(r'^.+?(費|影印|海報)\s*\d+\s*(我|@?\S+)?先付',core))
  if is_exp and re.search(r'\d',core):
   body=re.sub(r'^記帳\s*','',core)
   payer=sender;payer_note='（先付者預設為你）'
   m=re.search(r'@([A-Za-z][A-Za-z0-9_-]*)\s*先付',body) or re.search(r'([A-Za-z][A-Za-z0-9_-]*)\s*先付',body)
   if '我先付' in body: payer=sender;payer_note=''
   elif m: payer=next((k for k in known if k.lower()==m.group(1).lower()),m.group(1));payer_note=''
   nums=[int(x) for x in re.findall(r'(\d+)\s*元?',body)]
   total=nums[0] if nums else 0
   item=re.split(r'\d',body)[0].strip(' ，,、:：') or '共同支出'
   item=re.sub(r'(@?\S+)?先付.*$','',item).strip() or '共同支出'
   e={'item':item,'amount':total,'payer':payer,'shares':{},'status':'pending_split','settled':False}
   if re.search(r'不用分|我自己出|只算我的|自己出',body):
    ledger(proj).append(e);r=apply_split(proj,st,e,'no');return r[0]+payer_note,r[1]
   shares=parse_shares(re.sub(r'^.*?先付','',body),sender,known)
   shares={k:v for k,v in shares.items() if not (k==payer and v==total and len(shares)==1)}
   if len(shares)>=2:
    if sum(shares.values())!=total: return '分攤加總 %d 元，跟總額 %d 元差 %d 元，我先不硬算，也還沒記錄。請確認誰分多少。'%(sum(shares.values()),total,total-sum(shares.values())),_V2_SPLIT_B
    ledger(proj).append(e);return apply_split(proj,st,e,'custom',shares=shares)
   if '平分' in body or re.search(r'(只分|分給|和.+分)',body):
    people=[]
    if re.search(r'我\s*和|和我',body) or '我和' in body: people.append(sender)
    for k in known:
     if k.lower() in body.lower() and k not in people: people.append(k)
    if payer not in people and not people: people=known[:]
    if len(people)>=2:
     ledger(proj).append(e);r=apply_split(proj,st,e,'equal',people=people);return r[0]+payer_note,r[1]
   ledger(proj).append(e);save(st)
   return expense_reply(e)+payer_note,_V2_SPLIT_B
# assign
  items_now=valid_items(proj)
  if any(k in core for k in ('我的工作','我負責什麼','我的任務','我做什麼')) and items_now:
   mine=[t for n,t in items_now if n.lower()==sender.lower()]
   btn=_V2_ASSIGN_B if proj.get('pending_assignment') else [('修改分工','修改分工')]
   if mine: return '%s，你負責：%s'%(sender,'、'.join(mine)),btn
   return '目前還沒排到你（%s）。目前分工：\n%s\n點下方按鈕就好'%(sender,fmt(items_now)),[('修改分工','修改分工')]
  if core in ('重新分工','重分','重新抽籤分工'):
   proj['confirmed']=False;proj['pending_assignment']=False;save(st);return ask_method('好，重新分工。')
  def do_assign(mode):
   ol=outline_items(proj)
   if not ol: return '還沒有目錄項目，先討論出目錄，我再幫忙分工。',[('討論統整','討論統整'),('使用說明','使用說明')]
   if len(known)<2: return '目前只知道 %s 一個人，還有誰一起分？請對方在群組講一句話，或直接打名字。'%(known[0] if known else sender),[('自己指定','自己指定分工')]
   seq=ol[:]
   if mode=='lottery': _random.shuffle(seq)
   if mode=='discussion':
    hist=str(proj.get('history') or proj.get('log') or proj.get('discussion') or proj.get('messages') or '')
    counts={k:0 for k in known};assigned=[]
    for it in seq:
     score={k:sum(1 for ln in hist.splitlines() if k.lower() in ln.lower() and any(w in ln for w in [it[i:i+2] for i in range(max(0,len(it)-1))])) for k in known}
     pick=max(known,key=lambda k:(score[k],-counts[k]));counts[pick]+=1;assigned.append((pick,it))
    set_pending(proj,assigned);save(st)
    return '依討論內容分的分工（待確認）：\n'+fmt(assigned)+'\n點下方按鈕就好',_V2_ASSIGN_B
   assigned=[(known[i%len(known)],it) for i,it in enumerate(seq)];set_pending(proj,assigned);save(st)
   if mode=='lottery': return '抽籤結果（待確認）：\n'+fmt(assigned)+'\n點下方按鈕就好',_V2_LOTTERY_B
   return '按照目錄分的分工（待確認）：\n'+fmt(assigned)+'\n點下方按鈕就好',_V2_ASSIGN_B
  if core in ('按照目錄分',): return do_assign('outline')
  if core in ('分工抽籤','抽籤分工','自動抽籤','重新抽籤'): return do_assign('lottery')
  if core in ('依討論分工','依討論內容分'): return do_assign('discussion')
  if core in ('自己指定分工','自己指定'):
   proj['pending_action']='modify';save(st)
   return '直接打誰負責什麼就好，例如：@MILLI 負責海報 影片。我會合併，保留其他人的工作。',[('修改分工','修改分工')]
  if core in ('確認目錄',) or (core=='1' and proj.get('pending_outline')):
   proj['pending_outline']=False;proj['outline_confirmed']=True;save(st);return ask_method('目錄確認好了。')
  if core in ('分工','智慧分工','誰做什麼','查看分工'):
   if proj.get('confirmed') and items_now: return '目前已確認分工：\n'+fmt(items_now),_V2_DONE_B
   if proj.get('pending_assignment') and items_now: return '目前待確認分工：\n'+fmt(items_now)+'\n點下方按鈕就好',_V2_ASSIGN_B
   if outline_items(proj): return ask_method()
  if core in ('確認分工','確認') or (core=='1' and proj.get('pending_assignment')):
   if proj.get('pending_assignment') or items_now:
    if not items_now: return ask_method('這份分工還沒排到人，不能直接確認。')
    proj['confirmed']=True;proj['pending_assignment']=False;proj['pending_action']=''
    proj['tasks']=[{'owner':n,'name':n,'task':t,'title':t,'done':False,'status':'todo'} for n,t in items_now];save(st)
    nxt='\n'.join('%s 下一步：先開始「%s」的第一小步'%(n,t.split('、')[0]) for n,t in items_now)
    return '分工確認好了：\n'+fmt(items_now)+'\n'+nxt,_V2_DONE_B
  if core in ('修改分工',) or (core=='2' and proj.get('pending_assignment')):
   proj['pending_action']='modify';save(st)
   return '直接打要改的就好，例如：@MILLI 負責海報 影片。我會保留其他人的工作。',_V2_ASSIGN_B if items_now else _V2_METHOD_B
  if core=='修改目錄' or (core=='2' and proj.get('pending_outline')):
   proj['pending_action']='modify_outline';save(st)
   return '直接打修改後的目錄就好。',_V2_OUTLINE_B
# merge+delegate
  mod=re.findall(r'@([^\s@：:，,、]+)\s*負責\s*([^\n，,；;]+)',core)
  if not mod and proj.get('pending_action')=='modify':
   mod=re.findall(r'(?:^|[\n，,；;])\s*@?([^\s@：:，,、]{1,30})\s*(?:負責|[:：])\s*([^\n，,；;]+)',core)
  if mod and (proj.get('pending_action')=='modify' or '@' in core):
   new=[]
   for n,t in mod:
    n=sender if n=='我' else next((k for k in known if k.lower()==n.lower()),n);t=t.strip()
    ex=next((x for x in new if x[0].lower()==n.lower()),None)
    if ex: new[new.index(ex)]=(ex[0],ex[1]+'、'+t)
    else: new.append((n,t))
   if re.search(r'只剩|其他取消|全部改成',core): merged=new
   else:
    merged=list(items_now)
    for n,t in new:
     idx=next((i for i,x in enumerate(merged) if x[0].lower()==n.lower()),None)
     if idx is None: merged.append((n,t))
     else: merged[idx]=(merged[idx][0],t)
   set_pending(proj,merged);save(st)
   return '已更新分工（待確認）：\n'+fmt(merged)+'\n點下方按鈕就好',_V2_ASSIGN_B
  res=orig(text,group,sender,mentioned,*a,**kw)
  if res is None: return None
  if isinstance(res,(list,tuple)) and len(res)==2 and isinstance(res[1],(list,tuple)): txt,btns=res[0],list(res[1])
  else: txt,btns=res,[]
  txt=strip_bad(txt,sender)
  st2,proj2=ctx(key)
  if not btns:
   if proj2.get('pending_outline'): btns=_V2_OUTLINE_B
   elif proj2.get('pending_assignment') and valid_items(proj2): btns=_V2_ASSIGN_B
   elif proj2.get('confirmed') and any(k in txt for k in ('分工','進度','狀態')): btns=_V2_DONE_B
   elif '潤詞' in txt and ('版' in txt): btns=[('用第一版','用第一版'),('用第二版','用第二版'),('用第三版','用第三版')]
   elif '模式' in txt and '討論模式' in txt: btns=[('討論模式','討論模式'),('安靜模式','安靜模式')]
   elif '記帳' in txt and ('海報' in txt or '影印' in txt): btns=_V2_EXPENSE_B
  btns=[b for b in btns if not re.search(r'回\s*[12]',str(b[0]))]
  return (txt,btns) if btns else txt
# selftest+register
 old_self=app.view_functions.get('selftest_pending')
 def selftest_v2():
  from flask import jsonify
  checks={};details={}
  try:
   old=old_self();data=old.get_json() if hasattr(old,'get_json') else {}
   if isinstance(data,dict):
    for k,v in (data.get('checks') or {}).items(): checks['old_'+k]=bool(v)
    details['old']=data
  except Exception as e: checks['old_selftest']=False;details['old_error']=str(e)
  key='__selftest_v2__';prev=G.get('CURRENT')
  try:
   st,proj=ctx(key);proj.clear();proj.update({'topic':'海報與影片','members':['Nzz','MILLI'],'outline':'1. 海報\n2. 影片\n3. 報告','pending_outline':True,'outline_confirmed':False,'assignments':'Nzz 與 MILLI','pending_assignment':False,'confirmed':False,'pending_action':'','ledger':[],'tasks':[],'dx2':{'items':[['Nzz','海報'],['MILLI','影片']]}});save(st)
   replies=[]
   def run(text,mentioned=True):
    G['CURRENT']={'key':key,'name':'Nzz'}
    r=G['handle'](text,True,'Nzz',mentioned);replies.append(r);return r
   def txt(r): return r[0] if isinstance(r,(list,tuple)) else str(r or '')
   def btn(r): return [b[0] for b in r[1]] if isinstance(r,(list,tuple)) and len(r)>1 else []
   r=run('確認目錄');checks['method_buttons']=all(x in btn(r) for x in ('按照目錄分','自動抽籤'))
   r=run('按照目錄分');checks['outline_assign_buttons']=all(x in btn(r) for x in ('確認分工','修改分工'));checks['no_pending_name_line']='待確認：' not in txt(r)
   r=run('修改分工');checks['modify_buttons']=bool(btn(r))
   r=run('@MILLI 負責海報 影片');checks['merge_keeps_nzz']='Nzz' in txt(r) and 'MILLI' in txt(r);checks['updated_assign_buttons']=all(x in btn(r) for x in ('確認分工','修改分工'))
   r=run('確認分工');checks['confirmed_buttons']=all(x in btn(r) for x in ('任務進度','修改分工'));checks['no_preconfirm_sentence']='確認後我再拆任務' not in txt(r)
   r=run('我的工作呢？',False);checks['my_work']='Nzz' in txt(r) and '負責' in txt(r)
   r=run('@共學小幫手 分工');checks['no_loop_confirmed']='已確認' in txt(r) and '待確認' not in txt(r)
   r=run('重新分工');checks['redo_asks_method']='自動抽籤' in btn(r)
   r=run('分工抽籤');checks['lottery_buttons']=all(x in btn(r) for x in ('確認分工','重新抽籤'))
   lines=[ln for ln in txt(r).splitlines() if '：' in ln];checks['lottery_each_once']=all(txt(r).count(x)==1 for x in ('海報','影片','報告'))
   from collections import Counter;cnt=Counter(ln.split('：')[0] for ln in lines);checks['lottery_balanced']=len(cnt)==2 and max(cnt.values())-min(cnt.values())<=1; details['lottery_reply']=txt(r); details['lottery_cnt']=dict(cnt)
   r=run('記帳 海報影印 300 我先付');checks['expense_ask_split']=all(x in btn(r) for x in ('兩人平分','不用分，我自己出'));checks['expense_no_debt_yet']='MILLI 給 Nzz' not in txt(r)
   r=run('分帳平分');checks['expense_split_150']='150' in txt(r) and 'MILLI 給 Nzz 150' in txt(r) and bool(btn(r))
   r=run('記帳 影印費 80 我先付 不用分');checks['expense_no_split']='不產生欠款' in txt(r)
   r=run('結算');checks['settle_lists_debt']='海報影印' in txt(r) and 'MILLI 給 Nzz 150' in txt(r);checks['settle_excludes_no_split']='影印費' not in txt(r)
   r=run('已結清');checks['settled_clears']='無未結清' in txt(r)
   r=run('結算');checks['settle_empty']='沒有未結清' in txt(r)
   r=run('卡住了');checks['rescue_buttons']=all(x in btn(r) for x in ('繼續目前分工','重新分工','重新開始討論'))
   r=run('使用說明');checks['help_no_lunch']='午餐' not in txt(r) and '海報影印' in txt(r) and bool(btn(r))
   checks['no_reply_number_text']=all(not re.search(r'回\s*[12]',txt(x)) for x in replies)
   fx=_v2_flex('測試',_V2_ASSIGN_B);checks['flex_structure']=fx['type']=='flex' and bool(fx.get('altText')) and len(fx['contents']['footer']['contents'])==2 and all(len(b['action']['label'])<=20 for b in fx['contents']['footer']['contents'])
   details['replies']=[txt(x) for x in replies]
  except Exception as e:
   import traceback;checks['v2_exception']=False;details['error']=traceback.format_exc()[-2000:]
  finally:
   try:
    st,_p=ctx(key)
    def purge(o):
     if isinstance(o,dict):
      o.pop(key,None)
      for v in list(o.values()): purge(v)
    purge(st);save(st)
   except Exception: pass
   G['CURRENT']=prev
  return jsonify({'pass':all(checks.values()) and bool(checks),'checks':checks,'details':details})
 if old_self: app.view_functions['selftest_pending']=selftest_v2
 def wrap4():
  if G.get('_v2_wrapped') or 'handle' not in G: return
  orig=G['handle'];G['handle']=lambda *a,**kw: handle4(orig,*a,**kw);G['_v2_flex']=_v2_flex
  if '_send_result' in G:
   osend=G['_send_result']
   def send4(*a,**kw):
    out=a[-1] if a else kw.get('out')
    try:
     if isinstance(out,(list,tuple)) and len(out)==2 and out[1] and any(b[0] in _V2_DECISION for b in out[1]):
      import requests as _rq
      msgs=[{'type':'text','text':str(out[0])[:4900]},_v2_flex(out[0],out[1])]
      resp=_rq.post('https://api.line.me/v2/bot/message/reply',headers={'Authorization':'Bearer '+str(G.get('TOKEN') or ''),'Content-Type':'application/json'},json={'replyToken':a[0],'messages':msgs},timeout=10)
      if resp.status_code==200: return None
    except Exception: pass
    return osend(*a,**kw)
   G['_send_result']=send4
  G['_v2_wrapped']=True
 app.before_request(wrap4)
_orig_install_v1=install
def install(app,G):
 _orig_install_v1(app,G);_v2_install(app,G)
_install_v2_prev=install
def install(app,G):
 _ens=G.get('_sm_ensure')
 if _ens:
  def _ens2(key,_e=_ens):
   r=_e(key)
   if isinstance(r,tuple): return r
   p=r.get('project_state') if isinstance(r,dict) else None
   if not isinstance(p,dict): p={};r['project_state']=p
   return r,p
  G['_sm_ensure']=_ens2
 _install_v2_prev(app,G)
def install(app,G):
 if '_ens_orig' not in G: G['_ens_orig']=G.get('_sm_ensure')
 _e=G['_ens_orig']
 def _ens2(key):
  r=_e(key)
  if isinstance(r,tuple): return r
  import inspect;fr=inspect.currentframe().f_back;code=fr.f_code if fr else None
  if code and code.co_name=='ctx' and code.co_firstlineno>380:
   p=r.get('project_state') if isinstance(r,dict) else None
   if not isinstance(p,dict): p={};r['project_state']=p
   return r,p
  return r
 G['_sm_ensure']=_ens2
 _orig_install_v1(app,G);_v2_install(app,G)
 def _wrap5():
  if G.get('_v2_wrapped') and not G.get('_v2_wrapped5') and 'handle' in G:
   _h=G['handle']
   def h5(*a,**kw):
    r=_h(*a,**kw)
    if isinstance(r,(list,tuple)) and r and isinstance(r[0],str): return (r[0].replace('抽籤結果（待確認）','抽籤結果（待確認）'),)+tuple(r[1:])
    return r
   G['handle']=h5;G['_v2_wrapped5']=True
 app.before_request(_wrap5)

_install_prev6=install
def install(app,G):
 _install_prev6(app,G)
 def _wrap6():
  if G.get('_v2_wrapped5') and not G.get('_v2_wrapped6') and 'handle' in G:
   _h=G['handle']
   def h6(text,*a,**kw):
    t=str(text or '');sender=str(a[1] if len(a)>1 else kw.get('sender') or (G.get('CURRENT') or {}).get('name') or '')
    if re.sub(r'^@?(共學小幫手|小幫手)\s*','',t).strip()=='': t='分工'
    t=re.sub(r'\s+我負責\s*','\n@%s 負責'%sender,t) if sender else t
    r=_h(t,*a,**kw)
    if isinstance(r,(list,tuple)) and r and isinstance(r[0],str): return (r[0].replace('分工確認好了：','已確認分工：'),)+tuple(r[1:])
    if isinstance(r,str): return r.replace('分工確認好了：','已確認分工：')
    return r
   G['handle']=h6;G['_v2_wrapped6']=True
 app.before_request(_wrap6)

_install_prev7=install
def install(app,G):
 _install_prev7(app,G)
 def _wrap7():
  if G.get('_v2_wrapped6') and not G.get('_v2_wrapped7') and 'handle' in G:
   _h=G['handle']
   def h7(*a,**kw):
    r=_h(*a,**kw)
    def fix(s): return s.replace('直接打要改的就好','直接打修改內容就好').replace('下一步：','下一步任務：').replace('目前已確認分工：','目前狀態：分工已確認\n')
    if isinstance(r,(list,tuple)) and r and isinstance(r[0],str): return (fix(r[0]),)+tuple(r[1:])
    if isinstance(r,str): return fix(r)
    return r
   G['handle']=h7;G['_v2_wrapped7']=True
 app.before_request(_wrap7)

# v8 roster awaiting topic fix
_install_prev8 = install
def install(app, G):
    _install_prev8(app, G)
    import os as _os
    ADMIN = ('參賽資格', '初賽時程', '評分標準', '獎項設定', '繳交重點')
    MODES = {'按照目錄分': 'outline', '分工抽籤': 'lottery', '自動抽籤': 'lottery', '抽籤分工': 'lottery', '重新抽籤': 'lottery', '依討論分工': 'outline', '依討論內容分': 'outline'}
    CANCEL_B = [('取消分工', '取消分工')]
    ASSIGN_B = [('確認分工', '確認分工'), ('修改分工', '修改分工')]
    LOTTERY_B = [('確認分工', '確認分工'), ('重新抽籤', '分工抽籤'), ('修改分工', '修改分工')]
    OUTLINE_B = [('確認目錄', '確認目錄'), ('修改目錄', '修改目錄')]
    def ctx(key):
        return G['_sm_ensure'](key)
    def save(st):
        for fn in ('_sm_save_state', '_save_state'):
            try:
                f = G.get(fn)
                if f:
                    f(st) if fn == '_sm_save_state' else f()
            except Exception:
                pass
    def clean_core(text):
        t = str(text or '').strip()
        return re.sub(r'^@?(共學小幫手|小幫手)[\s:：,，]*', '', t).strip()
    def members(proj):
        out = []
        for m in proj.get('members') or []:
            n = m.get('name') if isinstance(m, dict) else m
            n = str(n or '').strip().lstrip('@')
            if n and n not in BOT_NAMES and n not in out:
                out.append(n)
            if isinstance(m, dict) and n and (m.get('user_id') or m.get('userId')):
                proj.setdefault('member_ids', {})[n] = m.get('user_id') or m.get('userId')
        extra = list((proj.get('member_ids') or {}).keys()) + list((proj.get('member_roles') or {}).keys())
        dx = proj.get('dx2') if isinstance(proj.get('dx2'), dict) else {}
        for it in dx.get('items') or []:
            if isinstance(it, (list, tuple)) and it: extra.append(it[0])
        for ln in str(proj.get('assignments') or '').splitlines():
            if ':' in ln or '：' in ln: extra.append(re.split(r'[:：]', ln)[0])
            elif ln.strip(): extra += re.split(r'\s*(?:與|和|、|,)\s*', ln.strip())
        for n in extra:
            n = re.sub(r'（待確認）$', '', str(n or '').strip().lstrip('@')).strip()
            if n and n not in BOT_NAMES and n not in ('修改', '確認', '分工', '目錄', '抽籤結果', '按照目錄分的分工', '待確認', '使用者') and len(n) <= 30 and n not in out: out.append(n)
        proj['members'] = out
        return out
    def add_member(proj, name, user_id=None, role=None, confirmed=None):
        name = str(name or '').strip().strip('，。,；;、：:').lstrip('@')
        if not name or name in BOT_NAMES or name in ('我', '你', '使用者', '待確認') or len(name) > 30:
            return None
        ms = members(proj)
        canon = next((m for m in ms if m.lower() == name.lower()), name)
        if canon not in ms:
            ms.append(canon); proj['members'] = ms
        if user_id:
            proj.setdefault('member_ids', {})[canon] = user_id
        if role:
            proj.setdefault('member_roles', {})[canon] = role
        unc = proj.setdefault('member_unconfirmed', [])
        if confirmed is True or user_id:
            if canon in unc: unc.remove(canon)
        elif confirmed is False and canon not in unc:
            unc.append(canon)
        return canon
    def mentionees_for(text, cur, key):
        raw = []
        if isinstance(cur, dict):
            raw = cur.get('mentionees') or cur.get('mention') or []
            if isinstance(raw, dict): raw = raw.get('mentionees') or []
        if not raw:
            for ev in reversed(G.get('_v8_mentionees') or []):
                if ev.get('text') == text or (key and key in ev.get('ids', [])):
                    raw = ev.get('mentionees') or []; break
        out = []
        for m in raw or []:
            if not isinstance(m, dict) or m.get('isSelf'):
                continue
            name = m.get('name') or ''
            if not name and m.get('index') is not None and m.get('length'):
                name = str(text or '')[int(m['index']):int(m['index']) + int(m['length'])].lstrip('@').strip()
            if name and name not in BOT_NAMES:
                out.append({'name': name, 'user_id': m.get('userId') or m.get('user_id')})
        return out
    def blob(proj):
        parts = []
        for k in ('v8_discussion', 'topic', 'history', 'log', 'discussion', 'messages', 'memory', 'ai_memory'):
            v = proj.get(k)
            if v: parts.append(str(v))
        return '\n'.join(parts)
    def admin_explicit(core):
        return any(a in core for a in ADMIN) and any(k in core for k in ('整理', '統整', '目錄', '列出', '說明'))
    def topic_outline(proj, core=''):
        b = blob(proj) + '\n' + core
        if admin_explicit(core):
            return ['參賽資格與團隊成員', '初賽時程與繳交重點', '評分標準與獎項設定']
        if 'ADHD' in b.upper() or '執行功能' in b:
            return ['ADHD 執行功能卡點', 'LINE 討論統整與目錄', '智慧分工與第一個小步驟', '驗證與限制']
        topic = str(proj.get('topic') or '').strip()
        if topic and not any(a in topic for a in ADMIN):
            return [topic + '的背景與卡點', '討論統整與目錄', '智慧分工與第一個小步驟', '驗證與限制']
        return ['問題背景與卡點', '討論重點統整', '智慧分工與第一個小步驟', '驗證與限制']
    def outline_items(proj):
        items = []
        for ln in str(proj.get('outline') or '').splitlines():
            s = re.sub(r'^[\s\-•*]*(?:\d+[.、)]\s*)?', '', ln).strip()
            s = re.sub(r'^(目錄|大綱|主題)[:：]\s*', '', s)
            if s and s not in ('目錄', '大綱') and '待確認' not in s:
                items.append(s)
        return items
    def ensure_outline(proj, core=''):
        items = outline_items(proj)
        contaminated = any(any(a in it for a in ADMIN) for it in items)
        if not items or (contaminated and not admin_explicit(core)):
            items = topic_outline(proj, core)
            proj['outline'] = '\n'.join('%d. %s' % (i + 1, x) for i, x in enumerate(items))
        return items
    def display_name(proj, name):
        return name + '（待確認）' if name in (proj.get('member_unconfirmed') or []) and not (proj.get('member_ids') or {}).get(name) else name
    def do_assign(st, proj, mode):
        items = ensure_outline(proj); ms = members(proj); seq = items[:]
        if mode == 'lottery': _random.shuffle(seq)
        assigned = [(ms[i % len(ms)], it) for i, it in enumerate(seq)]
        proj['assignments'] = '\n'.join('%s：%s' % (n, t) for n, t in assigned)
        proj['pending_assignment'] = True; proj['confirmed'] = False; proj['pending_action'] = ''
        dx = proj.get('dx2') if isinstance(proj.get('dx2'), dict) else {}
        dx.update({'items': [[n, t] for n, t in assigned], 'awaiting': 'confirm', 'confirmed': False})
        proj['dx2'] = dx; save(st)
        head = '抽籤結果（待確認）' if mode == 'lottery' else '按照目錄分的分工（待確認）'
        lines = [('%s%s：%s' % ('@' if (proj.get('member_ids') or {}).get(n) else '', display_name(proj, n), t)) for n, t in assigned]
        unc = [n for n in ms if n in (proj.get('member_unconfirmed') or []) and not (proj.get('member_ids') or {}).get(n)]
        note = ('\n' + '、'.join(unc) + ' 尚未在群組講話，先列入分工並標待確認；對方講一句話或被正確標記後就能真標記。') if unc else ''
        return head + '\n' + '\n'.join(lines) + note + '\n點下方按鈕就好', (LOTTERY_B if mode == 'lottery' else ASSIGN_B)
    def ask_members(st, proj, mode, prefix=''):
        proj['pending_action'] = 'awaiting_members'; proj['v8_pending_mode'] = mode; save(st)
        known = '、'.join(members(proj)) or '你'
        mode_txt = '抽籤' if mode == 'lottery' else '按照目錄分'
        txt = (prefix + '\n' if prefix else '') + '好，先用「%s」。目前名單只有 %s，還差一位一起分。\n直接打名字，例如 MILLI，或請對方在群組講一句；打了我就立刻繼續分，不會再重問方式。' % (mode_txt, known)
        return txt, CANCEL_B
    def parse_names(core, ments):
        out = [(m['name'], m.get('user_id')) for m in ments]
        for n in re.findall(r'@([A-Za-z0-9_\-\u4e00-\u9fff]+)', core):
            if n not in BOT_NAMES and all(n.lower() != x[0].lower() for x in out): out.append((n, None))
        if out: return out
        s = re.sub(r'^(還有|另外|加入|加上|跟|和|與)\s*', '', core.strip())
        s = re.sub(r'[啊呀喔哦啦呢。！!？?\s]+$', '', s)
        s = re.sub(r'(一起分|一起|加入|分工)$', '', s).strip()
        parts = [p.strip().lstrip('@') for p in re.split(r'[、,，/]|\s+(?:和|與|跟)\s+|\s+', s) if p.strip()]
        bad = ('修改', '確認', '趕快分', '分工', '抽籤', '目錄', '確認', '取消', '為什麼', '怎麼', '什麼', '負責')
        if parts and len(parts) <= 4 and all(1 <= len(p) <= 30 and not any(b in p for b in bad) for p in parts):
            return [(p, None) for p in parts]
        return []
    def roster_parse(core, ments):
        if not re.search(r'團隊人數|隊長|隊員|組員|成員名單|團隊成員|名單是|我們有', core): return []
        uid_by_name = {m['name'].lower(): m.get('user_id') for m in ments}; out = []
        for role, name in re.findall(r'(隊長|隊員|組員|成員)\s*[:：]?\s*@?([A-Za-z0-9_\-\u4e00-\u9fff]+)', core):
            if name not in BOT_NAMES and name != '人數': out.append((name, uid_by_name.get(name.lower()), role))
        for m in ments:
            if all(m['name'].lower() != x[0].lower() for x in out): out.append((m['name'], m.get('user_id'), None))
        if not out:
            for n in re.findall(r'@([A-Za-z0-9_\-\u4e00-\u9fff]+)', core):
                if n not in BOT_NAMES: out.append((n, uid_by_name.get(n.lower()), None))
        return out
    def summary_reply(st, proj, core):
        items = topic_outline(proj, core)
        proj['outline'] = '\n'.join('%d. %s' % (i + 1, x) for i, x in enumerate(items))
        proj['pending_outline'] = True; proj['outline_confirmed'] = False
        b = blob(proj); ms = members(proj)
        if 'ADHD' in b.upper() or 'ADHD' in core.upper():
            points = ['題材聚焦 ADHD 的執行功能卡點，目標是把卡住的任務拆成能開始的第一小步。', '主要實驗是串接 LINE 機器人，在群組裡統整討論、產生目錄並智慧分工。', '需要準備繳交資料，並驗證分工結果與限制。']
            nxt = '下一步：先確認下面目錄；確認後我直接用%s分工，第一小步是把一個 ADHD 卡點例子寫成一句話。' % (('、'.join(ms)) if len(ms) >= 2 else '目前名單')
        elif admin_explicit(core):
            points = ['這次整理的是競賽行政規則：參賽資格、時程、繳交重點與評分獎項。']
            nxt = '下一步：確認目錄後，逐項核對資格、截止時間與繳交格式。'
        else:
            points = [x for x in (proj.get('v8_discussion') or []) if x][-3:] or ['目前討論主題已記錄，目錄依討論內容整理，不混入競賽行政規則。']
            nxt = '下一步：先確認下面目錄；確認後選按照目錄分或自動抽籤，我就直接分工。'
        lines = ['討論統整：'] + ['- ' + p for p in points] + ['', '報告目錄：'] + ['%d. %s' % (i + 1, x) for i, x in enumerate(items)]
        unc = [n for n in ms if n in (proj.get('member_unconfirmed') or []) and not (proj.get('member_ids') or {}).get(n)]
        if unc: lines += ['', '待確認：' + '、'.join(unc) + ' 尚未在群組講話，分工時會先列入並標待確認。']
        lines += ['', nxt, '點下方按鈕就好']; save(st)
        return '\n'.join(lines), OUTLINE_B
    def post_fix(result, proj, core):
        if result is None: return None
        if isinstance(result, (list, tuple)) and result and isinstance(result[0], str): txt, rest = result[0], tuple(result[1:])
        elif isinstance(result, str): txt, rest = result, ()
        else: return result
        if any(a in txt for a in ADMIN) and not admin_explicit(core) and ('目錄' in txt or '統整' in txt):
            items = ensure_outline(proj, core)
            kept = [ln for ln in txt.splitlines() if not any(a in ln for a in ADMIN)]
            txt = '\n'.join(kept).strip() + '\n報告目錄：\n' + '\n'.join('%d. %s' % (i + 1, x) for i, x in enumerate(items))
        txt = re.sub(r'(?m)^.*下一步[:：]\s*確認下一步.*$', '下一步：確認目錄後直接選分工方式，我就用目前名單分工。', txt)
        txt = re.sub(r'(?m)^.*待確認[:：]\s*(目前沒有|無|沒有)。?\s*$', '', txt)
        txt = re.sub(r'\n{3,}', '\n\n', txt.replace('自己指定', '直接打名字')).strip()
        return (txt,) + rest if rest else txt
    def capture():
        try:
            from flask import request as _req
            data = _req.get_json(silent=True) or {}
            for ev in data.get('events') or []:
                msg = ev.get('message') or {}; src = ev.get('source') or {}
                ments = ((msg.get('mention') or {}).get('mentionees') or [])
                if ments:
                    G.setdefault('_v8_mentionees', []).append({'text': msg.get('text') or '', 'ids': [src.get('groupId'), src.get('roomId'), src.get('userId')], 'mentionees': ments})
                    G['_v8_mentionees'] = G['_v8_mentionees'][-20:]
        except Exception: pass
    app.before_request(capture)
    def wrap8():
        if G.get('_v8_wrapped') or not G.get('_v2_wrapped7') or 'handle' not in G: return
        orig = G['handle']
        def handle8(text, group=False, sender=None, mentioned=None, *a, **kw):
            cur = G.get('CURRENT') or {}; key = cur.get('key') or 'default'
            sender_name = str(sender or cur.get('name') or '').strip()
            try: st, proj = ctx(key)
            except Exception: return orig(text, group, sender, mentioned, *a, **kw)
            core = clean_core(text); ments = mentionees_for(text, cur, key)
            if sender_name and sender_name != '使用者':
                add_member(proj, sender_name, cur.get('user_id') or cur.get('userId'), confirmed=True)
            for m in ments:
                add_member(proj, m['name'], m.get('user_id'), confirmed=True if m.get('user_id') else None)
            if core and core not in MODES and len(core) >= 4 and not re.match(r'^(確認|修改|取消|分工|討論統整|趕快分|記帳|結算)', core):
                disc = proj.setdefault('v8_discussion', [])
                if core not in disc: disc.append(core); proj['v8_discussion'] = disc[-30:]
            roster = roster_parse(core, ments)
            if roster:
                names = []
                for name, uid, role in roster:
                    canon = add_member(proj, name, uid, role=role, confirmed=True if uid else (True if name == sender_name else False))
                    if canon and canon not in names: names.append(canon)
                save(st)
                if core not in MODES and '按照目錄分' not in core and '抽籤' not in core:
                    roles = proj.get('member_roles') or {}
                    desc = '、'.join(('%s %s' % (roles[n], n)) if roles.get(n) else n for n in names)
                    return '記下了，團隊名單是：%s。之後分工會直接用這份名單，不再問還有誰。' % desc, [('討論統整', '討論統整'), ('智慧分工', '分工')]
            awaiting = proj.get('pending_action') == 'awaiting_members'
            mode = proj.get('v8_pending_mode') or 'outline'
            if awaiting and core in ('取消分工', '取消'):
                proj['pending_action'] = ''; proj['v8_pending_mode'] = ''; save(st)
                return '好，已取消這次分工，名單和目錄都保留。想再分時打「分工」就好。', [('智慧分工', '分工'), ('討論統整', '討論統整')]
            if core in MODES:
                new_mode = MODES[core]
                if len(members(proj)) >= 2: return do_assign(st, proj, new_mode)
                if awaiting and new_mode != mode:
                    return ask_members(st, proj, new_mode, '好，改用抽籤繼續，不重問方式。' if new_mode == 'lottery' else '好，改用按照目錄分繼續。')
                return ask_members(st, proj, new_mode)
            if core in ('趕快分', '快分', '直接分', '趕快分工'):
                if len(members(proj)) >= 2: return do_assign(st, proj, mode if awaiting else 'outline')
                if awaiting:
                    return '好，我就用剛選的方式繼續，不重複問方式。還差一位名字：直接打名字，例如 MILLI，或請對方在群組講一句，我收到就立刻分。', CANCEL_B
                return ask_members(st, proj, 'outline', '好，馬上分。')
            if awaiting:
                added = []
                for name, uid in parse_names(core, ments):
                    canon = add_member(proj, name, uid, confirmed=True if uid else False)
                    if canon and canon not in added: added.append(canon)
                if added and len(members(proj)) >= 2: return do_assign(st, proj, mode)
                if added:
                    save(st); return '已加入 %s。還差一位：直接打名字，例如 MILLI，或請對方在群組講一句。' % '、'.join(added), CANCEL_B
                return '我還沒收到名字。直接打名字，例如 MILLI，或請對方在群組講一句；也可以打「趕快分」讓我用剛選的方式繼續等這一位。', CANCEL_B
            if re.search(r'討論統整|統整討論|整理討論|產生目錄|報告目錄|^目錄$', core):
                return summary_reply(st, proj, core)
            if core == '確認目錄': ensure_outline(proj, core); save(st)
            return post_fix(orig(text, group, sender, mentioned, *a, **kw), proj, core)
        G['handle'] = handle8
        if '_send_result' in G and not G.get('_v8_send_wrapped'):
            osend = G['_send_result']; G['_v8_send_wrapped'] = True
            def send8(*a, **kw):
                try:
                    out = a[-1] if a else kw.get('out')
                    txt = out[0] if isinstance(out, (list, tuple)) and out else (out if isinstance(out, str) else '')
                    btns = out[1] if isinstance(out, (list, tuple)) and len(out) > 1 else []
                    cur = G.get('CURRENT') or {}; st, proj = ctx(cur.get('key') or 'default')
                    subs = {}; new_txt = str(txt or '')
                    for name, uid in (proj.get('member_ids') or {}).items():
                        if uid and ('@' + name) in new_txt:
                            new_txt = new_txt.replace('@' + name, '{' + name + '}', 1)
                            subs[name] = {'type': 'mention', 'mentionee': {'type': 'user', 'userId': uid}}
                    if subs:
                        reply_token = next((x for x in a if isinstance(x, str) and len(x) > 10 and not x.startswith('http')), None) or kw.get('reply_token') or kw.get('replyToken')
                        token = next((str(G.get(k) or _os.environ.get(k) or '') for k in ('TOKEN', 'LINE_TOKEN', 'CHANNEL_ACCESS_TOKEN', 'LINE_CHANNEL_ACCESS_TOKEN') if G.get(k) or _os.environ.get(k)), '')
                        if reply_token and token:
                            msgs = [{'type': 'text', 'text': new_txt[:4900], 'substitution': subs}]
                            if btns: msgs.append(_v2_flex(new_txt, btns))
                            resp = requests.post('https://api.line.me/v2/bot/message/reply', headers={'Authorization': 'Bearer ' + token}, json={'replyToken': reply_token, 'messages': msgs}, timeout=10)
                            if resp.status_code == 200: return None
                except Exception: pass
                return osend(*a, **kw)
            G['_send_result'] = send8
        G['_v8_wrapped'] = True
    app.before_request(wrap8)
    old_self = app.view_functions.get('selftest_pending')
    def selftest_v8():
        checks = {}; details = {}
        try:
            old = old_self(); data = old.get_json() if hasattr(old, 'get_json') else {}
            if isinstance(data, dict): checks['old_pass'] = bool(data.get('pass')); details['old_checks'] = data.get('checks'); details['old_details'] = data.get('details')
        except Exception as e: checks['old_pass'] = False; details['old_error'] = str(e)
        key = '__v8_selftest__'; prev = G.get('CURRENT')
        def txt(r): return r[0] if isinstance(r, (list, tuple)) else str(r or '')
        def btn(r): return [b[0] for b in r[1]] if isinstance(r, (list, tuple)) and len(r) > 1 else []
        def run(text, ments=None, mentioned=True):
            G['CURRENT'] = {'key': key, 'name': 'Nzz', 'mentionees': ments or []}
            return G['handle'](text, True, 'Nzz', mentioned)
        def reset(mems, outline):
            st, proj = ctx(key); proj.clear()
            proj.update({'members': mems, 'member_ids': {}, 'member_unconfirmed': [], 'outline': outline, 'topic': 'ADHD LINE', 'v8_discussion': [], 'pending_action': '', 'assignments': ''})
            save(st); return proj
        try:
            wrap8()
            reset([], '1. 參賽資格與團隊成員\n2. 初賽時程與繳交重點\n3. 評分標準與獎項設定')
            r = run('團隊人數2 隊長 @Nzz 隊員 @MILLI', [{'name': 'Nzz', 'userId': 'U1'}, {'name': 'MILLI', 'userId': 'U2'}])
            checks['roster_saved'] = 'Nzz' in txt(r) and 'MILLI' in txt(r)
            run('我們要準備繳交資料，題材是ADHD，主要實驗是串接LINE機器人', mentioned=False)
            r = run('討論統整')
            checks['summary_topic'] = 'ADHD' in txt(r) and 'LINE' in txt(r) and '參賽資格' not in txt(r) and '評分標準' not in txt(r)
            checks['summary_next_concrete'] = '確認下一步' not in txt(r) and '待確認：目前沒有' not in txt(r) and '第一小步' in txt(r)
            checks['outline_topic'] = 'ADHD 執行功能卡點' in txt(r) and '智慧分工與第一個小步驟' in txt(r)
            r = run('確認目錄'); checks['confirm_outline_method'] = '按照目錄分' in btn(r)
            r = run('按照目錄分')
            checks['roster_assign_no_missing'] = 'Nzz' in txt(r) and 'MILLI' in txt(r) and '只知道' not in txt(r) and '還有誰' not in txt(r)
            reset(['Nzz'], '1. ADHD 執行功能卡點\n2. LINE 討論統整與目錄\n3. 智慧分工與第一個小步驟\n4. 驗證與限制')
            r1 = run('按照目錄分')
            checks['missing_clear_no_self_button'] = '直接打名字，例如 MILLI' in txt(r1) and '自己指定' not in btn(r1) and '取消分工' in btn(r1)
            r = run('@MILLI 啊')
            checks['at_name_assigns'] = 'Nzz' in txt(r) and 'MILLI（待確認）' in txt(r) and '按照目錄分' in txt(r)
            reset(['Nzz'], '1. ADHD 執行功能卡點\n2. LINE 討論統整與目錄')
            run('分工抽籤'); r = run('MILLI')
            checks['lottery_after_name'] = '抽籤結果' in txt(r) and 'Nzz' in txt(r) and 'MILLI' in txt(r)
            reset(['Nzz'], '1. ADHD 執行功能卡點\n2. LINE 討論統整與目錄')
            r1 = run('按照目錄分'); r2 = run('趕快分')
            checks['hurry_not_repeat'] = txt(r1) != txt(r2) and '不重複問' in txt(r2)
            r = run('MILLI'); checks['hurry_then_name_assigns'] = 'Nzz' in txt(r) and 'MILLI' in txt(r)
            reset(['Nzz'], '1. ADHD 執行功能卡點\n2. LINE 討論統整與目錄')
            run('按照目錄分'); r = run('分工抽籤')
            checks['switch_lottery_while_waiting'] = '改用抽籤' in txt(r)
            r = run('@MILLI', [{'name': 'MILLI', 'userId': 'U2'}])
            checks['mention_id_lottery'] = '抽籤結果' in txt(r) and 'MILLI（待確認）' not in txt(r)
            checks['member_ids_saved'] = bool((ctx(key)[1].get('member_ids') or {}).get('MILLI'))
        except Exception:
            import traceback; checks['v8_exception'] = False; details['error'] = traceback.format_exc()[-2500:]
        finally:
            try:
                st, proj = ctx(key); proj.clear(); save(st)
            except Exception: pass
            G['CURRENT'] = prev
        return jsonify({'pass': all(checks.values()) and bool(checks), 'checks': checks, 'details': details})
    if old_self: app.view_functions['selftest_pending'] = selftest_v8
    try: app.add_url_rule('/selftest-pending-v8', endpoint='selftest_pending_v8', view_func=selftest_v8)
    except Exception: pass

# v9: strict member names, no template-as-person, clean progress (2026-12-26 retest)
_install_prev9 = install
def install(app, G):
    _install_prev9(app, G)
    BAD_NAME = ('智慧分工', '確認', '修改', '分工', '目錄', '抽籤', '任務', '直接打', '修改內容', '拆任務', '下一步', '待確認', '自己指定', '依討論', '按照', '進度', '工作', '統整', '隊長', '隊員', '組員', '團隊', '名單', '小幫手', '共學')
    TEMPLATE = '確認後我再拆任務；要改直接打修改內容就好。'
    def clean_name(n):
        s = str(n or '').strip().strip('{}').lstrip('@').strip()
        s = re.sub(r'（待確認）$', '', s).strip().strip('{}')
        if not s or len(s) > 20: return None
        if not re.fullmatch(r'[A-Za-z0-9_\-\u4e00-\u9fff]+', s): return None
        if s in BOT_NAMES or any(b in s for b in BAD_NAME): return None
        return s
    def ctx(key):
        return G['_sm_ensure'](key)
    def save9(st):
        for fn in ('_sm_save_state', '_save_state'):
            try:
                f = G.get(fn)
                if f: f(st) if fn == '_sm_save_state' else f()
            except Exception: pass
    def parse_assignments(proj):
        out = []
        dx = proj.get('dx2') if isinstance(proj.get('dx2'), dict) else {}
        for it in dx.get('items') or []:
            if isinstance(it, (list, tuple)) and len(it) >= 2:
                n = clean_name(it[0]); t = str(it[1] or '').strip()
                if n and t and (n, t) not in out: out.append((n, t))
        if out: return out
        for ln in str(proj.get('assignments') or '').splitlines():
            m = re.match(r'^\s*\{?@?([^:：{}]{1,30})\}?\s*[:：]\s*(.+)$', ln)
            if m:
                n = clean_name(m.group(1)); t = m.group(2).strip()
                if n and t and TEMPLATE not in t and (n, t) not in out: out.append((n, t))
        return out
    def sanitize(proj):
        ms = []
        for m in proj.get('members') or []:
            n = clean_name(m.get('name') if isinstance(m, dict) else m)
            if n and n not in ms: ms.append(n)
        for src in ('member_ids', 'member_roles'):
            d = proj.get(src) if isinstance(proj.get(src), dict) else {}
            nd = {}
            for k, v in d.items():
                n = clean_name(k)
                if n: nd[n] = v
            proj[src] = nd
            for n in nd:
                if n not in ms: ms.append(n)
        proj['member_unconfirmed'] = [n for n in (clean_name(x) for x in proj.get('member_unconfirmed') or []) if n]
        items = parse_assignments(proj)
        for n, t in items:
            if n not in ms: ms.append(n)
        proj['members'] = ms
        if items:
            proj['assignments'] = '\n'.join('%s：%s' % (n, t) for n, t in items)
            dx = proj.get('dx2') if isinstance(proj.get('dx2'), dict) else {}
            dx['items'] = [[n, t] for n, t in items]; proj['dx2'] = dx
        elif proj.get('assignments') and (TEMPLATE in str(proj.get('assignments')) or '智慧分工' in str(proj.get('assignments'))):
            proj['assignments'] = ''
        return ms, items
    def clean_text(txt):
        t = str(txt or '')
        t = re.sub(r'\{([A-Za-z0-9_\-\u4e00-\u9fff]+)\}', r'\1', t)
        lines = []
        for ln in t.splitlines():
            if '智慧分工' in ln and ('確認後我再拆任務' in ln or '👥' in ln):
                continue
            if ln.startswith('下一步') and ('智慧分工' in ln or '👥' in ln or '、、' in ln or '。,' in ln or '。、' in ln):
                ln = '下一步：確認目錄後選分工方式，我就直接分工；第一小步是把一個 ADHD 卡點例子寫成一句話。'
            lines.append(ln.replace(TEMPLATE, '').strip())
        t = '\n'.join(lines)
        t = t.replace('👥', '').replace('、、', '、').replace('。、', '。').replace('，、', '，')
        t = re.sub(r'直接用[^\n]*?分工，第一小步', '直接分工，第一小步', t)
        return re.sub(r'\n{3,}', '\n\n', t).strip()
    def clean_result(result):
        if result is None: return None
        if isinstance(result, (list, tuple)) and result and isinstance(result[0], str):
            btns = []
            if len(result) > 1 and isinstance(result[1], (list, tuple)):
                for b in result[1]:
                    if isinstance(b, (list, tuple)) and b and b[0] != '自己指定': btns.append(b)
            return (clean_text(result[0]), btns) if len(result) > 1 else clean_text(result[0])
        if isinstance(result, str): return clean_text(result)
        return result
    def grouped(items):
        g = {}
        for n, t in items: g.setdefault(n, []).append(t)
        return g
    def progress_reply(proj, sender_name=''):
        ms, items = sanitize(proj); g = grouped(items)
        if not items:
            return '目前還沒有已確認分工。先確認目錄，再選按照目錄分或自動抽籤，我就直接分工。', [('討論統整', '討論統整'), ('智慧分工', '分工')]
        lines = ['任務進度：']
        for n in ms:
            tasks = g.get(n) or []
            if tasks: lines.append('%s：%s' % (n, '、'.join(tasks)))
        nxt = ['%s 先做「%s」' % (n, g[n][0]) for n in ms if g.get(n)]
        if nxt: lines.append('下一步任務：' + '；'.join(nxt) + '。')
        return '\n'.join(lines), [('我的工作', '我的工作'), ('修改分工', '修改分工')]
    def wrap9():
        if G.get('_v9_wrapped') or not G.get('_v8_wrapped') or 'handle' not in G: return
        orig = G['handle']
        def handle9(text, group=False, sender=None, mentioned=None, *a, **kw):
            cur = G.get('CURRENT') or {}; key = cur.get('key') or 'default'
            sender_name = clean_name(sender or cur.get('name')) or ''
            core = re.sub(r'^@?(共學小幫手|小幫手)[\s:：,，]*', '', str(text or '').strip()).strip()
            try: st, proj = ctx(key)
            except Exception: return clean_result(orig(text, group, sender, mentioned, *a, **kw))
            ms, items = sanitize(proj)
            if core in ('任務進度', '進度', '任務狀態', '目前進度'):
                save9(st); return progress_reply(proj, sender_name)
            if core in ('我的工作', '我負責什麼', '我的任務'):
                g = grouped(items); tasks = g.get(sender_name) or []
                if tasks:
                    return '%s 的工作：%s\n下一步：先做「%s」。' % (sender_name, '、'.join(tasks), tasks[0]), [('任務進度', '任務進度'), ('修改分工', '修改分工')]
                return progress_reply(proj, sender_name)
            if core == '確認分工' and items:
                proj['confirmed'] = True; proj['pending_assignment'] = False; proj['pending_action'] = ''
                dx = proj.get('dx2') if isinstance(proj.get('dx2'), dict) else {}
                dx.update({'items': [[n, t] for n, t in items], 'awaiting': '', 'confirmed': True}); proj['dx2'] = dx; save9(st)
                lines = ['已確認分工：'] + ['%s：%s' % (n, t) for n, t in items]
                g = grouped(items); nxt = ['%s 先做「%s」' % (n, g[n][0]) for n in ms if g.get(n)]
                if nxt: lines.append('下一步任務：' + '；'.join(nxt) + '。')
                return '\n'.join(lines), [('任務進度', '任務進度'), ('修改分工', '修改分工')]
            result = orig(text, group, sender, mentioned, *a, **kw)
            try: sanitize(proj); save9(st)
            except Exception: pass
            return clean_result(result)
        G['handle'] = handle9; G['_v9_wrapped'] = True
    app.before_request(wrap9)
    old_self9 = app.view_functions.get('selftest_pending')
    def selftest_v9():
        checks = {}; details = {}
        try:
            old = old_self9(); data = old.get_json() if hasattr(old, 'get_json') else {}
            if isinstance(data, dict): checks['old_pass'] = bool(data.get('pass')); details['old_checks'] = data.get('checks')
        except Exception as e: checks['old_pass'] = False; details['old_error'] = str(e)
        key = '__v9_selftest__'; prev = G.get('CURRENT')
        def txt(r): return r[0] if isinstance(r, (list, tuple)) else str(r or '')
        def run(text, ments=None, mentioned=True):
            G['CURRENT'] = {'key': key, 'name': 'Nzz', 'mentionees': ments or []}
            return G['handle'](text, True, 'Nzz', mentioned)
        fake = '👥智慧分工、確認後我再拆任務；要改直接打修改內容就好。'
        try:
            wrap9()
            st, proj = ctx(key); proj.clear()
            proj.update({'members': ['Nzz', fake, '{MILLI}'], 'member_ids': {'{MILLI}': 'U2'}, 'member_unconfirmed': [], 'outline': '', 'topic': 'ADHD LINE', 'v8_discussion': [], 'pending_action': '', 'assignments': 'Nzz：舊任務\n' + fake + '：假任務\n{MILLI}：舊任務2', 'dx2': {'items': [['Nzz', '舊任務'], [fake, '假任務'], ['{MILLI}', '舊任務2']]}})
            save9(st)
            run('團隊人數2 隊長 @Nzz 隊員 @MILLI', [{'name': 'Nzz', 'userId': 'U1'}, {'name': 'MILLI', 'userId': 'U2'}])
            run('我們要準備繳交資料，題材是ADHD，主要實驗是串接LINE機器人', mentioned=False)
            r = run('討論統整')
            checks['summary_clean'] = 'ADHD' in txt(r) and '智慧分工、確認後' not in txt(r) and '{' not in txt(r) and '👥' not in txt(r)
            checks['summary_next_clean'] = '下一步' in txt(r) and '直接用Nzz' not in txt(r)
            run('確認目錄')
            r = run('分工抽籤')
            from collections import Counter as _C
            cnt = _C()
            for ln in txt(r).splitlines():
                m = re.match(r'^@?(Nzz|MILLI)：', ln)
                if m: cnt[m.group(1)] += 1
            checks['lottery_only_two'] = cnt.get('Nzz') == 2 and cnt.get('MILLI') == 2 and '{' not in txt(r) and '👥' not in txt(r) and '智慧分工、確認後' not in txt(r)
            details['lottery'] = txt(r)
            r = run('確認分工')
            checks['confirm_clean'] = '已確認分工' in txt(r) and 'Nzz' in txt(r) and 'MILLI' in txt(r) and '{' not in txt(r) and '👥' not in txt(r) and TEMPLATE not in txt(r)
            r = run('任務進度')
            checks['progress_both'] = '任務進度' in txt(r) and 'Nzz：' in txt(r) and 'MILLI：' in txt(r) and '下一步' in txt(r) and '{' not in txt(r) and '👥' not in txt(r)
            details['progress'] = txt(r)
            r = run('我的工作')
            checks['my_work'] = 'Nzz 的工作' in txt(r) and '{' not in txt(r)
            checks['members_only_two'] = sorted(ctx(key)[1].get('members') or []) == ['MILLI', 'Nzz']
        except Exception:
            import traceback; checks['v9_exception'] = False; details['error'] = traceback.format_exc()[-2500:]
        finally:
            try:
                st, proj = ctx(key); proj.clear(); save9(st)
            except Exception: pass
            G['CURRENT'] = prev
        return jsonify({'pass': all(checks.values()) and bool(checks), 'checks': checks, 'details': details})
    if old_self9: app.view_functions['selftest_pending'] = selftest_v9
    try: app.add_url_rule('/selftest-pending-v9', endpoint='selftest_pending_v9', view_func=selftest_v9)
    except Exception: pass

# v10: formal concise welcome/help/idea/ADHD copy (2026-12-26)
_install_prev10 = install
def install(app, G):
    _install_prev10(app, G)
    BANNED = ('不需證明身分', '不貼標籤', '不診斷', '不治療', '陪你們', '能開始的下一步', '討論太散', '分工不清', '任務難開始', '適合所有組員', 'AI只整理與建議', '決定仍由你們共同確認')
    def sources():
        found = {}
        for k in ('_PF_SOURCES', '_PF_ADHD', '_PF_IDEA', '_PF_WELCOME', '_PF_HELP', 'WELCOME', 'HELP', 'ADHD_INFO', 'IDEA'):
            v = G.get(k)
            if isinstance(v, str):
                for u in re.findall(r'https?://[^\s]+', v):
                    u = u.strip('，。；;\'\")')
                    if 'mohw.gov.tw' in u: found['衛福部'] = u
                    elif 'nimh.nih.gov' in u: found['NIMH'] = u
                    elif 'github.io' in u: found['共學網站'] = u
        lines = ['來源：']
        for name in ('衛福部', 'NIMH', '共學網站'):
            if found.get(name): lines.append('%s：%s' % (name, found[name]))
        return '\n'.join(lines) if len(lines) > 1 else ''
    def welcome():
        return '嗨，我是共學小幫手。\n我可以協助討論統整、報告目錄、智慧分工、任務拆解、進度追蹤、友善潤詞與共同支出記帳。\n討論模式中標記我可直接提問，需要詳細回答時點「開AI問答」，打「使用說明」查看操作方式。\n本系統設計依據ADHD學生在任務啟動、工作記憶與時間管理上可能遇到的困難，適用於小組協作情境。\n' + sources()
    def help_text():
        return '使用說明\n1. 討論模式：直接在群組討論，標記我可提問；需要詳細回答時點「開AI問答」。\n2. 討論統整：打「討論統整」整理重點並產生報告目錄。\n3. 智慧分工：確認目錄後選擇按照目錄分、自動抽籤、依討論分或自己指定。\n4. 任務進度：打「任務進度」或「我的工作」查看各組員任務。\n5. 友善潤詞：打「友善潤詞」後輸入句子。\n6. 共同支出記帳：打「記帳」後輸入項目與金額，打「結算」查看分攤。範例：記帳 海報影印 300 我先付。\n' + sources()
    def idea_text():
        return '創作理念\n本系統設計依據ADHD學生在任務啟動、工作記憶與時間管理上可能遇到的困難，適用於小組協作情境。\n系統提供討論統整、報告目錄、智慧分工、任務拆解、進度追蹤、友善潤詞與共同支出記帳，協助小組將討論內容整理為可執行的任務。\n' + sources()
    def adhd_text():
        return '認識ADHD\nADHD（注意力不足過動症）可能影響注意力、工作記憶、時間管理與任務啟動。\n在小組協作中，明確的目錄、分工與進度追蹤有助於降低任務遺漏與延宕。\n本系統依據上述困難設計討論統整、智慧分工與任務拆解功能。\n' + sources()
    def strip_banned(txt):
        out = [ln for ln in str(txt or '').splitlines() if not any(b in ln for b in BANNED)]
        return re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip()
    def wrap10():
        if G.get('_v10_wrapped') or not G.get('_v9_wrapped') or 'handle' not in G: return
        for k in ('WELCOME', '_PF_WELCOME'):
            if k in G: G[k] = welcome()
        for k in ('HELP', '_PF_HELP'):
            if k in G: G[k] = help_text()
        orig = G['handle']
        def handle10(text, group=False, sender=None, mentioned=None, *a, **kw):
            core = re.sub(r'^@?(共學小幫手|小幫手)[\s:：,，]*', '', str(text or '').strip()).strip()
            kind = None
            if core in ('使用說明', '說明', 'help', 'HELP', '功能', '操作方式'): kind = help_text
            elif core in ('認識ADHD', 'ADHD說明', '認識 ADHD', 'ADHD'): kind = adhd_text
            elif core in ('創作理念', '設計理念', '理念', '關於本系統'): kind = idea_text
            elif core in ('歡迎', '歡迎訊息', '你好', '嗨', '開始', '自我介紹'): kind = welcome
            result = orig(text, group, sender, mentioned, *a, **kw)
            btns = result[1] if isinstance(result, (list, tuple)) and len(result) > 1 else None
            if kind: return (kind(), btns) if btns else kind()
            if isinstance(result, (list, tuple)) and result and isinstance(result[0], str) and any(b in result[0] for b in BANNED):
                return (strip_banned(result[0]),) + tuple(result[1:])
            if isinstance(result, str) and any(b in result for b in BANNED): return strip_banned(result)
            return result
        G['handle'] = handle10; G['_v10_wrapped'] = True; G['_v10_welcome'] = welcome
    app.before_request(wrap10)
    old_self10 = app.view_functions.get('selftest_pending')
    def selftest_v10():
        checks = {}; details = {}
        try:
            old = old_self10(); data = old.get_json() if hasattr(old, 'get_json') else {}
            if isinstance(data, dict): checks['old_pass'] = bool(data.get('pass'))
        except Exception as e: checks['old_pass'] = False; details['old_error'] = str(e)
        prev = G.get('CURRENT')
        def txt(r): return r[0] if isinstance(r, (list, tuple)) else str(r or '')
        def run(text):
            G['CURRENT'] = {'key': '__v10_selftest__', 'name': 'Nzz', 'mentionees': []}
            return G['handle'](text, True, 'Nzz', True)
        try:
            wrap10()
            for cmd, label in (('歡迎', 'welcome'), ('使用說明', 'help'), ('認識ADHD', 'adhd'), ('創作理念', 'idea')):
                r = run(cmd); t = txt(r); details[label] = t
                checks[label + '_no_banned'] = not any(b in t for b in BANNED)
                checks[label + '_sources'] = all(x in t for x in ('mohw.gov.tw', 'nimh.nih.gov', 'github.io'))
            w = details.get('welcome', '')
            checks['welcome_core'] = all(x in w for x in ('討論統整', '報告目錄', '智慧分工', '任務拆解', '進度追蹤', '友善潤詞', '共同支出記帳', '開AI問答', '使用說明', '任務啟動', '工作記憶', '時間管理'))
            r = run('使用說明')
            checks['help_buttons'] = isinstance(r, (list, tuple)) and len(r) > 1 and bool(r[1])
        except Exception:
            import traceback; checks['v10_exception'] = False; details['error'] = traceback.format_exc()[-2500:]
        finally: G['CURRENT'] = prev
        return jsonify({'pass': all(checks.values()) and bool(checks), 'checks': checks, 'details': details})
    if old_self10: app.view_functions['selftest_pending'] = selftest_v10
    try: app.add_url_rule('/selftest-pending-v10', endpoint='selftest_pending_v10', view_func=selftest_v10)
    except Exception: pass
