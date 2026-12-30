import os, re, io, json, random, secrets, sqlite3, hashlib, hmac
from html import escape
from fastapi import FastAPI, Request, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.middleware.sessions import SessionMiddleware
from dotenv import load_dotenv

load_dotenv()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
app = FastAPI()
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SECRET_KEY") or secrets.token_hex(32))
DB = os.getenv("DB_PATH", "aptis.db")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]
USE_PG = DATABASE_URL.startswith("postgresql://")

def _to_pg(sql):
    s = sql
    s = s.replace("DEFAULT (datetime('now','localtime'))", "DEFAULT to_char(CURRENT_TIMESTAMP,'YYYY-MM-DD HH24:MI:SS')")
    s = s.replace("datetime('now','localtime')", "to_char(CURRENT_TIMESTAMP,'YYYY-MM-DD HH24:MI:SS')")
    s = re.sub(r"\bid\s+INTEGER\s+PRIMARY\s+KEY\b", "id SERIAL PRIMARY KEY", s, flags=re.I)
    s = re.sub(
        r"INSERT\s+OR\s+REPLACE\s+INTO\s+users\s+VALUES\(\s*'admin'\s*,\s*\?\s*,\s*'admin'\s*\)",
        "INSERT INTO users(name,pw,role) VALUES('admin',%s,'admin') ON CONFLICT(name) DO UPDATE SET pw=EXCLUDED.pw, role=EXCLUDED.role",
        s,
        flags=re.I,
    )
    # Quote PostgreSQL reserved keyword `user` outside single-quoted string literals
    parts = re.split(r"('(?:''|[^'])*')", s)
    for idx in range(0, len(parts), 2):
        parts[idx] = re.sub(r'(?<!")\buser\b(?!")', '"user"', parts[idx], flags=re.I)
    s = "".join(parts)
    return s.replace("?", "%s")

def q(sql, *args):
    if USE_PG:
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as con:
            with con.cursor() as cur:
                cur.execute(_to_pg(sql), args)
                return cur.fetchall() if cur.description else []
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    with con:
        rows = con.execute(sql, args).fetchall()
    con.close()
    return rows

def insert_id(sql, *args):
    if USE_PG:
        import psycopg
        pg_sql = _to_pg(sql).rstrip().rstrip(";") + " RETURNING id"
        with psycopg.connect(DATABASE_URL) as con:
            with con.cursor() as cur:
                cur.execute(pg_sql, args)
                return cur.fetchone()[0]
    con = sqlite3.connect(DB)
    with con:
        cur = con.execute(sql, args)
        rid = cur.lastrowid
    con.close()
    return rid

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200000).hex()

q("CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, pw TEXT, role TEXT)")
q("CREATE TABLE IF NOT EXISTS lessons(id INTEGER PRIMARY KEY, topic TEXT, sentences TEXT, approved INTEGER DEFAULT 0)")
q("CREATE TABLE IF NOT EXISTS results(id INTEGER PRIMARY KEY, user TEXT, lesson INTEGER, score INTEGER, total INTEGER, at TEXT DEFAULT (datetime('now','localtime')))")
if ADMIN_PASSWORD:
    q("INSERT OR REPLACE INTO users VALUES('admin',?,'admin')", hash_pw(ADMIN_PASSWORD))

