import json, random, sqlite3, time
from html import escape
from fastapi import Request, HTTPException
import main
from main import app, q, go

DURATION_SEC = 35 * 60

q("""CREATE TABLE IF NOT EXISTS mock_sessions(
    id INTEGER PRIMARY KEY,
    user TEXT NOT NULL,
    config TEXT NOT NULL,
    started_at INTEGER NOT NULL,
    submitted_at INTEGER,
    score INTEGER DEFAULT 0,
    total INTEGER DEFAULT 0,
    answers TEXT DEFAULT '{}'
)""")

MOCK_CSS = """
.mock-hero{background:#fff;border:1px solid var(--border);border-radius:16px;padding:1.5rem;margin-bottom:1.25rem;box-shadow:var(--shadow)}
.mock-meta{display:flex;gap:2.5rem;flex-wrap:wrap;margin:1rem 0 1.25rem}
.mock-meta .lbl{font-size:.85rem;color:var(--muted);font-weight:600}
.mock-meta .val{font-size:1.35rem;font-weight:800;color:var(--ink)}
.mock-start{background:#2d0e5f;color:#fff;padding:.75rem 1.6rem;border-radius:8px;font-size:1rem;font-weight:700}
.mock-start:hover{background:#3b1a6e}
.mock-top{display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;flex-wrap:wrap;margin-bottom:.9rem}
.mock-timer{text-align:right;font-family:ui-monospace,Consolas,monospace}
.mock-timer .tval{font-size:1.35rem;font-weight:800;color:#0f172a}
.mock-timer .tlbl{font-size:.78rem;color:var(--muted)}
.mock-timer .tbar{height:4px;background:#e2e8f0;border-radius:999px;margin-top:.25rem;overflow:hidden;width:120px;margin-left:auto}
.mock-timer .tfill{height:100%;background:#2d0e5f;width:100%;transition:width .5s linear}
.bm-btn{background:#fff;color:#0f172a;border:1px solid #cbd5e1;padding:.45rem .85rem;border-radius:8px;font-size:.9rem;font-weight:600;box-shadow:none;min-height:38px}
.bm-btn.on{background:#fef3c7;border-color:#f59e0b;color:#92400e}
.mock-pane{display:none;background:#fff;border:1px solid var(--border);border-radius:14px;padding:1.25rem 1.4rem;margin-bottom:5.5rem;box-shadow:var(--shadow)}
.mock-pane.active{display:block}
.mock-p2-grid{display:grid;grid-template-columns:1fr 1fr;gap:1rem;align-items:start}
@media(max-width:768px){.mock-p2-grid{grid-template-columns:1fr}}
.mock-p2-left{border:1px solid var(--border);border-radius:10px;padding:1rem;background:#fff}
.mock-p2-right{background:#f1f5f9;border:1px solid var(--border);border-radius:10px;padding:.75rem}
.mock-drag{background:#fff;border:1px solid #cbd5e1;border-radius:8px;padding:.7rem .85rem;margin:.45rem 0;cursor:grab;box-shadow:0 1px 2px rgba(15,23,42,.05);user-select:none}
.mock-drag .grip{color:#94a3b8;font-weight:700;margin-right:.4rem}
.mock-inline-sel{display:inline-block;padding:.35rem .55rem;margin:0 .25rem;border:1px solid #94a3b8;border-radius:6px;background:#fff;font-size:.95rem;min-width:110px}
.mock-bottom{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:1px solid var(--border);box-shadow:0 -4px 16px rgba(15,23,42,.08);padding:.65rem 1rem;z-index:40}
.mock-bottom-inner{max-width:72rem;margin:auto;display:flex;justify-content:space-between;align-items:center;gap:.6rem;flex-wrap:wrap}
.mock-nav-dots{display:flex;gap:.35rem;align-items:center;flex-wrap:wrap}
.mock-dot{min-width:34px;height:34px;padding:0 .5rem;border-radius:6px;border:1px solid #cbd5e1;background:#fff;color:#0f172a;font-weight:700;cursor:pointer;min-height:34px;box-shadow:none}
.mock-dot.ans{background:#64748b;color:#fff;border-color:#64748b}
.mock-dot.bm{outline:2px solid #f59e0b;outline-offset:1px}
.mock-dot.cur{box-shadow:0 0 0 2px #2d0e5f}
.mock-prev{background:#fff;color:#0f172a;border:1px solid #cbd5e1;box-shadow:none}
.mock-next{background:#2d0e5f;color:#fff}
.mock-next:hover{background:#3b1a6e}
.mock-finish{background:#16a34a;color:#fff}
.pool-row{display:flex;justify-content:space-between;align-items:center;padding:.55rem .8rem;border:1px solid var(--border);border-radius:10px;background:#f8fafc;margin:.35rem 0;gap:.5rem;flex-wrap:wrap}
.pool-ok{color:#15803d;font-weight:700}.pool-miss{color:#b45309;font-weight:700}
"""

