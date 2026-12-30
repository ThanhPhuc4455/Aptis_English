import os, json, urllib.request, urllib.parse, urllib.error
from html import escape
from fastapi import Request, Form, HTTPException
from fastapi.responses import JSONResponse
import main
from main import app, q, go

q("""CREATE TABLE IF NOT EXISTS study_progress(
    user TEXT NOT NULL,
    kind TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    status TEXT NOT NULL,
    updated_at TEXT DEFAULT (datetime('now','localtime')),
    PRIMARY KEY(user, kind, item_id)
)""")

q("""CREATE TABLE IF NOT EXISTS study_notes(
    id INTEGER PRIMARY KEY,
    user TEXT NOT NULL,
    kind TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    translation TEXT DEFAULT '',
    note TEXT DEFAULT '',
    color TEXT DEFAULT 'yellow',
    at TEXT DEFAULT (datetime('now','localtime'))
)""")

HL_COLORS = {
    "yellow": ("#fef08a", "Vàng"),
    "green": ("#bbf7d0", "Xanh lá"),
    "blue": ("#bfdbfe", "Xanh dương"),
    "pink": ("#fbcfe8", "Hồng"),
}

STUDY_CSS = """
.st-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:.75rem;margin-bottom:1.25rem}
.st-kpi{background:#fff;border:1px solid var(--border);border-radius:14px;padding:1rem;box-shadow:var(--shadow)}
.st-kpi .num{font-size:1.6rem;font-weight:800;color:var(--ink)}
.st-kpi .lbl{font-size:.85rem;color:var(--muted);font-weight:600}
.st-filters{display:flex;gap:.45rem;flex-wrap:wrap;margin-bottom:1rem}
.st-fbtn{padding:.4rem .85rem;border-radius:999px;border:1px solid var(--border);background:#fff;color:#334155;font-size:.88rem;font-weight:600}
.st-fbtn.active{background:var(--reading);color:#fff;border-color:var(--reading)}
.st-badge-ok{background:#dcfce7;color:#166534;border:1px solid #86efac;padding:.18rem .55rem;border-radius:999px;font-size:.78rem;font-weight:700}
.st-badge-rev{background:#fef3c7;color:#92400e;border:1px solid #fcd34d;padding:.18rem .55rem;border-radius:999px;font-size:.78rem;font-weight:700}
.st-badge-new{background:#f1f5f9;color:#475569;border:1px solid #cbd5e1;padding:.18rem .55rem;border-radius:999px;font-size:.78rem;font-weight:700}
.st-card{background:#fff;border:1px solid var(--border);border-radius:12px;padding:.9rem 1.05rem;margin:.55rem 0;box-shadow:var(--shadow)}
.st-ans{margin-top:.45rem;padding:.55rem .8rem;border-radius:8px;background:#f0fdf4;border-left:4px solid #16a34a;color:#14532d;font-weight:600}
.st-ans.hidden{display:none}
.st-blur{filter:blur(6px);user-select:none;cursor:pointer;transition:filter .15s}
.st-blur.show{filter:none;cursor:auto}
.st-rev-btn{background:#f1f5f9;color:#0f172a;border:1px solid #cbd5e1;padding:.35rem .7rem;min-height:34px;font-size:.85rem;box-shadow:none;margin-top:.35rem}
.st-actions{display:flex;gap:.5rem;flex-wrap:wrap;margin-top:1.1rem}
mark.hl{padding:.05rem .18rem;border-radius:4px;color:#0f172a}
mark.hl-yellow{background:#fef08a}mark.hl-green{background:#bbf7d0}mark.hl-blue{background:#bfdbfe}mark.hl-pink{background:#fbcfe8}
#selBar{position:fixed;display:none;z-index:80;background:#0f172a;color:#fff;padding:.35rem .45rem;border-radius:10px;box-shadow:0 10px 25px rgba(15,23,42,.25);gap:.3rem;align-items:center;flex-wrap:wrap}
#selBar button{min-height:30px;padding:.25rem .55rem;font-size:.8rem;border-radius:7px;background:#1e293b;color:#fff;box-shadow:none}
#selBar button:hover{background:#334155}
#selBar .dot-c{width:20px;height:20px;min-height:20px;padding:0;border-radius:999px;border:2px solid #fff}
.note-box{background:#fff;border:1px solid var(--border);border-radius:14px;padding:1rem 1.15rem;margin-top:1.25rem;box-shadow:var(--shadow)}
.note-item{display:flex;justify-content:space-between;align-items:flex-start;gap:.75rem;border:1px solid var(--border);border-radius:10px;padding:.75rem .9rem;margin:.5rem 0;background:#f8fafc}
.note-del{background:#fee2e2;color:#b91c1c;border:1px solid #fca5a5;min-height:32px;padding:.2rem .6rem;font-size:.8rem;box-shadow:none}
"""

