import os, sqlite3, time
from contextlib import closing

def run(sql, args=()):
    with closing(sqlite3.connect(os.getenv("TRACEMIND_DB","tracemind.db"))) as c, c:
        c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,time TEXT,who TEXT,what TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY,service TEXT,status TEXT,opened TEXT,resolved TEXT)")
        return [dict(r) for r in c.execute(sql,args).fetchall()]

def now(): return time.strftime("%Y-%m-%d %H:%M:%S",time.gmtime())

def audit(who, what):
    run("INSERT INTO audit(time,who,what) VALUES(?,?,?)",(now(),who,what))

def recent_audit():
    return run("SELECT * FROM audit ORDER BY id DESC LIMIT 10")[::-1]

def open_incident(service):
    if not run("SELECT id FROM incidents WHERE service=? AND status='open'",(service,)):
        run("INSERT INTO incidents(service,status,opened) VALUES(?,'open',?)",(service,now()))

def resolve(service):
    run("UPDATE incidents SET status='resolved',resolved=? WHERE service=? AND status='open'",(now(),service))

def incidents():
    return run("SELECT * FROM incidents ORDER BY id DESC")