_prev_page_mock = main.page
def _mock_page(req, title, body):
    res = _prev_page_mock(req, title, body)
    html = res.body.decode().replace("</style>", MOCK_CSS + "</style>", 1)
    if req.session.get("user") and req.session.get("role") != "admin":
        html = html.replace("</nav>", "<a href='/reading/mock'>Thi thử Reading (5 Qs)</a></nav>", 1)
    return type(res)(html)
main.page = _mock_page


def _insert_mock(sql, *args):
    con = sqlite3.connect(main.DB)
    with con:
        cur = con.execute(sql, args)
        rid = cur.lastrowid
    con.close()
    return rid


def _bank_counts():
    c1 = q("SELECT COUNT(*) c FROM exams WHERE skill='Reading' AND part=1 AND approved=1")[0]["c"]
    c2 = q("SELECT COUNT(*) c FROM lessons WHERE approved=1")[0]["c"]
    c3 = q("SELECT COUNT(*) c FROM exams WHERE skill='Reading' AND part=3 AND approved=1")[0]["c"]
    c4 = q("SELECT COUNT(*) c FROM exams WHERE skill='Reading' AND part=4 AND approved=1")[0]["c"]
    return c1, c2, c3, c4


def _pick_mock_config():
    p1 = [r["id"] for r in q("SELECT id FROM exams WHERE skill='Reading' AND part=1 AND approved=1")]
    p2 = [r["id"] for r in q("SELECT id FROM lessons WHERE approved=1")]
    p3 = [r["id"] for r in q("SELECT id FROM exams WHERE skill='Reading' AND part=3 AND approved=1")]
    p4 = [r["id"] for r in q("SELECT id FROM exams WHERE skill='Reading' AND part=4 AND approved=1")]

    cfg = {"q1": None, "q2": None, "q3": None, "q4": None, "q5": None}
    if p1:
        cfg["q1"] = {"kind": "exam", "part": 1, "id": random.choice(p1)}
    if p2:
        chosen = random.sample(p2, 2) if len(p2) >= 2 else [p2[0]]
        for idx, lid in enumerate(chosen, 2):
            s = json.loads(q("SELECT sentences FROM lessons WHERE id=?", lid)[0]["sentences"])
            order = list(range(1, len(s)))
            random.shuffle(order)
            cfg[f"q{idx}"] = {"kind": "lesson", "part": 2, "id": lid, "order": order}
    if p3:
        cfg["q4"] = {"kind": "exam", "part": 3, "id": random.choice(p3)}
    if p4:
        cfg["q5"] = {"kind": "exam", "part": 4, "id": random.choice(p4)}
    return cfg


def _get_session(req, sid):
    r = q("SELECT * FROM mock_sessions WHERE id=?", sid)
    if not r:
        raise HTTPException(404)
    row = r[0]
    u = req.session.get("user")
    if not u:
        raise HTTPException(403)
    if row["user"] != u and req.session.get("role") != "admin":
        raise HTTPException(403)
    return row, json.loads(row["config"])