_prev_page_study = main.page
def _study_page(req, title, body):
    res = _prev_page_study(req, title, body)
    html = res.body.decode().replace("</style>", STUDY_CSS + "</style>", 1)
    if req.session.get("user") and req.session.get("role") != "admin":
        html = html.replace("</nav>", "<a href='/study'>Học tập</a></nav>", 1)
    return type(res)(html)
main.page = _study_page


def _status_map(user):
    rows = q("SELECT kind, item_id, status FROM study_progress WHERE user=?", user)
    return {(r["kind"], r["item_id"]): r["status"] for r in rows}


def _badge(st):
    if st == "learned":
        return "<span class='st-badge-ok'>✓ Đã thuộc</span>"
    if st == "review":
        return "<span class='st-badge-rev'>⚑ Cần ôn lại</span>"
    return "<span class='st-badge-new'>Chưa học</span>"


def _translate_en_vi(text):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, "Chưa cấu hình GEMINI_API_KEY trong .env — bạn hãy tự nhập nghĩa tiếng Việt vào ô bên dưới."
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    prompt = (
        "Dịch ngắn gọn, tự nhiên đoạn tiếng Anh sau sang tiếng Việt (nếu là 1 từ hoặc cụm từ vựng Aptis, "
        "ghi rõ nghĩa chính và từ loại nếu hữu ích; không giải thích dài dòng):\n\n" + text[:1500]
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1},
    }).encode("utf-8")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        out = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
        return out, ""
    except urllib.error.HTTPError as e:
        return None, f"Lỗi gọi Gemini API ({e.code}) — hãy thử lại hoặc tự nhập nghĩa."
    except Exception as e:
        return None, f"Không dịch tự động được ({e}) — hãy tự nhập nghĩa."


@app.post("/study/translate")
async def study_translate(req: Request):
    if not req.session.get("user"):
        raise HTTPException(403)
    try:
        body = await req.json()
        txt = str(body.get("text") or "").strip()
    except Exception:
        txt = ""
    if not txt:
        return JSONResponse({"ok": False, "error": "Chưa chọn đoạn cần dịch."}, status_code=400)
    translated, err = _translate_en_vi(txt)
    if err:
        return JSONResponse({"ok": False, "error": err})
    return JSONResponse({"ok": True, "translation": translated})


@app.get("/study/notes")
def study_notes_all(req: Request):
    u = req.session.get("user")
    if not u:
        return go("/login")
    rows = q("SELECT * FROM study_notes WHERE user=? ORDER BY id DESC", u)
    items = ""
    for r in rows:
        col = r["color"] if r["color"] in HL_COLORS else "yellow"
        tr_html = f"<div style='color:#15803d;font-weight:600;margin-top:.25rem'>→ {escape(r['translation'])}</div>" if r["translation"] else ""
        nt_html = f"<div style='color:#334155;font-size:.9rem;margin-top:.2rem'>📝 {escape(r['note'])}</div>" if r["note"] else ""
        items += (
            "<div class='note-item'>"
            f"<div><mark class='hl hl-{col}'>{escape(r['text'])}</mark>{tr_html}{nt_html}"
            f"<div style='font-size:.8rem;color:var(--muted);margin-top:.25rem'><a href='/study/{escape(r['kind'])}/{r['item_id']}'>Mở bài học →</a> • {escape(r['at'] or '')}</div></div>"
            f"<form method='post' action='/study/notes/{r['id']}/delete'>"
            f"<input type='hidden' name='back' value='/study/notes'>"
            "<button class='note-del' onclick=\"return confirm('Xóa ghi chú này?')\">Xóa</button></form>"
            "</div>"
        )
    body = (
        "<p style='color:var(--muted);margin-top:-.4rem'>"
        "Tất cả từ vựng, câu đã bôi sáng (highlight), bản dịch và ghi chú cá nhân của bạn."
        "</p>"
        f"<div class='note-box'>{items or '<p>Chưa có ghi chú nào. Vào một bài học và bôi đen từ/câu để highlight, dịch và ghi chú.</p>'}</div>"
        "<p style='margin-top:1rem'><a href='/study'>← Về Khu vực Học tập</a></p>"
    )
    return main.page(req, "Sổ tay Highlight & Ghi chú", body)


