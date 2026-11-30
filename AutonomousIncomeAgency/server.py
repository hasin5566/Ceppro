#!/usr/bin/env python3
"""Autonomous Income Agency — owner-only workflow server."""
import os, json, sqlite3, urllib.request, urllib.error, secrets, hashlib, hmac, time, re, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from pathlib import Path
from datetime import datetime, timezone

ROOT=Path(__file__).parent
DB=ROOT/'data'/'agency.sqlite3'
CONFIG=ROOT/'config.json'
DEFAULT={"owner_password":"change-this-password","ai_base_url":"https://api.openai.com/v1","ai_api_key":"","ai_model":"gpt-4o-mini","job_feeds":[{"name":"Remote OK RSS","url":"https://remoteok.com/remote-jobs.rss","enabled":False},{"name":"We Work Remotely RSS","url":"https://weworkremotely.com/categories/remote-programming-jobs.rss","enabled":False}],"minimum_budget_usd":25,"auto_scan_minutes":0,"auto_analyze":False,"auto_proposal":False,"auto_execute":False,"currency":"USD"}
if not CONFIG.exists(): CONFIG.write_text(json.dumps(DEFAULT,indent=2),encoding='utf8')
def cfg():
    c=DEFAULT.copy(); c.update(json.loads(CONFIG.read_text(encoding='utf8'))); return c
def db():
    con=sqlite3.connect(DB); con.row_factory=sqlite3.Row; return con
