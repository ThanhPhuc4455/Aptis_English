import json
from html import escape
from fastapi import Request, Form, HTTPException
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


@app.get("/study")
def study_hub(req: Request, f: str = "all"):
    u = req.session.get("user")
    if not u:
        return go("/login")
    smap = _status_map(u)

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
        + "</div>"
    )

    stats = (
        "<div class='st-stats'>"
        f"<div class='st-kpi'><div class='num'>{total}</div><div class='lbl'>Tổng bài học</div></div>"
        f"<div class='st-kpi'><div class='num' style='color:#16a34a'>{learned}</div><div class='lbl'>Đã thuộc</div></div>"
        f"<div class='st-kpi'><div class='num' style='color:#b45309'>{review}</div><div class='lbl'>Cần ôn lại</div></div>"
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
        "Chế độ học không bấm giờ: bấm ẩn/hiện để tự nhẩm lại trước khi xem đáp án, sau đó đánh dấu <strong>Đã thuộc</strong> hoặc <strong>Cần ôn lại</strong>."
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
        f"<div>{_badge(st)}</div>"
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

    actions = (
        f"<form method='post' action='/study/{kind}/{item_id}/mark' class='st-actions'>"
        "<button name='status' value='learned' style='background:#16a34a'>✓ Đã thuộc bài này</button>"
        "<button name='status' value='review' style='background:#d97706'>⚑ Cần ôn lại</button>"
        "<button name='status' value='clear' style='background:#64748b'>↺ Đặt lại</button>"
        f"<a href='{practice_url}'><button type='button' class='btn-purple'>Làm bài kiểm tra →</button></a>"
        "<a href='/study'><button type='button' style='background:#fff;color:#0f172a;border:1px solid var(--border)'>← Về mục Học tập</button></a>"
        "</form>"
    )
    js = """<script>
    function hideAll(){
      document.querySelectorAll('.st-blur').forEach(el=>el.classList.remove('show'));
      document.querySelectorAll('.st-toggle').forEach(el=>el.classList.add('hidden'));
    }
    function showAll(){
      document.querySelectorAll('.st-blur').forEach(el=>el.classList.add('show'));
      document.querySelectorAll('.st-toggle').forEach(el=>el.classList.remove('hidden'));
    }
    </script>"""
    return main.page(req, topic, f"<p class='badge'>{escape(subtitle)}</p>{toolbar}{content}{actions}{js}")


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
