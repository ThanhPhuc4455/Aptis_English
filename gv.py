import os, json
from html import escape
from fastapi import Request, HTTPException
import main
from main import app, q, go

GV_SKILL = "Grammar & Vocabulary"
GV_DURATION_SEC = 25 * 60
_DATA_PATH = os.path.join(os.path.dirname(__file__), "gv_data.json")

_GV_RULES = []

def _load_and_seed():
    global _GV_RULES
    if not os.path.isfile(_DATA_PATH):
        return
    with open(_DATA_PATH, "r", encoding="utf-8") as f:
        bundle = json.load(f)
    _GV_RULES = bundle.get("rules") or []
    existing = {r["topic"] for r in q("SELECT topic FROM exams WHERE skill=?", GV_SKILL)}
    for ex in bundle.get("exams") or []:
        topic = ex["topic"]
        if topic in existing:
            continue
        payload = json.dumps({"grammar": ex["grammar"], "vocab": ex.get("vocab") or []}, ensure_ascii=False)
        q(
            "INSERT INTO exams(skill,part,topic,data,warnings,approved) VALUES(?,1,?,?,'[]',1)",
            GV_SKILL, topic, payload,
        )

try:
    _load_and_seed()
except Exception:
    pass


GV_INS = {
    "y": "Select a word from the list that has the most similar meaning to the word on the left.",
    "c": "Select the word from the list that is most often used with the word on the left.",
    "s": "Complete each sentence using a word from the drop-down list.",
    "d": "Complete each definition using a word from the drop-down list.",
}

GV_CSS = """
.gv-tb{display:grid;grid-template-columns:1.6fr 1fr;border:1px solid var(--border);border-radius:10px;overflow:hidden;background:#fff;margin:.5rem 0}
.gv-tb>div{padding:.75rem}.gv-tb>div:first-child{border-right:1px solid var(--border)}
@media(max-width:640px){.gv-tb{grid-template-columns:1fr}.gv-tb>div:first-child{border-right:0;border-bottom:1px solid var(--border)}}
.gv-th{font-weight:700;font-size:.86rem;color:var(--muted);border-bottom:1px solid var(--border);margin:-.75rem -.75rem .55rem;padding:.5rem .75rem;background:#f8fafc}
.gv-row{padding:.45rem 0;border-bottom:1px dashed var(--border)}.gv-row:last-child{border-bottom:0}
.gv-bank{display:flex;flex-wrap:wrap;gap:.35rem;align-content:flex-start}
.gv-bank .gv-th{flex:none;width:calc(100% + 1.5rem)}
.gv-chip{padding:.18rem .55rem;border:1px solid var(--border);border-radius:999px;background:#f8fafc;font-size:.84rem}
.gv-sel{display:inline-block;padding:.28rem .45rem;margin:0 .15rem;border:1px solid #cbd5e1;border-radius:6px;background:#fff;font-size:.92rem;min-width:105px}
.gv-vi{margin-top:.35rem;padding:.45rem .7rem;border-left:3px solid var(--gv);background:#fff1f2;border-radius:6px;font-size:.9rem;color:#334155}
.gv-vi.hidden{display:none}
.gv-rule{background:#fff;border:1px solid var(--border);border-radius:10px;padding:.65rem .9rem;margin:.4rem 0;display:flex;gap:.5rem;flex-wrap:wrap;align-items:baseline}
.gv-rule code{background:var(--gv-bg);color:var(--gv);padding:.15rem .45rem;border-radius:6px;font-weight:700}
"""

_prev_page_gv = main.page
def _gv_page(req, title, body):
    res = _prev_page_gv(req, title, body)
    html = res.body.decode().replace("</style>", GV_CSS + "</style>", 1)
    return type(res)(html)
main.page = _gv_page


def _get_gv(req, eid):
    r = q("SELECT * FROM exams WHERE id=? AND skill=?", eid, GV_SKILL)
    if not r or not (r[0]["approved"] or req.session.get("role") == "admin"):
        raise HTTPException(404)
    return r[0], json.loads(r[0]["data"])