@app.get("/reading/mock")
def mock_landing(req: Request, msg: str = ""):
    u = req.session.get("user")
    if not u:
        return go("/login")
    is_admin = req.session.get("role") == "admin"
    c1, c2, c3, c4 = _bank_counts()
    has_any = (c1 + c2 + c3 + c4) > 0

    def pool_badge(count, need=1):
        cls = "pool-ok" if count >= need else "pool-miss"
        txt = f"{count} bài đã duyệt" if count >= need else f"{count}/{need} bài (chưa đủ)"
        return f"<span class='{cls}'>{txt}</span>"

    pools = (
        f"<div class='pool-row'><span><strong>Question 1</strong> • Ngân hàng Part 1 (điền từ, 5 chỗ trống)</span>{pool_badge(c1, 1)}</div>"
        f"<div class='pool-row'><span><strong>Question 2 &amp; 3</strong> • Ngân hàng Part 2 (sắp xếp câu, bốc ngẫu nhiên 2 bài khác nhau)</span>{pool_badge(c2, 2)}</div>"
        f"<div class='pool-row'><span><strong>Question 4</strong> • Ngân hàng Part 3 (4 người, 7 câu hỏi)</span>{pool_badge(c3, 1)}</div>"
        f"<div class='pool-row'><span><strong>Question 5</strong> • Ngân hàng Part 4 (7 đoạn, 8 tiêu đề)</span>{pool_badge(c4, 1)}</div>"
    )

    alert = f"<p class='warn'>{escape(msg)}</p>" if msg else ""
    if is_admin:
        action = "<p class='warn'>Chế độ Admin: chỉ theo dõi độ sẵn sàng của ngân hàng đề, không làm bài tính điểm.</p>"
    elif has_any:
        action = (
            "<form method='post' action='/reading/mock/start'>"
            "<button class='mock-start'>Start Assessment</button>"
            "</form>"
        )
    else:
        action = "<p class='warn'>Chưa có bài Reading nào được duyệt trong ngân hàng đề.</p>"

    history_rows = q(
        "SELECT id, score, total, datetime(submitted_at,'unixepoch','localtime') at "
        "FROM mock_sessions WHERE user=? AND submitted_at IS NOT NULL ORDER BY id DESC LIMIT 10",
        u,
    )
    hist_html = ""
    if history_rows and not is_admin:
        items = "".join(
            f"<a class='lesson-tile' href='/reading/mock/{r['id']}/result'>"
            f"<span class='title'>Reading Mock #{r['id']}</span>"
            f"<span class='meta'><span>{escape(r['at'] or '')}</span><strong>{r['score']}/{r['total']}</strong></span></a>"
            for r in history_rows
        )
        hist_html = f"<div class='part-box'><h2 style='margin-top:0'>Lịch sử thi thử Reading</h2><div class='lesson-grid'>{items}</div></div>"

    body = (
        f"{alert}<div class='mock-hero'>"
        "<div style='font-size:.95rem;color:var(--muted);font-weight:600'>Aptis General Practice Test</div>"
        "<h2 style='font-size:1.55rem;margin:.25rem 0'>Reading Practice Test</h2>"
        "<div class='mock-meta'>"
        "<div><div class='lbl'>Number of Questions</div><div class='val'>5</div></div>"
        "<div><div class='lbl'>Time Allowed</div><div class='val'>35 min</div></div>"
        "</div>"
        f"{action}</div>"
        f"<div class='part-box'><h2 style='margin-top:0'>Độ sẵn sàng ngân hàng đề</h2>"
        "<p style='color:var(--muted);font-size:.92rem;margin-top:-.2rem'>"
        "Mỗi lượt thi thử tự bốc ngẫu nhiên từ 4 kho Part 1–4. Kho Part 2 được dùng chung cho cả <strong>Question 2</strong> và <strong>Question 3</strong> (không cần nhân đôi dữ liệu)."
        f"</p>{pools}</div>{hist_html}"
    )
    return main.page(req, "Thi thử Reading chuẩn Aptis", body)