@app.post("/study/{kind}/{item_id}/notes")
def study_note_add(
    req: Request,
    kind: str,
    item_id: int,
    text: str = Form(),
    translation: str = Form(""),
    note: str = Form(""),
    color: str = Form("yellow"),
):
    u = req.session.get("user")
    if not u:
        return go("/login")
    if kind not in ("lesson", "exam"):
        raise HTTPException(400)
    col = color if color in HL_COLORS else "yellow"
    txt = text.strip()
    if txt:
        q(
            "INSERT INTO study_notes(user,kind,item_id,text,translation,note,color) VALUES(?,?,?,?,?,?,?)",
            u, kind, item_id, txt, translation.strip(), note.strip(), col,
        )
    return go(f"/study/{kind}/{item_id}#notes")


@app.post("/study/notes/{nid}/delete")
def study_note_del(req: Request, nid: int, back: str = Form("/study/notes")):
    u = req.session.get("user")
    if not u:
        return go("/login")
    q("DELETE FROM study_notes WHERE id=? AND user=?", nid, u)
    if not back.startswith("/study"):
        back = "/study/notes"
    return go(back)


@app.get("/study")
def study_hub(req: Request, f: str = "all"):
    u = req.session.get("user")
    if not u:
        return go("/login")
    smap = _status_map(u)
    note_cnt = q("SELECT COUNT(*) c FROM study_notes WHERE user=?", u)[0]["c"]

    p2_rows = q("SELECT id, topic FROM lessons WHERE approved=1 ORDER BY id")
    ex_rows = q("SELECT id, part, topic, data FROM exams WHERE skill='Reading' AND approved=1 ORDER BY part, id")

    all_items = []
    for r in ex_rows:
        if r["part"] == 1:
            all_items.append(("exam", r["id"], 1, r["topic"], smap.get(("exam", r["id"]), "new"), False))
    for r in p2_rows:
        all_items.append(("lesson", r["id"], 2, r["topic"], smap.get(("lesson", r["id"]), "new"), False))
    for r in ex_rows:
        if r["part"] == 3:
            all_items.append(("exam", r["id"], 3, r["topic"], smap.get(("exam", r["id"]), "new"), False))
        elif r["part"] == 4:
            is_t = False
            try:
                is_t = json.loads(r["data"]).get("mode") == "titles"
            except Exception:
                pass
            all_items.append(("exam", r["id"], 4, r["topic"], smap.get(("exam", r["id"]), "new"), is_t))

    total = len(all_items)
    learned = sum(1 for x in all_items if x[4] == "learned")
    review = sum(1 for x in all_items if x[4] == "review")

    def fbtn(key, label):
        cls = "st-fbtn active" if f == key else "st-fbtn"
        return f"<a class='{cls}' href='/study?f={key}'>{label}</a>"

    filters = (
        "<div class='st-filters'>"
        + fbtn("all", f"Tất cả ({total})")
        + fbtn("review", f"⚑ Cần ôn lại ({review})")
        + fbtn("learned", f"✓ Đã thuộc ({learned})")
        + fbtn("new", f"Chưa học ({total - learned - review})")
        + f"<a class='st-fbtn' href='/study/notes'>🖍 Sổ tay ghi chú ({note_cnt})</a>"
        + "</div>"
    )

    stats = (
        "<div class='st-stats'>"
        f"<div class='st-kpi'><div class='num'>{total}</div><div class='lbl'>Tổng bài học</div></div>"
        f"<div class='st-kpi'><div class='num' style='color:#16a34a'>{learned}</div><div class='lbl'>Đã thuộc</div></div>"
        f"<div class='st-kpi'><div class='num' style='color:#b45309'>{review}</div><div class='lbl'>Cần ôn lại</div></div>"
        f"<div class='st-kpi'><div class='num' style='color:#6d28d9'>{note_cnt}</div><div class='lbl'>Highlight &amp; Ghi chú</div></div>"
        "</div>"
    )

    part_titles = {
        1: "Part 1: Điền từ vào câu (xem & nhớ đáp án)",
        2: "Part 2: Sắp xếp câu (học trình tự mạch văn)",
        3: "Part 3: Ghép ý kiến 4 người (ôn từ khóa & đáp án)",
        4: "Part 4: Học thuộc 7 tiêu đề / ghép tiêu đề",
    }

    sections = ""
    for part in (1, 2, 3, 4):
        items = [x for x in all_items if x[2] == part and (f == "all" or x[4] == f)]
        if f != "all" and not items:
            continue
        tiles = ""
        for kind, iid, _, topic, st, is_t in items:
            sub = "7 tiêu đề" if is_t else f"Part {part}"
            tiles += (
                f"<a class='lesson-tile' href='/study/{kind}/{iid}'>"
                f"<span class='title'>{escape(topic)}</span>"
                f"<span class='meta'><span>{sub}</span>{_badge(st)}</span></a>"
            )
        sections += (
            f"<details class='part-box' open><summary>"
            f"<span><span class='skill-pill sk-reading'>Reading</span> {part_titles[part]}</span>"
            f"<span class='badge'>{len(items)} bài</span></summary>"
            f"<div class='lesson-grid'>{tiles or '<p>Chưa có bài nào.</p>'}</div></details>"
        )

    body = (
        "<p style='color:var(--muted);margin-top:-.5rem'>"
        "Bôi đen bất kỳ từ hoặc câu nào trong bài học để <strong>Dịch</strong>, <strong>Highlight</strong> và <strong>Ghi chú</strong>. Đánh dấu <strong>Đã thuộc</strong> hoặc <strong>Cần ôn lại</strong>."
        f"</p>{stats}{filters}{sections}"
    )
    return main.page(req, "Khu vực Học tập", body)