CSS = """
:root{
  --bg:#f8fafc;--card:#ffffff;--ink:#0f172a;--muted:#64748b;--border:#e2e8f0;
  --purple:#6d28d9;--purple-dark:#5b21b6;--red:#dc2626;--gray-ans:#64748b;
  --reading:#2563eb;--reading-bg:#eff6ff;
  --listening:#16a34a;--listening-bg:#f0fdf4;
  --writing:#ea580c;--writing-bg:#fff7ed;
  --speaking:#9333ea;--speaking-bg:#faf5ff;
  --gv:#e11d48;--gv-bg:#fff1f2;
  --shadow:0 1px 3px rgba(15,23,42,.06),0 1px 2px rgba(15,23,42,.04);
  --shadow-md:0 6px 18px rgba(15,23,42,.07);
}
*{box-sizing:border-box}
body{font-family:'Inter',system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:72rem;margin:auto;padding:1rem 1.25rem 3rem;background:var(--bg);color:var(--ink);line-height:1.6}
a{color:var(--reading);text-decoration:none}a:hover{text-decoration:none}
nav{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center;background:#fff;border:1px solid var(--border);border-radius:14px;padding:.65rem 1rem;margin-bottom:1.5rem;box-shadow:var(--shadow)}
nav .brand{font-weight:800;font-size:1.05rem;color:var(--ink);margin-right:.5rem;display:inline-flex;align-items:center;gap:.45rem}
nav .brand-dot{width:10px;height:10px;border-radius:999px;background:linear-gradient(135deg,var(--purple),var(--reading))}
nav a{font-weight:600;font-size:.92rem;color:#334155;padding:.45rem .8rem;border-radius:8px;transition:background .15s,color .15s}
nav a:hover{background:#f1f5f9;color:var(--reading)}
nav .user-pill{margin-left:auto;background:#f1f5f9;color:#334155;padding:.35rem .75rem;border-radius:999px;font-size:.85rem;font-weight:600}
@media(max-width:640px){nav .user-pill{margin-left:0}}
h1{font-size:1.75rem;font-weight:800;letter-spacing:-.02em;margin:.25rem 0 1.1rem;color:#0f172a}
h2{font-size:1.15rem;font-weight:700;margin:1.35rem 0 .65rem;display:flex;align-items:center;gap:.5rem}
input,textarea,select,button{font:inherit;padding:.65rem .85rem;max-width:100%;border-radius:10px}
input,textarea,select{border:1px solid var(--border);background:#fff;transition:border-color .15s,box-shadow .15s}
input:focus,textarea:focus,select:focus{outline:none;border-color:var(--reading);box-shadow:0 0 0 3px rgba(37,99,235,.12)}
textarea{width:100%}
button{background:var(--reading);color:#fff;border:0;cursor:pointer;font-weight:600;min-height:42px;transition:transform .1s,opacity .15s,box-shadow .15s;box-shadow:0 1px 2px rgba(15,23,42,.08)}
button:hover{opacity:.94}button:active{transform:translateY(1px)}
ul{list-style:none;padding:0;margin:.5rem 0}
li,.first{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:.9rem 1.05rem;margin:.5rem 0;box-shadow:var(--shadow)}
li.move{cursor:grab;user-select:none;transition:box-shadow .15s}
li.move:hover{box-shadow:var(--shadow-md)}
.ok{border-left:5px solid #16a34a;background:#f0fdf4}.no{border-left:5px solid #dc2626;background:#fef2f2}
.skill-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:.75rem;margin-bottom:1.5rem}
.skill-card{background:#fff;border:1px solid var(--border);border-radius:14px;padding:.85rem 1rem;display:flex;align-items:center;gap:.8rem;box-shadow:var(--shadow)}
.skill-card.active{border-color:#93c5fd;box-shadow:0 2px 10px rgba(37,99,235,.08)}
.skill-ico{width:40px;height:40px;border-radius:11px;display:flex;align-items:center;justify-content:center;font-size:1.15rem;flex-shrink:0}
.skill-pill{display:inline-flex;align-items:center;gap:.35rem;padding:.22rem .7rem;border-radius:999px;font-size:.82rem;font-weight:700}
.sk-reading{background:var(--reading-bg);color:var(--reading);border:1px solid #bfdbfe}
.sk-listening{background:var(--listening-bg);color:var(--listening);border:1px solid #bbf7d0}
.sk-writing{background:var(--writing-bg);color:var(--writing);border:1px solid #fed7aa}
.sk-speaking{background:var(--speaking-bg);color:var(--speaking);border:1px solid #e9d5ff}
.sk-gv{background:var(--gv-bg);color:var(--gv);border:1px solid #fecdd3}
.part-box{background:#fff;border:1px solid var(--border);border-radius:16px;padding:1rem 1.15rem;margin-bottom:1rem;box-shadow:var(--shadow)}
.part-box summary{cursor:pointer;list-style:none;display:flex;justify-content:space-between;align-items:center;gap:.75rem;font-weight:700;font-size:1.05rem}
.part-box summary::-webkit-details-marker{display:none}
.lesson-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:.65rem;margin-top:.85rem}
.lesson-tile{display:flex;flex-direction:column;justify-content:space-between;gap:.4rem;background:#f8fafc;border:1px solid var(--border);border-radius:12px;padding:.85rem 1rem;color:var(--ink);transition:border-color .15s,background .15s,transform .12s}
.lesson-tile:hover{background:#fff;border-color:#93c5fd;transform:translateY(-2px);box-shadow:var(--shadow-md)}
.lesson-tile .title{font-weight:600;color:#0f172a}
.lesson-tile .meta{font-size:.82rem;color:var(--muted);display:flex;justify-content:space-between;align-items:center}
.btn-purple{background:var(--purple)}.btn-purple:hover{background:var(--purple-dark)}
.btn-finish{background:#0f172a}
.aptis-bar{background:#fff;border:1px solid var(--border);border-radius:14px;padding:.85rem 1.05rem;margin-bottom:1rem;position:sticky;top:.5rem;z-index:20;box-shadow:var(--shadow-md)}
.prog-wrap{height:8px;background:#e2e8f0;border-radius:999px;overflow:hidden;margin:.55rem 0 .7rem}
.prog-fill{height:100%;width:0%;background:var(--red);transition:width .25s ease}
.qnav{display:flex;gap:.4rem;flex-wrap:wrap;align-items:center}
.qdot{min-width:36px;height:36px;padding:0 .5rem;border-radius:8px;border:1px solid var(--border);background:#fff;color:var(--ink);font-weight:700;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;font-size:.88rem;min-height:36px;box-shadow:none}
.qdot.ans{background:var(--gray-ans);color:#fff;border-color:var(--gray-ans)}
.qdot.flag{outline:2px solid #f59e0b;outline-offset:1px}
.qdot.cur{box-shadow:0 0 0 2px var(--purple)}
.flag-btn{background:#fff;color:#b45309;border:1px solid #fcd34d;padding:.25rem .65rem;min-height:32px;font-size:.82rem;border-radius:8px;box-shadow:none}
.flag-btn.active{background:#fef3c7;border-color:#f59e0b}
.opt:has(input:checked){border-color:var(--purple);background:#faf5ff}
nav a.is-active{background:#eff6ff;color:var(--reading)}
nav .nav-right{margin-left:auto;display:flex;align-items:center;gap:.45rem}
nav .user-pill{margin-left:0}
@media(max-width:700px){nav .nav-right{margin-left:0;width:100%;justify-content:space-between;padding-top:.35rem;border-top:1px solid var(--border)}}
.hero-card{background:linear-gradient(135deg,#ffffff 0%,#f5f3ff 100%);border:1px solid var(--border);border-radius:16px;padding:1.25rem 1.4rem;margin-bottom:1.15rem;box-shadow:var(--shadow);display:flex;justify-content:space-between;align-items:center;gap:1rem;flex-wrap:wrap}
.hero-actions{display:flex;gap:.55rem;flex-wrap:wrap}
.kpi-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.7rem;margin-bottom:1rem}
.kpi-card{background:#fff;border:1px solid var(--border);border-radius:14px;padding:.85rem 1rem;box-shadow:var(--shadow)}
.kpi-card .k-lbl{font-size:.82rem;color:var(--muted);font-weight:600}
.kpi-card .k-val{font-size:1.5rem;font-weight:800;color:var(--ink);line-height:1.2;margin-top:.15rem}
.kpi-card .k-sub{font-size:.78rem;color:var(--muted);margin-top:.15rem}
.filter-bar{display:flex;gap:.4rem;flex-wrap:wrap;align-items:center;margin:.6rem 0 .85rem}
.chip{min-height:34px;padding:.3rem .75rem;border-radius:999px;border:1px solid var(--border);background:#fff;color:#334155;font-size:.84rem;font-weight:600;box-shadow:none;cursor:pointer}
.chip:hover{background:#f1f5f9}
.chip.active{background:var(--ink);color:#fff;border-color:var(--ink)}
.search-inp{margin-left:auto;min-width:190px;flex:0 1 240px;padding:.4rem .75rem;font-size:.9rem;border-radius:999px}
@media(max-width:640px){.search-inp{margin-left:0;flex:1 1 100%}}
.p-tag{display:inline-block;background:var(--reading-bg);color:var(--reading);border:1px solid #bfdbfe;border-radius:6px;padding:.05rem .42rem;font-size:.72rem;font-weight:700;margin-right:.25rem;vertical-align:middle}
.tile-acts{display:flex;gap:.35rem}
.tile-act{display:inline-flex;align-items:center;padding:.22rem .6rem;border-radius:7px;font-size:.8rem;font-weight:600;background:var(--reading);color:#fff}
.tile-act.alt{background:#fff;color:var(--ink);border:1px solid var(--border)}
.tile-act:hover{opacity:.9}
.adm-tabs{display:flex;gap:.4rem;flex-wrap:wrap;margin-bottom:.75rem}
.adm-tab{min-height:36px;padding:.35rem .85rem;border-radius:8px;border:1px solid var(--border);background:#f8fafc;color:#334155;font-size:.88rem;font-weight:600;box-shadow:none}
.adm-tab.active{background:var(--purple);color:#fff;border-color:var(--purple)}
.adm-pane{display:none}.adm-pane.active{display:block}
.adm-row{display:flex;justify-content:space-between;align-items:center;gap:.6rem;flex-wrap:wrap;background:#fff;border:1px solid var(--border);border-radius:10px;padding:.65rem .9rem;margin:.4rem 0}
.adm-row:hover{border-color:#cbd5e1}
.adm-ok{background:#dcfce7;color:#166534;padding:.12rem .5rem;border-radius:999px;font-size:.75rem;font-weight:700}
.adm-draft{background:#fef3c7;color:#92400e;padding:.12rem .5rem;border-radius:999px;font-size:.75rem;font-weight:700}
.btn-sm{min-height:34px;padding:.25rem .65rem;font-size:.82rem;border-radius:7px;box-shadow:none}
.btn-outline{background:#fff;color:#0f172a;border:1px solid var(--border);box-shadow:none}
"""