@app.post("/reading/mock/start")
def mock_start(req: Request):
    u = req.session.get("user")
    if not u:
        return go("/login")
    if req.session.get("role") == "admin":
        raise HTTPException(403, "Admin chỉ xem cấu trúc đề, không thi thử")
    cfg = _pick_mock_config()
    if not any(cfg.values()):
        return go("/reading/mock?msg=Chưa có bài Reading nào được duyệt.")
    sid = _insert_mock(
        "INSERT INTO mock_sessions(user,config,started_at) VALUES(?,?,?)",
        u, json.dumps(cfg), int(time.time()),
    )
    return go(f"/reading/mock/{sid}")


def _render_q1_inline(data):
    html = "<p><strong>Read the sentences below. Choose one word from the list for each gap.</strong></p>"
    for idx, item in enumerate(data["questions"]):
        opts = "<option value=''>-- chọn --</option>" + "".join(
            f"<option value='{j}'>{escape(o)}</option>" for j, o in enumerate(item["options"])
        )
        sel = f"<select class='mock-inline-sel' name='q1_{idx}' data-slot='0'>{opts}</select>"
        prompt = escape(item["prompt"])
        if "___" in prompt:
            line = prompt.replace("___", sel, 1)
        else:
            line = f"{prompt} {sel}"
        html += f"<p style='margin:.85rem 0;line-height:2'>{idx+1}. {line}</p>"
    return html


def _render_q23_drag(slot_key, slot_idx, topic, sents, order):
    cards = "".join(
        f"<div class='mock-drag' data-i='{k}'><span class='grip'>⋮⋮</span>{escape(sents[k])}</div>"
        for k in order
    )
    return (
        "<p><strong>The sentences below are from a text. Put the sentences in the right order. The first sentence is done for you.</strong></p>"
        "<div class='mock-p2-grid'>"
        f"<div class='mock-p2-left'><strong>{escape(topic)}</strong>"
        f"<p style='margin-top:.75rem'>{escape(sents[0])}</p>"
        "<p style='color:var(--muted);font-size:.86rem'>Kéo thả các thẻ ở cột bên phải theo đúng thứ tự từ trên xuống dưới.</p></div>"
        f"<div class='mock-p2-right' id='{slot_key}_list' data-slot='{slot_idx}'>{cards}</div>"
        "</div>"
        f"<input type='hidden' name='{slot_key}_order' id='{slot_key}_order' value='{','.join(str(x) for x in order)}'>"
    )


def _render_q4_part3(data):
    html = "<p><strong>Four people express their opinions. Read the texts and then answer the questions below.</strong></p>"
    for idx, p in enumerate(data["people"]):
        html += f"<div style='margin:.9rem 0'><strong>{escape(p['name'])}</strong><p style='white-space:pre-wrap;margin:.25rem 0'>{escape(p['text'])}</p></div>"
    opts = "<option value=''>-- chọn --</option>" + "".join(
        f"<option value='{j}'>{escape(p['name'])}</option>" for j, p in enumerate(data["people"])
    )
    html += "<hr style='border:0;border-top:1px solid var(--border);margin:1.25rem 0'>"
    for idx, item in enumerate(data["questions"]):
        sel = f"<select class='mock-inline-sel' name='q4_{idx}' data-slot='3'>{opts}</select>"
        html += f"<p style='margin:.7rem 0'><strong>{idx+1}.</strong> {escape(item['prompt'])} {sel}</p>"
    return html


def _render_q5_part4(topic, data):
    if data.get("mode") == "titles":
        hs = data["headings"][:7]
        order = list(range(7))
        random.shuffle(order)
        cards = "".join(f"<div class='mock-drag' data-i='{k}'><span class='grip'>⋮⋮</span>{escape(hs[k])}</div>" for k in order)
        return (
            f"<p><strong>Chế độ học thuộc 7 tiêu đề — {escape(topic)}.</strong> Kéo thả 7 tiêu đề theo đúng thứ tự từ 1 đến 7.</p>"
            f"<div class='mock-p2-right' id='q5_list' data-slot='4'>{cards}</div>"
            f"<input type='hidden' name='q5_order' id='q5_order' value='{','.join(str(x) for x in order)}'>"
        )
    opts = "<option value=''>-- chọn tiêu đề --</option>" + "".join(
        f"<option value='{j}'>{chr(65+j)}. {escape(h)}</option>" for j, h in enumerate(data["headings"])
    )
    html = (
        "<p><strong>Read the passage quickly. Choose a heading for each numbered paragraph (1–7) from the drop-down box. There is one more heading than you need.</strong></p>"
        f"<h2 style='margin-top:.5rem'>{escape(topic)}</h2>"
    )
    for idx, p in enumerate(data["paragraphs"]):
        sel = f"<select class='mock-inline-sel' name='q5_{idx}' data-slot='4' style='max-width:100%'>{opts}</select>"
        html += (
            f"<div style='margin:1.1rem 0'>"
            f"<div style='margin-bottom:.35rem'><strong>{idx+1}.</strong> {sel}</div>"
            f"<p style='white-space:pre-wrap;margin:0'><strong>{idx+1}.</strong> {escape(p)}</p>"
            "</div>"
        )
    return html


