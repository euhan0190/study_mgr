"""학습관리 MCP 서버 — Claude(앱 안 대화 패널·Claude Code·Claude Desktop)가 학습관리로 채점하게 한다.

표준 라이브러리만 쓴다(stdio JSON-RPC). 실행 중인 학습관리의 로컬 API 에 붙는다.
  주소 찾기: 환경변수 GRADER_URL → %APPDATA%\\StudyGrader\\server.json(프로그램이 실행 중일 때 기록)
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "2.0.0"
PROTOCOL = "2025-06-18"


# ------------------------------------------------------------------ 학습관리 API
def base_url() -> str:
    if os.environ.get("GRADER_URL"):
        try:
            urllib.request.urlopen(os.environ["GRADER_URL"] + "/api/health", timeout=2).read()
            return os.environ["GRADER_URL"].rstrip("/")
        except Exception:
            pass
    root = Path(os.environ.get("GRADER_DATA_DIR") or Path(os.environ.get("APPDATA", Path.home())) / "StudyGrader")
    try:
        url = json.loads((root / "server.json").read_text(encoding="utf-8"))["url"]
        urllib.request.urlopen(url + "/api/health", timeout=2).read()
        return url.rstrip("/")
    except Exception:
        raise ApiError("OFFLINE", "학습관리에 연결할 수 없습니다. 학습관리 프로그램을 먼저 실행하세요.") from None


class ApiError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def api(method: str, path: str, params: dict | None = None, body=None, timeout=600):
    url = base_url() + "/api" + path
    if params:
        url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read())
        except Exception:
            d = {"code": "HTTP", "message": f"HTTP {e.code}"}
        raise ApiError(d.get("code"), d.get("message")) from None
    except urllib.error.URLError as e:
        raise ApiError("OFFLINE", f"학습관리에 연결할 수 없습니다({e.reason}).") from None


def text(s) -> list:
    return [{"type": "text", "text": s if isinstance(s, str) else json.dumps(s, ensure_ascii=False, indent=1)}]


def image(b64: str, caption: str) -> list:
    return [{"type": "text", "text": caption}, {"type": "image", "data": b64, "mimeType": "image/jpeg"}]


# ------------------------------------------------------------------ 도구
def t_status(a):
    return text(api("GET", "/mcp/status"))


def t_read_guide(a):
    r = api("GET", "/mcp/guide", {"name": a["name"]})
    return text(f"[지침 {r['name']}]\n{r['text']}")


def _probs(items) -> str:
    """[{no,page}] → '13쪽 0028, 0031 / 14쪽 0035'"""
    by: dict = {}
    for x in items or []:
        by.setdefault(x["page"], []).append(x.get("no") or "(번호 없음)")
    return " / ".join(f"{p}쪽 {', '.join(v)}" for p, v in by.items())


ONLY = "문제만 골라 출력한 시험지다. 아래 문제만 채점하고, 원본 쪽의 다른 문제는 시험에 없던 것이므로 넣지 않는다(무응답 아님)."


def t_list_photos(a):
    r = api("GET", "/mcp/photos", {"student": a.get("student"), "folder": a.get("folder")})
    lines = [f"사진 폴더: {r['folder']}", f"사진 {len(r['photos'])}장 (view_photo 의 index 는 1부터):"]
    pc = r.get("photo_codes") or {}
    for i, n in enumerate(r["photos"], 1):
        tag = ", ".join(f"QR {c['name'] or 'F:' + c['file_id']} {_probs(c.get('problems')) or str(c['page']) + '쪽'}"
                        + (f" · 받는 학생 {c['student']}" if c.get("student") else "") for c in pc.get(n, []))
        lines.append(f"  {i}. {n}" + (f"   ← {tag}" if tag else ""))
    codes = r.get("codes") or []
    if codes:
        lines.append("")
        lines.append("출력물 QR 로 찾은 시험지 (학습관리에서 출력한 문제지 — 이 파일·쪽을 시험으로 쓴다):")
        for c in codes:
            if c["found"]:
                lines.append(f"  - 파일: {c['name']}  폴더: {c['folder']}")
                lines.append(f"    원본 쪽: {', '.join(map(str, c['pages']))}  (사진: {', '.join(c['photos'])})"
                             f"  → read_exam_text / view_exam_page(folder, file, page=원본 쪽)")
                if c.get("problems"):
                    lines.append(f"    ※ {ONLY}")
                    lines.append(f"    출력한 문제: {_probs(c['problems'])}")
                if c.get("students"):
                    lines.append(f"    출력할 때 정한 받는 학생: {', '.join(c['students'])}"
                                 + (f"  (꼬리말: {' / '.join(c['notes'])})" if c.get("notes") else ""))
            else:
                lines.append(f"  - 파일번호 F:{c['file_id']} 쪽 {c['pages']} — 문제은행에서 파일을 찾지 못함(지워졌거나 다른 PC 의 출력물)")
        lines.append("  답안은 같은 폴더의 정답·답지·해설 파일이나 같은 파일 뒤쪽에서 찾는다.")
    else:
        lines.append("(출력물 QR 을 읽지 못했습니다. 사진 아래에 'HG F:xxxx p37 · P:xxxx' 글자가 보이면 find_by_code 로 찾는다.)")
    if r.get("other_submissions"):
        lines.append("이 학생의 다른 제출 폴더: " + ", ".join(r["other_submissions"]))
    return text("\n".join(lines))


def t_find_by_code(a):
    r = api("GET", "/mcp/code", {"text": a["text"]})
    if "print" in r:
        pr = r["print"]
        return text(f"출력번호 P:{pr['code']} ({pr['at']} 출력)\n파일: {r['name']}  폴더: {r['folder']}\n원본 쪽: {pr['pages']}"
                    + (f"\n{ONLY}\n출력한 문제: {_probs([x for s in pr['sheets'] for x in s])}" if pr.get("sheets") else "")
                    + (f"\n받는 학생: {pr['student']}" if pr.get("student") else "")
                    + (f"\n꼬리말: {pr['note']}" if pr.get("note") else ""))
    if not r.get("found"):
        return text(f"파일번호 F:{r['file_id']} 을(를) 문제은행에서 찾지 못했습니다.")
    return text(f"파일: {r['name']}  폴더: {r['folder']}\n원본 쪽: {r['page']}" +
                (f"  (출력 {r['printed_at']})" if r.get("printed_at") else "") +
                (f"\n{ONLY}\n출력한 문제: {_probs(r['problems'])}" if r.get("problems") else "") +
                (f"\n받는 학생: {r['student']}" if r.get("student") else ""))


def t_view_photo(a):
    r = api("GET", "/mcp/photo", {"folder": a["folder"], "index": a.get("index", 1)})
    return image(r["jpeg_b64"], f"답안 사진 {r['index']}/{r['count']}: {r['name']}")


def t_list_exams(a):
    r = api("GET", "/exams", {"hint": a.get("hint")})
    if not r:
        return text("맞는 시험이 없습니다. hint 를 바꾸거나 비워서 전체 목록을 보세요.")
    lines = []
    for e in r:
        lines.append(f"- {e['name']}  (폴더: {e['folder']})")
        lines += [f"    문제지: {f}" for f in e["problem_files"]]
        lines += [f"    답안지: {f}" for f in e["answer_files"]]
    return text("\n".join(lines))


def t_read_exam_text(a):
    r = api("GET", "/mcp/exam_text", {"folder": a["folder"], "file": a["file"]})
    return text(f"[{r['file']}] ({r['pages']}쪽)\n{r['text'] or '(텍스트 없음 — view_exam_page 로 보세요)'}")


def t_view_exam_page(a):
    r = api("GET", "/mcp/exam_page", {"folder": a["folder"], "file": a["file"], "page": a.get("page", 1)})
    return image(r["jpeg_b64"], f"{r['file']} {r['page']}/{r['pages']}쪽")


def t_save_grading(a):
    r = api("POST", "/mcp/save_grading", body={k: a.get(k) for k in
                                                ("student", "guide", "exam_folder", "photo_folder", "result")})
    lines = [f"저장했습니다: {r['folder']}",
             f"점수: {r['total_score']:g} / {r['max_score']:g}",
             f"틀린 문항: {', '.join(r['wrong']) or '없음'}",
             f"선생님 확인 필요: {', '.join(r['needs_review']) or '없음'}",
             *(["자동 점검:"] + [f"  - {c}" for c in r.get("auto_checks") or []] if r.get("auto_checks") else []),
             "만든 파일: " + ", ".join(r["files"].keys()),
             "화면에 결과가 열렸습니다. 카톡은 선생님이 화면의 '카톡 보내기' 로 직접 보냅니다."]
    return text("\n".join(lines))


def t_get_record(a):
    r = api("GET", "/mcp/record", {"folder": a["folder"]})
    return text(json.dumps(r, ensure_ascii=False, indent=1))


def t_update_report_text(a):
    ch = {k: a[k] for k in ("parent_summary", "strengths", "weaknesses", "study_advice") if a.get(k) is not None}
    r = api("POST", "/mcp/record_text", body={"folder": a["folder"], "changes": ch})
    return text("보고서 글을 저장하고 보고서·카톡 메시지를 다시 만들었습니다: " + ", ".join(r["files"].keys()))


def t_history(a):
    r = api("GET", "/mcp/history", {"student": a["student"], "limit": a.get("limit", 20)})
    if not r:
        return text("채점 기록이 없습니다.")
    lines = [f"{x['date']}  {x['exam']}  {x['score']}  틀림:{','.join(x.get('wrong') or []) or '-'}"
             f"  카톡:{'보냄' if x.get('kakao_sent') else '안 보냄'}  ({x['folder']})" for x in r]
    return text("\n".join(lines))


def t_save_guide(a):
    r = api("POST", "/mcp/guide", body={"name": a["name"], "text": a["text"]})
    return text(f"지침을 저장했습니다: {r['path']}")


def t_show(a):
    api("POST", "/mcp/show", body={k: v for k, v in a.items() if v})
    return text("화면에 열었습니다.")


S = {"type": "string"}
N = {"type": "number"}
QUESTION = {
    "type": "object",
    "properties": {
        "number": {"type": "string", "description": "문제 번호(문제지 그대로)"},
        "kind": {"type": "string", "enum": ["객관식", "단답형", "서술형"]},
        "topic": {"type": "string", "description": "단원/유형"},
        "question_text": {"type": "string", "description": "문제 원문 그대로(보기 포함). 재시험지에 인쇄됨"},
        "has_figure": {"type": "boolean", "description": "그림·도표가 있어야 풀 수 있으면 true"},
        "source_file": {"type": "string", "description": "문제가 있는 문제지 파일 이름"},
        "source_page": {"type": "integer", "description": "문제가 있는 쪽(1부터, 모르면 0)"},
        "correct_answer": S, "student_answer": S, "score": N, "max_score": N,
        "result": {"type": "string", "enum": ["정답", "오답", "부분정답", "무응답", "판독불가"]},
        "feedback": {"type": "string", "description": "틀린 이유나 칭찬 한두 문장"},
        "needs_review": {"type": "boolean", "description": "판독·채점이 애매하면 true (추측해서 정답 처리하지 말 것)"},
        "review_reason": {"type": "string", "description": "needs_review 인 까닭 한 줄 (예: '답의 7과 1이 헷갈림'). 선생님 검토 화면에 보임"},
        "error_type": {"type": "string", "enum": ["", "계산실수", "개념부족", "문제이해", "조건누락", "표기·단위", "무응답", "판독불가"],
                       "description": "틀린 원인(정답이면 빈 문자열). 보고서 '틀린 원인' 표에 쓰임"},
        "answer_photo": {"type": "string", "description": "학생 답이 보이는 답안 사진 파일 이름(list_photos 의 이름)"},
        "figure_box": {"type": "array", "items": N, "description":
                       "source_file·source_page 에서 이 문제(번호·본문·보기·그림 모두) 영역 [왼쪽, 위, 오른쪽, 아래], 0~1 비율. "
                       "그림 문제는 꼭 넣는다 — 재시험지에 이 영역을 잘라 넣는다. 모르면 []"},
    },
    "required": ["number", "kind", "topic", "question_text", "has_figure", "source_file", "source_page",
                 "correct_answer", "student_answer", "score", "max_score", "result", "feedback", "needs_review"],
}
RESULT = {
    "type": "object",
    "properties": {
        "exam_title": S, "total_score": N, "max_score": N,
        "questions": {"type": "array", "items": QUESTION},
        "strengths": {"type": "array", "items": S}, "weaknesses": {"type": "array", "items": S},
        "study_advice": {"type": "array", "items": S, "description": "가정에서 도와주실 점"},
        "teacher_notes": {"type": "array", "items": S, "description": "선생님 확인 사항"},
        "parent_summary": {"type": "string", "description": "학부모님께 드리는 3~5문장 요약(존댓말)"},
    },
    "required": ["exam_title", "total_score", "max_score", "questions", "strengths", "weaknesses",
                 "study_advice", "teacher_notes", "parent_summary"],
}
FOLDER = {"type": "string", "description": "폴더 전체 경로"}
TOOLS = [
    ("grader_status", "학습관리 화면 상태(선택한 학생·지침·사진 폴더·문제 폴더·고른 시험지 파일 exam_files), 학생·지침 목록을 본다. 처음에 한 번 호출하라.",
     {}, [], t_status, True),
    ("read_guide", "채점 지침(.md) 전체를 읽는다. 지침의 규칙이 채점 기준이다.", {"name": S}, ["name"], t_read_guide, True),
    ("list_photos", "학생 답안 사진 목록. folder 를 비우면 그 학생의 가장 최근 제출 폴더.",
     {"student": S, "folder": FOLDER}, [], t_list_photos, True),
    ("view_photo", "답안 사진 한 장을 본다(index 1부터).", {"folder": FOLDER, "index": {"type": "integer"}},
     ["folder", "index"], t_view_photo, True),
    ("find_by_code", "출력물 아래 글자 코드(예: 'HG F:3K9Q p37 · P:7K3Q')로 문제은행 파일과 원본 쪽을 찾는다. "
                     "list_photos 가 QR 을 못 읽은 사진에 이 글자가 보일 때 쓴다.",
     {"text": {"type": "string", "description": "사진에서 읽은 코드 글자 그대로"}}, ["text"], t_find_by_code, True),
    ("list_exams", "문제은행의 시험(문제지·답안지 폴더)을 찾는다. hint: 폴더·파일 이름 일부(비우면 전체).",
     {"hint": S}, [], t_list_exams, True),
    ("read_exam_text", "문제지·답안지 파일의 글자를 읽는다(pdf·hwp·hwpx·doc·docx·txt).",
     {"folder": FOLDER, "file": {"type": "string", "description": "파일 이름"}}, ["folder", "file"], t_read_exam_text, True),
    ("view_exam_page", "문제지·답안지의 한 쪽을 이미지로 본다(그림·수식 확인용).",
     {"folder": FOLDER, "file": S, "page": {"type": "integer"}}, ["folder", "file", "page"], t_view_exam_page, True),
    ("save_grading", "채점 결과를 저장하고 재시험지(틀린 문제 원문)·재시험 정답지·학부모 보고서·카톡 메시지를 만든다. "
                     "문제지의 모든 문항을 넣는다. total_score 는 score 합계.",
     {"student": S, "guide": {"type": "string", "description": "사용한 지침 이름"},
      "exam_folder": FOLDER, "photo_folder": FOLDER, "result": RESULT},
     ["student", "guide", "exam_folder", "photo_folder", "result"], t_save_grading, False),
    ("get_record", "채점 기록 한 건(문항별 결과·코멘트·틀린 원인·선생님이 고친 이력 edits)을 읽는다.",
     {"folder": FOLDER}, ["folder"], t_get_record, True),
    ("update_report_text", "채점 기록의 보고서 글(학부모 요약·잘한 점·보완할 점·가정에서 도와주실 점)을 고치고 보고서·카톡 메시지를 다시 만든다. "
                           "문항 결과·점수는 바꾸지 않는다(선생님이 검토 화면에서 고친다).",
     {"folder": FOLDER, "parent_summary": S, "strengths": {"type": "array", "items": S},
      "weaknesses": {"type": "array", "items": S}, "study_advice": {"type": "array", "items": S}},
     ["folder"], t_update_report_text, False),
    ("get_history", "학생의 날짜별 채점 기록(점수·틀린 문항·카톡 전송 여부).",
     {"student": S, "limit": {"type": "integer"}}, ["student"], t_history, True),
    ("save_guide", "채점 지침(.md)을 새로 만들거나 바꾼다. 맨 위 --- 사이에 이름·과목·문제폴더·재시험정답지, 아래에 채점 규칙.",
     {"name": S, "text": S}, ["name", "text"], t_save_guide, False),
    ("show_in_app", "학습관리 화면에 무언가를 연다. what=record(folder 필요)·history(student)·guide(name).",
     {"what": {"type": "string", "enum": ["record", "history", "guide"]}, "folder": FOLDER, "student": S, "name": S},
     ["what"], t_show, True),
]
HANDLERS = {n: fn for n, _, _, _, fn, _ in TOOLS}


def tool_list():
    return [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": r},
             "annotations": {"readOnlyHint": ro}} for n, d, p, r, _, ro in TOOLS]


# ------------------------------------------------------------------ JSON-RPC(stdio)
def handle(msg: dict):
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "grader", "version": VERSION},
                "instructions": "학습관리(학생 답안 사진 채점) 연동. grader_status 로 시작 → read_guide → list_photos/view_photo → "
                                "list_exams/read_exam_text/view_exam_page → save_grading. 카톡은 선생님이 직접 보낸다."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": tool_list()}
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        fn = HANDLERS.get(name)
        if not fn:
            raise LookupError(f"없는 도구: {name}")
        try:
            return {"content": fn(args)}
        except ApiError as e:
            return {"content": text(f"[{e.code}] {e.message}"), "isError": True}
        except KeyError as e:
            return {"content": text(f"인자가 빠졌습니다: {e}"), "isError": True}
    if mid is None:
        return None
    raise LookupError(f"Method not found: {method}")


def main():
    stdout = sys.stdout.buffer
    for line in sys.stdin.buffer:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid = msg.get("id")
        try:
            res = handle(msg)
            if mid is None:
                continue
            out = {"jsonrpc": "2.0", "id": mid, "result": res}
        except LookupError as e:
            if mid is None:
                continue
            out = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": str(e)}}
        except Exception as e:
            if mid is None:
                continue
            out = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
        stdout.write(json.dumps(out, ensure_ascii=False).encode("utf-8") + b"\n")
        stdout.flush()


if __name__ == "__main__":
    main()