def page(req, title, body):
    u = req.session.get("user")
    role = req.session.get("role")
    path = req.url.path
    def lnk(href, label, match=None):
        active = path == href if match is None else match(path)
        return f"<a href='{href}' class='{'is-active' if active else ''}'>{label}</a>"

    nav = "<span class='brand'><span class='brand-dot'></span>Aptis ESOL</span>"
    if not u:
        nav += lnk("/login", "Đăng nhập")
    elif role == "admin":
        nav += lnk("/admin", "Quản lý đề", lambda p: p == "/admin" or p.startswith("/admin/exam") or p.startswith("/admin/edit"))
        nav += lnk("/admin/import", "Nhập ảnh / AI", lambda p: p.startswith("/admin/import"))
        nav += lnk("/kho", "Kho tài liệu", lambda p: p.startswith("/kho"))
        nav += lnk("/", "Xem cấu trúc đề", lambda p: p == "/" or p.startswith("/do/") or p.startswith("/exam/"))
        nav += f"<div class='nav-right'><span class='user-pill'>Admin • {escape(u)}</span><a href='/logout'>Đăng xuất</a></div>"
    else:
        nav += lnk("/", "Trang chủ", lambda p: p == "/" or p.startswith("/do/") or p.startswith("/exam/"))
        nav += lnk("/study", "Học tập", lambda p: p == "/study" or (p.startswith("/study/") and not p.startswith("/study/notes")))
        nav += lnk("/study/notes", "Sổ tay", lambda p: p.startswith("/study/notes"))
        nav += lnk("/reading/mock", "Thi thử (5 Qs)", lambda p: p.startswith("/reading/mock"))
        nav += lnk("/gv", "G&amp;V", lambda p: p.startswith("/gv"))
        nav += f"<div class='nav-right'><span class='user-pill'>{escape(u)}</span><a href='/logout'>Đăng xuất</a></div>"
    return HTMLResponse(f"<!doctype html><html lang='vi'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{escape(title)}</title><style>{CSS}</style><nav>{nav}</nav><h1>{escape(title)}</h1>{body}</html>")

def go(url):
    return RedirectResponse(url, 303)

def need_admin(req):
    if req.session.get("role") != "admin":
        raise HTTPException(403, "Chỉ admin được vào")

@app.get("/login")
def login_page(req: Request, msg: str = "", tab: str = "login"):
    is_reg = tab == "register"
    alert = f"<div style='background:#faf5ff;border:1px solid #e9d5ff;border-left:4px solid #6d28d9;border-radius:10px;padding:.7rem .9rem;margin-bottom:1rem;font-size:.92rem;color:#3b0764'>{escape(msg)}</div>" if msg else ""
    auth_css = """
    body{display:flex;align-items:center;justify-content:center;min-height:100vh;padding:1.25rem;background:radial-gradient(circle at top left,#eff6ff 0%,#f8fafc 45%,#f5f3ff 100%)}
    .auth-wrap{width:100%;max-width:420px}
    .auth-brand{text-align:center;margin-bottom:1.25rem}
    .auth-logo{display:inline-flex;align-items:center;gap:.55rem;font-size:1.35rem;font-weight:800;color:#0f172a;letter-spacing:-.02em}
    .auth-dot{width:14px;height:14px;border-radius:999px;background:linear-gradient(135deg,#2d0e5f,#2563eb)}
    .auth-sub{color:#64748b;font-size:.9rem;margin:.3rem 0 0}
    .auth-card{background:#fff;border:1px solid #e2e8f0;border-radius:18px;padding:1.5rem;box-shadow:0 12px 32px rgba(15,23,42,.08)}
    .auth-tabs{display:grid;grid-template-columns:1fr 1fr;background:#f1f5f9;border-radius:11px;padding:4px;margin-bottom:1.2rem;gap:4px}
    .auth-tab{background:transparent;color:#475569;border:0;border-radius:8px;min-height:38px;font-weight:700;font-size:.92rem;box-shadow:none;cursor:pointer;display:flex;align-items:center;justify-content:center}
    .auth-tab.active{background:#fff;color:#0f172a;box-shadow:0 1px 4px rgba(15,23,42,.1)}
    .auth-field{margin-bottom:.9rem}
    .auth-field label{display:block;font-size:.85rem;font-weight:600;color:#334155;margin-bottom:.35rem}
    .auth-field input{width:100%;padding:.7rem .85rem;border:1px solid #cbd5e1;border-radius:10px;background:#fff}
    .auth-submit{width:100%;min-height:44px;background:#2d0e5f;color:#fff;border-radius:10px;font-size:.96rem;font-weight:700;margin-top:.25rem}
    .auth-submit:hover{background:#3b1a6e}
    .auth-foot{text-align:center;margin-top:1rem;font-size:.86rem;color:#64748b}
    .auth-foot a{color:#6d28d9;font-weight:600}
    """
    html = f"""<!doctype html><html lang='vi'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
    <title>Đăng nhập • Aptis ESOL</title><style>{CSS}{auth_css}</style>
    <div class='auth-wrap'>
      <div class='auth-brand'>
        <div class='auth-logo'><span class='auth-dot'></span>Aptis ESOL</div>
        <p class='auth-sub'>Hệ thống học &amp; luyện thi Reading chuẩn 5 Questions</p>
      </div>
      <div class='auth-card'>
        <div class='auth-tabs'>
          <a href='/login' class='auth-tab {'active' if not is_reg else ''}'>Đăng nhập</a>
          <a href='/login?tab=register' class='auth-tab {'active' if is_reg else ''}'>Đăng ký</a>
        </div>
        {alert}
        <form method='post' action='{'/register' if is_reg else '/login'}'>
          <div class='auth-field'>
            <label for='uName'>Tên đăng nhập</label>
            <input id='uName' name='name' autocomplete='username' placeholder='Nhập tên đăng nhập' required autofocus>
          </div>
          <div class='auth-field'>
            <label for='uPw'>Mật khẩu</label>
            <input id='uPw' name='pw' type='password' autocomplete='{'new-password' if is_reg else 'current-password'}' placeholder='{'Tối thiểu 6 ký tự' if is_reg else 'Nhập mật khẩu'}' {'minlength="6"' if is_reg else ''} required>
          </div>
          <button class='auth-submit'>{'Tạo tài khoản học viên' if is_reg else 'Đăng nhập'}</button>
        </form>
        <div class='auth-foot'>
          {'Đã có tài khoản? <a href="/login">Đăng nhập ngay</a>' if is_reg else 'Học viên mới? <a href="/login?tab=register">Đăng ký tài khoản</a>'}
        </div>
      </div>
    </div></html>"""
    return HTMLResponse(html)

