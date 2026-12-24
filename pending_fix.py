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
