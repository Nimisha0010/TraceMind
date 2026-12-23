import os, json, time, uuid, hashlib, hmac, secrets, threading, sqlite3
from pathlib import Path
from contextlib import contextmanager
from typing import Literal
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
import engine
from investigate import investigate, architecture_violations

app=FastAPI(title='TraceMind',version='2.0')
lock=threading.RLock()
cache={}
@contextmanager
def db():
    c=sqlite3.connect(os.getenv('TRACEMIND_DB','tracemind.db'),timeout=30)
    c.row_factory=sqlite3.Row
    try:
        with c:
            c.executescript('''CREATE TABLE IF NOT EXISTS telemetry(id INTEGER PRIMARY KEY,service TEXT,ts REAL,latency_ms REAL,error_rate REAL,saturation REAL);
            CREATE INDEX IF NOT EXISTS telemetry_service ON telemetry(service,id);
            CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, password TEXT, role TEXT);
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,name TEXT,expires REAL);
            CREATE TABLE IF NOT EXISTS actions(id TEXT PRIMARY KEY,body TEXT);
            CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY,service TEXT,status TEXT,opened TEXT,resolved TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS one_open ON incidents(service) WHERE status='open';
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,time TEXT,who TEXT,what TEXT);
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);''')
            yield c
    finally: c.close()
def now(): return time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
def password_hash(p,salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+':'+hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),600000).hex()
def audit(c,user,msg): c.execute('INSERT INTO audit(time,who,what) VALUES(?,?,?)',(now(),user,msg))
def seed(c,fault):
    c.execute('DELETE FROM telemetry')
    t=time.time()-60
    for s,rows in engine.generate(fault).items():
        c.executemany('INSERT INTO telemetry(service,ts,latency_ms,error_rate,saturation) VALUES(?,?,?,?,?)',[(s,t+i,*[r[k] for k in engine.KEYS]) for i,r in enumerate(rows)])
    c.execute("INSERT OR REPLACE INTO meta VALUES('mode',?)",('demo:'+fault,))
    c.execute("INSERT OR REPLACE INTO meta VALUES('revision',?)",(uuid.uuid4().hex,))
def init(c):
    for name,role,env,default in [('alice','operator','TRACEMIND_OPERATOR_PASSWORD','operator-demo-2026'),('bob','approver','TRACEMIND_APPROVER_PASSWORD','approver-demo-2026')]:
        if not c.execute('SELECT 1 FROM users WHERE name=?',(name,)).fetchone():
            c.execute('INSERT INTO users VALUES(?,?,?)',(name,password_hash(os.getenv(env,default)),role))
    if not c.execute('SELECT 1 FROM telemetry LIMIT 1').fetchone(): seed(c,'healthy')
def revision(c): return c.execute("SELECT value FROM meta WHERE key='revision'").fetchone()[0]
def rows(c):
    return {s:[dict(r) for r in c.execute('SELECT ts,latency_ms,error_rate,saturation FROM telemetry WHERE service=? ORDER BY id DESC LIMIT 500',(s,)).fetchall()[::-1]] for s in engine.G}
def analysis(c):
    rev=revision(c)
    if cache.get('rev')!=rev:
        data=rows(c); found=engine.detect(data); hyps=engine.rank(found)
        # Trend projection, not a calibrated probability.
        risks={}
        for s,rs in data.items():
            y=[r['saturation'] for r in rs[-12:]]
            slope=float(engine.np.polyfit(range(len(y)),y,1)[0]) if len(y)>1 else 0
            projected=max(0,min(1,y[-1]+max(0,slope)*10)) if y else 0
            risks[s]={'projected_saturation':round(projected,3),'slope_per_sample':round(slope,5),'level':'high' if projected>=.9 else 'medium' if projected>=.75 else 'low'}
        cache.update(rev=rev,data=data,found=found,hyps=hyps,risks=risks)
    return cache

def sync_incidents(c):
    a=analysis(c); top=a['hyps'][0]['service'] if a['hyps'] else None
    if top: c.execute("INSERT OR IGNORE INTO incidents(service,status,opened) VALUES(?,'open',?)",(top,now()))
    for r in c.execute("SELECT service FROM incidents WHERE status='open'").fetchall():
        if r['service'] not in a['found']: c.execute("UPDATE incidents SET status='resolved',resolved=? WHERE service=? AND status='open'",(now(),r['service']))
def overview(c):
    a=analysis(c); found=a['found']; hyps=a['hyps']; top=hyps[0]['service'] if hyps else None
    return dict(services=list(engine.G),edges=list(engine.G.edges),anomalies=found,hypotheses=hyps,blast_radius=engine.blast_radius(top) if top else [],simulation=engine.simulate(found[top]['saturation'],2) if top else None,risks=a['risks'],mode=c.execute("SELECT value FROM meta WHERE key='mode'").fetchone()[0],actions=[json.loads(r[0]) for r in c.execute('SELECT body FROM actions ORDER BY rowid DESC LIMIT 30')],incidents=[dict(r) for r in c.execute('SELECT * FROM incidents ORDER BY id DESC LIMIT 50')],audit=[dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 50')])
class Login(BaseModel):
    username:str; password:str
class Point(BaseModel):
    service:str; latency_ms:float=Field(ge=0,allow_inf_nan=False); error_rate:float=Field(ge=0,le=1); saturation:float=Field(ge=0,le=1)
class Approval(BaseModel):
    action_hash:str
class Simulation(BaseModel):
    service:str; factor:float=Field(ge=1,le=10)
def user(authorization:str=Header(default='')):
    if not authorization.startswith('Bearer '): raise HTTPException(401,'Login required')
    token=hashlib.sha256(authorization[7:].encode()).hexdigest()
    with lock,db() as c:
        r=c.execute('SELECT users.name,role FROM sessions JOIN users USING(name) WHERE token=? AND expires>?',(token,time.time())).fetchone()
        if not r: raise HTTPException(401,'Invalid or expired session')
        return dict(r)
def require(u,role):
    if u['role']!=role: raise HTTPException(403,'Requires '+role+' role')
@app.get('/')
def home(): return FileResponse(Path(__file__).parent/'static/index.html')
@app.get('/health')
def health(): return {'status':'ok'}
@app.post('/api/v1/login')
def login(p:Login):
    with lock,db() as c:
        init(c); r=c.execute('SELECT * FROM users WHERE name=?',(p.username,)).fetchone()
        if not r or not hmac.compare_digest(r['password'],password_hash(p.password,r['password'].split(':')[0])): raise HTTPException(401,'Invalid credentials')
        token=secrets.token_urlsafe(32); c.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),r['name'],time.time()+28800)); return {'token':token,'username':r['name'],'role':r['role']}