@app.post("/login")
def login(req: Request, name: str = Form(), pw: str = Form()):
    r = q("SELECT * FROM users WHERE name=?", name)
    if not r or not hmac.compare_digest(hash_pw(pw, r[0]["pw"].split("$")[0]), r[0]["pw"]):
        return go("/login?msg=Sai tên hoặc mật khẩu")
    req.session.update(user=name, role=r[0]["role"])
    return go("/")

@app.post("/register")
def register(name: str = Form(), pw: str = Form()):
    if name.lower() == "admin" or len(pw) < 6 or q("SELECT 1 FROM users WHERE name=?", name):
        return go("/login?msg=Tên đã dùng hoặc mật khẩu dưới 6 ký tự")
    q("INSERT INTO users VALUES(?,?,'student')", name, hash_pw(pw))
    return go("/login?msg=Đăng ký xong, mời đăng nhập")

@app.get("/logout")
def logout(req: Request):
    req.session.clear()
    return go("/login")

@app.get("/")
def home(req: Request):
    u = req.session.get("user")
    if not u:
        return go("/login")
    is_admin = req.session.get("role") == "admin"
    if is_admin:
        note = "<p class='warn'>Chế độ Admin: chỉ xem cấu trúc đề, không nộp bài hay lưu điểm. Vào <a href='/admin'><strong>Quản lý đề</strong></a> để thêm/duyệt/dọn đề.</p>"
        if "reading_ai" in globals():
            return page(req, "Xem cấu trúc đề Reading", note + reading_ai.render_home_sections(u, is_admin=True))
        return page(req, "Xem cấu trúc đề Reading", note)

    # Student stats
    learned, review, notes_cnt, mock_cnt = 0, 0, 0, 0
    if "study" in globals():
        learned = q("SELECT COUNT(*) c FROM study_progress WHERE user=? AND status='learned'", u)[0]["c"]
        review = q("SELECT COUNT(*) c FROM study_progress WHERE user=? AND status='review'", u)[0]["c"]
        notes_cnt = q("SELECT COUNT(*) c FROM study_notes WHERE user=?", u)[0]["c"]
    if "reading_mock" in globals():
        mock_cnt = q("SELECT COUNT(*) c FROM mock_sessions WHERE user=? AND submitted_at IS NOT NULL", u)[0]["c"]

    hero = (
        "<div class='hero-card'>"
        f"<div><div style='color:var(--muted);font-size:.9rem;font-weight:600'>Xin chào, {escape(u)}</div>"
        "<h2 style='margin:.15rem 0;font-size:1.35rem'>Luyện thi Aptis Reading chuẩn 5 Questions</h2>"
        "<div style='color:var(--muted);font-size:.9rem'>Học thuộc &amp; ghi chú ở mục <strong>Học tập</strong>, sau đó vào <strong>Thi thử 35 phút</strong>.</div></div>"
        "<div class='hero-actions'>"
        "<a href='/reading/mock'><button type='button' style='background:#2d0e5f'>Thi thử 5 Qs (35p)</button></a>"
        "<a href='/study'><button type='button'>Vào Học tập</button></a>"
        "</div></div>"
        "<div class='kpi-row'>"
        f"<div class='kpi-card'><div class='k-lbl'>Đã thuộc</div><div class='k-val' style='color:#16a34a'>{learned}</div></div>"
        f"<div class='kpi-card'><div class='k-lbl'>Cần ôn lại</div><div class='k-val' style='color:#b45309'>{review}</div></div>"
        f"<div class='kpi-card'><div class='k-lbl'>Highlight &amp; Ghi chú</div><div class='k-val' style='color:#6d28d9'>{notes_cnt}</div></div>"
        f"<div class='kpi-card'><div class='k-lbl'>Lượt thi thử</div><div class='k-val' style='color:var(--reading)'>{mock_cnt}</div></div>"
        "</div>"
    )
    if "reading_ai" in globals():
        return page(req, "Trang chủ Học viên", hero + reading_ai.render_home_sections(u, is_admin=False))
    return page(req, "Trang chủ Học viên", hero)

def get_lesson(req, i):
    r = q("SELECT * FROM lessons WHERE id=?", i)
    if not r or not (r[0]["approved"] or req.session.get("role") == "admin"):
        raise HTTPException(404)
    return r[0], json.loads(r[0]["sentences"])

@app.get("/do/{i}")
def do(req: Request, i: int):
    if not req.session.get("user"):
        return go("/login")
    lesson, s = get_lesson(req, i)
    if req.session.get("role") == "admin":
        items = "".join(f"<li>{escape(x)}</li>" for x in s[1:])
        return page(req, lesson["topic"], f"<p class='warn'>Chế độ xem cấu trúc đề (Admin) — <a href='/admin/edit/{i}'>Sửa bài này</a></p><div class='first'>{escape(s[0])}</div><ol>{items}</ol>")
    order = list(range(1, len(s)))
    random.shuffle(order)
    items = "".join(f"<li class='move' data-i='{k}'>☰ {escape(s[k])}</li>" for k in order)
    return page(req, lesson["topic"], f"""<p>Kéo thả các câu theo đúng thứ tự.</p><div class='first'>{escape(s[0])}</div><ul id='list'>{items}</ul>
<form method='post' onsubmit="order.value=[...list.children].map(x=>x.dataset.i).join()"><input type='hidden' name='order'><button>Nộp bài</button></form>
<script src='https://cdn.jsdelivr.net/npm/sortablejs@1.15.2/Sortable.min.js'></script><script>new Sortable(list,{{animation:150}})</script>""")

