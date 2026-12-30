import os, re, json, base64, secrets, sqlite3, mimetypes, urllib.request, urllib.parse, urllib.error
from html import escape
from typing import List
from fastapi import Request, Form, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
import main
from main import app, q, go, need_admin

q("""CREATE TABLE IF NOT EXISTS exams(
    id INTEGER PRIMARY KEY,
    skill TEXT NOT NULL,
    part INTEGER NOT NULL,
    topic TEXT NOT NULL,
    data TEXT NOT NULL,
    images TEXT DEFAULT '[]',
    warnings TEXT DEFAULT '[]',
    approved INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now','localtime'))
)""")
q("""CREATE TABLE IF NOT EXISTS exam_results(
    id INTEGER PRIMARY KEY,
    user TEXT NOT NULL,
    exam_id INTEGER NOT NULL,
    score INTEGER NOT NULL,
    total INTEGER NOT NULL,
    answers TEXT DEFAULT '{}',
    at TEXT DEFAULT (datetime('now','localtime'))
)""")

EXTRA_CSS = """
body{max-width:64rem}
select,input,textarea,button{font-size:16px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:1rem;align-items:start}
@media(max-width:768px){.grid2{grid-template-columns:1fr}}
.card{background:#fff;border:1px solid #c3d2e0;border-radius:8px;padding:.9rem;margin:.6rem 0}
.warn{background:#fff7ed;border:1px solid #fdba74;border-left:6px solid #ea580c;border-radius:6px;padding:.75rem;margin:.6rem 0}
.opt{display:flex;gap:.5rem;align-items:center;background:#fff;border:1px solid #c3d2e0;border-radius:6px;padding:.65rem;margin:.35rem 0;cursor:pointer}
.opt input{width:auto;margin:0}
.row{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center;margin:.4rem 0}
.row>*{flex:1;min-width:120px}
.imgbox img{max-width:100%;border:1px solid #c3d2e0;border-radius:6px;margin-bottom:.6rem;display:block}
.sticky{position:sticky;top:.5rem;max-height:88vh;overflow:auto}
@media(max-width:768px){.sticky{position:static;max-height:none}}
.badge{display:inline-block;padding:.15rem .5rem;border-radius:999px;font-size:.85rem;background:#e0ecfa;color:#0b5cad}
"""

_prev_page = main.page
def _page(req, title, body):
    res = _prev_page(req, title, body)
    html = res.body.decode().replace("</style>", EXTRA_CSS + "</style>", 1)
    return type(res)(html)
main.page = _page

READING_PART_NAMES = {
    1: "Part 1: Điền từ (5 câu)",
    2: "Part 2: Sắp xếp câu",
    3: "Part 3: Ghép ý kiến 4 người (7 câu)",
    4: "Part 4: Ghép tiêu đề 7 đoạn (8 tiêu đề)",
}

AI_PROMPT = """Bạn là trợ lý số hóa đề thi Aptis ESOL General từ các ảnh chụp màn hình (có thể là nhiều ảnh liên tiếp của 1 đề, ví dụ chụp từ Zalo).
Hãy đọc TẤT CẢ các ảnh theo đúng thứ tự từ trên xuống dưới, bỏ qua chữ thừa của giao diện chat (Hôm nay, HD, nút like, giờ...) và nối các câu/đoạn bị cắt ngang giữa 2 ảnh.
TUYỆT ĐỐI KHÔNG TỰ BỊA nội dung, câu hỏi hay đáp án bị thiếu/bị cắt mất: chỗ nào thiếu hoặc không đọc được hãy để chuỗi rỗng "" hoặc "[THIẾU]" và ghi rõ vào mảng "warnings".

Xác định đúng part của Reading theo format Aptis:
- part 1: 5 câu điền từ vào chỗ trống, mỗi câu 3 lựa chọn.
- part 2: có "Topic:", 1 câu mở đầu + 5 câu đánh số để sắp xếp thứ tự.
- part 3: 4 đoạn văn ngắn của 4 người (tên hoặc Person A-D) + 7 câu hỏi ghép với đúng người.
- part 4: 7 đoạn văn + 8 tiêu đề (thừa 1), ghép tiêu đề với từng đoạn.

Trả về DUY NHẤT JSON hợp lệ theo schema:
{
  "skill": "Reading",
  "part": 1 | 2 | 3 | 4,
  "topic": "string",
  "warnings": ["string"],
  "data": {
    // Nếu part == 1:
    "questions": [{"prompt": "string", "options": ["a", "b", "c"], "answer": 0}]
    // Nếu part == 2:
    "sentences": ["opening sentence", "1", "2", "3", "4", "5"]
    // Nếu part == 3:
    "people": [{"name": "string", "text": "string"}],
    "questions": [{"prompt": "string", "answer": 0}]
    // Nếu part == 4:
    "paragraphs": ["string"],
    "headings": ["string"],
    "answers": [0]
  }
}
Nếu chưa rõ đáp án trong ảnh, đặt answer là -1 (hoặc mảng rỗng) và ghi vào warnings."""

def insert_id(sql, *args):
    return main.insert_id(sql, *args)