@app.get("/gv")
def gv_hub(req: Request):
    u = req.session.get("user")
    if not u:
        return go("/login")
    is_admin = req.session.get("role") == "admin"
    rows = q(
        "SELECT e.id, e.topic, e.data, "
        "(SELECT CAST(score AS TEXT)||'/'||CAST(total AS TEXT) FROM exam_results WHERE user=? AND exam_id=e.id ORDER BY score DESC LIMIT 1) best "
        "FROM exams e WHERE e.skill=? AND e.approved=1 ORDER BY e.id",
        u, GV_SKILL,
    )
    tiles = ""
    full_cnt = 0
    for r in rows:
        d = json.loads(r["data"])
        has_v = bool(d.get("vocab"))
        if has_v:
            full_cnt += 1
        tag = "50 câu (Ngữ pháp + Từ vựng)" if has_v else "25 câu Ngữ pháp"
        badge = f"Điểm: {r['best']}" if (r["best"] and not is_admin) else ("25p" if not has_v else "50 câu")
        acts = (
            f"<a class='tile-act' href='/gv/{r['id']}'>Xem cấu trúc →</a>"
            if is_admin else
            f"<a class='tile-act alt' href='/gv/{r['id']}/study'>Học</a>"
            f"<a class='tile-act' style='background:var(--gv)' href='/gv/{r['id']}'>Làm bài</a>"
        )
        tiles += (
            f"<div class='lesson-tile'>"
            f"<div><span class='skill-pill sk-gv' style='font-size:.72rem;padding:.08rem .5rem'>G&amp;V</span> "
            f"<span class='title'>{escape(r['topic'])}</span>"
            f"<div style='color:var(--muted);font-size:.82rem;margin-top:.2rem'>{tag}</div></div>"
            f"<div class='meta'><span>{badge}</span><div class='tile-acts'>{acts}</div></div></div>"
        )

    rules_html = "".join(
        f"<div class='gv-rule'><code>{escape(a)}</code><span>— {escape(b)}</span></div>"
        for a, b in _GV_RULES
    )
    hero = (
        "<div class='hero-card' style='background:linear-gradient(135deg,#fff 0%,#fff1f2 100%)'>"
        "<div><span class='skill-pill sk-gv'>Grammar &amp; Vocabulary • 25 phút</span>"
        "<h2 style='margin:.35rem 0 .15rem'>Bộ 10 đề Ngữ pháp &amp; Từ vựng Aptis</h2>"
        f"<div style='color:var(--muted);font-size:.9rem'>{len(rows)} đề ({full_cnt} đề đầy đủ 50 câu có Từ vựng Q26–30, {len(rows)-full_cnt} đề 25 câu Ngữ pháp) • Có dịch tiếng Việt &amp; giải thích từng câu.</div></div>"
        "</div>"
    )
    body = (
        hero
        + f"<div class='part-box'><h2 style='margin-top:0'>Danh sách đề ({len(rows)} đề)</h2><div class='lesson-grid'>{tiles or '<p>Chưa có đề.</p>'}</div></div>"
        + f"<details class='part-box'><summary><span>🧩 Tóm tắt {len(_GV_RULES)} quy tắc Ngữ pháp trọng tâm</span><span class='badge'>Mở nhanh</span></summary><div style='margin-top:.75rem'>{rules_html}</div></details>"
    )
    return main.page(req, "Grammar & Vocabulary", body)


@app.get("/gv/{eid}/study")
def gv_study(req: Request, eid: int):
    if not req.session.get("user"):
        return go("/login")
    row, data = _get_gv(req, eid)
    html = (
        f"<div style='display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap;margin-bottom:.75rem'>"
        f"<span class='skill-pill sk-gv'>Chế độ Học • Không bấm giờ</span>"
        "<div style='display:flex;gap:.4rem'>"
        "<button type='button' class='btn-sm btn-outline' onclick=\"document.querySelectorAll('.gv-vi').forEach(x=>x.classList.add('hidden'))\">Ẩn tất cả đáp án</button>"
        "<button type='button' class='btn-sm btn-outline' onclick=\"document.querySelectorAll('.gv-vi').forEach(x=>x.classList.remove('hidden'))\">Hiện tất cả</button>"
        "</div></div>"
        "<h2>Phần 1: 25 câu Ngữ pháp</h2>"
    )
    for idx, qitem in enumerate(data.get("grammar") or [], 1):
        ans_i = qitem["answer"]
        ans_txt = qitem["options"][ans_i] if 0 <= ans_i < len(qitem["options"]) else ""
        opts_str = " · ".join(escape(o) for o in qitem["options"])
        html += (
            f"<div class='card'><strong>Câu {idx}:</strong> {escape(qitem['prompt'])}"
            f"<div style='color:var(--muted);font-size:.88rem;margin-top:.2rem'>{opts_str}</div>"
            f"<div class='gv-vi'><strong>Đáp án: {escape(ans_txt)}</strong><br>{escape(qitem.get('vi',''))} — <em>{escape(qitem.get('explain',''))}</em></div>"
            "<button type='button' class='btn-sm btn-outline' style='margin-top:.35rem' onclick='this.previousElementSibling.classList.toggle(\"hidden\")'>Ẩn / Hiện đáp án &amp; giải thích</button></div>"
        )
    vocab = data.get("vocab") or []
    if vocab:
        html += "<h2>Phần 2: Từ vựng (Câu 26–30)</h2>"
        for g in vocab:
            rows_h = "".join(
                f"<div class='gv-row'>{escape(r['q'])}<div class='gv-vi'><strong>{escape(r['a'])}</strong> — {escape(r.get('v',''))}</div></div>"
                for r in g["rows"]
            )
            html += f"<div class='card'><strong>{escape(g['title'])}</strong><div style='margin-top:.4rem'>{rows_h}</div></div>"
    html += (
        "<div style='display:flex;gap:.5rem;flex-wrap:wrap;margin-top:1rem'>"
        f"<a href='/gv/{eid}'><button type='button' style='background:var(--gv)'>Làm bài kiểm tra →</button></a>"
        "<a href='/gv'><button type='button' class='btn-outline'>← Về danh sách G&amp;V</button></a></div>"
    )
    return main.page(req, f"Học: {row['topic']}", html)