@app.get('/api/v1/overview')
def get_overview(u=Depends(user)):
    with lock,db() as c: return overview(c)
@app.get('/api/v1/telemetry/{service}')
def history(service:str,u=Depends(user)):
    if service not in engine.G: raise HTTPException(404,'Unknown service')
    with lock,db() as c: return rows(c)[service]
@app.post('/api/v1/telemetry',status_code=202)
def ingest(p:Point,u=Depends(user)):
    require(u,'operator')
    if p.service not in engine.G: raise HTTPException(404,'Unknown service')
    with lock,db() as c:
        c.execute('INSERT INTO telemetry(service,ts,latency_ms,error_rate,saturation) VALUES(?,?,?,?,?)',(p.service,time.time(),p.latency_ms,p.error_rate,p.saturation)); c.execute('DELETE FROM telemetry WHERE service=? AND id NOT IN (SELECT id FROM telemetry WHERE service=? ORDER BY id DESC LIMIT 500)',(p.service,p.service)); c.execute("UPDATE meta SET value='external' WHERE key='mode'"); c.execute("UPDATE meta SET value=? WHERE key='revision'",(uuid.uuid4().hex,)); sync_incidents(c)
    return {'accepted':1}
@app.post('/api/v1/demo/{fault}')
def inject(fault:Literal['connection_leak','cache_outage','slow_payment','healthy'],u=Depends(user)):
    require(u,'operator')
    with lock,db() as c: seed(c,fault); sync_incidents(c); audit(c,u['name'],'Loaded demo '+fault); return overview(c)
@app.get('/api/v1/investigation')
def investigation(u=Depends(user)):
    with lock,db() as c: return {**investigate(analysis(c)['found']),'architecture_violations':architecture_violations()}
@app.get('/api/v1/incidents')
def incidents(u=Depends(user)):
    with lock,db() as c: return [dict(r) for r in c.execute('SELECT * FROM incidents ORDER BY id DESC')]
@app.post('/api/v1/simulation')
def simulation(p:Simulation,u=Depends(user)):
    with lock,db() as c:
        rs=rows(c).get(p.service)
        if not rs: raise HTTPException(404,'Unknown service')
        return engine.simulate(rs[-1]['saturation'],p.factor)
@app.post('/api/v1/remediations')
def propose(u=Depends(user)):
    require(u,'operator')
    with lock,db() as c:
        a=analysis(c)
        if not a['hyps']: raise HTTPException(409,'No current anomaly')
        if not overview(c)['mode'].startswith('demo:'): raise HTTPException(409,'Remediation is simulation-only')
        body=dict(id=uuid.uuid4().hex,target=a['hyps'][0]['service'],factor=2,revision=revision(c),proposed_by=u['name'],expires=time.time()+600,status='awaiting_approval'); body['hash']=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest(); c.execute('INSERT INTO actions VALUES(?,?)',(body['id'],json.dumps(body))); audit(c,u['name'],'Proposed '+body['target']); return body
@app.post('/api/v1/remediations/{aid}/approve')
def approve(aid:str,p:Approval,u=Depends(user)):
    require(u,'approver')
    with lock,db() as c:
        r=c.execute('SELECT body FROM actions WHERE id=?',(aid,)).fetchone()
        if not r: raise HTTPException(404,'Unknown action')
        a=json.loads(r[0]);
        if a['proposed_by']==u['name']: raise HTTPException(403,'Self approval forbidden')
        if a['status']!='awaiting_approval' or a['expires']<time.time() or a['hash']!=p.action_hash or a['revision']!=revision(c): raise HTTPException(409,'Stale, expired or invalid action')
        target=a['target']; affected=[target]+engine.blast_radius(target); healthy=engine.generate(); t=time.time()
        for s in affected:
            c.executemany('INSERT INTO telemetry(service,ts,latency_ms,error_rate,saturation) VALUES(?,?,?,?,?)',[(s,t+i/100,*[r[k] for k in engine.KEYS]) for i,r in enumerate(healthy[s][-10:])])
        c.execute("UPDATE meta SET value=? WHERE key='revision'",(uuid.uuid4().hex,)); sync_incidents(c); a['status']='succeeded' if target not in analysis(c)['found'] else 'failed'; a['approved_by']=u['name']; c.execute('UPDATE actions SET body=? WHERE id=?',(json.dumps(a),aid)); audit(c,u['name'],'Simulated remediation '+a['status']+' for '+target); return a
