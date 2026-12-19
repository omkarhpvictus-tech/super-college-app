#!/usr/bin/env python3
"""ITM Student Hub backend. Python 3.8+ only, no pip install needed.
Run:  python server.py   ->  http://localhost:8000
"""
import base64, json, sqlite3, hashlib, secrets, os, re, datetime as dt
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "hub.db")
PORT = int(os.environ.get("PORT", 8000))
UP = os.path.join(BASE, "uploads"); os.makedirs(UP, exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, name TEXT, salt TEXT, pw TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, created TEXT);
CREATE TABLE IF NOT EXISTS settings(user_id INTEGER PRIMARY KEY, target INTEGER DEFAULT 75, batch TEXT DEFAULT '', exam TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS portals(user_id INTEGER, portal TEXT, portal_user TEXT, since TEXT, PRIMARY KEY(user_id, portal));
CREATE TABLE IF NOT EXISTS attendance(user_id INTEGER, subject TEXT, kind TEXT, attended INTEGER, total INTEGER, pos INTEGER, PRIMARY KEY(user_id, subject, kind));
CREATE TABLE IF NOT EXISTS timetable(id INTEGER PRIMARY KEY, user_id INTEGER, day INTEGER, t_start TEXT, t_end TEXT, subject TEXT, type TEXT, batch TEXT, room TEXT);
CREATE TABLE IF NOT EXISTS courses(id INTEGER PRIMARY KEY, name TEXT, resources INTEGER, assignments INTEGER, progress INTEGER);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, name TEXT, subject TEXT, due TEXT);
CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY, text TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS lockouts(username TEXT PRIMARY KEY, fails INTEGER, until TEXT);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT, subject TEXT, type TEXT, filename TEXT, stored TEXT, size INTEGER, created TEXT);
CREATE TABLE IF NOT EXISTS note_helpful(note_id INTEGER, user_id INTEGER, PRIMARY KEY(note_id, user_id));
CREATE TABLE IF NOT EXISTS grades(user_id INTEGER, sem INTEGER, subject TEXT, credits REAL, marks REAL);
CREATE TABLE IF NOT EXISTS todos(id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT, subject TEXT, due TEXT, done INTEGER DEFAULT 0);
"""

# ---- demo seed data (same as the original app) ----
ATT = [("DBMS", [("Theory", 24, 32), ("Practical", 9, 10)]), ("Data Structures", [("Theory", 30, 34), ("Practical", 8, 10)]),
       ("OOPS", [("Theory", 22, 30), ("Practical", 6, 10)]), ("Probability and Statistics", [("Theory", 26, 33)]),
       ("Technical Communication", [("Theory", 17, 22)]), ("Python", [("Practical", 7, 9)]), ("PBL", [("Practical", 10, 12)])]
COURSES = [("Database Management Systems", 4, 2, 50), ("Data Structures", 6, 3, 75), ("Object Oriented Programming", 5, 4, 60),
           ("Probability and Statistics", 7, 3, 40), ("Technical Communication", 3, 1, 20), ("Python", 4, 1, 35)]
TASKS = [("DBMS: ER diagram sheet", "DBMS", 2), ("Data Structures: Linked list problems", "Data Structures", 5),
         ("OOPS: Inheritance programs", "OOPS", 1), ("PBL: Mini project demo", "PBL", 9)]
NOTICES = ["Mid-sem timetable will be shared on Monday.", "Library closed this Saturday.", "Fee receipt upload deadline extended."]
TT = {1: [("11:00", "12:40", "Data Structures", "Lab", "B1", "Python Lab"), ("11:00", "12:40", "Python", "Lab", "B2", "MBA KB"), ("12:40", "1:30", "VAC", "Class"),
          ("1:30", "2:20", "Technical Communication", "Theory"), ("2:50", "3:40", "Data Structures", "Theory"), ("3:40", "4:30", "DBMS", "Theory"), ("4:30", "5:20", "Probability and Statistics", "Theory")],
      2: [("11:00", "11:50", "OOPS", "Theory"), ("11:50", "12:40", "OOPS", "Theory"), ("12:40", "1:30", "DBMS", "Theory"), ("1:30", "2:20", "Probability and Statistics", "Theory"),
          ("2:50", "3:40", "Data Structures", "Theory"), ("3:40", "4:30", "Technical Communication", "Theory"), ("4:30", "5:20", "Library", "Library")],
      3: [("11:00", "11:50", "Technical Communication", "Theory"), ("11:50", "12:40", "VAC", "Class"), ("12:40", "2:20", "Python", "Lab", "B1", "MBA KB"),
          ("12:40", "2:20", "Data Structures", "Lab", "B2", "OS Lab"), ("2:50", "3:40", "Probability and Statistics", "Theory"), ("3:40", "4:30", "Data Structures", "Theory"), ("4:30", "5:20", "DBMS", "Theory")],
      4: [("11:00", "11:50", "DBMS", "Theory"), ("11:50", "12:40", "OOPS", "Theory"), ("12:40", "1:30", "Technical Communication", "Theory"), ("1:30", "2:20", "VAC", "Class"),
          ("2:50", "4:30", "OOPS", "Lab", "B1", "MBA KB"), ("2:50", "4:30", "DBMS", "Lab", "B2", "Network NRB"), ("4:30", "5:20", "Probability and Statistics", "Theory")],
      5: [("11:00", "11:50", "Data Structures", "Theory"), ("11:50", "12:40", "VAC", "Class"), ("12:40", "2:20", "DBMS", "Lab", "B1", "Network NRB"),
          ("12:40", "2:20", "OOPS", "Lab", "B2", "ADA NRB"), ("2:50", "3:40", "OOPS", "Theory"), ("3:40", "5:20", "PBL", "PBL")]}


class ApiError(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg


def now(): return dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
def n24(t):
    h, m = t.split(":"); h = int(h); return "%02d:%s" % (h + 12 if h < 8 else h, m)
def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c


def init_db():
    con = db(); con.executescript(SCHEMA)
    if not con.execute("SELECT 1 FROM courses").fetchone():
        today = dt.date.today()
        con.executemany("INSERT INTO courses(name,resources,assignments,progress) VALUES(?,?,?,?)", COURSES)
        con.executemany("INSERT INTO tasks(name,subject,due) VALUES(?,?,?)", [(n, s, (today + dt.timedelta(days=d)).isoformat()) for n, s, d in TASKS])
        con.executemany("INSERT INTO notices(text,created) VALUES(?,?)", [(n, now()) for n in NOTICES])
    con.commit(); con.close()


def seed_timetable(con, uid):
    con.execute("DELETE FROM timetable WHERE user_id=?", (uid,))
    for d, rows in TT.items():
        for r in rows:
            r = list(r) + [""] * (6 - len(r))
            con.execute("INSERT INTO timetable(user_id,day,t_start,t_end,subject,type,batch,room) VALUES(?,?,?,?,?,?,?,?)",
                        (uid, d, n24(r[0]), n24(r[1]), r[2], r[3], r[4], r[5]))


def hash_pw(pw, salt): return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 120000).hex()
def new_session(con, uid):
    t = secrets.token_hex(24); con.execute("INSERT INTO sessions VALUES(?,?,?)", (t, uid, now())); return {"token": t}


def timetable(con, uid):
    tt = {d: [] for d in range(1, 6)}
    for r in con.execute("SELECT * FROM timetable WHERE user_id=? ORDER BY day,t_start,id", (uid,)):
        tt[r["day"]].append([r["t_start"], r["t_end"], r["subject"], r["type"], r["batch"] or "", r["room"] or ""])
    return tt


def bootstrap(con, uid):
    u = con.execute("SELECT username,name FROM users WHERE id=?", (uid,)).fetchone()
    s = con.execute("SELECT target,batch,exam FROM settings WHERE user_id=?", (uid,)).fetchone()
    subj = {}
    for r in con.execute("SELECT subject,kind,attended,total FROM attendance WHERE user_id=? ORDER BY pos,rowid", (uid,)):
        subj.setdefault(r["subject"], []).append([r["kind"], r["attended"], r["total"]])
    today = dt.date.today()
    tasks = []
    for r in con.execute("SELECT name,subject,due FROM tasks ORDER BY due"):
        d = (dt.date.fromisoformat(r["due"]) - today).days
        if d >= 0: tasks.append({"n": r["name"], "s": r["subject"], "d": d})
    return {"user": {"username": u["username"], "name": u["name"] or u["username"]},
            "settings": dict(s),
            "portals": {r["portal"]: {"user": r["portal_user"], "since": r["since"]} for r in con.execute("SELECT * FROM portals WHERE user_id=?", (uid,))},
            "subjects": [{"n": n, "p": p} for n, p in subj.items()],
            "courses": [{"n": r["name"], "r": r["resources"], "a": r["assignments"], "g": r["progress"]} for r in con.execute("SELECT * FROM courses")],
            "tasks": tasks, "notices": [r["text"] for r in con.execute("SELECT text FROM notices ORDER BY id")],
            "timetable": timetable(con, uid),
            "grades": [dict(r) for r in con.execute("SELECT sem,subject,credits,marks FROM grades WHERE user_id=? ORDER BY sem", (uid,))],
            "todos": [dict(r) for r in con.execute("SELECT id,title,subject,due,done FROM todos WHERE user_id=? ORDER BY id", (uid,))]}


def api(con, m, p, b, token, qs=None):
    qs = qs or {}
    if not isinstance(b, dict): raise ApiError(400, "Bad request")
    if (m, p) == ("GET", "/api/health"): return {"ok": True}
    if (m, p) == ("POST", "/api/register"):
        u, pw, name = str(b.get("username", "")).strip(), str(b.get("password", "")), str(b.get("name", "")).strip()[:60]
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,30}", u): raise ApiError(400, "Username: 3-30 letters/numbers")
        if len(pw) < 6: raise ApiError(400, "Password must be at least 6 characters")
        if con.execute("SELECT 1 FROM users WHERE username=? COLLATE NOCASE", (u,)).fetchone(): raise ApiError(409, "Username already taken")
        salt = secrets.token_hex(16)
        uid = con.execute("INSERT INTO users(username,name,salt,pw,created) VALUES(?,?,?,?,?)", (u, name, salt, hash_pw(pw, salt), now())).lastrowid
        con.execute("INSERT INTO settings(user_id) VALUES(?)", (uid,))
        for i, (n, parts) in enumerate(ATT):
            for k, a, t in parts: con.execute("INSERT INTO attendance VALUES(?,?,?,?,?,?)", (uid, n, k, a, t, i))
        seed_timetable(con, uid)
        return new_session(con, uid)
    if (m, p) == ("POST", "/api/login"):
        un = str(b.get("username", "")).strip()
        lk = con.execute("SELECT fails,until FROM lockouts WHERE username=?", (un.lower(),)).fetchone()
        if lk and lk["until"] > now(): raise ApiError(429, "Too many wrong attempts. Try again in 5 minutes.")
        r = con.execute("SELECT id,salt,pw FROM users WHERE username=? COLLATE NOCASE", (un,)).fetchone()
        if not r or not secrets.compare_digest(r["pw"], hash_pw(str(b.get("password", "")), r["salt"])):
            f = (lk["fails"] if lk else 0) + 1
            until = (dt.datetime.utcnow() + dt.timedelta(minutes=5)).replace(microsecond=0).isoformat() + "Z" if f >= 5 else ""
            con.execute("INSERT OR REPLACE INTO lockouts VALUES(?,?,?)", (un.lower(), 0 if until else f, until)); con.commit()
            raise ApiError(401, "Wrong username or password")
        con.execute("DELETE FROM lockouts WHERE username=?", (un.lower(),))
        return new_session(con, r["id"])

    row = con.execute("SELECT user_id FROM sessions WHERE token=? AND created>?", (token, (dt.datetime.utcnow() - dt.timedelta(days=30)).replace(microsecond=0).isoformat() + "Z")).fetchone()
    if not row: raise ApiError(401, "Please sign in")
    uid = row[0]
    if (m, p) == ("GET", "/api/bootstrap"): return bootstrap(con, uid)
    if (m, p) == ("POST", "/api/logout"):
        con.execute("DELETE FROM sessions WHERE token=?", (token,)); return {"ok": True}
    if (m, p) == ("PUT", "/api/settings"):
        if "target" in b:
            if not isinstance(b["target"], int) or not 50 <= b["target"] <= 95: raise ApiError(400, "Target must be 50-95")
            con.execute("UPDATE settings SET target=? WHERE user_id=?", (b["target"], uid))
        if "batch" in b:
            if b["batch"] not in ("", "B1", "B2"): raise ApiError(400, "Invalid batch")
            con.execute("UPDATE settings SET batch=? WHERE user_id=?", (b["batch"], uid))
        if "exam" in b:
            if not re.fullmatch(r"(\d{4}-\d{2}-\d{2})?", str(b["exam"])): raise ApiError(400, "Invalid date")
            con.execute("UPDATE settings SET exam=? WHERE user_id=?", (b["exam"], uid))
        return {"ok": True}
    m2 = re.fullmatch(r"/api/portal/(mis|lms)", p)
    if m2 and m == "POST":
        user = str(b.get("user", "")).strip()[:60]
        if not user or not b.get("password"): raise ApiError(400, "Enter both username and password.")
        t = now()  # portal password is never stored
        con.execute("INSERT OR REPLACE INTO portals VALUES(?,?,?,?)", (uid, m2.group(1), user, t))
        return {"user": user, "since": t}
    if m2 and m == "DELETE":
        con.execute("DELETE FROM portals WHERE user_id=? AND portal=?", (uid, m2.group(1))); return {"ok": True}
    if (m, p) == ("PUT", "/api/timetable"):
        ok = lambda t: isinstance(t, str) and re.fullmatch(r"\d{1,2}:\d{2}", t)
        for d in "12345":
            if not isinstance(b.get(d), list): raise ApiError(400, "Invalid timetable")
            for c in b[d]:
                if not (isinstance(c, list) and len(c) >= 4 and ok(c[0]) and ok(c[1]) and isinstance(c[2], str)): raise ApiError(400, "Invalid timetable")
        con.execute("DELETE FROM timetable WHERE user_id=?", (uid,))
        for d in "12345":
            for c in b[d]:
                c = [str(x) for x in c] + [""] * (6 - len(c))
                con.execute("INSERT INTO timetable(user_id,day,t_start,t_end,subject,type,batch,room) VALUES(?,?,?,?,?,?,?,?)", (uid, int(d), *c[:6]))
        return {"ok": True}
    if (m, p) == ("DELETE", "/api/timetable"):
        seed_timetable(con, uid); return {"timetable": timetable(con, uid)}
    if (m, p) == ("PUT", "/api/attendance"):  # {subject, kind, attended, total}
        a, t = b.get("attended"), b.get("total")
        if not (isinstance(a, int) and isinstance(t, int) and 0 <= a <= t): raise ApiError(400, "Invalid numbers")
        n = con.execute("UPDATE attendance SET attended=?,total=? WHERE user_id=? AND subject=? AND kind=?", (a, t, uid, b.get("subject"), b.get("kind"))).rowcount
        if not n: raise ApiError(404, "Subject not found")
        return {"ok": True}
    def check_pw(pw):
        r = con.execute("SELECT salt,pw FROM users WHERE id=?", (uid,)).fetchone()
        return secrets.compare_digest(r["pw"], hash_pw(str(pw or ""), r["salt"]))
    if (m, p) == ("POST", "/api/password"):
        if not check_pw(b.get("old")): raise ApiError(401, "Current password is wrong")
        npw = str(b.get("new", ""))
        if len(npw) < 6: raise ApiError(400, "Password must be at least 6 characters")
        salt = secrets.token_hex(16)
        con.execute("UPDATE users SET salt=?,pw=? WHERE id=?", (salt, hash_pw(npw, salt), uid))
        con.execute("DELETE FROM sessions WHERE user_id=? AND token!=?", (uid, token)); return {"ok": True}
    if (m, p) == ("POST", "/api/logout_all"):
        con.execute("DELETE FROM sessions WHERE user_id=?", (uid,)); return {"ok": True}
    if (m, p) == ("DELETE", "/api/account"):
        if not check_pw(b.get("password")): raise ApiError(401, "Password is wrong")
        for r in con.execute("SELECT stored FROM notes WHERE user_id=?", (uid,)).fetchall():
            try: os.remove(os.path.join(UP, r["stored"]))
            except OSError: pass
        con.execute("DELETE FROM note_helpful WHERE user_id=? OR note_id IN (SELECT id FROM notes WHERE user_id=?)", (uid, uid))
        for t in ("notes", "grades", "todos", "timetable", "attendance", "portals", "settings", "sessions"):
            con.execute("DELETE FROM %s WHERE user_id=?" % t, (uid,))
        con.execute("DELETE FROM users WHERE id=?", (uid,)); return {"ok": True}
    # ---- notes / PYQ sharing ----
    if (m, p) == ("GET", "/api/notes"):
        sub = qs.get("subject", "")
        rows = con.execute("""SELECT n.id,n.title,n.subject,n.type,n.filename,n.size,n.user_id,u.name,u.username,
            (SELECT COUNT(*) FROM note_helpful h WHERE h.note_id=n.id) AS helpful,
            (SELECT COUNT(*) FROM note_helpful h WHERE h.note_id=n.id AND h.user_id=?) AS voted
            FROM notes n JOIN users u ON u.id=n.user_id WHERE (?='' OR n.subject=?) AND n.title LIKE ?
            ORDER BY helpful DESC, n.id DESC LIMIT 100""", (uid, sub, sub, "%" + qs.get("q", "") + "%")).fetchall()
        return {"notes": [{"id": r["id"], "title": r["title"], "subject": r["subject"], "type": r["type"], "filename": r["filename"], "size": r["size"],
                           "by": r["name"] or r["username"], "helpful": r["helpful"], "voted": r["voted"], "mine": r["user_id"] == uid} for r in rows]}
    if (m, p) == ("POST", "/api/notes"):
        title, ty = str(b.get("title", "")).strip()[:100], b.get("type")
        ext = os.path.splitext(str(b.get("filename", "")))[1].lower()
        if not title or ty not in ("Notes", "PYQ", "Assignment"): raise ApiError(400, "Title and type are required")
        if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".doc", ".docx", ".ppt", ".pptx"): raise ApiError(400, "Allowed: PDF, image, Word, PPT")
        try: raw = base64.b64decode(str(b.get("data", "")), validate=True)
        except Exception: raise ApiError(400, "Bad file data")
        if not raw or len(raw) > 5 * 1024 * 1024: raise ApiError(400, "File must be under 5 MB")
        stored = secrets.token_hex(16) + ext
        with open(os.path.join(UP, stored), "wb") as f: f.write(raw)
        nid = con.execute("INSERT INTO notes(user_id,title,subject,type,filename,stored,size,created) VALUES(?,?,?,?,?,?,?,?)",
                          (uid, title, str(b.get("subject", "Other"))[:60], ty, os.path.basename(str(b["filename"]))[:120], stored, len(raw), now())).lastrowid
        return {"id": nid}
    m3 = re.fullmatch(r"/api/notes/(\d+)(/download|/helpful)?", p)
    if m3:
        nid, sfx = int(m3.group(1)), m3.group(2)
        n = con.execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()
        if not n: raise ApiError(404, "Not found")
        if m == "GET" and sfx == "/download": return ("file", os.path.join(UP, n["stored"]))
        if m == "POST" and sfx == "/helpful":
            if con.execute("DELETE FROM note_helpful WHERE note_id=? AND user_id=?", (nid, uid)).rowcount == 0:
                con.execute("INSERT INTO note_helpful VALUES(?,?)", (nid, uid))
            return {"ok": True}
        if m == "DELETE" and not sfx:
            if n["user_id"] != uid: raise ApiError(403, "You can delete only your own uploads")
            try: os.remove(os.path.join(UP, n["stored"]))
            except OSError: pass
            con.execute("DELETE FROM note_helpful WHERE note_id=?", (nid,)); con.execute("DELETE FROM notes WHERE id=?", (nid,)); return {"ok": True}
    # ---- grades (RGPV 10-point; grade points are computed in the app) ----
    if (m, p) == ("POST", "/api/grades"):
        sem, rows = b.get("sem"), b.get("rows")
        if not (isinstance(sem, int) and 1 <= sem <= 8 and isinstance(rows, list) and 1 <= len(rows) <= 15): raise ApiError(400, "Invalid semester data")
        num = lambda x, lo, hi: isinstance(x, (int, float)) and not isinstance(x, bool) and lo <= x <= hi
        for r in rows:
            if not (isinstance(r, dict) and str(r.get("subject", "")).strip() and num(r.get("credits"), 0.5, 10) and num(r.get("marks"), 0, 100)): raise ApiError(400, "Invalid subject row")
        con.execute("DELETE FROM grades WHERE user_id=? AND sem=?", (uid, sem))
        for r in rows: con.execute("INSERT INTO grades VALUES(?,?,?,?,?)", (uid, sem, str(r["subject"]).strip()[:60], r["credits"], r["marks"]))
        return {"ok": True}
    m4 = re.fullmatch(r"/api/grades/([1-8])", p)
    if m4 and m == "DELETE":
        con.execute("DELETE FROM grades WHERE user_id=? AND sem=?", (uid, int(m4.group(1)))); return {"ok": True}
    # ---- personal to-do ----
    if (m, p) == ("POST", "/api/todos"):
        title, due = str(b.get("title", "")).strip()[:100], str(b.get("due", ""))
        if not title or not re.fullmatch(r"(\d{4}-\d{2}-\d{2})?", due): raise ApiError(400, "Invalid task")
        return {"id": con.execute("INSERT INTO todos(user_id,title,subject,due) VALUES(?,?,?,?)", (uid, title, str(b.get("subject", "Other"))[:60], due)).lastrowid}
    m5 = re.fullmatch(r"/api/todos/(\d+)", p)
    if m5 and m == "PUT":
        con.execute("UPDATE todos SET done=? WHERE id=? AND user_id=?", (1 if b.get("done") else 0, int(m5.group(1)), uid)); return {"ok": True}
    if m5 and m == "DELETE":
        con.execute("DELETE FROM todos WHERE id=? AND user_id=?", (int(m5.group(1)), uid)); return {"ok": True}
    raise ApiError(404, "Not found")


class H(BaseHTTPRequestHandler):
    def send(self, code, obj=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store"); self.send_header("X-Content-Type-Options", "nosniff"); self.end_headers(); self.wfile.write(data)

    def handle_any(self, m):
        p = urlparse(self.path).path
        if not p.startswith("/api/"):
            if m == "GET" and p in ("/", "/index.html"):
                return self.send(200, raw=open(os.path.join(BASE, "static", "index.html"), "rb").read(), ctype="text/html")
            return self.send(404, {"error": "Not found"})
        con = db()
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 8_000_000: raise ApiError(413, "File too large (max 5 MB)")
            body = json.loads(self.rfile.read(n)) if n else {}
            out = api(con, m, p, body, self.headers.get("Authorization", "").replace("Bearer ", ""), {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()})
            con.commit()
            if isinstance(out, tuple): self.send(200, raw=open(out[1], "rb").read(), ctype="application/octet-stream")
            else: self.send(200, out)
        except ApiError as e: self.send(e.code, {"error": e.msg})
        except ValueError: self.send(400, {"error": "Bad JSON"})
        except Exception as e: print("ERROR", e); self.send(500, {"error": "Server error"})
        finally: con.close()

    def do_GET(self): self.handle_any("GET")
    def do_POST(self): self.handle_any("POST")
    def do_PUT(self): self.handle_any("PUT")
    def do_DELETE(self): self.handle_any("DELETE")
    def log_message(self, f, *a): print("%s %s" % (self.command, self.path))


if __name__ == "__main__":
    init_db()
    print("ITM Student Hub running -> http://localhost:%d" % PORT)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