@app.get("/reading/mock/{sid}")
def mock_run(req: Request, sid: int):
    row, cfg = _get_session(req, sid)
    if row["submitted_at"]:
        return go(f"/reading/mock/{sid}/result")
    if req.session.get("role") == "admin":
        raise HTTPException(403, "Admin không làm bài thi thử")

    elapsed = int(time.time()) - int(row["started_at"])
    remaining = max(0, DURATION_SEC - elapsed)

    panes = ""
    dots = ""
    slot_labels = ["q1", "q2", "q3", "q4", "q5"]
    sortable_ids = []
    for idx, key in enumerate(slot_labels):
        item = cfg.get(key)
        dots += f"<button type='button' class='mock-dot' data-dot='{idx}' onclick='goSlot({idx})'>{idx+1}</button>"
        header = (
            "<div class='mock-top'>"
            f"<div><div style='font-size:.88rem;color:var(--muted);font-weight:600'>Reading</div>"
            f"<h2 style='margin:.1rem 0;font-size:1.35rem'>Question {idx+1} of 5</h2></div>"
            f"<button type='button' class='bm-btn' data-bm='{idx}' onclick='toggleBm({idx})'>⚑ Bookmark</button>"
            "</div>"
        )
        if not item:
            inner = "<p class='warn'>Ngân hàng đề chưa có bài đã duyệt cho phần này. Bấm <strong>Next</strong> để tiếp tục.</p>"
        elif item["kind"] == "exam" and item["part"] == 1:
            er = q("SELECT topic, data FROM exams WHERE id=?", item["id"])
            inner = _render_q1_inline(main.reading_ai.normalize_data(1, json.loads(er[0]["data"]))) if er else "<p class='warn'>Không tìm thấy đề.</p>"
        elif item["kind"] == "lesson":
            lr = q("SELECT topic, sentences FROM lessons WHERE id=?", item["id"])
            if lr:
                sents = json.loads(lr[0]["sentences"])
                order = item.get("order") or list(range(1, len(sents)))
                inner = _render_q23_drag(key, idx, lr[0]["topic"], sents, order)
                sortable_ids.append(key)
            else:
                inner = "<p class='warn'>Không tìm thấy đề.</p>"
        elif item["kind"] == "exam" and item["part"] == 3:
            er = q("SELECT topic, data FROM exams WHERE id=?", item["id"])
            inner = _render_q4_part3(main.reading_ai.normalize_data(3, json.loads(er[0]["data"]))) if er else "<p class='warn'>Không tìm thấy đề.</p>"
        elif item["kind"] == "exam" and item["part"] == 4:
            er = q("SELECT topic, data FROM exams WHERE id=?", item["id"])
            if er:
                pdata = main.reading_ai.normalize_data(4, json.loads(er[0]["data"]))
                inner = _render_q5_part4(er[0]["topic"], pdata)
                if pdata.get("mode") == "titles":
                    sortable_ids.append("q5")
            else:
                inner = "<p class='warn'>Không tìm thấy đề.</p>"
        else:
            inner = "<p class='warn'>Định dạng chưa hỗ trợ.</p>"
        panes += f"<div class='mock-pane' data-pane='{idx}'>{header}{inner}</div>"

    timer_bar = (
        "<div class='mock-top' style='justify-content:flex-end;margin-bottom:.5rem'>"
        "<div class='mock-timer'>"
        f"<div class='tval' id='mTimer'>{remaining//60:02d}:{remaining%60:02d}</div>"
        "<div class='tlbl'>Time remaining</div>"
        "<div class='tbar'><div class='tfill' id='mTfill'></div></div>"
        "</div></div>"
    )
    sort_js = "".join(
        f"new Sortable(document.getElementById('{k}_list'),{{animation:150,onEnd:function(){{"
        f"document.getElementById('{k}_order').value=[...this.el.children].map(x=>x.dataset.i).join(',');"
        f"touched[{slot_labels.index(k)}]=true;refreshDots();}}}});"
        for k in sortable_ids
    )

    body = (
        f"{timer_bar}"
        f"<form method='post' action='/reading/mock/{sid}/submit' id='mockForm'>{panes}</form>"
        "<div class='mock-bottom'><div class='mock-bottom-inner'>"
        f"<div class='mock-nav-dots'>{dots}</div>"
        "<div style='display:flex;gap:.5rem'>"
        "<button type='button' class='mock-prev' id='btnPrev' onclick='stepSlot(-1)'>← Previous</button>"
        "<button type='button' class='mock-next' id='btnNext' onclick='stepSlot(1)'>Next →</button>"
        "<button type='submit' form='mockForm' class='mock-finish' id='btnFinish' style='display:none' onclick=\"return confirm('Nộp toàn bộ bài Reading 5 Questions?')\">Finish</button>"
        "</div></div></div>"
        "<script src='https://cdn.jsdelivr.net/npm/sortablejs@1.15.2/Sortable.min.js'></script>"
        f"""<script>
        (function(){{
          let cur = 0;
          const total = 5;
          const touched = [false,false,false,false,false];
          const bms = [false,false,false,false,false];
          function isAnswered(idx){{
            if(touched[idx]) return true;
            const sels = document.querySelectorAll("select[data-slot='"+idx+"']");
            if(!sels.length) return false;
            return [...sels].every(s => s.value !== "");
          }}
          window.refreshDots = function(){{
            for(let i=0;i<total;i++){{
              const d = document.querySelector("[data-dot='"+i+"']");
              if(!d) continue;
              d.classList.toggle("cur", i===cur);
              d.classList.toggle("ans", isAnswered(i));
              d.classList.toggle("bm", bms[i]);
            }}
          }};
          window.goSlot = function(idx){{
            cur = Math.max(0, Math.min(total - 1, idx));
            document.querySelectorAll(".mock-pane").forEach((p,k)=>p.classList.toggle("active", k===cur));
            document.getElementById("btnPrev").disabled = (cur === 0);
            document.getElementById("btnNext").style.display = (cur === total - 1) ? "none" : "inline-block";
            document.getElementById("btnFinish").style.display = (cur === total - 1) ? "inline-block" : "none";
            refreshDots();
            window.scrollTo({{top:0, behavior:"smooth"}});
          }};
          window.stepSlot = function(d){{ goSlot(cur + d); }};
          window.toggleBm = function(idx){{
            bms[idx] = !bms[idx];
            const btn = document.querySelector("[data-bm='"+idx+"']");
            if(btn) btn.classList.toggle("on", bms[idx]);
            refreshDots();
          }};
          document.getElementById("mockForm").addEventListener("change", refreshDots);
          {sort_js}
          let rem = {remaining};
          const full = {DURATION_SEC};
          setInterval(()=>{{
            if(rem > 0) rem--;
            const h = String(Math.floor(rem/3600)).padStart(2,"0");
            const m = String(Math.floor((rem%3600)/60)).padStart(2,"0");
            const s = String(rem%60).padStart(2,"0");
            document.getElementById("mTimer").textContent = (rem >= 3600 ? h+":" : "") + m + ":" + s;
            document.getElementById("mTfill").style.width = Math.max(0, Math.round(rem * 100 / full)) + "%";
          }}, 1000);
          goSlot(0);
        }})();
        </script>"""
    )
    return main.page(req, f"Reading Practice Test #{sid}", body)