@app.post("/do/{i}")
def grade(req: Request, i: int, order: str = Form()):
    u = req.session.get("user")
    if not u:
        return go("/login")
    if req.session.get("role") == "admin":
        raise HTTPException(403, "Admin chỉ xem cấu trúc đề, không nộp bài")
    lesson, s = get_lesson(req, i)
    try:
        ids = [int(x) for x in order.split(",")]
        assert sorted(ids) == list(range(1, len(s)))
    except (ValueError, AssertionError):
        raise HTTPException(400, "Bài nộp không hợp lệ")
    marks = [s[k] == s[pos] for pos, k in enumerate(ids, 1)]
    q("INSERT INTO results(user,lesson,score,total) VALUES(?,?,?,?)", u, i, sum(marks), len(marks))
    yours = "".join(f"<li class='{'ok' if m else 'no'}'>{'Đúng' if m else 'Sai'}: {escape(s[k])}</li>" for k, m in zip(ids, marks))
    right = "".join(f"<li>{escape(x)}</li>" for x in s[1:])
    return page(req, f"{lesson['topic']}: {sum(marks)}/{len(marks)}", f"<ol>{yours}</ol><h2>Đáp án</h2><div class='first'>{escape(s[0])}</div><ol>{right}</ol><a href='/do/{i}'>Làm lại</a>")

def _split_sentences(lines):
    """Gộp các dòng bị ngắt giữa chừng khi có đánh số 0./O./1..5. hoặc bảng số 0..5; giữ nguyên từng dòng nếu không đánh số."""
    num_re = re.compile(r"^(?:(\d{1,2}|O)\s*[.)]\s*(.*)|([0-5]|O)\s{2,}(.+)|([0-5]|O)\s+([A-Z\"'].+)|([0-5]|O))$")
    has_num = any(num_re.match(l) for l in lines)
    if not has_num:
        return [l for l in lines if l]
    sents = []
    for l in lines:
        m = num_re.match(l)
        if m:
            if m.group(7) is not None:
                sents.append("")
            else:
                txt = (m.group(2) if m.group(1) is not None else (m.group(4) if m.group(3) is not None else m.group(6))).strip()
                if txt or m.group(1) is not None:
                    sents.append(txt)
        elif not sents:
            sents.append(l)
        else:
            sents[-1] = (sents[-1] + " " + l).strip()
    return [s for s in sents if s]

def _clean_part2_lines(lines):
    out = []
    for l in lines:
        s = l.strip()
        if not s:
            continue
        if re.match(r"^\d{1,2}:\d{2}$", s):
            continue
        if re.match(r"^APTIS GENERAL\s*\|\s*READING PRACTICE$", s, re.I):
            continue
        if re.match(r"^READING PART 2\s*&\s*3\s*[•·\-]\s*\d+$", s, re.I):
            continue
        out.append(s)
    return out