@app.get("/gv/{eid}")
def gv_do(req: Request, eid: int):
    if not req.session.get("user"):
        return go("/login")
    is_admin = req.session.get("role") == "admin"
    row, data = _get_gv(req, eid)
    grammar = data.get("grammar") or []
    vocab = data.get("vocab") or []
    total_q = len(grammar) + sum(len(g["rows"]) for g in vocab)

    banner = f"<p class='warn'>Chế độ xem cấu trúc đề (Admin) — không nộp bài hay lưu điểm.</p>" if is_admin else ""
    bar = ""
    if not is_admin:
        dots = "".join(f"<button type='button' class='qdot' data-gdot='{idx}' onclick='jumpG({idx})'>{idx+1}</button>" for idx in range(len(grammar)))
        bar = (
            "<div class='aptis-bar'>"
            "<div style='display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap'>"
            f"<span class='skill-pill sk-gv'>G&amp;V • {total_q} câu</span>"
            f"<span id='gvProg' style='font-weight:700;font-size:.9rem'>Ngữ pháp: 0/{len(grammar)}</span>"
            "<span id='gvTimer' style='font-family:monospace;font-weight:700;background:#f1f5f9;padding:.25rem .6rem;border-radius:6px'>25:00</span>"
            "</div>"
            "<div class='prog-wrap'><div class='prog-fill' id='gvFill'></div></div>"
            f"<div class='qnav'>{dots}</div></div>"
        )

    body = f"{banner}{bar}<form method='post' id='gvForm'><h2>Phần 1: Ngữ pháp (25 câu)</h2>"
    for idx, qitem in enumerate(grammar):
        opts = "".join(
            f"<label class='opt'><input type='radio' name='g{idx}' value='{j}' {'disabled' if is_admin else 'required'}> <span>{chr(65+j)}. {escape(o)}</span></label>"
            for j, o in enumerate(qitem["options"])
        )
        body += f"<div class='card' data-gcard='{idx}'><strong>Câu {idx+1}:</strong> {escape(qitem['prompt'])}{opts}</div>"

    if vocab:
        body += "<h2>Phần 2: Từ vựng (Câu 26–30)</h2>"
        for gi, g in enumerate(vocab):
            ins = GV_INS.get(g["type"], "")
            bank_html = "".join(f"<span class='gv-chip'>{escape(w)}</span>" for w in g["bank"])
            opts = "<option value=''>-- chọn --</option>" + "".join(f"<option value='{escape(w)}'>{escape(w)}</option>" for w in g["bank"])
            rows_html = ""
            for ri, r in enumerate(g["rows"]):
                sel = f"<select class='gv-sel' name='v{gi}_{ri}' {'disabled' if is_admin else 'required'}>{opts}</select>"
                prompt = escape(r["q"]).replace("___", sel, 1) if "___" in r["q"] else f"{escape(r['q'])} {sel}"
                rows_html += f"<div class='gv-row'>{prompt}</div>"
            body += (
                f"<div class='card'><strong>{escape(g['title'])}</strong>"
                f"<div style='color:var(--muted);font-size:.86rem;margin:.2rem 0'>{escape(ins)}</div>"
                f"<div class='gv-tb'><div><div class='gv-th'>{'Sentence' if g['type'] in ('s','d') else 'Given words'}</div>{rows_html}</div>"
                f"<div class='gv-bank'><div class='gv-th'>List of options</div>{bank_html}</div></div></div>"
            )

    if is_admin:
        body += "</form>"
    else:
        body += (
            "<div class='row' style='margin-top:1rem'>"
            "<button type='button' class='btn-purple' onclick='stepG(-1)'>← Previous</button>"
            "<button type='button' class='btn-purple' onclick='stepG(1)'>Next →</button>"
            "<button class='btn-finish'>Finish / Nộp bài</button></div></form>"
            f"""<script>
            (function(){{
              const total = {len(grammar)};
              let cur = 0;
              function refresh(){{
                let done = 0;
                for(let i=0;i<total;i++){{
                  const ok = [...document.querySelectorAll("input[name='g"+i+"']")].some(r=>r.checked);
                  if(ok) done++;
                  const d = document.querySelector("[data-gdot='"+i+"']");
                  if(d) d.classList.toggle("ans", ok);
                }}
                document.getElementById("gvProg").textContent = "Ngữ pháp: " + done + "/" + total;
                document.getElementById("gvFill").style.width = Math.round(done*100/Math.max(1,total)) + "%";
              }}
              window.jumpG = function(idx){{
                cur = Math.max(0, Math.min(total-1, idx));
                document.querySelectorAll("[data-gdot]").forEach((d,k)=>d.classList.toggle("cur", k===cur));
                const c = document.querySelector("[data-gcard='"+cur+"']");
                if(c) c.scrollIntoView({{behavior:"smooth", block:"center"}});
              }};
              window.stepG = function(delta){{ jumpG(cur + delta); }};
              document.getElementById("gvForm").addEventListener("change", refresh);
              let sec = {GV_DURATION_SEC};
              setInterval(()=>{{
                if(sec>0) sec--;
                const m = String(Math.floor(sec/60)).padStart(2,"0");
                const s = String(sec%60).padStart(2,"0");
                document.getElementById("gvTimer").textContent = m + ":" + s;
              }}, 1000);
              jumpG(0);
              refresh();
            }})();
            </script>"""
        )
    return main.page(req, row["topic"], body)