def initdb():
    DB.parent.mkdir(exist_ok=True)
    with db() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, source TEXT, title TEXT, url TEXT UNIQUE, description TEXT, company TEXT, budget TEXT, status TEXT DEFAULT 'new', score INTEGER DEFAULT 0, analysis TEXT DEFAULT '', proposal TEXT DEFAULT '', created TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, job_id INTEGER, title TEXT, prompt TEXT, status TEXT DEFAULT 'queued', result TEXT DEFAULT '', created TEXT, updated TEXT, FOREIGN KEY(job_id) REFERENCES jobs(id));
        CREATE TABLE IF NOT EXISTS ledger(id INTEGER PRIMARY KEY, kind TEXT, amount REAL, currency TEXT, note TEXT, job_id INTEGER, created TEXT);
        CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY, level TEXT, message TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, expires INTEGER);''')
def log(level,msg):
    with db() as c: c.execute('INSERT INTO logs(level,message,created) VALUES(?,?,?)',(level,str(msg)[:2000],now()))
def now(): return datetime.now(timezone.utc).isoformat()
def pw_hash(p): return hashlib.sha256(p.encode()).hexdigest()
def request_ai(system,prompt):
    c=cfg(); key=c.get('ai_api_key'); base=c.get('ai_base_url','').rstrip('/'); model=c.get('ai_model')
    if not key: raise RuntimeError('AI API key not configured. Open Settings and add it.')
    body=json.dumps({'model':model,'messages':[{'role':'system','content':system},{'role':'user','content':prompt}], 'temperature':0.3}).encode()
    req=urllib.request.Request(base+'/chat/completions',data=body,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=90) as r: data=json.loads(r.read())
        return data['choices'][0]['message']['content']
    except Exception as e: raise RuntimeError('AI provider request failed: '+str(e))
def cleanhtml(s):
    s=re.sub(r'<[^>]+>',' ',s or ''); s=re.sub(r'\s+',' ',s); return s.strip()
def scan_feeds():
    c=cfg(); total=0; errors=[]
    for feed in c.get('job_feeds',[]):
        if not feed.get('enabled'): continue
        try:
            req=urllib.request.Request(feed['url'],headers={'User-Agent':'AutonomousIncomeAgency/1.0'})
            with urllib.request.urlopen(req,timeout=30) as r: raw=r.read().decode('utf8','replace')
            # Simple RSS/Atom parser with stdlib XML.
            import xml.etree.ElementTree as ET
            root=ET.fromstring(raw)
            entries=root.findall('.//item') or root.findall('.//{http://www.w3.org/2005/Atom}entry')
            for e in entries[:80]:
                title=cleanhtml(e.findtext('title') or e.findtext('{http://www.w3.org/2005/Atom}title'))
                link=e.findtext('link') or ''
                if not link:
                    le=e.find('{http://www.w3.org/2005/Atom}link'); link=le.attrib.get('href','') if le is not None else ''
                desc=e.findtext('description') or e.findtext('{http://www.w3.org/2005/Atom}summary') or ''
                desc=cleanhtml(desc)[:10000]
                if not title or not link: continue
                with db() as d:
                    cur=d.execute('INSERT OR IGNORE INTO jobs(source,title,url,description,created,updated) VALUES(?,?,?,?,?,?)',(feed['name'],title,link,desc,now(),now()))
                    total+=cur.rowcount
        except Exception as ex:
            errors.append(feed.get('name','feed')+': '+str(ex)); log('error','Feed scan error: '+str(ex))
    log('info',f'Feed scan complete: {total} new opportunities')
    return {'added':total,'errors':errors}
def analyze_job(job_id):
    with db() as c: j=c.execute('SELECT * FROM jobs WHERE id=?',(job_id,)).fetchone()
    if not j: raise ValueError('Opportunity not found')
    system='You are a conservative freelance opportunity analyst. Only use evidence in the listing. The owner minimum target budget is USD '+str(cfg().get('minimum_budget_usd',25))+'. Return concise JSON: score (0-100), fit (yes/maybe/no), estimated_hours, suggested_price_usd, risks (array), missing_info (array), summary, next_action. Never claim the user has experience not provided. Avoid suspicious, unpaid, credential requests, or platform-rule violations. Flag listings below the owner minimum target.'
    result=request_ai(system, json.dumps(dict(j),ensure_ascii=False))
    try:
        obj=json.loads(result[result.find('{'):result.rfind('}')+1]); score=int(obj.get('score',0))
    except: obj={'summary':result,'score':0,'fit':'maybe','risks':['AI response was not structured; review manually'],'next_action':'Review'}; score=0
    with db() as c: c.execute('UPDATE jobs SET score=?,analysis=?,status=?,updated=? WHERE id=?',(score,json.dumps(obj,ensure_ascii=False), 'analyzed',now(),job_id))
    return obj
def draft_proposal(job_id):
    with db() as c: j=c.execute('SELECT * FROM jobs WHERE id=?',(job_id,)).fetchone()
    if not j: raise ValueError('Opportunity not found')
    prompt='Write a truthful, customized freelance proposal. Do not invent portfolio, credentials, client history, or results. Include brief understanding, approach, deliverables, clarifying question if needed, and price only if reasonable. Listing:\n'+json.dumps(dict(j),ensure_ascii=False)+'\nAnalysis:\n'+j['analysis']
    p=request_ai('You write honest, tailored freelance proposals. No fabricated claims. Keep concise.',prompt)
    with db() as c: c.execute("UPDATE jobs SET proposal=?,status='proposal_ready',updated=? WHERE id=?",(p,now(),job_id))
    return p
def create_task(job_id,title,prompt):
    with db() as c:
        cur=c.execute('INSERT INTO tasks(job_id,title,prompt,created,updated) VALUES(?,?,?,?,?)',(job_id,title,prompt,now(),now())); tid=cur.lastrowid
    log('info',f'Task #{tid} created for opportunity #{job_id}'); return tid
def run_task(task_id):
    with db() as c: t=c.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone()
    if not t: raise ValueError('Task not found')
    with db() as c: c.execute("UPDATE tasks SET status='running',updated=? WHERE id=?",(now(),task_id))
    try:
        # Three specialist passes: project planning, production, and independent QA.
        plan=request_ai('You are a project manager. Turn the brief into a practical checklist, assumptions, acceptance criteria and risks. Do not fabricate facts.',t['prompt'])
        production=request_ai('You are the selected specialist agent. Infer the specialty from the task ROLE line and use professional standards for that field. Execute the brief and produce a complete, usable deliverable, including files/code/tests/setup instructions when relevant. Do not claim deployment, sending or external changes. Brief and plan follow:\n\n'+t['prompt']+'\n\nPLAN:\n'+plan)
        qa=request_ai('You are an independent QA reviewer. Review the deliverable against the original brief and plan. Identify concrete errors, missing requirements, unsafe claims and defects. If there are no critical issues, say PASS. Be specific and do not invent test execution.', 'BRIEF:\n'+t['prompt']+'\n\nPLAN:\n'+plan+'\n\nDELIVERABLE:\n'+production)
        final=production
        if 'critical' in qa.lower() or 'fail' in qa.lower() or 'missing' in qa.lower():
            final=request_ai('You are the production specialist revising work based on QA. Fix substantive issues where possible and clearly disclose remaining limitations. Return the revised complete deliverable, not just commentary. Do not claim external actions.', 'BRIEF:\n'+t['prompt']+'\n\nPREVIOUS OUTPUT:\n'+production+'\n\nQA FINDINGS:\n'+qa)
        result='## Project plan\n'+plan+'\n\n## Production output\n'+final+'\n\n## Independent QA review\n'+qa+'\n\n---\nReview status: AI-generated draft. Owner review required before delivery.'
        with db() as c: c.execute("UPDATE tasks SET status='review',result=?,updated=? WHERE id=?",(result,now(),task_id))
        log('info',f'Task #{task_id}: planning, production, QA passes completed; awaiting owner review')
        return result
    except Exception as e:
        with db() as c: c.execute("UPDATE tasks SET status='failed',result=?,updated=? WHERE id=?",(str(e),now(),task_id))
        raise
def scheduler_loop():
    last_scan=0
    while True:
        try:
            c=cfg(); interval=int(c.get('auto_scan_minutes') or 0)
            if interval>0 and time.time()-last_scan>=interval*60:
                last_scan=time.time(); report=scan_feeds()
                if c.get('auto_analyze') and c.get('ai_api_key'):
                    with db() as d: pending=[r['id'] for r in d.execute("SELECT id FROM jobs WHERE status='new' ORDER BY id DESC LIMIT 20")]
                    for jid in pending:
                        try:
                            analysis=analyze_job(jid)
                            if c.get('auto_proposal') and analysis.get('fit') in ('yes','maybe') and int(analysis.get('score',0))>=60:
                                draft_proposal(jid)
                        except Exception as ex: log('error',f'Autopilot failed for job #{jid}: {ex}')
                log('info',f'Automatic scan cycle completed: {report.get("added",0)} new listings')
        except Exception as ex: log('error','Scheduler: '+str(ex))
        time.sleep(30)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send(self,status,obj,ctype='application/json'):
        data=obj.encode() if isinstance(obj,str) else json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type',ctype+'; charset=utf-8'); self.send_header('Content-Length',str(len(data))); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(data)
    def body(self):
        n=int(self.headers.get('Content-Length',0)); return json.loads(self.rfile.read(n) or b'{}')
    def auth(self):
        tok=self.headers.get('Authorization','').replace('Bearer ','')
        with db() as c: row=c.execute('SELECT expires FROM sessions WHERE token=?',(tok,)).fetchone()
        return bool(row and row['expires']>int(time.time()))
    def do_GET(self):
        path=urlparse(self.path).path
        if path=='/' or path.startswith('/static/'):
            static_root=(ROOT/'static').resolve()
            f=(static_root/'index.html') if path=='/' else (ROOT/path.lstrip('/')).resolve()
            if not f.is_relative_to(static_root) or not f.exists() or not f.is_file(): return self.send(404,'not found','text/plain')
            ctype='text/html' if f.suffix=='.html' else 'text/javascript' if f.suffix=='.js' else 'text/css' if f.suffix=='.css' else 'application/octet-stream'
            return self.send(200,f.read_text(encoding='utf8'),'text/html' if f.suffix=='.html' else ctype)
        if path=='/api/health': return self.send(200,{'ok':True,'time':now()})
        if not self.auth(): return self.send(401,{'error':'Unauthorized'})
        with db() as c:
            if path=='/api/jobs': return self.send(200,[dict(r) for r in c.execute('SELECT * FROM jobs ORDER BY created DESC')])
            if path=='/api/tasks': return self.send(200,[dict(r) for r in c.execute('SELECT * FROM tasks ORDER BY created DESC')])
            if path=='/api/ledger': return self.send(200,[dict(r) for r in c.execute('SELECT * FROM ledger ORDER BY created DESC')])
            if path=='/api/logs': return self.send(200,[dict(r) for r in c.execute('SELECT * FROM logs ORDER BY id DESC LIMIT 100')])
            if path=='/api/dashboard':
                jobs=c.execute('SELECT status,count(*) n FROM jobs GROUP BY status').fetchall(); tasks=c.execute('SELECT status,count(*) n FROM tasks GROUP BY status').fetchall(); income=c.execute("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE kind='income'").fetchone()[0]; expense=c.execute("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE kind='expense'").fetchone()[0]
                return self.send(200,{'jobs':{r['status']:r['n'] for r in jobs},'tasks':{r['status']:r['n'] for r in tasks},'income':income,'expenses':expense,'profit':income-expense})
        if path=='/api/config':
            x=cfg(); x['owner_password']=''; x['password_set']=bool(cfg().get('owner_password')); x['ai_api_key']=''; x['has_key']=bool(cfg().get('ai_api_key')); return self.send(200,x)
        return self.send(404,{'error':'Not found'})
    def do_POST(self):
        path=urlparse(self.path).path; b=self.body()
        if path=='/api/login':
            if not hmac.compare_digest(pw_hash(str(b.get('password',''))),pw_hash(cfg().get('owner_password',''))): return self.send(401,{'error':'Incorrect password'})
            token=secrets.token_urlsafe(32)
            with db() as c: c.execute('INSERT INTO sessions(token,expires) VALUES(?,?)',(token,int(time.time())+86400*7))
            return self.send(200,{'token':token})
        if not self.auth(): return self.send(401,{'error':'Unauthorized'})
        try:
            if path=='/api/scan': return self.send(200,scan_feeds())
            if path=='/api/analyze': return self.send(200,analyze_job(int(b['job_id'])))
            if path=='/api/proposal': return self.send(200,{'proposal':draft_proposal(int(b['job_id']))})
            if path=='/api/task': return self.send(200,{'id':create_task(int(b.get('job_id') or 0),b.get('title','Task'),b.get('prompt',''))})
            if path=='/api/task/run': return self.send(200,{'result':run_task(int(b['task_id']))})
            if path=='/api/ledger':
                with db() as c: c.execute('INSERT INTO ledger(kind,amount,currency,note,job_id,created) VALUES(?,?,?,?,?,?)',(b['kind'],float(b['amount']),b.get('currency','USD'),b.get('note',''),b.get('job_id'),now()))
                return self.send(200,{'ok':True})
            if path=='/api/jobs/status':
                with db() as c: c.execute('UPDATE jobs SET status=?,updated=? WHERE id=?',(b['status'],now(),int(b['job_id'])))
                return self.send(200,{'ok':True})
            if path=='/api/config':
                x=cfg(); x.update(b); x['owner_password']=b.get('owner_password') or cfg().get('owner_password'); x['ai_api_key']=b.get('ai_api_key') or cfg().get('ai_api_key'); CONFIG.write_text(json.dumps(x,indent=2),encoding='utf8'); return self.send(200,{'ok':True})
        except Exception as e: log('error',str(e)); return self.send(400,{'error':str(e)})
        return self.send(404,{'error':'Not found'})
    def do_DELETE(self):
        if not self.auth(): return self.send(401,{'error':'Unauthorized'})
        path=urlparse(self.path).path
        try:
            if path.startswith('/api/jobs/'): jid=int(path.rsplit('/',1)[1]);
            else: return self.send(404,{'error':'Not found'})
            with db() as c: c.execute('DELETE FROM jobs WHERE id=?',(jid,)); c.execute('DELETE FROM tasks WHERE job_id=?',(jid,))
            return self.send(200,{'ok':True})
        except Exception as e: return self.send(400,{'error':str(e)})
if __name__=='__main__':
    initdb(); threading.Thread(target=scheduler_loop,daemon=True).start(); port=int(os.getenv('PORT','8080')); print(f'Autonomous Income Agency running at http://127.0.0.1:{port}'); ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()