@app.post("/reading/mock/{sid}/submit")
async def mock_submit(req: Request, sid: int):
    row, cfg = _get_session(req, sid)
    if req.session.get("role") == "admin":
        raise HTTPException(403, "Admin không nộp bài thi thử")
    if row["submitted_at"]:
        return go(f"/reading/mock/{sid}/result")
    form = await req.form()

    total_score, total_max = 0, 0
    saved = {}
    for key in ("q1", "q2", "q3", "q4", "q5"):
        item = cfg.get(key)
        if not item:
            continue
        if item["kind"] == "exam" and item["part"] == 1:
            er = q("SELECT data FROM exams WHERE id=?", item["id"])
            if not er:
                continue
            data = main.reading_ai.normalize_data(1, json.loads(er[0]["data"]))
            picks = [int(form.get(f"q1_{i}") or -1) for i in range(5)]
            sc = sum(1 for i, it in enumerate(data["questions"]) if picks[i] == it["answer"])
            total_score += sc
            total_max += 5
            saved[key] = {"score": sc, "total": 5, "picks": picks}
        elif item["kind"] == "lesson":
            lr = q("SELECT sentences FROM lessons WHERE id=?", item["id"])
            if not lr:
                continue
            s = json.loads(lr[0]["sentences"])
            raw_ord = str(form.get(f"{key}_order") or "")
            try:
                ids = [int(x) for x in raw_ord.split(",") if x.strip()]
                if sorted(ids) != list(range(1, len(s))):
                    ids = item.get("order") or list(range(1, len(s)))
            except ValueError:
                ids = item.get("order") or list(range(1, len(s)))
            sc = sum(1 for pos, k in enumerate(ids, 1) if s[k] == s[pos])
            total_score += sc
            total_max += max(0, len(s) - 1)
            saved[key] = {"score": sc, "total": max(0, len(s) - 1), "order": ids}
        elif item["kind"] == "exam" and item["part"] == 3:
            er = q("SELECT data FROM exams WHERE id=?", item["id"])
            if not er:
                continue
            data = main.reading_ai.normalize_data(3, json.loads(er[0]["data"]))
            picks = [int(form.get(f"q4_{i}") or -1) for i in range(7)]
            sc = sum(1 for i, it in enumerate(data["questions"]) if picks[i] == it["answer"])
            total_score += sc
            total_max += 7
            saved[key] = {"score": sc, "total": 7, "picks": picks}
        elif item["kind"] == "exam" and item["part"] == 4:
            er = q("SELECT data FROM exams WHERE id=?", item["id"])
            if not er:
                continue
            data = main.reading_ai.normalize_data(4, json.loads(er[0]["data"]))
            if data.get("mode") == "titles":
                raw_ord = str(form.get("q5_order") or "")
                try:
                    ids = [int(x) for x in raw_ord.split(",") if x.strip()]
                    assert sorted(ids) == list(range(7))
                except (ValueError, AssertionError):
                    ids = list(range(7))
                sc = sum(1 for pos, k in enumerate(ids) if k == pos)
                total_score += sc
                total_max += 7
                saved[key] = {"score": sc, "total": 7, "order": ids, "mode": "titles"}
            else:
                picks = [int(form.get(f"q5_{i}") or -1) for i in range(7)]
                sc = sum(1 for i, ans in enumerate(data["answers"]) if picks[i] == ans)
                total_score += sc
                total_max += 7
                saved[key] = {"score": sc, "total": 7, "picks": picks}

    q(
        "UPDATE mock_sessions SET submitted_at=?, score=?, total=?, answers=? WHERE id=?",
        int(time.time()), total_score, total_max, json.dumps(saved), sid,
    )
    return go(f"/reading/mock/{sid}/result")