@app.post("/gv/{eid}")
async def gv_grade(req: Request, eid: int):
    u = req.session.get("user")
    if not u:
        return go("/login")
    if req.session.get("role") == "admin":
        raise HTTPException(403, "Admin chỉ xem cấu trúc đề, không nộp bài")
    row, data = _get_gv(req, eid)
    form = await req.form()

    g_score, g_total = 0, len(data.get("grammar") or [])
    g_html = ""
    picks = {"g": [], "v": []}
    for idx, qitem in enumerate(data.get("grammar") or []):
        ans = int(form.get(f"g{idx}") or -1)
        ok = ans == qitem["answer"]
        picks["g"].append(ans)
        if ok:
            g_score += 1
        y_txt = qitem["options"][ans] if 0 <= ans < len(qitem["options"]) else "Chưa chọn"
        r_txt = qitem["options"][qitem["answer"]]
        g_html += (
            f"<li class='{'ok' if ok else 'no'}'><strong>Câu {idx+1}:</strong> {escape(qitem['prompt'])}<br>"
            f"Bạn chọn: {escape(y_txt)} | Đáp án: <strong>{escape(r_txt)}</strong>"
            f"<div class='gv-vi'>{escape(qitem.get('vi',''))} — <em>{escape(qitem.get('explain',''))}</em></div></li>"
        )

    v_score, v_total = 0, 0
    v_html = ""
    for gi, g in enumerate(data.get("vocab") or []):
        row_items = ""
        g_picks = []
        for ri, r in enumerate(g["rows"]):
            val = str(form.get(f"v{gi}_{ri}") or "").strip()
            g_picks.append(val)
            ok = val.lower() == r["a"].lower()
            v_total += 1
            if ok:
                v_score += 1
            row_items += (
                f"<li class='{'ok' if ok else 'no'}'>{escape(r['q'])}<br>"
                f"Bạn chọn: {escape(val or 'Chưa chọn')} | Đáp án: <strong>{escape(r['a'])}</strong>"
                f"<div class='gv-vi'>{escape(r.get('v',''))}</div></li>"
            )
        picks["v"].append(g_picks)
        v_html += f"<h3>{escape(g['title'])}</h3><ul>{row_items}</ul>"

    score, total = g_score + v_score, g_total + v_total
    q(
        "INSERT INTO exam_results(user,exam_id,score,total,answers) VALUES(?,?,?,?,?)",
        u, eid, score, total, json.dumps(picks, ensure_ascii=False),
    )
    summary = (
        f"<div class='hero-card'><div><h2 style='margin:0'>Kết quả: {score}/{total}</h2>"
        f"<div style='color:var(--muted)'>Ngữ pháp: {g_score}/{g_total}"
        + (f" • Từ vựng: {v_score}/{v_total}" if v_total else "")
        + "</div></div>"
        f"<div class='hero-actions'><a href='/gv/{eid}'><button type='button' class='btn-purple'>Làm lại</button></a>"
        "<a href='/gv'><button type='button' class='btn-outline'>Về danh sách G&amp;V</button></a></div></div>"
    )
    return main.page(req, row["topic"], summary + f"<h2>Ngữ pháp</h2><ul>{g_html}</ul>" + (f"<h2>Từ vựng</h2>{v_html}" if v_html else ""))
