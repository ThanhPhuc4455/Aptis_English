import os, re, hashlib, secrets
from html import escape
from typing import List
from fastapi import Request, Form, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
import main
from main import app, q, go, need_admin, parse, read_file

FORMAT = {
 "Grammar & Vocabulary": ["Grammar: 25 câu, 3 lựa chọn", "Vocabulary: 25 câu (đồng nghĩa, định nghĩa, điền từ, kết hợp từ)"],
 "Reading": ["Điền từ vào câu (5 câu)", "Sắp xếp câu (2 bài)", "Ghép ý kiến (4 người, 7 câu)", "Ghép tiêu đề (7 đoạn, 8 tiêu đề)"],
 "Listening": ["Nhận biết thông tin", "Ghép thông tin (4 người nói)", "Ghép ý kiến (nam, nữ, cả hai)", "Nghe độc thoại"],
 "Writing": ["Trả lời 5 tin nhắn (1-5 từ)", "Viết ngắn (20-30 từ)", "3 câu trả lời (30-40 từ mỗi câu)", "Email thân mật (40-50 từ) và trang trọng (120-150 từ)"],
 "Speaking": ["Thông tin cá nhân (3 câu, 30 giây)", "Tả 1 ảnh (45 giây mỗi câu)", "So sánh 2 ảnh (45 giây mỗi câu)", "Chủ đề trừu tượng (1 phút chuẩn bị, 2 phút nói)"],
}
SHOW = (".png", ".jpg", ".jpeg", ".webp", ".pdf", ".mp3", ".wav", ".m4a")
ALLOW = SHOW + (".docx", ".doc", ".txt")
os.makedirs("uploads", exist_ok=True)
q("CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, name TEXT, stored TEXT, skill TEXT, part INTEGER, sha TEXT, at TEXT DEFAULT (datetime('now','localtime')))")

old_page = main.page
def page(req, title, body):
    res = old_page(req, title, body)
    html = res.body.decode().replace("</nav>", "<a href='/kho'>Kho đề 4 kỹ năng</a></nav>", 1)
    return type(res)(html)
main.page = page

def login_needed(req):
    if not req.session.get("user"):
        raise HTTPException(403, "Hãy đăng nhập")

@app.get("/kho")
def library(req: Request, msg: str = ""):
    login_needed(req)
    body = f"<p>{escape(msg)}</p>"
    if req.session.get("role") == "admin":
        opts = "".join(f"<option value='{s}|{i}'>{escape(s)} - Part {i}: {escape(d)}</option>" for s, ps in FORMAT.items() for i, d in enumerate(ps, 1))
        body += f"<form method='post' enctype='multipart/form-data'><select name='where' style='max-width:100%'>{opts}</select><p><input type='file' name='files' multiple required></p><button>Tải lên kho</button></form>"
    rows = q("SELECT * FROM files ORDER BY id DESC")
    for skill, parts in FORMAT.items():
        body += f"<h2>{escape(skill)}</h2>"
        for i, d in enumerate(parts, 1):
            links = "".join(f"<li><a href='/kho/{r['id']}'>{escape(r['name'])}</a></li>" for r in rows if r["skill"] == skill and r["part"] == i)
            body += f"<details><summary>Part {i}: {escape(d)}</summary><ul>{links or '<li>Chưa có tài liệu</li>'}</ul></details>"
    return page(req, "Kho đề", body)

@app.post("/kho")
def add(req: Request, where: str = Form(), files: List[UploadFile] = File()):
    need_admin(req)
    skill, part = where.split("|")
    if skill not in FORMAT:
        raise HTTPException(400)
    notes = []
    for f in files:
        ext = os.path.splitext(f.filename)[1].lower()
        data = f.file.read()
        sha = hashlib.sha256(data).hexdigest()
        if ext not in ALLOW:
            notes.append(f"{f.filename}: loại file không hỗ trợ")
        elif q("SELECT 1 FROM files WHERE sha=? AND skill=? AND part=?", sha, skill, int(part)):
            notes.append(f"{f.filename}: đã có trong kho")
        else:
            stored = secrets.token_hex(8) + ext
            with open(os.path.join("uploads", stored), "wb") as out:
                out.write(data)
            q("INSERT INTO files(name,stored,skill,part,sha) VALUES(?,?,?,?,?)", f.filename, stored, skill, int(part), sha)
            note = f"{f.filename}: đã lưu"
            if skill == "Reading" and part == "2" and ext in (".docx", ".pdf", ".txt"):
                try:
                    found = parse(read_file(f.filename, data))
                    for topic, s in found:
                        q("INSERT INTO lessons(topic,sentences) VALUES(?,?)", topic, main.json.dumps(s, ensure_ascii=False))
                    note += f", tách {len(found)} bài chờ duyệt"
                except Exception:
                    note += ", không đọc được chữ"
            notes.append(note)
    return go("/kho?msg=" + main.re.sub(r"[&#%]", " ", "; ".join(notes)))

def get_file(req, i):
    login_needed(req)
    r = q("SELECT * FROM files WHERE id=?", i)
    if not r:
        raise HTTPException(404)
    return r[0], os.path.join("uploads", r[0]["stored"])

@app.get("/kho/{i}")
def view(req: Request, i: int):
    r, path = get_file(req, i)
    ext = os.path.splitext(path)[1]
    src = f"/kho/{i}/raw"
    body = f"<p><a href='{src}'>Mở hoặc tải file gốc</a></p>"
    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        body += f"<img src='{src}' style='max-width:100%'>"
    elif ext in (".mp3", ".wav", ".m4a"):
        body += f"<audio controls src='{src}'></audio>"
    elif ext in (".docx", ".txt"):
        try:
            with open(path, "rb") as f:
                body += f"<div class='first' style='white-space:pre-wrap'>{escape(read_file(path, f.read()))}</div>"
        except Exception:
            body += "<p>Không đọc được nội dung, hãy tải file về.</p>"
    return page(req, r["name"], body)

@app.get("/kho/{i}/raw")
def raw(req: Request, i: int):
    r, path = get_file(req, i)
    mode = "inline" if path.endswith(SHOW) else "attachment"
    return FileResponse(path, filename=r["name"], content_disposition_type=mode)