def analyze_images_with_gemini(image_paths):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, ["Chưa cấu hình GEMINI_API_KEY trong .env — hãy nhập tay dựa vào ảnh gốc bên trái."]
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    parts = [{"text": AI_PROMPT}]
    for p in image_paths:
        mime, _ = mimetypes.guess_type(p)
        with open(p, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        parts.append({"inline_data": {"mime_type": mime or "image/jpeg", "data": b64}})
    payload = json.dumps({
        "contents": [{"parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
    }).encode("utf-8")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        text = raw["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text), []
    except urllib.error.HTTPError as e:
        return None, [f"Lỗi gọi Gemini API ({e.code}): hãy kiểm tra GEMINI_API_KEY hoặc nhập tay từ ảnh gốc."]
    except Exception as e:
        return None, [f"Không đọc được bằng AI ({e}) — hãy nhập tay dựa vào ảnh gốc."]

def _match_person_idx(name_str, people):
    clean = re.sub(r"[\s(]*\d+\)?\s*$", "", name_str or "").strip().lower()
    clean = re.sub(r"[:.\-→=>●•]+$", "", clean).strip()
    for idx, p in enumerate(people):
        pname = p["name"].strip().lower()
        if clean == pname or clean.startswith(pname) or pname.startswith(clean):
            return idx
    return -1

def _parse_part3_qa(qa_lines, people):
    names_alt = "|".join(re.escape(p["name"]) for p in people)
    person_only_re = re.compile(rf"^[●•\-\*\s]*({names_alt})\s*(?:\(?\d+\)?)?\s*$", re.I)
    arrow_re = re.compile(rf"^(.*?)\s*(?:→|=>|->)\s*({names_alt})\s*(?:\(?\d+\)?)?\s*$", re.I)
    table_end_re = re.compile(rf"^(.*?[?.)])\s+({names_alt})\s*(?:\(?\d+\)?)?\s*$", re.I)

    lines = []
    for l in qa_lines:
        if re.match(rf"^(?:→|=>|->)\s*(?:{names_alt})\s*(?:\(?\d+\)?)?\s*$", l, re.I) and lines and not person_only_re.match(lines[-1]):
            lines[-1] += " " + l
        else:
            lines.append(l)

    questions = []
    current_person = -1
    buf = []

    for l in lines:
        if re.match(r"^(?:No\.?\s*)?(?:Question|Answer)$", l, re.I) or re.match(r"^(?:No\.?\s+)?Question\s+Answer$", l, re.I):
            continue

        # Style 2: Question -> / => / -> Person
        m_arr = arrow_re.match(l)
        if m_arr and m_arr.group(1).strip():
            q_txt = re.sub(r"^(?:[●•\-\*]|\d+[.)])\s*", "", m_arr.group(1)).strip()
            ans = _match_person_idx(m_arr.group(2), people)
            if q_txt and ans >= 0:
                questions.append({"prompt": q_txt, "answer": ans})
            buf.clear()
            continue

        # Standalone person line (Style 3 group header OR Style 1 wrapped table answer)
        m_ponly = person_only_re.match(l)
        if m_ponly:
            ans = _match_person_idx(m_ponly.group(1), people)
            if buf:
                q_txt = re.sub(r"^(?:[●•\-\*]|\d+[.)])\s*", "", " ".join(buf)).strip()
                if q_txt and ans >= 0:
                    questions.append({"prompt": q_txt, "answer": ans})
                buf.clear()
            else:
                current_person = ans
            continue

        # Style 1 / Style 2-no-arrow: "Who ...? PERSON A2" or "1. Who ...? Ben"
        m_tbl = table_end_re.match(l)
        if m_tbl:
            head = re.sub(r"^(?:[●•\-\*]|\d+[.)])\s*", "", m_tbl.group(1)).strip()
            q_txt = " ".join(buf + ([head] if head else [])).strip()
            ans = _match_person_idx(m_tbl.group(2), people)
            if q_txt and ans >= 0:
                questions.append({"prompt": q_txt, "answer": ans})
                buf.clear()
                continue

        # Style 3: "-> who ..." or bullet or "Who ..." under current_person
        if current_person >= 0:
            is_new_q = bool(
                re.match(r"^(?:->|=>|→|[●•>\-\*]|\d+[.)])\s*", l)
                or re.match(r"^Who\b", l, re.I)
                or (questions and questions[-1]["answer"] != current_person)
                or (questions and questions[-1]["prompt"].endswith("?"))
            )
            clean_l = re.sub(r"^(?:->|=>|→|[●•>\-\*]|\d+[.)])\s*", "", l).strip()
            if clean_l:
                if is_new_q or not questions:
                    questions.append({"prompt": clean_l, "answer": current_person})
                else:
                    questions[-1]["prompt"] += " " + clean_l
            continue

        clean_l = re.sub(r"^\d+[.)]?\s+", "", l).strip()
        if clean_l:
            buf.append(clean_l)

    return questions

def parse_part3_text(text):
    """Tách nhiều đề Reading Part 3 (ĐỀ N, 4 người, câu hỏi & đáp án)."""
    text = re.sub(r"(?im)^Tổng hợp .*?\(Matching Opinions\).*$", "", text)
    text = re.sub(r"(?im)^Page\s+\d+\s+of\s+\d+\s*$", "", text)
    header_re = re.compile(r"(?im)^\s*ĐỀ\s+\d+\s*(?:[:.\-]\s*(.+?))?\s*$")
    matches = list(header_re.finditer(text))
    if not matches:
        return []
    out = []
    person_re = re.compile(r"^(?:(Person\s+[A-D])\b\s*[:.\-]?\s*(.*)|([A-Z][a-zA-Z]{1,15})\s*:\s*(.*)|(Anna|Ben|Chloe|David)\b\s*[:.\-]?\s*(.*))$", re.I)

    for idx, m in enumerate(matches):
        topic = (m.group(1) or "").strip()
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        block = text[start:end]

        raw_lines = [l.strip() for l in block.splitlines() if l.strip() and not l.strip().startswith("---")]
        # Extract topic if not on "ĐỀ N" line
        body_start = 0
        for li, l in enumerate(raw_lines[:4]):
            tm = re.match(r"(?i)^topic\s*:\s*(.+)$", l)
            if tm:
                topic = tm.group(1).strip().rstrip(".")
                body_start = li + 1
                break
            am = re.search(r"(?i)\babout\s+(.+?)\.\s*Read\b", l)
            if am and not topic:
                topic = am.group(1).strip()
        if not topic and raw_lines:
            topic = raw_lines[0].strip().rstrip(".")
            body_start = 1

        people = []
        qa_lines = []
        in_qa = False
        pre_qa = []
        # Detect if Q&A appears BEFORE the 4 passages (e.g. "Questions & Answers:" or Q&A lines before 4 long texts)
        for idx_l, l in enumerate(raw_lines[body_start:]):
            if re.match(r"(?i)^\*?\s*(?:Đoạn văn của 4 người|Four people express|answer the questions)\b", l):
                continue
            if re.match(r"(?i)^Questions\s*&\s*Answers\s*:?$", l):
                in_qa = True
                continue
            if not in_qa and len(people) == 4:
                names_alt = "|".join(re.escape(p["name"]) for p in people)
                if (
                    re.match(r"(?i)^(?:No\.?\s+)?Question(?:\s+Answer)?$", l)
                    or re.match(rf"(?i)^[●•\-\*\s]*(?:{names_alt})\s*$", l)
                    or re.match(r"^(?:[●•\-\*]|\d+[.)])\s*Who\b", l, re.I)
                    or re.search(r"(?:→|=>|->)", l)
                    or re.match(rf"^Who\b.*\b(?:{names_alt})\s*\d*\s*$", l, re.I)
                ):
                    in_qa = True
            if in_qa:
                # If Q&A was at the top and we now hit a long passage starting with a person name, switch back to passages
                pm_top = person_re.match(l)
                if pm_top and len(people) < 4:
                    rest_txt = (pm_top.group(2) or pm_top.group(4) or pm_top.group(6) or "").strip()
                    nxt = raw_lines[body_start + idx_l + 1] if (body_start + idx_l + 1) < len(raw_lines) else ""
                    is_passage = len(rest_txt) > 40 or (nxt and not re.match(r"^(?:->|=>|→|[●•>\-\*]|\d+[.)]|Who\b)", nxt, re.I) and len(nxt) > 40)
                    if is_passage:
                        in_qa = False
                        pre_qa.extend(qa_lines)
                        qa_lines = []
                if in_qa:
                    qa_lines.append(l)
                    continue

            # If before any person, check if this line looks like a top Q&A line
            if len(people) == 0 and (
                re.match(r"(?i)^(?:No\.?\s+)?Question(?:\s+Answer)?$", l)
                or re.search(r"(?:→|=>|->)", l)
                or re.match(r"^(?:[●•\-\*]|\d+[.)])?\s*Who\b", l, re.I)
            ):
                in_qa = True
                qa_lines.append(l)
                continue

            pm = person_re.match(l)
            if pm and len(people) < 4 and not re.match(r"(?i)^topic\s*:", l):
                name = (pm.group(1) or pm.group(3) or pm.group(5)).strip()
                rest = (pm.group(2) or pm.group(4) or pm.group(6) or "").strip()
                nxt = raw_lines[body_start + idx_l + 1] if (body_start + idx_l + 1) < len(raw_lines) else ""
                # If Q&A group header at top (followed by Who/->), send to pre_qa instead of people
                if len(people) == 0 and not rest and nxt and re.match(r"^(?:->|=>|→|[●•>\-\*]|\d+[.)]|Who\b)", nxt, re.I):
                    in_qa = True
                    qa_lines.append(l)
                    continue
                people.append({"name": name, "text": rest})
            elif people:
                people[-1]["text"] = (people[-1]["text"] + " " + l).strip()

        if pre_qa and not qa_lines:
            qa_lines = pre_qa
        elif pre_qa:
            qa_lines = pre_qa + qa_lines

        if len(people) != 4:
            continue
        for p in people:
            p["text"] = re.sub(r"\s*\(\d+\)", "", p["text"]).strip()

        questions = _parse_part3_qa(qa_lines, people)
        warns = []
        if len(questions) != 7:
            warns.append(f"Tách được {len(questions)}/7 câu hỏi, cần kiểm tra lại trước khi duyệt.")
        out.append((topic or f"Đề {idx+1}", {"people": people, "questions": questions}, warns))
    return out

def _gemini_json_with_err(prompt_text):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, "Chưa cấu hình GEMINI_API_KEY."
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }).encode("utf-8")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        txt = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.I).strip()
        return json.loads(txt), ""
    except urllib.error.HTTPError as e:
        return None, f"Gemini API lỗi HTTP {e.code} (model={model})."
    except Exception as e:
        return None, f"Lỗi gọi Gemini ({model}): {e}"

def _gemini_json(prompt_text):
    res, _ = _gemini_json_with_err(prompt_text)
    return res

def _generate_part1_distractors(ai_items):
    """Gọi Gemini tạo đúng 2 từ gây nhiễu cùng từ loại/chủ đề cho mỗi câu Part 1."""
    if not ai_items:
        return {}, ""
    ai_prompt = (
        "Bạn là giáo viên ra đề Aptis ESOL General Reading Part 1.\n"
        "Với mỗi câu tiếng Anh có chỗ trống ___ và đáp án đúng `answer`, hãy tạo ĐÚNG 2 từ gây nhiễu `wrong` "
        "(CÙNG TỪ LOẠI và chủ đề liên quan nhưng SAI ngữ nghĩa hoặc ngữ pháp trong câu đó, mô phỏng đề thi thật).\n"
        "KHÔNG sửa `answer` và KHÔNG đổi câu. Trả về JSON duy nhất:\n"
        "{\"items\": [{\"id\": \"0\", \"wrong\": [\"word1\", \"word2\"]}]}\n\n"
        + json.dumps(ai_items, ensure_ascii=False)
    )
    ai_res, err = _gemini_json_with_err(ai_prompt)
    if err:
        return {}, err
    distractors = {}
    if isinstance(ai_res, dict) and isinstance(ai_res.get("items"), list):
        for it in ai_res["items"]:
            iid = str(it.get("id") or "")
            wr = [str(w).strip() for w in (it.get("wrong") or []) if str(w).strip()]
            if iid and len(wr) >= 2:
                distractors[iid] = wr[:2]
    return distractors, ("" if distractors else "Gemini không trả về danh sách đáp án sai đúng định dạng.")

def _extract_part1_paren_gaps(block_text):
    """Tìm các từ trong ngoặc (...) và trả về danh sách (prompt_with_blank, answer_word)."""
    lines = [re.sub(r"\s+", " ", l).strip() for l in block_text.splitlines() if l.strip()]
    units = []
    for l in lines:
        for s in re.split(r"(?<=[.!?])\s+", l):
            if s.strip():
                units.append(s.strip())
    gap_re = re.compile(r"\(([A-Za-z][A-Za-z\s'\-]{0,30})\)")
    gaps = []
    for u in units:
        ms = list(gap_re.finditer(u))
        for m in ms:
            ans = m.group(1).strip()
            # Replace target gap with ___, unwrap any other (word) in the same sentence
            before = gap_re.sub(r"\1", u[:m.start()])
            after = gap_re.sub(r"\1", u[m.end():])
            prompt = f"{before}___{after}".strip()
            gaps.append((prompt, ans))
    return gaps

def parse_part1_text(text):
    """Tách đề Reading Part 1 (ĐỀ 1: ...): giữ nguyên đáp án trong ngoặc (...), chỉ dùng AI tạo 2 đáp án nhiễu."""
    import random
    de_re = re.compile(r"ĐỀ\s*(\d+)\s*:\s*", re.I)
    matches = list(de_re.finditer(text))
    blocks = []
    if matches:
        for idx, m in enumerate(matches):
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            if body:
                blocks.append((f"Part 1 - Đề {m.group(1)}", body))
    else:
        single_gaps = _extract_part1_paren_gaps(text)
        if len(single_gaps) >= 3:
            first_line = next((l.strip().rstrip(",:.") for l in text.splitlines() if l.strip()), "Bài mới")
            topic = f"Part 1 - {first_line[:40]}"
            blocks.append((topic, text.strip()))
    if not blocks:
        return []

    parsed_blocks = [(t, b, _extract_part1_paren_gaps(b)) for t, b in blocks]
    has_any_paren = any(gaps for _, _, gaps in parsed_blocks)

    if has_any_paren:
        # Build one compact Gemini request to generate ONLY 2 distractors per exact (word) gap
        ai_items = []
        ref_map = []
        for bi, (t, _, gaps) in enumerate(parsed_blocks):
            for gi, (prompt, ans) in enumerate(gaps[:5]):
                item_id = f"{bi}_{gi}"
                ai_items.append({"id": item_id, "sentence": prompt, "answer": ans})
                ref_map.append((bi, gi, item_id))

        distractors, ai_err = _generate_part1_distractors(ai_items)

        out = []
        for bi, (t, b, gaps) in enumerate(parsed_blocks):
            warns = []
            if not gaps:
                sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", b)) if s.strip()][:5]
                qs = [{"prompt": s, "options": ["", "", ""], "answer": -1} for s in sents]
                while len(qs) < 5:
                    qs.append({"prompt": "", "options": ["", "", ""], "answer": -1})
                out.append((t, {"questions": qs}, ["Không tìm thấy từ trong ngoặc (...) — hãy nhập chỗ trống và lựa chọn."]))
                continue
            if len(gaps) > 5:
                warns.append(f"Đề có {len(gaps)} từ trong ngoặc, đã lấy 5 câu đầu theo chuẩn Part 1 (kiểm tra lại nếu câu đầu là ví dụ).")
            elif len(gaps) < 5:
                warns.append(f"Đề chỉ có {len(gaps)}/5 từ trong ngoặc — hãy bổ sung câu còn thiếu.")
            qs = []
            missing_ai = 0
            for gi, (prompt, ans) in enumerate(gaps[:5]):
                iid = f"{bi}_{gi}"
                wr = distractors.get(iid)
                if wr and all(w.lower() != ans.lower() for w in wr):
                    opts = [ans, wr[0], wr[1]]
                    random.shuffle(opts)
                    qs.append({"prompt": prompt, "options": opts, "answer": opts.index(ans)})
                else:
                    missing_ai += 1
                    qs.append({"prompt": prompt, "options": [ans, "", ""], "answer": 0})
            while len(qs) < 5:
                qs.append({"prompt": "", "options": ["", "", ""], "answer": -1})
            if missing_ai:
                extra_msg = f" ({ai_err})" if ai_err else ""
                warns.append(f"Có {missing_ai} câu chưa tạo được 2 đáp án sai bằng AI{extra_msg} — bấm nút '✨ Tự tạo 2 đáp án sai' hoặc tự nhập.")
            else:
                warns.append("Đã giữ đúng đáp án trong (...) và dùng AI thêm 2 đáp án sai — kiểm tra lại trước khi duyệt.")
            out.append((t, {"questions": qs}, warns))
        return out

    # Fallback when no (...) markers are found
    out = []
    for t, b, _ in parsed_blocks:
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", b)) if s.strip()][:5]
        qs = [{"prompt": s, "options": ["", "", ""], "answer": -1} for s in sents]
        while len(qs) < 5:
            qs.append({"prompt": "", "options": ["", "", ""], "answer": -1})
        out.append((t, {"questions": qs}, ["Không có từ trong ngoặc (...) — hãy tự điền chỗ trống ___ và 3 lựa chọn."]))
    return out

def parse_part4_titles_text(text):
    """Tách đề Reading Part 4 dạng học thuộc 7 tiêu đề (Topic: ... 1. ... 7., không có bài đọc)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u200b", "").replace("\xa0", " ")
    blocks = re.split(r"(?im)^\s*topic\s*(?:\([^)]*\))?\s*:\s*", text)
    if len(blocks) < 2:
        return []
    out = []
    num_re = re.compile(r"^([1-7])\s*[.)]\s*(.*)$")
    for block in blocks[1:]:
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if not lines:
            continue
        topic = lines[0].strip()
        headings = []
        has_zero = False
        for l in lines[1:]:
            if re.match(r"^(?:0|O)\s*[.)]\s*", l):
                has_zero = True
                break
            m = num_re.match(l)
            if m:
                headings.append(m.group(2).strip())
            elif headings:
                headings[-1] = (headings[-1] + " " + l).strip()
            else:
                # Non-numbered opening sentence -> likely Part 2, not title-only Part 4
                headings = []
                break
        headings = [h for h in headings if h]
        if has_zero or len(headings) != 7:
            return []
        avg_len = sum(len(h) for h in headings) / 7
        if avg_len > 85:
            return []
        data = {
            "mode": "titles",
            "paragraphs": [""] * 7,
            "headings": headings + [""],
            "answers": list(range(7)),
        }
        out.append((topic, data, []))
    return out

def default_data(part):
    if part == 1:
        return {"questions": [{"prompt": "", "options": ["", "", ""], "answer": -1} for _ in range(5)]}
    if part == 3:
        return {
            "people": [{"name": f"Person {chr(65+i)}", "text": ""} for i in range(4)],
            "questions": [{"prompt": "", "answer": -1} for _ in range(7)],
        }
    if part == 4:
        return {"paragraphs": ["" for _ in range(7)], "headings": ["" for _ in range(8)], "answers": [-1 for _ in range(7)]}
    return {"sentences": []}

def normalize_data(part, data):
    base = default_data(part)
    if not isinstance(data, dict):
        return base
    if part == 1:
        qs = data.get("questions") or []
        for idx in range(5):
            if idx < len(qs) and isinstance(qs[idx], dict):
                opts = (qs[idx].get("options") or [])[:3]
                opts += [""] * (3 - len(opts))
                ans = qs[idx].get("answer", -1)
                base["questions"][idx] = {
                    "prompt": str(qs[idx].get("prompt") or ""),
                    "options": [str(o or "") for o in opts],
                    "answer": ans if isinstance(ans, int) and 0 <= ans <= 2 else -1,
                }
    elif part == 3:
        ppl = data.get("people") or []
        for idx in range(4):
            if idx < len(ppl) and isinstance(ppl[idx], dict):
                base["people"][idx] = {
                    "name": str(ppl[idx].get("name") or f"Person {chr(65+idx)}"),
                    "text": str(ppl[idx].get("text") or ""),
                }
        qs = data.get("questions") or []
        for idx in range(7):
            if idx < len(qs) and isinstance(qs[idx], dict):
                ans = qs[idx].get("answer", -1)
                base["questions"][idx] = {
                    "prompt": str(qs[idx].get("prompt") or ""),
                    "answer": ans if isinstance(ans, int) and 0 <= ans <= 3 else -1,
                }
    elif part == 4:
        ps = data.get("paragraphs") or []
        hs = data.get("headings") or []
        ans = data.get("answers") or []
        if data.get("mode") == "titles":
            base["mode"] = "titles"
        for idx in range(7):
            if idx < len(ps):
                base["paragraphs"][idx] = str(ps[idx] or "")
            if idx < len(ans) and isinstance(ans[idx], int) and 0 <= ans[idx] <= 7:
                base["answers"][idx] = ans[idx]
        for idx in range(8):
            if idx < len(hs):
                base["headings"][idx] = str(hs[idx] or "")
        if base.get("mode") == "titles" and all(a == -1 for a in base["answers"]):
            base["answers"] = list(range(7))
    return base

def validate_for_approve(part, topic, data):
    if not topic.strip():
        return "Thiếu Topic."
    if part == 1:
        for i, item in enumerate(data["questions"], 1):
            if not item["prompt"].strip() or any(not o.strip() for o in item["options"]) or item["answer"] not in (0, 1, 2):
                return f"Câu {i} chưa đủ nội dung, 3 lựa chọn hoặc đáp án đúng."
    elif part == 3:
        for i, p in enumerate(data["people"], 1):
            if not p["name"].strip() or not p["text"].strip():
                return f"Đoạn của người {i} chưa đủ tên hoặc nội dung."
        for i, item in enumerate(data["questions"], 1):
            if not item["prompt"].strip() or item["answer"] not in (0, 1, 2, 3):
                return f"Câu hỏi {i} chưa đủ nội dung hoặc chưa chọn đáp án."
    elif part == 4:
        is_titles = data.get("mode") == "titles"
        if is_titles:
            for i in range(7):
                if not data["headings"][i].strip():
                    return f"Tiêu đề {i+1} đang trống."
            return ""
        for i, p in enumerate(data["paragraphs"], 1):
            if not p.strip():
                return f"Đoạn {i} đang trống."
        for i, h in enumerate(data["headings"], 1):
            if not h.strip():
                return f"Tiêu đề {i} đang trống."
        if any(a not in range(8) for a in data["answers"]) or len(set(data["answers"])) != 7:
            return "Cần chọn đủ 7 đáp án không trùng nhau cho 7 đoạn."
    else:
        return "Part không hợp lệ."
    return ""

def render_home_sections(user, is_admin=False, part2_html=""):
    p2_rows = q("SELECT l.id,l.topic,(SELECT CAST(score AS TEXT)||'/'||CAST(total AS TEXT) FROM results WHERE user=? AND lesson=l.id ORDER BY score DESC LIMIT 1) best FROM lessons l WHERE approved=1 ORDER BY id", user)
    tiles = ""
    counts = {1: 0, 2: len(p2_rows), 3: 0, 4: 0}
    for part in (1, 2, 3, 4):
        if part == 2:
            for r in p2_rows:
                badge = f"Điểm: {r['best']}" if (r["best"] and not is_admin) else "Part 2"
                actions = (
                    f"<a class='tile-act' href='/do/{r['id']}'>Xem cấu trúc →</a>"
                    if is_admin else
                    f"<a class='tile-act alt' href='/study/lesson/{r['id']}'>Học</a>"
                    f"<a class='tile-act' href='/do/{r['id']}'>Làm bài</a>"
                )
                tiles += (
                    f"<div class='lesson-tile' data-part='2' data-title='{escape(r['topic'].lower())}'>"
                    f"<div><span class='p-tag'>Part 2</span> <span class='title'>{escape(r['topic'])}</span></div>"
                    f"<div class='meta'><span>{badge}</span><div class='tile-acts'>{actions}</div></div></div>"
                )
            continue
        rows = q(
            "SELECT e.id, e.topic, (SELECT CAST(score AS TEXT)||'/'||CAST(total AS TEXT) FROM exam_results WHERE user=? AND exam_id=e.id ORDER BY score DESC LIMIT 1) best "
            "FROM exams e WHERE skill='Reading' AND part=? AND approved=1 ORDER BY e.id",
            user, part,
        )
        counts[part] = len(rows)
        for r in rows:
            badge = f"Điểm: {r['best']}" if (r["best"] and not is_admin) else f"Part {part}"
            actions = (
                f"<a class='tile-act' href='/exam/{r['id']}'>Xem cấu trúc →</a>"
                if is_admin else
                f"<a class='tile-act alt' href='/study/exam/{r['id']}'>Học</a>"
                f"<a class='tile-act' href='/exam/{r['id']}'>Làm bài</a>"
            )
            tiles += (
                f"<div class='lesson-tile' data-part='{part}' data-title='{escape(r['topic'].lower())}'>"
                f"<div><span class='p-tag'>Part {part}</span> <span class='title'>{escape(r['topic'])}</span></div>"
                f"<div class='meta'><span>{badge}</span><div class='tile-acts'>{actions}</div></div></div>"
            )

    total = sum(counts.values())
    skills = (
        "<div class='skill-grid'>"
        "<div class='skill-card active'><div class='skill-ico sk-reading'>📖</div><div><strong>Reading</strong><br><small style='color:var(--muted)'>35p • 4 Parts</small></div></div>"
        "<div class='skill-card'><div class='skill-ico sk-listening'>🎧</div><div><strong>Listening</strong><br><small style='color:var(--muted)'>40p • Sắp mở</small></div></div>"
        "<div class='skill-card'><div class='skill-ico sk-writing'>✏️</div><div><strong>Writing</strong><br><small style='color:var(--muted)'>50p • Sắp mở</small></div></div>"
        "<div class='skill-card'><div class='skill-ico sk-speaking'>🎙️</div><div><strong>Speaking</strong><br><small style='color:var(--muted)'>12p • Sắp mở</small></div></div>"
        "<a class='skill-card active' href='/gv' style='border-color:#fda4af'><div class='skill-ico sk-gv'>文A</div><div><strong style='color:var(--ink)'>Grammar &amp; Vocab</strong><br><small style='color:var(--muted)'>25p • 10 đề sẵn</small></div></a>"
        "</div>"
    )
    bar = (
        "<div class='filter-bar'>"
        f"<button type='button' class='chip active' data-hpart='all'>Tất cả ({total})</button>"
        f"<button type='button' class='chip' data-hpart='1'>Part 1 ({counts[1]})</button>"
        f"<button type='button' class='chip' data-hpart='2'>Part 2 ({counts[2]})</button>"
        f"<button type='button' class='chip' data-hpart='3'>Part 3 ({counts[3]})</button>"
        f"<button type='button' class='chip' data-hpart='4'>Part 4 ({counts[4]})</button>"
        "<input id='homeSearch' class='search-inp' placeholder='Tìm chủ đề...'>"
        "</div>"
    )
    empty = "<p id='homeEmpty' style='display:none;color:var(--muted)'>Không có bài phù hợp.</p>"
    js = """<script>
    (function(){
      let part = 'all';
      const qInp = document.getElementById('homeSearch');
      const cards = [...document.querySelectorAll('#homeGrid .lesson-tile')];
      const empty = document.getElementById('homeEmpty');
      function apply(){
        const kw = (qInp.value || '').trim().toLowerCase();
        let shown = 0;
        cards.forEach(c => {
          const ok = (part === 'all' || c.dataset.part === part) && (!kw || c.dataset.title.includes(kw));
          c.style.display = ok ? 'flex' : 'none';
          if(ok) shown++;
        });
        if(empty) empty.style.display = shown ? 'none' : 'block';
      }
      document.querySelectorAll('[data-hpart]').forEach(b => {
        b.onclick = () => {
          part = b.dataset.hpart;
          document.querySelectorAll('[data-hpart]').forEach(x => x.classList.toggle('active', x === b));
          apply();
        };
      });
      if(qInp) qInp.oninput = apply;
    })();
    </script>"""
    return f"{skills}<div class='part-box'><h2 style='margin-top:0'>Ngân hàng bài luyện Reading</h2>{bar}<div class='lesson-grid' id='homeGrid'>{tiles or '<p>Chưa có bài nào được duyệt.</p>'}</div>{empty}</div>{js}"

def render_admin_sections():
    rows = q("SELECT id, part, topic, approved, images FROM exams WHERE skill='Reading' ORDER BY approved, part, id DESC")
    items = ""
    for r in rows:
        imgs = json.loads(r["images"] or "[]")
        tag = f" • {len(imgs)} ảnh" if imgs else ""
        tog_val, tog_lbl, tog_bg = ("draft", "Lưu nháp", "#475569") if r["approved"] else ("approve", "Duyệt", "#16803c")
        items += (
            f"<li style='display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap'>"
            f"<div><span class='badge'>Part {r['part']}</span> "
            f"<a href='/admin/exam/{r['id']}'>{escape(r['topic'])}</a> "
            f"<small>({'đã duyệt' if r['approved'] else 'chờ duyệt'}{tag})</small></div>"
            f"<form method='post' action='/admin/exam/{r['id']}/quick' style='display:flex;gap:.35rem'>"
            f"<button name='action' value='{tog_val}' style='background:{tog_bg};padding:.35rem .65rem'>{tog_lbl}</button>"
            f"<button name='action' value='delete' style='background:#c0262d;padding:.35rem .65rem' onclick=\"return confirm('Xóa bài này?')\">Xóa</button>"
            f"</form></li>"
        )
    return f"<h2>Reading Part 1, 3, 4</h2><ul style='list-style:none;padding:0'>{items or '<li>Chưa có bài nào.</li>'}</ul>"

@app.get("/admin/import")
def import_page(req: Request, msg: str = ""):
    need_admin(req)
    has_key = bool(os.getenv("GEMINI_API_KEY", "").strip())
    note = (
        "<p class='badge'>AI Gemini đã sẵn sàng</p>"
        if has_key
        else "<p class='warn'>Chưa có <code>GEMINI_API_KEY</code> trong <code>.env</code>. Bạn vẫn có thể tải nhiều ảnh lên để xem đối chiếu bên trái và nhập tay bên phải.</p>"
    )
    body = f"""<p>{escape(msg)}</p>{note}
    <form method='post' enctype='multipart/form-data' class='card' id='importForm'>
      <p><label>Chọn Part (hoặc để AI tự nhận diện):</label><br>
      <select name='hint_part'>
        <option value='auto'>Tự nhận diện bằng AI</option>
        <option value='1'>Reading Part 1 (5 câu điền từ)</option>
        <option value='2'>Reading Part 2 (Sắp xếp câu)</option>
        <option value='3'>Reading Part 3 (4 người, 7 câu)</option>
        <option value='4'>Reading Part 4 (7 đoạn, 8 tiêu đề)</option>
      </select></p>
      <p><label>Chọn file đề (<code>.pdf</code>, <code>.docx</code>, <code>.txt</code>) hoặc bấm <strong>Ctrl+V</strong> để dán nhiều ảnh:</label></p>
      <div id='dropZone' tabindex='0' style='border:2px dashed #0b5cad;border-radius:8px;padding:1rem;text-align:center;background:#f8fbff;margin:.5rem 0;cursor:pointer'>
        Bấm vào đây rồi nhấn <strong>Ctrl+V</strong> để dán ảnh chụp màn hình (có thể dán nhiều lần liên tiếp)<br>
        <small>hoặc chọn file .pdf / .docx / .txt / ảnh bên dưới</small>
      </div>
      <p><input id='fileInput' type='file' name='files' accept='.pdf,.docx,.txt,.png,.jpg,.jpeg,.webp' multiple required></p>
      <div id='previewList' class='row'></div>
      <button>Đọc đề & Kiểm tra trước khi duyệt</button>
    </form>
    <script>
    (function(){{
      const input = document.getElementById('fileInput');
      const preview = document.getElementById('previewList');
      const zone = document.getElementById('dropZone');
      let list = [];
      let pasteIdx = 1;

      function sync(){{
        const dt = new DataTransfer();
        list.forEach(f => dt.items.add(f));
        input.files = dt.files;
        preview.innerHTML = '';
        list.forEach((f, idx) => {{
          const box = document.createElement('div');
          box.className = 'card';
          box.style.maxWidth = '180px';
          box.style.textAlign = 'center';
          if(f.type && f.type.startsWith('image/')){{
            const img = document.createElement('img');
            img.src = URL.createObjectURL(f);
            img.style.maxWidth = '100%';
            img.style.maxHeight = '140px';
            img.style.display = 'block';
            img.style.margin = '0 auto .4rem';
            box.append(img);
          }}
          const cap = document.createElement('div');
          cap.textContent = (f.type && f.type.startsWith('image/')) ? ('Ảnh ' + (idx + 1)) : f.name;
          const del = document.createElement('button');
          del.type = 'button';
          del.textContent = 'Xóa';
          del.style.background = '#c0262d';
          del.style.marginTop = '.3rem';
          del.onclick = () => {{ list.splice(idx, 1); sync(); }};
          box.append(cap, del);
          preview.appendChild(box);
        }});
      }}

      function addFiles(files){{
        for(const f of files){{
          if(f.type && f.type.startsWith('image/')) list.push(f);
        }}
        sync();
      }}

      input.addEventListener('change', () => {{
        for(const f of input.files) list.push(f);
        sync();
      }});

      zone.addEventListener('click', () => zone.focus());
      window.addEventListener('paste', (e) => {{
        const items = e.clipboardData && e.clipboardData.items;
        if(!items) return;
        const added = [];
        for(const it of items){{
          if(it.type.startsWith('image/')){{
            const blob = it.getAsFile();
            if(blob){{
              const ext = (blob.type.split('/')[1] || 'png').replace('jpeg','jpg');
              added.push(new File([blob], 'paste_' + (pasteIdx++) + '.' + ext, {{type: blob.type}}));
            }}
          }}
        }}
        if(added.length){{
          e.preventDefault();
          addFiles(added);
        }}
      }});
    }})();
    </script>"""
    return main.page(req, "Nhập đề từ nhiều ảnh", body)

@app.post("/admin/import")
def import_upload(req: Request, hint_part: str = Form("auto"), files: List[UploadFile] = File()):
    need_admin(req)
    os.makedirs("uploads", exist_ok=True)
    doc_files, img_files = [], []
    for f in files:
        ext = os.path.splitext(f.filename)[1].lower()
        raw = f.file.read()
        if ext in (".pdf", ".docx", ".txt"):
            doc_files.append((f.filename, raw))
        elif ext in (".png", ".jpg", ".jpeg", ".webp"):
            img_files.append((ext, raw))
        else:
            raise HTTPException(400, f"Không hỗ trợ loại file: {f.filename}")

    if doc_files:
        p3_count, p2_count, last_eid = 0, 0, 0
        for fname, raw in doc_files:
            text = main.read_file(fname, raw)
            if hint_part in ("auto", "3"):
                found_p3 = parse_part3_text(text)
                if found_p3:
                    for topic, pdata, warns in found_p3:
                        last_eid = insert_id(
                            "INSERT INTO exams(skill,part,topic,data,warnings,approved) VALUES('Reading',3,?,?,?,0)",
                            topic, json.dumps(normalize_data(3, pdata), ensure_ascii=False),
                            json.dumps(warns, ensure_ascii=False),
                        )
                        p3_count += 1
                    continue
            if hint_part in ("auto", "2"):
                found_p2 = main.parse(text)
                if found_p2:
                    for topic, sents in found_p2:
                        q("INSERT INTO lessons(topic,sentences,approved) VALUES(?,?,0)", topic, json.dumps(sents, ensure_ascii=False))
                        p2_count += 1
        if p3_count == 1 and p2_count == 0:
            return go(f"/admin/exam/{last_eid}")
        if p3_count or p2_count:
            return go("/admin?msg=" + urllib.parse.quote(f"Đã tách {p3_count} bài Part 3 và {p2_count} bài Part 2 chờ duyệt."))
        return go("/admin/import?msg=" + urllib.parse.quote("Không tách được đề từ file. Hãy kiểm tra lại định dạng file."))

    stored_names, paths = [], []
    for ext, raw in img_files:
        stored = secrets.token_hex(8) + ext
        path = os.path.join("uploads", stored)
        with open(path, "wb") as out:
            out.write(raw)
        stored_names.append(stored)
        paths.append(path)

    ai_res, ai_warns = analyze_images_with_gemini(paths)
    part = int(hint_part) if hint_part in ("1", "2", "3", "4") else 3
    topic = "Đề mới từ ảnh"
    warnings = list(ai_warns)
    data = default_data(part)

    if ai_res:
        if hint_part == "auto" and ai_res.get("part") in (1, 2, 3, 4):
            part = int(ai_res["part"])
        topic = str(ai_res.get("topic") or topic)
        warnings.extend(str(w) for w in (ai_res.get("warnings") or []))
        if part == 2:
            sents = [str(x) for x in ((ai_res.get("data") or {}).get("sentences") or []) if str(x).strip()]
            lid = insert_id("INSERT INTO lessons(topic,sentences,approved) VALUES(?,?,0)", topic, json.dumps(sents, ensure_ascii=False))
            return go(f"/admin/edit/{lid}")
        data = normalize_data(part, ai_res.get("data"))

    if part == 2:
        lid = insert_id("INSERT INTO lessons(topic,sentences,approved) VALUES(?,?,0)", topic, json.dumps([], ensure_ascii=False))
        return go(f"/admin/edit/{lid}")

    eid = insert_id(
        "INSERT INTO exams(skill,part,topic,data,images,warnings,approved) VALUES('Reading',?,?,?,?,?,0)",
        part, topic, json.dumps(data, ensure_ascii=False),
        json.dumps(stored_names), json.dumps(warnings, ensure_ascii=False),
    )
    return go(f"/admin/exam/{eid}")

@app.get("/admin/exam/img/{name}")
def exam_img(req: Request, name: str):
    need_admin(req)
    safe = os.path.basename(name)
    path = os.path.join("uploads", safe)
    if not os.path.isfile(path):
        raise HTTPException(404)
    return FileResponse(path)

def _render_exam_form(part, topic, data):
    html = f"<p><label>Topic:</label><br><input name='topic' value='{escape(topic)}' style='width:100%' required></p>"
    if part == 1:
        for idx, item in enumerate(data["questions"]):
            opts_html = "".join(
                f"<input name='q{idx}_o{j}' value='{escape(item['options'][j])}' placeholder='Lựa chọn {chr(65+j)}'>"
                for j in range(3)
            )
            sel = "".join(
                f"<option value='{j}' {'selected' if item['answer'] == j else ''}>Đáp án {chr(65+j)}</option>"
                for j in range(3)
            )
            html += (
                f"<div class='card'><strong>Câu {idx+1}</strong>"
                f"<input name='q{idx}_p' value='{escape(item['prompt'])}' placeholder='Câu có chỗ trống ___' style='width:100%;margin:.3rem 0'>"
                f"<div class='row'>{opts_html}</div>"
                f"<select name='q{idx}_a'><option value='-1'>-- Chọn đáp án --</option>{sel}</select></div>"
            )
    elif part == 3:
        for idx, p in enumerate(data["people"]):
            html += (
                f"<div class='card'><strong>Người {chr(65+idx)}</strong>"
                f"<input name='p{idx}_n' value='{escape(p['name'])}' placeholder='Tên người' style='width:100%;margin:.3rem 0'>"
                f"<textarea name='p{idx}_t' rows='4' placeholder='Đoạn văn'>{escape(p['text'])}</textarea></div>"
            )
        for idx, item in enumerate(data["questions"]):
            sel = "".join(
                f"<option value='{j}' {'selected' if item['answer'] == j else ''}>{chr(65+j)}. {escape(data['people'][j]['name'])}</option>"
                for j in range(4)
            )
            html += (
                f"<div class='card'><strong>Câu hỏi {idx+1}</strong>"
                f"<input name='q{idx}_p' value='{escape(item['prompt'])}' placeholder='Nội dung câu hỏi' style='width:100%;margin:.3rem 0'>"
                f"<select name='q{idx}_a'><option value='-1'>-- Chọn người đúng --</option>{sel}</select></div>"
            )
    elif part == 4:
        html += "<div class='card'><strong>8 Tiêu đề (A-H, thừa 1)</strong>"
        for idx, h in enumerate(data["headings"]):
            html += f"<input name='h{idx}' value='{escape(h)}' placeholder='Tiêu đề {chr(65+idx)}' style='width:100%;margin:.25rem 0'>"
        html += "</div>"
        is_titles = data.get("mode") == "titles"
        html += (
            f"<div class='card'><label style='display:flex;gap:.5rem;align-items:center;cursor:pointer'>"
            f"<input type='checkbox' name='titles_only' value='1' {'checked' if is_titles else ''} style='width:auto'>"
            f"<span><strong>Chế độ học thuộc 7 tiêu đề</strong> (không cần nhập đoạn văn &amp; tiêu đề 8; học viên kéo thả đúng thứ tự 1→7)</span>"
            f"</label></div>"
        )
        for idx, p in enumerate(data["paragraphs"]):
            sel = "".join(
                f"<option value='{j}' {'selected' if data['answers'][idx] == j else ''}>Tiêu đề {chr(65+j)}</option>"
                for j in range(8)
            )
            html += (
                f"<div class='card'><strong>Đoạn {idx+1}</strong>"
                f"<textarea name='p{idx}' rows='3' placeholder='Nội dung đoạn {idx+1} (để trống nếu học thuộc 7 tiêu đề)'>{escape(p)}</textarea>"
                f"<select name='a{idx}'><option value='-1'>-- Chọn tiêu đề đúng --</option>{sel}</select></div>"
            )
    return html

@app.get("/admin/exam/{i}")
def edit_exam(req: Request, i: int, part: int = 1, msg: str = ""):
    need_admin(req)
    if i:
        r = q("SELECT * FROM exams WHERE id=?", i)
        if not r:
            raise HTTPException(404)
        row = r[0]
        part = row["part"]
        topic = row["topic"]
        data = normalize_data(part, json.loads(row["data"]))
        imgs = json.loads(row["images"] or "[]")
        warns = json.loads(row["warnings"] or "[]")
    else:
        if part not in (1, 3, 4):
            raise HTTPException(400)
        topic, data, imgs, warns = "", default_data(part), [], []

    warn_html = f"<p class='warn'>{escape(msg)}</p>" if msg else ""
    if warns:
        warn_html += "<div class='warn'><strong>Cảnh báo từ AI (kiểm tra kỹ trước khi duyệt):</strong><ul>" + "".join(f"<li>{escape(w)}</li>" for w in warns) + "</ul></div>"

    form_html = (
        f"<form method='post'><input type='hidden' name='part' value='{part}'>"
        + _render_exam_form(part, topic, data)
        + "<div class='row'><button name='action' value='approve'>Lưu và duyệt</button>"
        "<button name='action' value='draft' style='background:#475569'>Lưu nháp</button>"
        "<button name='action' value='delete' style='background:#c0262d'>Xóa bài</button></div></form>"
    )
    extra_btn = ""
    if i and part == 1:
        extra_btn = (
            f"<form method='post' action='/admin/exam/{i}/distractors' style='margin-bottom:.75rem'>"
            "<button type='submit' style='background:#6d28d9'>✨ Tự tạo 2 đáp án sai (cùng loại) bằng AI</button></form>"
        )
    if imgs:
        re_ai = (
            f"<form method='post' action='/admin/exam/{i}/ai' style='margin-bottom:.6rem'>"
            "<button type='submit' style='background:#0f766e'>Thử đọc lại bằng AI</button></form>"
        )
        left = "<div class='imgbox sticky'><h3>Ảnh gốc đối chiếu</h3>" + re_ai + "".join(
            f"<img src='/admin/exam/img/{escape(im)}' alt='Ảnh gốc'>" for im in imgs
        ) + "</div>"
        body = f"{warn_html}{extra_btn}<div class='grid2'>{left}<div>{form_html}</div></div>"
    else:
        body = warn_html + extra_btn + form_html
    return main.page(req, f"Sửa Reading {READING_PART_NAMES.get(part, f'Part {part}')}", body)

@app.post("/admin/exam/{i}/quick")
def quick_exam(req: Request, i: int, action: str = Form()):
    need_admin(req)
    r = q("SELECT * FROM exams WHERE id=?", i)
    if not r:
        raise HTTPException(404)
    if action == "delete":
        q("DELETE FROM exams WHERE id=?", i)
        return go("/admin?msg=" + urllib.parse.quote("Đã xóa bài"))
    if action == "draft":
        q("UPDATE exams SET approved=0 WHERE id=?", i)
        return go("/admin?msg=" + urllib.parse.quote("Đã chuyển về nháp"))
    if action == "approve":
        row = r[0]
        err = validate_for_approve(row["part"], row["topic"], normalize_data(row["part"], json.loads(row["data"])))
        if err:
            return go(f"/admin/exam/{i}?msg=" + urllib.parse.quote(f"Chưa thể duyệt ({err})"))
        q("UPDATE exams SET approved=1 WHERE id=?", i)
        return go("/admin?msg=" + urllib.parse.quote("Đã duyệt"))
    raise HTTPException(400)

@app.post("/admin/exams/bulk")
def bulk_exams(req: Request, action: str = Form()):
    need_admin(req)
    if action == "delete_drafts":
        q("DELETE FROM exams WHERE skill='Reading' AND approved=0")
        return go("/admin?msg=" + urllib.parse.quote("Đã xóa tất cả bài chờ duyệt (Part 1, 3, 4)"))
    if action == "approve_all":
        ok_cnt, skip_cnt = 0, 0
        for row in q("SELECT * FROM exams WHERE skill='Reading' AND approved=0"):
            err = validate_for_approve(row["part"], row["topic"], normalize_data(row["part"], json.loads(row["data"])))
            if err:
                skip_cnt += 1
            else:
                q("UPDATE exams SET approved=1 WHERE id=?", row["id"])
                ok_cnt += 1
        return go("/admin?msg=" + urllib.parse.quote(f"Đã duyệt {ok_cnt} bài; bỏ qua {skip_cnt} bài chưa đủ câu/đáp án."))
    raise HTTPException(400)

@app.post("/admin/exam/{i}/distractors")
def gen_part1_distractors(req: Request, i: int):
    import random
    need_admin(req)
    r = q("SELECT * FROM exams WHERE id=?", i)
    if not r or r[0]["part"] != 1:
        raise HTTPException(404)
    data = normalize_data(1, json.loads(r[0]["data"]))
    ai_items = []
    for idx, it in enumerate(data["questions"]):
        ans_i = it["answer"]
        ans = it["options"][ans_i].strip() if 0 <= ans_i < 3 else ""
        if it["prompt"].strip() and ans:
            ai_items.append({"id": str(idx), "sentence": it["prompt"], "answer": ans})
    if not ai_items:
        return go(f"/admin/exam/{i}?msg=" + urllib.parse.quote("Chưa có câu hỏi hoặc đáp án đúng để tạo đáp án sai."))
    distractors, err = _generate_part1_distractors(ai_items)
    if err:
        return go(f"/admin/exam/{i}?msg=" + urllib.parse.quote(err))
    filled = 0
    for idx, it in enumerate(data["questions"]):
        wr = distractors.get(str(idx))
        ans_i = it["answer"]
        ans = it["options"][ans_i].strip() if 0 <= ans_i < 3 else ""
        if wr and ans and all(w.lower() != ans.lower() for w in wr):
            opts = [ans, wr[0], wr[1]]
            random.shuffle(opts)
            it["options"] = opts
            it["answer"] = opts.index(ans)
            filled += 1
    warns = [f"Đã dùng AI thêm 2 đáp án sai cho {filled}/5 câu — kiểm tra lại trước khi duyệt."]
    q(
        "UPDATE exams SET data=?, warnings=? WHERE id=?",
        json.dumps(data, ensure_ascii=False), json.dumps(warns, ensure_ascii=False), i,
    )
    return go(f"/admin/exam/{i}?msg=" + urllib.parse.quote(f"Đã tạo 2 đáp án sai cho {filled} câu!"))

@app.post("/admin/exam/{i}/ai")
def retry_exam_ai(req: Request, i: int):
    need_admin(req)
    r = q("SELECT * FROM exams WHERE id=?", i)
    if not r:
        raise HTTPException(404)
    row = r[0]
    imgs = json.loads(row["images"] or "[]")
    if not imgs:
        return go(f"/admin/exam/{i}?msg=Không có ảnh gốc để đọc lại")
    paths = [os.path.join("uploads", os.path.basename(im)) for im in imgs]
    ai_res, ai_warns = analyze_images_with_gemini(paths)
    if not ai_res:
        q("UPDATE exams SET warnings=? WHERE id=?", json.dumps(ai_warns, ensure_ascii=False), i)
        return go(f"/admin/exam/{i}")
    part = row["part"]
    if ai_res.get("part") in (1, 3, 4):
        part = int(ai_res["part"])
    topic = str(ai_res.get("topic") or row["topic"])
    data = normalize_data(part, ai_res.get("data"))
    warns = [str(w) for w in (ai_res.get("warnings") or [])]
    q(
        "UPDATE exams SET part=?, topic=?, data=?, warnings=? WHERE id=?",
        part, topic, json.dumps(data, ensure_ascii=False), json.dumps(warns, ensure_ascii=False), i,
    )
    return go(f"/admin/exam/{i}")

@app.post("/admin/exam/{i}")
async def save_exam(req: Request, i: int):
    need_admin(req)
    form = await req.form()
    action = str(form.get("action") or "draft")
    if action == "delete":
        if i:
            q("DELETE FROM exams WHERE id=?", i)
        return go("/admin?msg=Đã xóa bài")

    part = int(form.get("part") or 1)
    topic = str(form.get("topic") or "").strip()
    if part == 1:
        data = {"questions": [{
            "prompt": str(form.get(f"q{idx}_p") or "").strip(),
            "options": [str(form.get(f"q{idx}_o{j}") or "").strip() for j in range(3)],
            "answer": int(form.get(f"q{idx}_a") or -1),
        } for idx in range(5)]}
    elif part == 3:
        data = {
            "people": [{
                "name": str(form.get(f"p{idx}_n") or "").strip(),
                "text": str(form.get(f"p{idx}_t") or "").strip(),
            } for idx in range(4)],
            "questions": [{
                "prompt": str(form.get(f"q{idx}_p") or "").strip(),
                "answer": int(form.get(f"q{idx}_a") or -1),
            } for idx in range(7)],
        }
    elif part == 4:
        titles_only = str(form.get("titles_only") or "") == "1"
        data = {
            "paragraphs": [str(form.get(f"p{idx}") or "").strip() for idx in range(7)],
            "headings": [str(form.get(f"h{idx}") or "").strip() for idx in range(8)],
            "answers": list(range(7)) if titles_only else [int(form.get(f"a{idx}") or -1) for idx in range(7)],
        }
        if titles_only:
            data["mode"] = "titles"
    else:
        raise HTTPException(400)

    err = validate_for_approve(part, topic, data) if action == "approve" else ""
    approved = 1 if (action == "approve" and not err) else 0
    payload = json.dumps(data, ensure_ascii=False)
    if i:
        q("UPDATE exams SET topic=?, data=?, approved=? WHERE id=?", topic or "Chưa đặt tên", payload, approved, i)
        eid = i
    else:
        eid = insert_id("INSERT INTO exams(skill,part,topic,data,approved) VALUES('Reading',?,?,?,?)", part, topic or "Chưa đặt tên", payload, approved)
    if err:
        return go(f"/admin/exam/{eid}?msg=" + urllib.parse.quote(f"Chưa thể duyệt ({err}). Đã lưu nháp."))
    return go("/admin?msg=" + ("Đã duyệt" if approved else "Đã lưu nháp"))

def _get_exam(req, i):
    r = q("SELECT * FROM exams WHERE id=?", i)
    if not r or not (r[0]["approved"] or req.session.get("role") == "admin"):
        raise HTTPException(404)
    return r[0], normalize_data(r[0]["part"], json.loads(r[0]["data"]))

@app.get("/exam/{i}")
def do_exam(req: Request, i: int):
    if not req.session.get("user"):
        return go("/login")
    is_admin = req.session.get("role") == "admin"
    row, data = _get_exam(req, i)
    part = row["part"]
    banner = f"<p class='warn'>Chế độ xem cấu trúc đề (Admin) — <a href='/admin/exam/{i}'>Sửa bài này</a></p>" if is_admin else ""
    q_count = 5 if part == 1 else 7
    exam_bar = ""
    if not is_admin:
        dots = "".join(f"<button type='button' class='qdot' data-qnav='{idx}' onclick='jumpQ({idx})'>{idx+1}</button>" for idx in range(q_count))
        exam_bar = (
            "<div class='aptis-bar'>"
            "<div style='display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap'>"
            "<span class='skill-pill sk-reading'>Reading • Part " + str(part) + "</span>"
            "<span id='progTxt' style='font-weight:700;font-size:.9rem'>Đã làm: 0/" + str(q_count) + "</span>"
            "<span id='timerBox' style='font-family:monospace;font-weight:700;background:#f1f5f9;padding:.25rem .6rem;border-radius:6px'>35:00</span>"
            "</div>"
            "<div class='prog-wrap'><div class='prog-fill' id='progFill'></div></div>"
            "<div class='qnav' id='qNav'>" + dots + "</div>"
            "</div>"
        )
    body = f"{banner}{exam_bar}<p class='badge'>Reading {escape(READING_PART_NAMES[part])}</p><form method='post' id='examForm'>"
    flag_btn = lambda idx: "" if is_admin else f"<button type='button' class='flag-btn' data-flag='{idx}' onclick='toggleFlag({idx})'>⚑ Đánh dấu</button>"
    if part == 1:
        for idx, item in enumerate(data["questions"]):
            opts = "".join(
                f"<label class='opt'><input type='radio' name='q{idx}' value='{j}' required> <span>{chr(65+j)}. {escape(o)}</span></label>"
                for j, o in enumerate(item["options"])
            )
            body += (
                f"<div class='card' data-qcard='{idx}'>"
                f"<div style='display:flex;justify-content:space-between;align-items:center;gap:.5rem'>"
                f"<strong>Câu {idx+1}:</strong>{flag_btn(idx)}</div>"
                f"<p>{escape(item['prompt'])}</p>{opts}</div>"
            )
    elif part == 3:
        people_html = "".join(
            f"<div class='card'><strong>{chr(65+idx)}. {escape(p['name'])}</strong><p style='white-space:pre-wrap'>{escape(p['text'])}</p></div>"
            for idx, p in enumerate(data["people"])
        )
        qs_html = ""
        opts = "".join(f"<option value='{j}'>{chr(65+j)}. {escape(p['name'])}</option>" for j, p in enumerate(data["people"]))
        for idx, item in enumerate(data["questions"]):
            qs_html += (
                f"<div class='card' data-qcard='{idx}'>"
                f"<div style='display:flex;justify-content:space-between;align-items:center;gap:.5rem'>"
                f"<strong>Câu {idx+1}:</strong>{flag_btn(idx)}</div>"
                f"<p>{escape(item['prompt'])}</p>"
                f"<select name='q{idx}' required><option value=''>-- Chọn người --</option>{opts}</select></div>"
            )
        body += f"<div class='grid2'><div>{people_html}</div><div>{qs_html}</div></div>"
    elif part == 4 and data.get("mode") == "titles":
        hs = data["headings"][:7]
        if is_admin:
            items = "".join(f"<li class='first'><strong>{idx+1}.</strong> {escape(h)}</li>" for idx, h in enumerate(hs))
            return main.page(req, row["topic"], f"{banner}<p class='badge'>Reading Part 4 • Học thuộc thứ tự 7 tiêu đề</p><ol>{items}</ol>")
        import random
        order = list(range(7))
        random.shuffle(order)
        items = "".join(f"<li class='move' data-i='{k}'>☰ {escape(hs[k])}</li>" for k in order)
        body_t = (
            f"<p class='badge'>Reading Part 4 • Sắp xếp đúng thứ tự 7 tiêu đề</p>"
            f"<p>Kéo thả 7 tiêu đề dưới đây theo đúng thứ tự từ 1 đến 7 (không có đoạn văn).</p>"
            f"<ul id='list'>{items}</ul>"
            f"<form method='post' onsubmit=\"order.value=[...list.children].map(x=>x.dataset.i).join(',')\">"
            f"<input type='hidden' name='order' value='{','.join(str(x) for x in order)}'>"
            f"<button class='btn-finish'>Finish / Nộp bài</button></form>"
            f"<script src='https://cdn.jsdelivr.net/npm/sortablejs@1.15.2/Sortable.min.js'></script>"
            f"<script>new Sortable(list,{{animation:150}})</script>"
        )
        return main.page(req, row["topic"], body_t)
    elif part == 4:
        heads = "".join(f"<li><strong>{chr(65+j)}.</strong> {escape(h)}</li>" for j, h in enumerate(data["headings"]))
        opts = "".join(f"<option value='{j}'>{chr(65+j)}. {escape(h)}</option>" for j, h in enumerate(data["headings"]))
        paras = ""
        for idx, p in enumerate(data["paragraphs"]):
            paras += (
                f"<div class='card' data-qcard='{idx}'>"
                f"<div style='display:flex;justify-content:space-between;align-items:center;gap:.5rem'>"
                f"<strong>Đoạn {idx+1}:</strong>{flag_btn(idx)}</div>"
                f"<p style='white-space:pre-wrap'>{escape(p)}</p>"
                f"<select name='q{idx}' required><option value=''>-- Chọn tiêu đề --</option>{opts}</select></div>"
            )
        body += f"<div class='card'><strong>Danh sách tiêu đề:</strong><ul style='margin:.4rem 0;padding-left:1.2rem'>{heads}</ul></div>{paras}"
    if is_admin:
        body += "</form>"
    else:
        body += (
            "<div class='row' style='margin-top:1rem'>"
            "<button type='button' class='btn-purple' onclick='stepQ(-1)'>← Previous</button>"
            "<button type='button' class='btn-purple' onclick='stepQ(1)'>Next →</button>"
            "<button class='btn-finish'>Finish / Nộp bài</button>"
            "</div></form>"
            f"""<script>
            (function(){{
              const total = {q_count};
              let cur = 0;
              function updateProgress(){{
                let done = 0;
                for(let i=0;i<total;i++){{
                  const radios = document.querySelectorAll("input[name='q"+i+"']");
                  const sel = document.querySelector("select[name='q"+i+"']");
                  const answered = radios.length ? [...radios].some(r=>r.checked) : (sel && sel.value !== "");
                  if(answered) done++;
                  const dot = document.querySelector("[data-qnav='"+i+"']");
                  if(dot) dot.classList.toggle("ans", answered);
                }}
                document.getElementById("progTxt").textContent = "Đã làm: " + done + "/" + total;
                document.getElementById("progFill").style.width = Math.round(done * 100 / total) + "%";
              }}
              window.jumpQ = function(idx){{
                cur = Math.max(0, Math.min(total - 1, idx));
                document.querySelectorAll(".qdot").forEach((d,k)=>d.classList.toggle("cur", k===cur));
                const card = document.querySelector("[data-qcard='"+cur+"']");
                if(card) card.scrollIntoView({{behavior:"smooth", block:"center"}});
              }};
              window.stepQ = function(delta){{ jumpQ(cur + delta); }};
              window.toggleFlag = function(idx){{
                const dot = document.querySelector("[data-qnav='"+idx+"']");
                const btn = document.querySelector("[data-flag='"+idx+"']");
                const on = dot ? dot.classList.toggle("flag") : false;
                if(btn) btn.classList.toggle("active", on);
              }};
              document.getElementById("examForm").addEventListener("change", updateProgress);
              let sec = 35 * 60;
              setInterval(()=>{{
                if(sec > 0) sec--;
                const m = String(Math.floor(sec/60)).padStart(2,"0");
                const s = String(sec%60).padStart(2,"0");
                const tb = document.getElementById("timerBox");
                if(tb) tb.textContent = m + ":" + s;
              }}, 1000);
              jumpQ(0);
              updateProgress();
            }})();
            </script>"""
        )
    return main.page(req, row["topic"], body)

@app.post("/exam/{i}")
async def grade_exam(req: Request, i: int):
    u = req.session.get("user")
    if not u:
        return go("/login")
    if req.session.get("role") == "admin":
        raise HTTPException(403, "Admin chỉ xem cấu trúc đề, không nộp bài")
    row, data = _get_exam(req, i)
    part = row["part"]
    form = await req.form()
    picked, marks, details = [], [], ""

    if part == 1:
        for idx, item in enumerate(data["questions"]):
            ans = int(form.get(f"q{idx}", -1))
            ok = ans == item["answer"]
            picked.append(ans)
            marks.append(ok)
            your_txt = item["options"][ans] if 0 <= ans < 3 else "Chưa chọn"
            right_txt = item["options"][item["answer"]] if 0 <= item["answer"] < 3 else ""
            details += (
                f"<li class='{'ok' if ok else 'no'}'><strong>Câu {idx+1}:</strong> {escape(item['prompt'])}<br>"
                f"Bạn chọn: {escape(your_txt)} | Đáp án đúng: <strong>{escape(right_txt)}</strong></li>"
            )
    elif part == 3:
        for idx, item in enumerate(data["questions"]):
            ans = int(form.get(f"q{idx}", -1))
            ok = ans == item["answer"]
            picked.append(ans)
            marks.append(ok)
            your_txt = data["people"][ans]["name"] if 0 <= ans < 4 else "Chưa chọn"
            right_txt = data["people"][item["answer"]]["name"] if 0 <= item["answer"] < 4 else ""
            details += (
                f"<li class='{'ok' if ok else 'no'}'><strong>Câu {idx+1}:</strong> {escape(item['prompt'])}<br>"
                f"Bạn chọn: {escape(your_txt)} | Đáp án đúng: <strong>{escape(right_txt)}</strong></li>"
            )
    elif part == 4 and data.get("mode") == "titles":
        hs = data["headings"][:7]
        raw_ord = str(form.get("order") or "")
        try:
            ids = [int(x) for x in raw_ord.split(",") if x.strip()]
            assert sorted(ids) == list(range(7))
        except (ValueError, AssertionError):
            raise HTTPException(400, "Bài nộp không hợp lệ")
        picked = ids
        marks = [k == pos for pos, k in enumerate(ids)]
        details = "".join(
            f"<li class='{'ok' if m else 'no'}'><strong>Vị trí {pos+1}:</strong> {escape(hs[k])}"
            + ("" if m else f"<br><small>Đáp án đúng: <strong>{escape(hs[pos])}</strong></small>")
            + "</li>"
            for pos, (k, m) in enumerate(zip(ids, marks))
        )
    elif part == 4:
        for idx, right_idx in enumerate(data["answers"]):
            ans = int(form.get(f"q{idx}", -1))
            ok = ans == right_idx
            picked.append(ans)
            marks.append(ok)
            your_txt = f"{chr(65+ans)}. {data['headings'][ans]}" if 0 <= ans < 8 else "Chưa chọn"
            right_txt = f"{chr(65+right_idx)}. {data['headings'][right_idx]}" if 0 <= right_idx < 8 else ""
            details += (
                f"<li class='{'ok' if ok else 'no'}'><strong>Đoạn {idx+1}:</strong><br>"
                f"Bạn chọn: {escape(your_txt)}<br>Đáp án đúng: <strong>{escape(right_txt)}</strong></li>"
            )

    score, total = sum(marks), len(marks)
    q("INSERT INTO exam_results(user,exam_id,score,total,answers) VALUES(?,?,?,?,?)", u, i, score, total, json.dumps(picked))
    return main.page(req, f"{row['topic']}: {score}/{total}", f"<ol>{details}</ol><p><a href='/exam/{i}'>Làm lại</a> | <a href='/'>Về trang chủ</a></p>")