@app.get("/study/{kind}/{item_id}")
def study_item(req: Request, kind: str, item_id: int):
    u = req.session.get("user")
    if not u:
        return go("/login")
    if kind not in ("lesson", "exam"):
        raise HTTPException(404)

    st = _status_map(u).get((kind, item_id), "new")
    toolbar = (
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap;margin-bottom:.75rem'>"
        f"<div>{_badge(st)} <small style='color:var(--muted);margin-left:.4rem'>Bôi đen từ/câu bất kỳ để Dịch • Highlight • Ghi chú</small></div>"
        "<div style='display:flex;gap:.4rem;flex-wrap:wrap'>"
        "<button type='button' class='st-rev-btn' onclick='hideAll()'>Ẩn để tự nhẩm</button>"
        "<button type='button' class='st-rev-btn' onclick='showAll()'>Hiện tất cả</button>"
        "</div></div>"
    )

    if kind == "lesson":
        r = q("SELECT * FROM lessons WHERE id=? AND approved=1", item_id)
        if not r:
            raise HTTPException(404)
        row = r[0]
        sents = json.loads(row["sentences"])
        topic = row["topic"]
        content = f"<div class='st-card' style='border-left:5px solid var(--reading)'><strong>Câu mở đầu (cố định):</strong><p style='margin:.35rem 0 0'>{escape(sents[0])}</p></div>"
        for idx, s in enumerate(sents[1:], 1):
            content += (
                f"<div class='st-card'><strong>Thứ tự {idx}:</strong>"
                f"<p class='st-blur show' onclick='this.classList.toggle(\"show\")' style='margin:.35rem 0 0'>{escape(s)}</p></div>"
            )
        practice_url = f"/do/{item_id}"
        subtitle = "Reading Part 2 • Học trình tự sắp xếp câu"
    else:
        r = q("SELECT * FROM exams WHERE id=? AND approved=1", item_id)
        if not r:
            raise HTTPException(404)
        row = r[0]
        part = row["part"]
        topic = row["topic"]
        data = main.reading_ai.normalize_data(part, json.loads(row["data"]))
        practice_url = f"/exam/{item_id}"
        content = ""
        if part == 1:
            subtitle = "Reading Part 1 • Học từ vựng & ngữ pháp điền chỗ trống"
            for idx, it in enumerate(data["questions"], 1):
                ans_i = it["answer"]
                ans_txt = it["options"][ans_i] if 0 <= ans_i < 3 else ""
                opts_line = " • ".join(escape(o) for o in it["options"])
                content += (
                    f"<div class='st-card'><strong>Câu {idx}:</strong> {escape(it['prompt'])}"
                    f"<div style='color:var(--muted);font-size:.88rem;margin-top:.25rem'>Lựa chọn: {opts_line}</div>"
                    f"<div class='st-ans st-toggle'>Đáp án: {escape(ans_txt)}</div>"
                    "<button type='button' class='st-rev-btn' onclick='this.previousElementSibling.classList.toggle(\"hidden\")'>Ẩn / Hiện đáp án</button></div>"
                )
        elif part == 3:
            subtitle = "Reading Part 3 • Học nối ý kiến 4 người"
            for p in data["people"]:
                content += f"<div class='st-card'><strong>{escape(p['name'])}</strong><p style='white-space:pre-wrap;margin:.3rem 0 0'>{escape(p['text'])}</p></div>"
            content += "<h2>7 câu hỏi &amp; đáp án (bấm để tự kiểm tra)</h2>"
            for idx, it in enumerate(data["questions"], 1):
                ans_i = it["answer"]
                ans_name = data["people"][ans_i]["name"] if 0 <= ans_i < 4 else ""
                content += (
                    f"<div class='st-card'><strong>Câu {idx}:</strong> {escape(it['prompt'])}"
                    f"<div class='st-ans st-toggle'>Đáp án: {escape(ans_name)}</div>"
                    "<button type='button' class='st-rev-btn' onclick='this.previousElementSibling.classList.toggle(\"hidden\")'>Ẩn / Hiện đáp án</button></div>"
                )
        elif part == 4 and data.get("mode") == "titles":
            subtitle = "Reading Part 4 • Học thuộc thứ tự 7 tiêu đề"
            for idx, h in enumerate(data["headings"][:7], 1):
                content += (
                    f"<div class='st-card'><strong>Tiêu đề {idx}:</strong>"
                    f"<p class='st-blur show' onclick='this.classList.toggle(\"show\")' style='margin:.35rem 0 0;font-size:1.05rem'>{escape(h)}</p></div>"
                )
        else:
            subtitle = "Reading Part 4 • Học ghép tiêu đề với 7 đoạn"
            for idx, p in enumerate(data["paragraphs"], 1):
                ans_i = data["answers"][idx - 1]
                ans_h = data["headings"][ans_i] if 0 <= ans_i < 8 else ""
                content += (
                    f"<div class='st-card'><strong>Đoạn {idx}:</strong><p style='white-space:pre-wrap;margin:.3rem 0'>{escape(p)}</p>"
                    f"<div class='st-ans st-toggle'>Tiêu đề đúng: {escape(ans_h)}</div>"
                    "<button type='button' class='st-rev-btn' onclick='this.previousElementSibling.classList.toggle(\"hidden\")'>Ẩn / Hiện tiêu đề</button></div>"
                )

    notes = q("SELECT * FROM study_notes WHERE user=? AND kind=? AND item_id=? ORDER BY id DESC", u, kind, item_id)
    hl_json = json.dumps([{"text": n["text"], "color": n["color"]} for n in notes], ensure_ascii=False)
    notes_html = ""
    for n in notes:
        col = n["color"] if n["color"] in HL_COLORS else "yellow"
        tr_html = f"<div style='color:#15803d;font-weight:600;margin-top:.2rem'>→ {escape(n['translation'])}</div>" if n["translation"] else ""
        nt_html = f"<div style='color:#334155;font-size:.9rem;margin-top:.15rem'>📝 {escape(n['note'])}</div>" if n["note"] else ""
        notes_html += (
            "<div class='note-item'>"
            f"<div><mark class='hl hl-{col}'>{escape(n['text'])}</mark>{tr_html}{nt_html}</div>"
            f"<form method='post' action='/study/notes/{n['id']}/delete'>"
            f"<input type='hidden' name='back' value='/study/{kind}/{item_id}#notes'>"
            "<button class='note-del' onclick=\"return confirm('Xóa ghi chú này?')\">Xóa</button></form>"
            "</div>"
        )

    note_panel = (
        f"<div class='note-box' id='notes'>"
        f"<div style='display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap'>"
        f"<h2 style='margin:0'>🖍 Highlight, Dịch &amp; Ghi chú của bài ({len(notes)})</h2>"
        f"<a href='/study/notes' style='font-size:.9rem;font-weight:600'>Xem tất cả sổ tay →</a></div>"
        f"<div id='trStatus' style='margin:.45rem 0;font-size:.9rem;color:#6d28d9'></div>"
        f"<form method='post' action='/study/{kind}/{item_id}/notes' id='noteForm' style='margin-top:.6rem'>"
        "<input name='text' id='nText' placeholder='Từ/câu tiếng Anh (tự điền khi bôi đen)' style='width:100%;margin-bottom:.45rem' required>"
        "<div style='display:flex;gap:.45rem;flex-wrap:wrap;margin-bottom:.45rem'>"
        "<input name='translation' id='nTrans' placeholder='Nghĩa tiếng Việt' style='flex:2;min-width:180px'>"
        "<button type='button' id='btnTr' style='background:#6d28d9'>🌐 Dịch AI</button>"
        "<select name='color' id='nColor' style='flex:0 0 auto'>"
        "<option value='yellow'>Highlight vàng</option>"
        "<option value='green'>Highlight xanh lá</option>"
        "<option value='blue'>Highlight xanh dương</option>"
        "<option value='pink'>Highlight hồng</option>"
        "</select></div>"
        "<textarea name='note' id='nNote' rows='2' placeholder='Ghi chú cá nhân (từ khóa, mẹo nhớ...)'></textarea>"
        "<button style='margin-top:.45rem'>Lưu Highlight / Ghi chú</button>"
        "</form>"
        "<div style='margin-top:.85rem'>" + (notes_html or "<p style='color:var(--muted);margin:0'>Chưa có ghi chú nào cho bài này.</p>") + "</div>"
        "</div>"
    )

    actions = (
        f"<form method='post' action='/study/{kind}/{item_id}/mark' class='st-actions'>"
        "<button name='status' value='learned' style='background:#16a34a'>✓ Đã thuộc bài này</button>"
        "<button name='status' value='review' style='background:#d97706'>⚑ Cần ôn lại</button>"
        "<button name='status' value='clear' style='background:#64748b'>↺ Đặt lại</button>"
        f"<a href='{practice_url}'><button type='button' class='btn-purple'>Làm bài kiểm tra →</button></a>"
        "<a href='/study'><button type='button' style='background:#fff;color:#0f172a;border:1px solid var(--border)'>← Về mục Học tập</button></a>"
        "</form>"
    )

    sel_bar = (
        "<div id='selBar'>"
        "<button type='button' id='sbTr'>🌐 Dịch</button>"
        "<button type='button' class='dot-c' style='background:#fef08a' title='Highlight vàng' data-hl='yellow'></button>"
        "<button type='button' class='dot-c' style='background:#bbf7d0' title='Highlight xanh lá' data-hl='green'></button>"
        "<button type='button' class='dot-c' style='background:#bfdbfe' title='Highlight xanh dương' data-hl='blue'></button>"
        "<button type='button' class='dot-c' style='background:#fbcfe8' title='Highlight hồng' data-hl='pink'></button>"
        "<button type='button' id='sbNote'>📝 Ghi chú</button>"
        "</div>"
    )

    js = f"""<script>
    function hideAll(){{
      document.querySelectorAll('.st-blur').forEach(el=>el.classList.remove('show'));
      document.querySelectorAll('.st-toggle').forEach(el=>el.classList.add('hidden'));
    }}
    function showAll(){{
      document.querySelectorAll('.st-blur').forEach(el=>el.classList.add('show'));
      document.querySelectorAll('.st-toggle').forEach(el=>el.classList.remove('hidden'));
    }}
    (function(){{
      const savedHL = {hl_json};
      const studyArea = document.getElementById('studyArea');
      const selBar = document.getElementById('selBar');
      const nText = document.getElementById('nText');
      const nTrans = document.getElementById('nTrans');
      const nColor = document.getElementById('nColor');
      const nNote = document.getElementById('nNote');
      const trStatus = document.getElementById('trStatus');
      let lastSel = '';

      function applyHighlights(){{
        savedHL.forEach(h => {{
          if(!h.text || h.text.length < 2) return;
          const walker = document.createTreeWalker(studyArea, NodeFilter.SHOW_TEXT);
          const nodes = [];
          while(walker.nextNode()){{
            const p = walker.currentNode.parentElement;
            if(p && p.tagName !== 'SCRIPT' && p.tagName !== 'STYLE' && p.tagName !== 'MARK') nodes.push(walker.currentNode);
          }}
          for(const node of nodes){{
            const idx = node.nodeValue.indexOf(h.text);
            if(idx >= 0){{
              const range = document.createRange();
              range.setStart(node, idx);
              range.setEnd(node, idx + h.text.length);
              const mark = document.createElement('mark');
              mark.className = 'hl hl-' + (h.color || 'yellow');
              range.surroundContents(mark);
              break;
            }}
          }}
        }});
      }}
      applyHighlights();

      async function doTranslate(txt){{
        trStatus.textContent = 'Đang dịch...';
        try{{
          const r = await fetch('/study/translate', {{
            method: 'POST',
            headers: {{'Content-Type': 'application/json'}},
            body: JSON.stringify({{text: txt}})
          }});
          const d = await r.json();
          if(d.ok){{
            nTrans.value = d.translation;
            trStatus.textContent = 'Đã dịch xong — bấm "Lưu Highlight / Ghi chú" để lưu lại.';
          }}else{{
            trStatus.textContent = d.error || 'Không dịch được.';
          }}
        }}catch(e){{
          trStatus.textContent = 'Lỗi kết nối khi dịch.';
        }}
      }}

      document.getElementById('btnTr').onclick = () => {{
        const t = nText.value.trim();
        if(t) doTranslate(t);
      }};

      studyArea.addEventListener('mouseup', () => {{
        const sel = window.getSelection();
        const txt = (sel ? sel.toString() : '').trim();
        if(txt.length >= 2 && txt.length <= 500){{
          lastSel = txt;
          const rect = sel.getRangeAt(0).getBoundingClientRect();
          selBar.style.display = 'flex';
          selBar.style.top = Math.max(8, rect.top - 42) + 'px';
          selBar.style.left = Math.max(8, Math.min(window.innerWidth - 260, rect.left)) + 'px';
        }}else{{
          selBar.style.display = 'none';
        }}
      }});

      document.getElementById('sbTr').onclick = () => {{
        nText.value = lastSel;
        selBar.style.display = 'none';
        document.getElementById('notes').scrollIntoView({{behavior:'smooth', block:'center'}});
        doTranslate(lastSel);
      }};

      document.getElementById('sbNote').onclick = () => {{
        nText.value = lastSel;
        selBar.style.display = 'none';
        document.getElementById('notes').scrollIntoView({{behavior:'smooth', block:'center'}});
        nNote.focus();
      }};

      selBar.querySelectorAll('[data-hl]').forEach(btn => {{
        btn.onclick = () => {{
          nText.value = lastSel;
          nColor.value = btn.dataset.hl;
          selBar.style.display = 'none';
          document.getElementById('noteForm').submit();
        }};
      }});
    }})();
    </script>"""
    return main.page(
        req, topic,
        f"<p class='badge'>{escape(subtitle)}</p>{toolbar}"
        f"<div id='studyArea'>{content}</div>"
        f"{actions}{note_panel}{sel_bar}{js}"
    )


@app.post("/study/{kind}/{item_id}/mark")
def study_mark(req: Request, kind: str, item_id: int, status: str = Form()):
    u = req.session.get("user")
    if not u:
        return go("/login")
    if kind not in ("lesson", "exam") or status not in ("learned", "review", "clear"):
        raise HTTPException(400)
    if status == "clear":
        q("DELETE FROM study_progress WHERE user=? AND kind=? AND item_id=?", u, kind, item_id)
    else:
        q(
            "INSERT INTO study_progress(user,kind,item_id,status,updated_at) VALUES(?,?,?,?,datetime('now','localtime')) "
            "ON CONFLICT(user,kind,item_id) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at",
            u, kind, item_id, status,
        )
    return go(f"/study/{kind}/{item_id}")