@app.get("/reading/mock/{sid}/result")
def mock_result(req: Request, sid: int):
    row, cfg = _get_session(req, sid)
    if not row["submitted_at"]:
        return go(f"/reading/mock/{sid}")
    saved = json.loads(row["answers"] or "{}")
    blocks = ""
    labels = {
        "q1": "Question 1 (Part 1 • Điền từ)",
        "q2": "Question 2 (Part 2 • Sắp xếp câu)",
        "q3": "Question 3 (Part 2 • Sắp xếp câu)",
        "q4": "Question 4 (Part 3 • Ghép ý kiến)",
        "q5": "Question 5 (Part 4 • Ghép tiêu đề)",
    }
    for key in ("q1", "q2", "q3", "q4", "q5"):
        item = cfg.get(key)
        res = saved.get(key)
        if not item or not res:
            continue
        detail = ""
        if item["kind"] == "exam" and item["part"] == 1:
            data = main.reading_ai.normalize_data(1, json.loads(q("SELECT data FROM exams WHERE id=?", item["id"])[0]["data"]))
            for i, it in enumerate(data["questions"]):
                p = res["picks"][i]
                ok = p == it["answer"]
                y = it["options"][p] if 0 <= p < 3 else "Chưa chọn"
                r = it["options"][it["answer"]] if 0 <= it["answer"] < 3 else ""
                detail += f"<li class='{'ok' if ok else 'no'}'>Câu {i+1}: {escape(y)} | Đáp án: <strong>{escape(r)}</strong></li>"
        elif item["kind"] == "lesson":
            s = json.loads(q("SELECT sentences FROM lessons WHERE id=?", item["id"])[0]["sentences"])
            for pos, k in enumerate(res["order"], 1):
                ok = s[k] == s[pos]
                detail += f"<li class='{'ok' if ok else 'no'}'>{escape(s[k])}</li>"
        elif item["kind"] == "exam" and item["part"] == 3:
            data = main.reading_ai.normalize_data(3, json.loads(q("SELECT data FROM exams WHERE id=?", item["id"])[0]["data"]))
            for i, it in enumerate(data["questions"]):
                p = res["picks"][i]
                ok = p == it["answer"]
                y = data["people"][p]["name"] if 0 <= p < 4 else "Chưa chọn"
                r = data["people"][it["answer"]]["name"] if 0 <= it["answer"] < 4 else ""
                detail += f"<li class='{'ok' if ok else 'no'}'>{escape(it['prompt'])} — Bạn chọn: {escape(y)} | Đáp án: <strong>{escape(r)}</strong></li>"
        elif item["kind"] == "exam" and item["part"] == 4:
            data = main.reading_ai.normalize_data(4, json.loads(q("SELECT data FROM exams WHERE id=?", item["id"])[0]["data"]))
            if res.get("mode") == "titles":
                hs = data["headings"][:7]
                for pos, k in enumerate(res["order"]):
                    ok = k == pos
                    detail += f"<li class='{'ok' if ok else 'no'}'>Vị trí {pos+1}: {escape(hs[k])} | Đáp án: <strong>{escape(hs[pos])}</strong></li>"
            else:
                for i, ans in enumerate(data["answers"]):
                    p = res["picks"][i]
                    ok = p == ans
                    y = f"{chr(65+p)}. {data['headings'][p]}" if 0 <= p < 8 else "Chưa chọn"
                    r = f"{chr(65+ans)}. {data['headings'][ans]}" if 0 <= ans < 8 else ""
                    detail += f"<li class='{'ok' if ok else 'no'}'>Đoạn {i+1}: {escape(y)} | Đáp án: <strong>{escape(r)}</strong></li>"
        blocks += (
            f"<details class='part-box' open><summary>"
            f"<span>{labels[key]}</span><span class='skill-pill sk-reading'>{res['score']}/{res['total']}</span></summary>"
            f"<ul>{detail}</ul></details>"
        )

    body = (
        f"<div class='mock-hero'><h2 style='margin:0'>Tổng điểm: {row['score']}/{row['total']}</h2>"
        "<p style='margin:.6rem 0 0'><a href='/reading/mock'><button type='button' class='mock-start'>Làm đề mới</button></a> "
        "<a href='/' style='margin-left:.6rem'>Về trang chủ</a></p></div>"
        f"{blocks}"
    )
    return main.page(req, f"Kết quả Reading Mock #{sid}", body)
