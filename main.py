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

def q(sql, *args):
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    with con:
        rows = con.execute(sql, args).fetchall()
    con.close()
    return rows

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
"""

def page(req, title, body):
    u = req.session.get("user")
    nav = "<span class='brand'><span class='brand-dot'></span>Aptis ESOL</span><a href='/'>Bài Reading</a>"
    if req.session.get("role") == "admin":
        nav += "<a href='/admin'>Quản lý đề</a>"
    nav += f"<span class='user-pill'>{escape(u)}</span><a href='/logout'>Đăng xuất</a>" if u else "<a href='/login'>Đăng nhập</a>"
    return HTMLResponse(f"<!doctype html><html lang='vi'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{escape(title)}</title><style>{CSS}</style><nav>{nav}</nav><h1>{escape(title)}</h1>{body}</html>")

def go(url):
    return RedirectResponse(url, 303)

def need_admin(req):
    if req.session.get("role") != "admin":
        raise HTTPException(403, "Chỉ admin được vào")

@app.get("/login")
def login_page(req: Request, msg: str = ""):
    alert = f"<div class='first' style='border-left:5px solid var(--purple);margin-bottom:1rem'>{escape(msg)}</div>" if msg else ""
    def auth_card(act, label, ac_pw, btn_cls, sub):
        return (
            f"<form method='post' action='{act}' class='part-box' style='margin:0'>"
            f"<h2 style='margin-top:0'>{label}</h2>"
            f"<p style='color:var(--muted);font-size:.9rem;margin-top:-.3rem'>{sub}</p>"
            f"<div style='display:flex;flex-direction:column;gap:.65rem'>"
            f"<input name='name' autocomplete='username' placeholder='Tên đăng nhập' required>"
            f"<input name='pw' type='password' autocomplete='{ac_pw}' placeholder='Mật khẩu (tối thiểu 6 ký tự)' required>"
            f"<button class='{btn_cls}' style='width:100%'>{label}</button>"
            f"</div></form>"
        )
    cards = (
        "<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:1rem;margin-top:.5rem'>"
        + auth_card("/login", "Đăng nhập", "current-password", "btn-purple", "Dành cho học viên & quản trị viên")
        + auth_card("/register", "Đăng ký học viên", "new-password", "", "Tạo tài khoản mới để luyện đề & lưu điểm")
        + "</div>"
    )
    return page(req, "Tài khoản", alert + cards)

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
    rows = q("SELECT l.id,l.topic,(SELECT MAX(score)||'/'||total FROM results WHERE user=? AND lesson=l.id) best FROM lessons l WHERE approved=1 ORDER BY id", u)
    items = "".join(
        f"<a class='lesson-tile' href='/do/{r['id']}'>"
        f"<span class='title'>{escape(r['topic'])}</span>"
        f"<span class='meta'><span>Part 2 • Sắp xếp câu</span>"
        f"<span>{('Điểm: ' + r['best']) if (r['best'] and not is_admin) else 'Mở →'}</span></span></a>"
        for r in rows
    )
    note = "<p class='warn'>Chế độ Admin: chỉ xem cấu trúc đề, không nộp bài hay lưu điểm.</p>" if is_admin else ""
    mock_cta = "" if is_admin else (
        "<div class='part-box' style='display:flex;justify-content:space-between;align-items:center;gap:1rem;flex-wrap:wrap;border-left:5px solid #2d0e5f'>"
        "<div><strong>Thi thử Reading chuẩn Aptis (5 Questions • 35 phút)</strong>"
        "<div style='color:var(--muted);font-size:.9rem'>Tự ghép Q1 (Part 1) + Q2 &amp; Q3 (2 bài Part 2 khác nhau) + Q4 (Part 3) + Q5 (Part 4) từ ngân hàng đề đã duyệt.</div></div>"
        "<a href='/reading/mock'><button type='button' style='background:#2d0e5f'>Vào thi thử →</button></a>"
        "</div>"
    )
    part2_html = (
        f"<details class='part-box' open><summary>"
        f"<span><span class='skill-pill sk-reading'>Reading</span> Part 2: Sắp xếp câu</span>"
        f"<span class='badge'>{len(rows)} bài</span></summary>"
        f"<div class='lesson-grid'>{items or '<p>Chưa có bài nào được duyệt.</p>'}</div></details>"
    )
    if "reading_ai" in globals():
        return page(req, "Bài Reading", note + mock_cta + reading_ai.render_home_sections(u, is_admin=is_admin, part2_html=part2_html))
    return page(req, "Bài Reading", note + mock_cta + part2_html)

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
    topic_blocks = re.split(r"(?im)^\s*topic\s*:", text)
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
    body = (
        f"<p>{escape(msg)}</p>"
        "<form method='post' action='/admin/upload' enctype='multipart/form-data'><input type='file' name='file' accept='.docx,.pdf,.txt' required> <button>Tải đề lên</button></form>"
        "<form method='post' action='/admin/paste' style='margin:.6rem 0'><textarea name='raw_text' rows='4' placeholder='Hoặc dán đề trực tiếp từ Zalo/Word vào đây (Part 2 có Topic:, Part 3 có ĐỀ 1...)' required></textarea><button style='margin-top:.3rem'>Tách đề từ văn bản</button></form>"
        "<div class='card'>"
        "<div class='row'>"
        "<a href='/admin/import'><button type='button'>Nhập từ nhiều ảnh / file (AI)</button></a>"
        "<a href='/admin/exam/0?part=1'><button type='button'>+ Thêm Part 1</button></a>"
        "<a href='/admin/edit/0'><button type='button'>+ Thêm Part 2</button></a>"
        "<a href='/admin/exam/0?part=3'><button type='button'>+ Thêm Part 3</button></a>"
        "<a href='/admin/exam/0?part=4'><button type='button'>+ Thêm Part 4</button></a>"
        "</div>"
        "<form method='post' action='/admin/all/bulk' class='row' style='margin-top:.5rem'>"
        "<button name='action' value='approve_all' style='background:#16803c'>Duyệt tất cả chờ duyệt</button>"
        "<button name='action' value='delete_drafts' style='background:#c0262d' onclick=\"return confirm('Xóa tất cả bài đang chờ duyệt (Part 1, 2, 3, 4)?')\">Xóa tất cả chờ duyệt</button>"
        "</form>"
        "<form method='post' action='/admin/dedupe' class='row' style='margin-top:.45rem'>"
        "<button style='background:#b45309' onclick=\"return confirm('Tự động giữ lại 1 bản tốt nhất (ưu tiên đã duyệt, đủ câu nhất) và xóa các đề trùng tên?')\">Dọn đề trùng lặp (Part 1, 2, 3, 4)</button>"
        "</form></div>"
        "<h2>Reading Part 2</h2><ul style='list-style:none;padding:0'>"
    )
    for r in q("SELECT * FROM lessons ORDER BY approved,id"):
        n = len(json.loads(r["sentences"]))
        tog_val, tog_lbl, tog_bg = ("draft", "Lưu nháp", "#475569") if r["approved"] else ("approve", "Duyệt", "#16803c")
        body += (
            f"<li style='display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap'>"
            f"<div><span class='skill-pill sk-reading'>Part 2</span> <a href='/admin/edit/{r['id']}'>{escape(r['topic'])}</a> <small>({n} câu, {'đã duyệt' if r['approved'] else 'chờ duyệt'})</small></div>"
            f"<form method='post' action='/admin/lesson/{r['id']}/quick' style='display:flex;gap:.35rem'>"
            f"<button name='action' value='{tog_val}' style='background:{tog_bg};padding:.35rem .65rem'>{tog_lbl}</button>"
            f"<button name='action' value='delete' style='background:#c0262d;padding:.35rem .65rem' onclick=\"return confirm('Xóa bài này?')\">Xóa</button>"
            f"</form></li>"
        )
    extra = reading_ai.render_admin_sections() if "reading_ai" in globals() else ""
    return page(req, "Quản lý đề", body + "</ul>" + extra)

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