def parse(text):
    """Tách các bài Part 2: dạng 'Topic:' hoặc dạng mục '01. Tên bài' (PDF bảng)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u200b", "").replace("\xa0", " ")
    text = re.sub(r"(?im)^.*APTIS GENERAL\s*\|\s*READING PRACTICE.*$", "", text)
    text = re.sub(r"(?im)^.*READING PART 2\s*&\s*3\s*[•·\-]\s*\d+.*$", "", text)
    out = []
    topic_blocks = re.split(r"(?im)^\s*topic\s*(?:\([^)]*\))?\s*:", text)
    if len(topic_blocks) > 1:
        for block in topic_blocks[1:]:
            lines = _clean_part2_lines(block.splitlines())
            if not lines:
                continue
            out.append((lines[0], _split_sentences(lines[1:])))
        return out

    # Fallback: "01. library card" ... "23. ..."
    sec_re = re.compile(r"(?m)^\s*\d{2}\.\s+(.+?)\s*$")
    matches = list(sec_re.finditer(text))
    for idx, m in enumerate(matches):
        topic = m.group(1).strip()
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        lines = _clean_part2_lines(text[start:end].splitlines())
        # Handle "23. Instructions ... O. Thank you ..." wrapped onto next line
        mo = re.search(r"\s+O\.\s+(.+)$", topic)
        if mo:
            first_part = mo.group(1).strip()
            topic = topic[:mo.start()].strip()
            extra = []
            while lines and not re.match(r"^(?:[0-5]|O)\b", lines[0]):
                extra.append(lines.pop(0))
            lines = ["O. " + " ".join([first_part] + extra)] + lines
        out.append((topic, _split_sentences(lines)))
    return out

def read_file(name, data):
    name = name.lower()
    if name.endswith(".docx"):
        from docx import Document
        return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    if name.endswith(".pdf"):
        import fitz
        return "\n".join(p.get_text(sort=True) for p in fitz.open(stream=data, filetype="pdf"))
    if name.endswith(".txt"):
        return data.decode("utf-8-sig")
    raise HTTPException(400, "Chỉ nhận .docx, .pdf (có chữ) hoặc .txt")

@app.get("/admin")
def admin(req: Request, msg: str = ""):
    need_admin(req)
    p2_rows = q("SELECT id, topic, sentences, approved FROM lessons ORDER BY approved, id")
    ex_rows = q("SELECT id, part, topic, approved, images FROM exams WHERE skill='Reading' ORDER BY approved, part, id DESC") if "reading_ai" in globals() else []

    stats = {1: [0, 0], 2: [0, 0], 3: [0, 0], 4: [0, 0]}  # [approved, total]
    all_rows_html = ""
    draft_total = 0

    for r in p2_rows:
        stats[2][1] += 1
        if r["approved"]:
            stats[2][0] += 1
        else:
            draft_total += 1
        n = len(json.loads(r["sentences"] or "[]"))
        st_key = "ok" if r["approved"] else "draft"
        st_html = "<span class='adm-ok'>Đã duyệt</span>" if r["approved"] else "<span class='adm-draft'>Chờ duyệt</span>"
        tog_val, tog_lbl, tog_bg = ("draft", "Bỏ duyệt", "#475569") if r["approved"] else ("approve", "Duyệt", "#16803c")
        all_rows_html += (
            f"<div class='adm-row' data-part='2' data-st='{st_key}' data-title='{escape(r['topic'].lower())}'>"
            f"<div><span class='p-tag'>Part 2</span> <a href='/admin/edit/{r['id']}' style='font-weight:600;color:var(--ink)'>{escape(r['topic'])}</a> "
            f"{st_html} <small style='color:var(--muted)'>{n} câu</small></div>"
            f"<form method='post' action='/admin/lesson/{r['id']}/quick' style='display:flex;gap:.35rem;flex-wrap:wrap'>"
            f"<a href='/admin/edit/{r['id']}'><button type='button' class='btn-sm btn-outline'>Sửa</button></a>"
            f"<button name='action' value='{tog_val}' class='btn-sm' style='background:{tog_bg}'>{tog_lbl}</button>"
            f"<button name='action' value='delete' class='btn-sm' style='background:#dc2626' onclick=\"return confirm('Xóa bài này?')\">Xóa</button>"
            f"</form></div>"
        )

    for r in ex_rows:
        p = int(r["part"])
        if p in stats:
            stats[p][1] += 1
            if r["approved"]:
                stats[p][0] += 1
            else:
                draft_total += 1
        imgs = json.loads(r["images"] or "[]")
        img_tag = f" • {len(imgs)} ảnh" if imgs else ""
        st_key = "ok" if r["approved"] else "draft"
        st_html = "<span class='adm-ok'>Đã duyệt</span>" if r["approved"] else "<span class='adm-draft'>Chờ duyệt</span>"
        tog_val, tog_lbl, tog_bg = ("draft", "Bỏ duyệt", "#475569") if r["approved"] else ("approve", "Duyệt", "#16803c")
        all_rows_html += (
            f"<div class='adm-row' data-part='{p}' data-st='{st_key}' data-title='{escape(r['topic'].lower())}'>"
            f"<div><span class='p-tag'>Part {p}</span> <a href='/admin/exam/{r['id']}' style='font-weight:600;color:var(--ink)'>{escape(r['topic'])}</a> "
            f"{st_html} <small style='color:var(--muted)'>{img_tag}</small></div>"
            f"<form method='post' action='/admin/exam/{r['id']}/quick' style='display:flex;gap:.35rem;flex-wrap:wrap'>"
            f"<a href='/admin/exam/{r['id']}'><button type='button' class='btn-sm btn-outline'>Sửa</button></a>"
            f"<button name='action' value='{tog_val}' class='btn-sm' style='background:{tog_bg}'>{tog_lbl}</button>"
            f"<button name='action' value='delete' class='btn-sm' style='background:#dc2626' onclick=\"return confirm('Xóa bài này?')\">Xóa</button>"
            f"</form></div>"
        )

    total_all = sum(v[1] for v in stats.values())
    ok_all = sum(v[0] for v in stats.values())
    msg_html = f"<div class='first' style='border-left:5px solid var(--purple);margin-bottom:1rem'>{escape(msg)}</div>" if msg else ""

    kpis = "<div class='kpi-row'>"
    for p, desc in ((1, "Điền từ (Q1)"), (2, "Sắp xếp câu (Q2&Q3)"), (3, "Ghép ý kiến (Q4)"), (4, "Tiêu đề (Q5)")):
        a, t = stats[p]
        d = t - a
        sub = f"{d} chờ duyệt" if d else "Tất cả đã duyệt"
        kpis += f"<div class='kpi-card'><div class='k-lbl'>Part {p} • {desc}</div><div class='k-val'>{a}/{t}</div><div class='k-sub'>{sub}</div></div>"
    kpis += "</div>"

    import_box = (
        "<div class='part-box'>"
        "<div class='adm-tabs'>"
        "<button type='button' class='adm-tab active' data-tab='paste'>Dán văn bản (Zalo/Word)</button>"
        "<button type='button' class='adm-tab' data-tab='file'>Tải file (.pdf / .docx / .txt)</button>"
        "<a href='/admin/import'><button type='button' class='adm-tab' style='background:#eff6ff;color:var(--reading);border-color:#bfdbfe'>Nhập nhiều ảnh (AI) →</button></a>"
        "</div>"
        "<div class='adm-pane active' id='pane-paste'>"
        "<form method='post' action='/admin/paste'>"
        "<textarea name='raw_text' rows='4' placeholder='Dán đề vào đây: Part 1 (ĐỀ 1: ... có từ trong ngoặc), Part 2 (Topic: ...), Part 3 (ĐỀ 1: ...), Part 4 (Topic: ... 7 tiêu đề)...' required></textarea>"
        "<div style='display:flex;gap:.5rem;flex-wrap:wrap;margin-top:.5rem;align-items:center'>"
        "<button>Tách đề tự động</button>"
        "<span style='color:var(--muted);font-size:.85rem'>Tự bỏ qua bài trùng tên • Lưu ở trạng thái chờ duyệt</span>"
        "</div></form></div>"
        "<div class='adm-pane' id='pane-file'>"
        "<form method='post' action='/admin/upload' enctype='multipart/form-data' style='display:flex;gap:.5rem;flex-wrap:wrap;align-items:center'>"
        "<input type='file' name='file' accept='.docx,.pdf,.txt' required> <button>Tải file &amp; Tách đề</button>"
        "</form></div>"
        "<hr style='border:0;border-top:1px solid var(--border);margin:.9rem 0'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap'>"
        "<div style='display:flex;gap:.4rem;flex-wrap:wrap'>"
        "<a href='/admin/exam/0?part=1'><button type='button' class='btn-sm btn-outline'>+ Part 1</button></a>"
        "<a href='/admin/edit/0'><button type='button' class='btn-sm btn-outline'>+ Part 2</button></a>"
        "<a href='/admin/exam/0?part=3'><button type='button' class='btn-sm btn-outline'>+ Part 3</button></a>"
        "<a href='/admin/exam/0?part=4'><button type='button' class='btn-sm btn-outline'>+ Part 4</button></a>"
        "</div>"
        "<div style='display:flex;gap:.4rem;flex-wrap:wrap'>"
        "<form method='post' action='/admin/all/bulk' style='display:inline'>"
        "<button name='action' value='approve_all' class='btn-sm' style='background:#16a34a'>Duyệt tất cả chờ duyệt</button></form>"
        "<form method='post' action='/admin/dedupe' style='display:inline'>"
        "<button class='btn-sm' style='background:#b45309' onclick=\"return confirm('Giữ 1 bản tốt nhất và xóa các đề trùng tên?')\">Dọn đề trùng</button></form>"
        "<form method='post' action='/admin/all/bulk' style='display:inline'>"
        "<button name='action' value='delete_drafts' class='btn-sm' style='background:#dc2626' onclick=\"return confirm('Xóa tất cả bài đang chờ duyệt (Part 1, 2, 3, 4)?')\">Xóa chờ duyệt</button></form>"
        "</div></div></div>"
    )

    filters = (
        "<div class='filter-bar'>"
        f"<button type='button' class='chip active' data-af='all'>Tất cả ({total_all})</button>"
        f"<button type='button' class='chip' data-af='draft'>Chờ duyệt ({draft_total})</button>"
        f"<button type='button' class='chip' data-af='ok'>Đã duyệt ({ok_all})</button>"
        f"<button type='button' class='chip' data-af='p1'>Part 1 ({stats[1][1]})</button>"
        f"<button type='button' class='chip' data-af='p2'>Part 2 ({stats[2][1]})</button>"
        f"<button type='button' class='chip' data-af='p3'>Part 3 ({stats[3][1]})</button>"
        f"<button type='button' class='chip' data-af='p4'>Part 4 ({stats[4][1]})</button>"
        "<input id='admSearch' class='search-inp' placeholder='Tìm tên đề...'>"
        "</div>"
    )

    list_box = (
        f"<div class='part-box'><h2 style='margin-top:0'>Ngân hàng đề ({total_all} bài)</h2>"
        + filters
        + "<div id='admList'>" + (all_rows_html or "<p style='color:var(--muted)'>Chưa có đề nào.</p>") + "</div>"
        + "<p id='admEmpty' style='display:none;color:var(--muted)'>Không có đề nào khớp bộ lọc.</p></div>"
    )

    js = """<script>
    (function(){
      document.querySelectorAll('[data-tab]').forEach(btn => {
        btn.onclick = () => {
          document.querySelectorAll('[data-tab]').forEach(b => b.classList.toggle('active', b === btn));
          document.querySelectorAll('.adm-pane').forEach(p => p.classList.toggle('active', p.id === 'pane-' + btn.dataset.tab));
        };
      });
      let mode = 'all';
      const inp = document.getElementById('admSearch');
      const rows = [...document.querySelectorAll('#admList .adm-row')];
      const empty = document.getElementById('admEmpty');
      function apply(){
        const kw = (inp.value || '').trim().toLowerCase();
        let shown = 0;
        rows.forEach(r => {
          const okMode = (
            mode === 'all' ||
            (mode === 'draft' && r.dataset.st === 'draft') ||
            (mode === 'ok' && r.dataset.st === 'ok') ||
            (mode === 'p' + r.dataset.part)
          );
          const okKw = !kw || r.dataset.title.includes(kw);
          r.style.display = (okMode && okKw) ? 'flex' : 'none';
          if(okMode && okKw) shown++;
        });
        if(empty) empty.style.display = shown ? 'none' : 'block';
      }
      document.querySelectorAll('[data-af]').forEach(b => {
        b.onclick = () => {
          mode = b.dataset.af;
          document.querySelectorAll('[data-af]').forEach(x => x.classList.toggle('active', x === b));
          apply();
        };
      });
      if(inp) inp.oninput = apply;
    })();
    </script>"""

    return page(req, "Quản lý đề", msg_html + kpis + import_box + list_box + js)

def _norm_topic(t):
    return re.sub(r"\s+", " ", (t or "").strip()).lower().rstrip(".")

@app.post("/admin/dedupe")
def admin_dedupe(req: Request):
    need_admin(req)
    # Dedupe Part 2 lessons: keep approved=1 first, then most sentences, then smallest id
    del_p2 = 0
    seen_p2 = {}
    for r in q("SELECT id, topic, sentences, approved FROM lessons ORDER BY id"):
        key = _norm_topic(r["topic"])
        if not key:
            continue
        score = (int(r["approved"]), len(json.loads(r["sentences"] or "[]")), -int(r["id"]))
        if key not in seen_p2:
            seen_p2[key] = (r["id"], score)
        else:
            keep_id, keep_score = seen_p2[key]
            if score > keep_score:
                q("DELETE FROM lessons WHERE id=?", keep_id)
                seen_p2[key] = (r["id"], score)
            else:
                q("DELETE FROM lessons WHERE id=?", r["id"])
            del_p2 += 1

    # Dedupe exams (Part 1, 3, 4): group by (skill, part, normalized topic)
    del_ex = 0
    seen_ex = {}
    for r in q("SELECT id, skill, part, topic, data, approved FROM exams ORDER BY id"):
        key = (r["skill"], int(r["part"]), _norm_topic(r["topic"]))
        if not key[2]:
            continue
        score = (int(r["approved"]), len(r["data"] or ""), -int(r["id"]))
        if key not in seen_ex:
            seen_ex[key] = (r["id"], score)
        else:
            keep_id, keep_score = seen_ex[key]
            if score > keep_score:
                q("DELETE FROM exams WHERE id=?", keep_id)
                seen_ex[key] = (r["id"], score)
            else:
                q("DELETE FROM exams WHERE id=?", r["id"])
            del_ex += 1

    return go(f"/admin?msg=Đã dọn {del_p2} bài Part 2 và {del_ex} bài Part 1/3/4 trùng lặp.")

@app.post("/admin/all/bulk")
def bulk_all(req: Request, action: str = Form()):
    need_admin(req)
    if action == "delete_drafts":
        q("DELETE FROM lessons WHERE approved=0")
        if "reading_ai" in globals():
            q("DELETE FROM exams WHERE skill='Reading' AND approved=0")
        return go("/admin?msg=Đã xóa tất cả bài đang chờ duyệt")
    if action == "approve_all":
        ok_p2, ok_ex, skip_ex = 0, 0, 0
        for r in q("SELECT id, sentences FROM lessons WHERE approved=0"):
            if len(json.loads(r["sentences"])) >= 3:
                q("UPDATE lessons SET approved=1 WHERE id=?", r["id"])
                ok_p2 += 1
        if "reading_ai" in globals():
            for row in q("SELECT * FROM exams WHERE skill='Reading' AND approved=0"):
                err = reading_ai.validate_for_approve(row["part"], row["topic"], reading_ai.normalize_data(row["part"], json.loads(row["data"])))
                if err:
                    skip_ex += 1
                else:
                    q("UPDATE exams SET approved=1 WHERE id=?", row["id"])
                    ok_ex += 1
        return go(f"/admin?msg=Đã duyệt {ok_p2 + ok_ex} bài; bỏ qua {skip_ex} bài chưa đủ câu/đáp án.")
    raise HTTPException(400)

@app.post("/admin/lesson/{i}/quick")
def quick_lesson(req: Request, i: int, action: str = Form()):
    need_admin(req)
    r = q("SELECT * FROM lessons WHERE id=?", i)
    if not r:
        raise HTTPException(404)
    if action == "delete":
        q("DELETE FROM lessons WHERE id=?", i)
        return go("/admin?msg=Đã xóa bài Part 2")
    if action == "draft":
        q("UPDATE lessons SET approved=0 WHERE id=?", i)
        return go("/admin?msg=Đã chuyển Part 2 về nháp")
    if action == "approve":
        s = json.loads(r[0]["sentences"])
        if len(s) < 3:
            return go(f"/admin/edit/{i}")
        q("UPDATE lessons SET approved=1 WHERE id=?", i)
        return go("/admin?msg=Đã duyệt Part 2")
    raise HTTPException(400)

@app.post("/admin/lessons/bulk")
def bulk_lessons(req: Request, action: str = Form()):
    need_admin(req)
    if action == "delete_drafts":
        q("DELETE FROM lessons WHERE approved=0")
        return go("/admin?msg=Đã xóa tất cả Part 2 chờ duyệt")
    if action == "approve_all":
        ok_cnt = 0
        for r in q("SELECT id, sentences FROM lessons WHERE approved=0"):
            if len(json.loads(r["sentences"])) >= 3:
                q("UPDATE lessons SET approved=1 WHERE id=?", r["id"])
                ok_cnt += 1
        return go(f"/admin?msg=Đã duyệt {ok_cnt} bài Part 2")
    raise HTTPException(400)

@app.post("/admin/upload")
def upload(req: Request, file: UploadFile = File()):
    need_admin(req)
    return _import_plain_text(read_file(file.filename, file.file.read()))

@app.post("/admin/paste")
def paste_text(req: Request, raw_text: str = Form()):
    need_admin(req)
    return _import_plain_text(raw_text)

def _import_plain_text(text):
    if not text or not text.strip():
        return go("/admin?msg=File không có chữ (có thể là PDF scan/ảnh). Hãy dùng mục Nhập từ nhiều ảnh hoặc lưu vào Kho đề.")
    if "reading_ai" in globals():
        found_p3 = reading_ai.parse_part3_text(text)
        if found_p3:
            existing = {_norm_topic(r["topic"]) for r in q("SELECT topic FROM exams WHERE skill='Reading' AND part=3")}
            added, skipped = 0, 0
            for topic, pdata, warns in found_p3:
                k = _norm_topic(topic)
                if k in existing:
                    skipped += 1
                    continue
                existing.add(k)
                q("INSERT INTO exams(skill,part,topic,data,warnings,approved) VALUES('Reading',3,?,?,?,0)", topic, json.dumps(reading_ai.normalize_data(3, pdata), ensure_ascii=False), json.dumps(warns, ensure_ascii=False))
                added += 1
            return go(f"/admin?msg=Đã tách {added} bài Reading Part 3 (bỏ qua {skipped} bài trùng).")
        found_p4t = reading_ai.parse_part4_titles_text(text)
        if found_p4t:
            existing = {_norm_topic(r["topic"]) for r in q("SELECT topic FROM exams WHERE skill='Reading' AND part=4")}
            added, skipped = 0, 0
            for topic, pdata, warns in found_p4t:
                k = _norm_topic(topic)
                if k in existing:
                    skipped += 1
                    continue
                existing.add(k)
                q("INSERT INTO exams(skill,part,topic,data,warnings,approved) VALUES('Reading',4,?,?,?,0)", topic, json.dumps(reading_ai.normalize_data(4, pdata), ensure_ascii=False), json.dumps(warns, ensure_ascii=False))
                added += 1
            return go(f"/admin?msg=Đã tách {added} bài Reading Part 4 (bỏ qua {skipped} bài trùng).")
    found = parse(text)
    if found:
        existing = {_norm_topic(r["topic"]) for r in q("SELECT topic FROM lessons")}
        added, skipped = 0, 0
        for topic, s in found:
            k = _norm_topic(topic)
            if k in existing:
                skipped += 1
                continue
            existing.add(k)
            q("INSERT INTO lessons(topic,sentences) VALUES(?,?)", topic, json.dumps(s, ensure_ascii=False))
            added += 1
        return go(f"/admin?msg=Đã tách {added} bài Part 2 (bỏ qua {skipped} bài trùng).")
    if "reading_ai" in globals():
        found_p1 = reading_ai.parse_part1_text(text)
        if found_p1:
            existing = {_norm_topic(r["topic"]) for r in q("SELECT topic FROM exams WHERE skill='Reading' AND part=1")}
            added, skipped = 0, 0
            for topic, pdata, warns in found_p1:
                k = _norm_topic(topic)
                if k in existing:
                    skipped += 1
                    continue
                existing.add(k)
                q("INSERT INTO exams(skill,part,topic,data,warnings,approved) VALUES('Reading',1,?,?,?,0)", topic, json.dumps(reading_ai.normalize_data(1, pdata), ensure_ascii=False), json.dumps(warns, ensure_ascii=False))
                added += 1
            return go(f"/admin?msg=Đã tách {added} bài Reading Part 1 (bỏ qua {skipped} bài trùng).")
    return go("/admin?msg=Đã đọc được chữ nhưng chưa nhận diện được cấu trúc Part 1, Part 2 hay Part 3.")

@app.get("/admin/edit/{i}")
def edit(req: Request, i: int):
    need_admin(req)
    r = q("SELECT * FROM lessons WHERE id=?", i)
    topic, s = (r[0]["topic"], json.loads(r[0]["sentences"])) if r else ("", [])
    warn = "" if len(s) == 6 else f"<p class='first no'>Bài đang có {len(s)} câu, dạng này thường cần 6 câu.</p>"
    return page(req, "Sửa đề", f"""{warn}<form method='post'><input name='topic' value='{escape(topic)}' placeholder='Topic' required>
<p>Mỗi dòng một câu theo đúng thứ tự, dòng đầu là câu mở đầu.</p><textarea name='text' rows='12' required>{escape(chr(10).join(s))}</textarea>
<button name='action' value='approve'>Lưu và duyệt</button> <button name='action' value='draft' formnovalidate>Lưu nháp</button> <button name='action' value='delete' formnovalidate>Xóa bài</button></form>""")

@app.post("/admin/edit/{i}")
def save(req: Request, i: int, topic: str = Form(), text: str = Form(), action: str = Form()):
    need_admin(req)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    s = _split_sentences(lines)
    if action == "delete":
        q("DELETE FROM lessons WHERE id=?", i)
        return go("/admin?msg=Đã xóa bài")
    ok = int(action == "approve" and len(s) >= 3)
    args = (topic, json.dumps(s, ensure_ascii=False), ok)
    if i:
        q("UPDATE lessons SET topic=?,sentences=?,approved=? WHERE id=?", *args, i)
    else:
        q("INSERT INTO lessons(topic,sentences,approved) VALUES(?,?,?)", *args)
    return go("/admin?msg=" + ("Đã duyệt" if ok else "Đã lưu nháp"))

import library
import reading_ai
import reading_mock
import study
import gv
