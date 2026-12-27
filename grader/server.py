"""로컬 HTTP 서버: 화면(static)과 /api (화면·MCP 도구가 같이 쓴다). 127.0.0.1 에서만 연다."""
from __future__ import annotations

import json
import os
import logging
import mimetypes
import re
import secrets
import socket
import subprocess
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import claude_runner, docloader, service, sigma, storage
from .config import (SERVER_FILE, STATIC_DIR, VERSION, Settings, ensure_folders, load_settings,
                     save_settings)
from .guidelines import find_guide, list_guides, new_guide, with_common
from .models import GradingResult

log = logging.getLogger("grader")


class ApiError(Exception):
    def __init__(self, status: int, message: str, code: str = "ERROR"):
        super().__init__(message)
        self.status, self.message, self.code = status, message, code


class App:
    def __init__(self):
        self.s: Settings = load_settings()
        ensure_folders(self.s)
        self.url = ""
        self.ui_state: dict = {}
        self.ui_seen = 0.0
        self.commands: list[dict] = []
        self.cmd_seq = int(time.time())
        self.lock = threading.Lock()
        self.embed = None      # desktop.py 가 창을 만들면 EmbeddedBrowser
        self.sigma_key = secrets.token_urlsafe(24)   # /api/sigma/mcp 는 이 키를 아는 Claude 만

    def push(self, cmd: dict):
        with self.lock:
            self.cmd_seq += 1
            self.commands.append({**cmd, "id": self.cmd_seq})
            self.commands = self.commands[-100:]


APP: App | None = None
ROUTES: list[tuple[str, re.Pattern, callable]] = []


def route(method: str, pattern: str):
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn))
        return fn
    return deco


def _student(name: str) -> storage.Student:
    name = name.strip()
    if not name:
        raise ApiError(400, "학생 이름이 없습니다.")
    return storage.load_student(APP.s.students, name)


def _folder(p: str) -> Path:
    path = Path(p)
    if not service.allowed_path(APP.s, path) or not path.exists():
        raise ApiError(404, f"폴더가 없습니다: {p}")
    return path


def _record_summary(h: storage.HistoryItem) -> dict:
    r = h.record
    d = {"folder": str(h.folder), "date": h.date, "exam": h.exam, "score": h.score_text,
         "percent": h.percent, "error": h.error, "files": {}}
    for k, f in (("report", storage.REPORT_FILE), ("retest", storage.RETEST_FILE),
                 ("answer", storage.RETEST_ANSWER_FILE), ("kakao", storage.KAKAO_FILE)):
        d["files"][k] = bool(h.file(f))
    if r:
        d.update(title=r.result.exam_title, guide=r.meta.guide, wrong=[q.number for q in r.wrong],
                 review=[q.number for q in r.pending_review],
                 checked=[q.number for q in r.result.questions if q.teacher_checked],
                 reviewed_at=r.meta.reviewed_at, stale=r.meta.outputs_stale,
                 kakao_sent=r.meta.kakao_sent, kakao_sent_at=r.meta.kakao_sent_at)
    return d


# ================================================================== 기본
@route("GET", "/api/health")
def health(q, b):
    return {"ok": True, "app": "grader", "version": VERSION}


@route("GET", "/api/settings")
def get_settings(q, b):
    return APP.s.public()


@route("PUT", "/api/settings")
def put_settings(q, b):
    new = {}                       # 모두 확인한 뒤에 한꺼번에 바꾼다
    for k, v in (b or {}).items():
        if k in Settings.__dataclass_fields__ and k != "extra":
            cur = getattr(APP.s, k)
            if isinstance(cur, bool):
                v = v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "on", "예")
            elif isinstance(cur, int):
                try:
                    v = int(float(v))
                except (TypeError, ValueError):
                    raise ApiError(400, f"'{k}' 은(는) 숫자여야 합니다.")
                if k == "print_dpi" and not 72 <= v <= 600:
                    raise ApiError(400, "일부 출력 해상도는 72~600 dpi 사이로 정하세요.")
                if k == "print_keep_days" and not 0 <= v <= 3650:
                    raise ApiError(400, "보관 일수는 0(지우지 않음)~3650 사이로 정하세요.")
            elif k == "print_out_dir":
                v = str(v or "").strip().strip('"')
                if v:
                    d = Path(v)
                    if not d.is_absolute():
                        raise ApiError(400, "보관 폴더는 C:\\… 처럼 전체 경로로 적으세요.")
                    try:
                        d.mkdir(parents=True, exist_ok=True)
                    except OSError as e:
                        raise ApiError(400, f"보관 폴더를 만들 수 없습니다: {e}")
            new[k] = v
    for k, v in new.items():
        setattr(APP.s, k, v)
    save_settings(APP.s)
    ensure_folders(APP.s)
    return APP.s.public()


@route("POST", "/api/setup/default")
def setup_default(q, b):
    """설정 → 기본설정: 내려받은 폴더(<프로그램 폴더>\\data)를 작업 폴더로 정하고 기본 폴더·지침을 만든다."""
    from . import updater
    r = updater.default_setup(APP.s, shortcut=bool((b or {}).get("shortcut", True)))
    if (b or {}).get("plugin"):
        r["steps"].append({"step": "Claude 플러그인", **_plugin_summary()})
    r["settings"] = APP.s.public()
    return r


def _plugin_summary() -> dict:
    try:
        p = claude_runner.install_plugin(APP.s)
        return {"ok": p["ok"], "output": "\n".join(f"{x['step']}: {'성공' if x['ok'] else '실패'}" for x in p["steps"])}
    except Exception as e:
        return {"ok": False, "output": str(e)}


@route("GET", "/api/update/check")
def update_check(q, b):
    from . import updater
    return updater.check()


@route("POST", "/api/update/apply")
def update_apply(q, b):
    from . import updater
    try:
        return updater.apply()
    except RuntimeError as e:
        raise ApiError(400, str(e))
    except Exception as e:
        raise ApiError(500, f"갱신하지 못했습니다(자료는 그대로입니다): {e}")


@route("POST", "/api/update/restart")
def update_restart(q, b):
    from . import updater
    updater.restart()
    return {"ok": True}


@route("POST", "/api/open")
def open_file(q, b):
    service.open_path(APP.s, Path(b["path"]))
    return {"ok": True}


# ================================================================== 프로그램 안 웹 화면 (SIGMA)
def _web_url(u: str) -> str:
    u = (u or "").strip() or APP.s.sigma_url
    if not u.lower().startswith(("http://", "https://")):
        u = "https://" + u
    return u


@route("GET", "/api/web/state")
def web_state(q, b):
    return APP.embed.state() if APP.embed else {"embedded": False}


@route("POST", "/api/web/show")
def web_show(q, b):
    if not APP.embed:
        return {"embedded": False}
    APP.embed.show(b.get("rect") or {}, _web_url(b["url"]) if b.get("url") is not None else "")
    return APP.embed.state()


@route("POST", "/api/web/hide")
def web_hide(q, b):
    if APP.embed:
        APP.embed.hide()
    return {"ok": True}


@route("POST", "/api/web/close")
def web_close(q, b):
    if APP.embed:
        APP.embed.close()
    return {"ok": True}


@route("POST", "/api/web/nav")
def web_nav(q, b):
    if APP.embed:
        APP.embed.nav(b.get("act", ""), _web_url(b.get("url", "")) if b.get("act") == "go" else "")
    return {"ok": True}


@route("POST", "/api/web/external")
def web_external(q, b):
    """기본 브라우저로 열기 (새 창)."""
    os.startfile(_web_url(b.get("url", "")))
    return {"ok": True}


# ================================================================== 학생
@route("GET", "/api/students")
def students(q, b):
    names = set(storage.list_students(APP.s.students))
    if APP.s.inbox.exists():
        names |= {p.name for p in APP.s.inbox.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))}
    out = []
    for n in sorted(names):
        st = storage.load_student(APP.s.students, n)
        hist = storage.history(st)
        subs = service.submissions(APP.s, n)
        out.append({"name": n, "info": st.info, "records": len(hist),
                    "last": hist[0].date if hist else "", "last_score": hist[0].percent if hist else None,
                    "new_photos": subs[0]["name"] if subs else ""})
    return out


@route("POST", "/api/students")
def add_student(q, b):
    st = _student(b.get("name", ""))
    (APP.s.inbox / st.name).mkdir(parents=True, exist_ok=True)
    return {"name": st.name}


@route("POST", "/api/students/import")
def import_students(q, b):
    import base64
    text = storage.decode_text(base64.b64decode(b["b64"]))
    return storage.import_students_csv(APP.s.students, text)


@route("POST", "/api/students/(?P<name>[^/]+)/kakao")
def student_kakao(q, b, name):
    from . import kakao as kk
    st = _student(name)
    n = service.kakao_name(st.info)
    try:
        return kk.open_chat(n, APP.s.kakao_exe)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "message": f"카카오톡 대화창을 열지 못했습니다: {e}"}


@route("GET", "/api/students/(?P<name>[^/]+)")
def get_student(q, b, name):
    st = _student(name)
    return {"name": st.name, "info": st.info, "fields": storage.INFO_FIELDS,
            "submissions": service.submissions(APP.s, st.name)}


@route("PUT", "/api/students/(?P<name>[^/]+)")
def put_student(q, b, name):
    st = _student(name)
    st.info.update({k: str(v) for k, v in (b.get("info") or {}).items()})
    storage.save_student(st)
    return {"ok": True}


@route("POST", "/api/students/(?P<name>[^/]+)/inbox")
def make_inbox(q, b, name):
    from datetime import date
    d = APP.s.inbox / name / (b.get("date") or date.today().isoformat())
    d.mkdir(parents=True, exist_ok=True)
    service.open_path(APP.s, d)
    return {"folder": str(d)}


@route("GET", "/api/students/(?P<name>[^/]+)/history")
def history(q, b, name):
    return [_record_summary(h) for h in storage.history(_student(name))]


@route("GET", "/api/thumb")
def thumb(q, b):
    p = Path(q["path"])
    if not service.allowed_path(APP.s, p) or p.suffix.lower() not in docloader.IMAGE_EXT:
        raise ApiError(404, "없는 사진")
    return ("image/jpeg", docloader.thumbnail_bytes(p, int(q.get("side", 360))))


# ================================================================== 지침
@route("GET", "/api/guides")
def guides(q, b):
    return [{"name": g.path.stem, "title": g.name, "subject": g.get("과목"), "exam": g.get("문제폴더")}
            for g in list_guides(APP.s.guides)]


@route("GET", "/api/guides/(?P<name>[^/]+)")
def get_guide(q, b, name):
    if name.startswith("_"):            # 공통 규칙·양식: 목록에는 없지만 편집은 된다
        p = APP.s.guides / f"{name}.md"
        if not p.exists():
            raise ApiError(404, "없는 지침")
        return {"name": name, "text": p.read_text(encoding="utf-8-sig"), "path": str(p)}
    g = find_guide(APP.s.guides, name)
    return {"name": g.path.stem, "text": g.full_text, "path": str(g.path)}


@route("PUT", "/api/guides/(?P<name>[^/]+)")
def put_guide(q, b, name):
    path = APP.s.guides / f"{name}.md"
    if not path.exists():
        raise ApiError(404, "없는 지침")
    path.write_text(b["text"], encoding="utf-8")
    return {"ok": True}


@route("POST", "/api/guides")
def add_guide(q, b):
    name = b["name"].strip()
    if b.get("copy_from"):
        src = find_guide(APP.s.guides, b["copy_from"]).full_text
        path = APP.s.guides / f"{name}.md"
        if path.exists():
            raise ApiError(409, "같은 이름의 지침이 있습니다.")
        path.write_text(re.sub(r"^이름:.*$", f"이름: {name}", src, count=1, flags=re.M), encoding="utf-8")
    else:
        try:
            path = new_guide(APP.s.guides, name)
        except FileExistsError:
            raise ApiError(409, "같은 이름의 지침이 있습니다.")
    return {"name": path.stem}


@route("DELETE", "/api/guides/(?P<name>[^/]+)")
def del_guide(q, b, name):
    (APP.s.guides / f"{name}.md").unlink(missing_ok=True)
    return {"ok": True}


# ================================================================== 문제은행
@route("GET", "/api/exams")
def exams(q, b):
    return service.exam_list(APP.s, q.get("hint", ""))


@route("GET", "/api/exams/tree")
def exams_tree(q, b):
    from . import exams as exams_mod
    return exams_mod.bank_tree(APP.s.exams)


# ---------------------------------------------------------------- 출력물 QR·코드 (stamp.py)
def _registry():
    from . import stamp
    return stamp.Registry(APP.s.root, APP.s.exams)


def _photo_codes(folder: Path) -> list[dict]:
    """사진마다 읽은 출력 코드 → [{photo, codes:[{file_id,page,print_id,file,folder,name,found}]}]"""
    from . import stamp
    reg = _registry()
    return [{"photo": p.name, "codes": stamp.describe(reg, stamp.read_photo(p))} for p in docloader.list_images(folder)]


def _codes_summary(items: list[dict]) -> list[dict]:
    """사진들의 코드를 파일별로 묶는다: [{file, folder, name, file_id, pages:[..], photos:[..]}]"""
    by: dict[str, dict] = {}
    for it in items:
        for c in it["codes"]:
            g = by.setdefault(c["file_id"], {"file_id": c["file_id"], "file": c["file"], "folder": c["folder"],
                                             "name": c["name"], "found": c["found"], "pages": [], "photos": [], "print_ids": [],
                                             "students": [], "notes": [], "problems": []})
            if c.get("student") and c["student"] not in g["students"]:
                g["students"].append(c["student"])
            if c.get("note") and c["note"] not in g["notes"]:
                g["notes"].append(c["note"])
            for x in c.get("problems") or []:                       # 문제만 골라 뽑은 출력
                if x not in g["problems"]:
                    g["problems"].append(x)
            for n in [c["page"], *(x["page"] for x in c.get("problems") or [])]:
                if n not in g["pages"]:
                    g["pages"].append(n)
            if it["photo"] not in g["photos"]:
                g["photos"].append(it["photo"])
            if c.get("print_id") and c["print_id"] not in g["print_ids"]:
                g["print_ids"].append(c["print_id"])
    for g in by.values():
        g["pages"].sort()
    return list(by.values())


@route("GET", "/api/photos/codes")
def photo_codes(q, b):
    from . import stamp
    folder = _folder(q["folder"])
    items = _photo_codes(folder)
    return {"decoder": stamp.decoder_ok(), "photos": items, "files": _codes_summary(items)}


@route("GET", "/api/mcp/code")
def mcp_code(q, b):
    """사진 아래 글자 'HG F:3K9Q p37 · P:7K3Q' 로 찾기 (QR 을 못 읽었을 때)."""
    from . import stamp
    reg = _registry()
    text = q.get("text", "")
    c = stamp.parse(text)
    if not c:
        m = re.search(r"P\s*[:：]?\s*([23456789A-HJ-NP-Z]{4})", text, re.I)
        pr = reg.get_print(m[1]) if m else None
        if not pr:
            raise ApiError(404, f"코드를 알아볼 수 없습니다: '{text}' (예: F:3K9Q p37 · P:7K3Q)")
        f = reg.resolve_file(pr["file_id"])
        return {"print": pr, "file": str(f) if f else "", "folder": str(f.parent) if f else "", "name": f.name if f else ""}
    return stamp.describe(reg, [c])[0]


# ---------------------------------------------------------------- 일부 출력 (큰 PDF 에서 쪽만 뽑기)
def _bank_file(path: str) -> Path:
    p = Path(path or "")
    if not service.allowed_path(APP.s, p) or not p.is_file():
        raise ApiError(404, f"파일이 없습니다: {p}")
    return p


@route("GET", "/api/exams/pages")
def exam_pages(q, b):
    from . import printout
    p = _bank_file(q.get("path"))
    try:
        return {"pages": printout.page_count(p), "size": p.stat().st_size, "name": p.name}
    except ValueError as e:
        raise ApiError(400, str(e))


@route("GET", "/api/exams/page_thumb")
def exam_page_thumb(q, b):
    from . import printout
    p = _bank_file(q.get("path"))
    try:
        return ("image/jpeg", printout.page_thumb(p, int(q.get("page", 1)), min(int(q.get("side", 260)), 1600)))
    except ValueError as e:
        raise ApiError(400, str(e))


@route("GET", "/api/exams/problems")
def exam_problems(q, b):
    """쪽에서 찾은 문제 네모: {page, w, h, items:[{no, box, stem?}], manual, text}"""
    from . import problems
    p = _bank_file(q.get("path"))
    try:
        return problems.find(p, int(q.get("page", 1)), _registry())
    except ValueError as e:
        raise ApiError(400, str(e))


@route("POST", "/api/exams/problems")
def exam_problems_save(q, b):
    """직접 고친 네모 저장. b: path, page, items([{no, box, stem?}] | null = 자동으로 되돌리기)"""
    from . import problems
    p = _bank_file(b.get("path"))
    try:
        problems.save_page(_registry(), p, int(b.get("page") or 0), b.get("items"))
        return problems.find(p, int(b["page"]), _registry())
    except ValueError as e:
        raise ApiError(400, str(e))


@route("POST", "/api/exams/extract")
def exam_extract(q, b):
    """b: path, pages('3-7,10') 또는 items([{page, no, box, stem?}] 문제만 모으기) + cols(1|2)·space(풀이 여백 mm)·header({title, sub, unit, guide} 머리글),
    light(bool), then('open'|'print'|'folder'|'')"""
    from . import printout
    p = _bank_file(b.get("path"))
    try:
        stamp_on = APP.s.print_stamp if b.get("stamp") is None else bool(b.get("stamp"))
        out_dir = APP.s.print_dir
        from . import stamp
        tpl = b.get("footer")
        if tpl is None:
            tpl = APP.s.print_footer
        elif tpl != APP.s.print_footer:                 # 마지막으로 쓴 틀을 기억
            APP.s.print_footer = tpl
            save_settings(APP.s)
        names = [str(x).strip() for x in (b.get("students") or []) if str(x).strip()]
        mk = lambda st: {"student": st, "note": stamp.note_text(tpl, st, APP.s.academy_name, APP.s.teacher_name)}
        copies = [mk(st) for st in dict.fromkeys(names)] or [mk("")]
        args = (out_dir, bool(b.get("light")), int(b.get("dpi") or APP.s.print_dpi), _registry() if stamp_on else None)
        kw = {"keep_days": APP.s.print_keep_days, "copies": copies,
              "legacy": out_dir.resolve() == (APP.s.root / "출력").resolve()}
        if b.get("items") is not None:
            r = printout.extract_items(p, b["items"], *args, **kw, cols=b.get("cols") or 2, space=printout.SPACE_MM if b.get("space") is None else b["space"],
                                       header={**b["header"], "academy": APP.s.academy_name} if isinstance(b.get("header"), dict) else None)
        else:
            r = printout.extract(p, b.get("pages", ""), *args, **kw)
    except ValueError as e:
        raise ApiError(400, str(e))
    then = b.get("then") or ""
    out = Path(r["file"])
    r["message"] = ""
    if then == "print":
        try:
            os.startfile(str(out), "print")   # noqa: S606  기본 PDF 프로그램의 '인쇄'
            r["message"] = "프린터로 보냈습니다."
        except OSError:
            os.startfile(str(out))            # noqa: S606  인쇄 동작이 없는 PDF 프로그램이면 열어서 Ctrl+P
            r["message"] = "기본 PDF 프로그램이 바로 인쇄를 지원하지 않아 파일을 열었습니다. Ctrl+P 로 인쇄하세요."
    elif then == "open":
        os.startfile(str(out))                # noqa: S606
    elif then == "folder":
        subprocess.Popen(["explorer", "/select,", str(out)])
    return r


# ================================================================== 기록
@route("GET", "/api/record")
def record(q, b):
    folder = _folder(q["folder"])
    rec = storage.load_record(folder)
    h = storage.HistoryItem(folder, rec)
    return {"summary": _record_summary(h), "record": rec.model_dump()}


@route("POST", "/api/record/rebuild")
def rebuild(q, b):
    files = service.build_outputs(APP.s, _folder(b["folder"]))
    return {k: str(v) for k, v in files.items()}


@route("POST", "/api/record/kakao")
def kakao(q, b):
    return service.kakao(APP.s, _folder(b["folder"]))


@route("POST", "/api/record/sent")
def sent(q, b):
    storage.mark_kakao_sent(_folder(b["folder"]))
    return {"ok": True}


@route("POST", "/api/record/open")
def record_open(q, b):
    folder = _folder(b["folder"])
    name = {"report": storage.REPORT_FILE, "retest": storage.RETEST_FILE, "answer": storage.RETEST_ANSWER_FILE,
            "kakao": storage.KAKAO_FILE, "folder": ""}[b["file"]]
    service.open_path(APP.s, folder / name if name else folder)
    return {"ok": True}


# ================================================================== 선생님 검토
def _rec_folder(p: str) -> Path:
    folder = _folder(p)
    if not folder.resolve().is_relative_to(APP.s.students.resolve()):
        raise ApiError(400, "기록 폴더가 아닙니다.")
    return folder


def _svc(fn, *a):
    try:
        return fn(*a)
    except service.ServiceError as e:
        raise ApiError(400, str(e))
    except ValueError as e:      # pydantic 검증 오류
        raise ApiError(400, f"값이 올바르지 않습니다: {e}")


@route("GET", "/api/review/pending")
def review_pending(q, b):
    return service.pending_reviews(APP.s)


@route("POST", "/api/record/question")
def record_question(q, b):
    folder = _rec_folder(b["folder"])
    rec = _svc(service.update_question, folder, b["number"], b.get("changes") or {})
    return {"summary": _record_summary(storage.HistoryItem(folder, rec)), "record": rec.model_dump()}


@route("POST", "/api/record/text")
def record_text(q, b):
    folder = _rec_folder(b["folder"])
    rec = _svc(service.update_texts, folder, b.get("changes") or {})
    return {"summary": _record_summary(storage.HistoryItem(folder, rec)), "record": rec.model_dump()}


@route("POST", "/api/record/finish")
def record_finish(q, b):
    folder = _rec_folder(b["folder"])
    return {"files": _svc(service.finish_review, APP.s, folder)}


@route("GET", "/api/record/figure")
def record_figure(q, b):
    data = service.figure_jpeg(_rec_folder(q["folder"]), q["number"])
    if not data:
        raise ApiError(404, "그림 출처를 찾지 못했습니다.")
    return ("image/jpeg", data)


@route("DELETE", "/api/record")
def record_delete(q, b):
    import shutil
    folder = _folder(q["folder"])
    if not folder.is_relative_to(APP.s.students):
        raise ApiError(400, "기록 폴더가 아닙니다.")
    shutil.rmtree(folder)
    return {"ok": True}


# ================================================================== 화면 ↔ Claude(MCP) 연결
@route("PUT", "/api/bridge/state")
def bridge_put(q, b):
    APP.ui_state = b or {}
    APP.ui_seen = time.time()
    return {"ok": True}


@route("GET", "/api/bridge/state")
def bridge_get(q, b):
    return {**APP.ui_state, "ui_connected": time.time() - APP.ui_seen < 5}


@route("GET", "/api/bridge/commands")
def bridge_cmds(q, b):
    after = float(q.get("after", 0))
    with APP.lock:
        return {"seq": APP.cmd_seq, "commands": [c for c in APP.commands if c["id"] > after]}


@route("POST", "/api/bridge/commands")
def bridge_add(q, b):
    APP.push(b)
    return {"ok": True}


# ================================================================== MCP 도구용
@route("GET", "/api/mcp/status")
def mcp_status(q, b):
    st = bridge_get(q, b)
    return {"app": "학습관리", "version": VERSION, "data_root": str(APP.s.root),
            "ui_connected": st.get("ui_connected"), "screen": APP.ui_state,
            "students": storage.list_students(APP.s.students),
            "guides": [g.path.stem for g in list_guides(APP.s.guides)]}


@route("GET", "/api/mcp/guide")
def mcp_guide(q, b):
    g = find_guide(APP.s.guides, q["name"])
    return {"name": g.path.stem, "text": with_common(APP.s.guides, g)}


@route("GET", "/api/mcp/photos")
def mcp_photos(q, b):
    student = q.get("student", "")
    folder = Path(q["folder"]) if q.get("folder") else service.default_photo_dir(APP.s, student)
    if not service.allowed_path(APP.s, folder):
        raise ApiError(400, "작업 폴더 밖입니다.")
    try:
        items = _photo_codes(folder)
    except Exception as e:  # noqa: BLE001  QR 을 못 읽어도 채점은 계속
        log.warning("QR 읽기 실패: %s", e)
        items = []
    return {"folder": str(folder), "photos": [p.name for p in docloader.list_images(folder)],
            "codes": _codes_summary(items), "photo_codes": {i["photo"]: i["codes"] for i in items if i["codes"]},
            "other_submissions": [x["folder"] for x in service.submissions(APP.s, student)][:10] if student else []}


@route("GET", "/api/mcp/photo")
def mcp_photo(q, b):
    folder = Path(q["folder"])
    photos = docloader.list_images(folder)
    i = int(q.get("index", 1))
    if not service.allowed_path(APP.s, folder) or not 1 <= i <= len(photos):
        raise ApiError(404, f"사진 번호는 1~{len(photos)} 입니다.")
    return {"name": photos[i - 1].name, "index": i, "count": len(photos), "jpeg_b64": docloader.photo_b64(photos[i - 1])}


def _exam_file(q) -> Path:
    folder = Path(q["folder"])
    f = folder / q["file"]
    if not service.allowed_path(APP.s, f) or not f.exists():
        raise ApiError(404, f"파일이 없습니다: {f}")
    return f


@route("GET", "/api/mcp/exam_text")
def mcp_exam_text(q, b):
    f = _exam_file(q)
    return {"file": f.name, "pages": docloader.page_count(f), "text": docloader.extract_text(f)}


@route("GET", "/api/mcp/exam_page")
def mcp_exam_page(q, b):
    f = _exam_file(q)
    page = int(q.get("page", 1))
    return {"file": f.name, "page": page, "pages": docloader.page_count(f), "jpeg_b64": docloader.page_image_b64(f, page)}


@route("GET", "/api/mcp/schema")
def mcp_schema(q, b):
    return GradingResult.model_json_schema()


@route("POST", "/api/mcp/save_grading")
def mcp_save(q, b):
    out = service.save_result(APP.s, b["student"], b["guide"], b["exam_folder"], b.get("photo_folder", ""), b["result"])
    APP.push({"op": "record_saved", "student": b["student"], "folder": out["folder"]})
    return out


@route("GET", "/api/mcp/history")
def mcp_history(q, b):
    return [_record_summary(h) for h in storage.history(_student(q["student"]))][: int(q.get("limit", 20))]


@route("GET", "/api/mcp/record")
def mcp_record(q, b):
    folder = _rec_folder(q["folder"])
    rec = storage.load_record(folder)
    return {"folder": str(folder), "meta": {k: v for k, v in rec.meta.model_dump().items() if k != "photos"},
            "result": rec.result.model_dump()}


@route("POST", "/api/mcp/record_text")
def mcp_record_text(q, b):
    folder = _rec_folder(b["folder"])
    rec = _svc(service.update_texts, folder, b.get("changes") or {}, "Claude")
    files = service.build_outputs(APP.s, folder)
    APP.push({"op": "record_saved", "student": rec.meta.student, "folder": str(folder),
              "msg": f"Claude 가 {rec.meta.student} 보고서 글을 다시 썼습니다. 보고서·카톡 메시지에 반영했습니다."})
    return {"ok": True, "files": {k: str(v) for k, v in files.items()}}


@route("POST", "/api/mcp/guide")
def mcp_save_guide(q, b):
    name = b["name"].strip().removesuffix(".md")
    path = APP.s.guides / f"{name}.md"
    if not re.match(r"^[^\\/:*?\"<>|]+$", name):
        raise ApiError(400, "지침 이름에 쓸 수 없는 글자가 있습니다.")
    path.write_text(b["text"], encoding="utf-8")
    APP.push({"op": "guides_changed", "name": name})
    return {"path": str(path)}


@route("POST", "/api/mcp/show")
def mcp_show(q, b):
    APP.push({"op": "show", **b})
    return {"ok": True}


# ================================================================== Claude 대화 패널
@route("GET", "/api/claude/status")
def claude_status(q, b):
    return claude_runner.status(APP.s, force=q.get("force") == "1")


@route("PUT", "/api/claude/model")
def claude_model(q, b):
    APP.s.claude_model = b.get("model", "")
    save_settings(APP.s)
    return {"ok": True}


@route("POST", "/api/claude/chat")
def claude_chat(q, b):
    try:
        run = claude_runner.start_chat(APP.s, APP.url, b["message"], b.get("session"), APP.sigma_key)
    except RuntimeError as e:
        raise ApiError(400, str(e))
    return {"run": run.id}


@route("GET", "/api/claude/chat/(?P<rid>[^/]+)")
def claude_poll(q, b, rid):
    r = claude_runner.poll(rid, int(q.get("after", 0)))
    if r is None:
        raise ApiError(404, "없는 실행")
    return r


@route("POST", "/api/claude/chat/(?P<rid>[^/]+)/stop")
def claude_stop(q, b, rid):
    claude_runner.stop(rid)
    return {"ok": True}


@route("POST", "/api/claude/install-plugin")
def claude_install(q, b):
    return claude_runner.install_plugin(APP.s)



# ================================================================== Sigma 학원관리 (로컬 Claude 로 조회·관리)
def _sigma(fn, *a, **k):
    try:
        return fn(*a, **k)
    except sigma.SigmaError as e:
        raise ApiError(400, str(e), "SIGMA")


@route("GET", "/api/sigma/status")
def sigma_status(q, b):
    d = sigma.status(check=q.get("check") == "1")
    d["allow_write"] = APP.s.sigma_allow_write
    d["quick"] = [{"name": n, "label": l} for n, l in sigma.QUICK]
    return d


@route("POST", "/api/sigma/login")
def sigma_login(q, b):
    c = sigma.load()
    url = (b or {}).get("url") or (c or {}).get("url") or sigma.origin(APP.s.sigma_url)
    inside = bool((b or {}).get("embedded")) and APP.embed is not None   # 프로그램 안 SIGMA 화면에서 승인
    return {**_sigma(sigma.start_login, sigma.origin(url), None if inside else os.startfile), "embedded": inside}


@route("POST", "/api/sigma/login/cancel")
def sigma_login_cancel(q, b):
    sigma.cancel_login()
    return sigma.LOGIN.public()


@route("POST", "/api/sigma/logout")
def sigma_logout(q, b):
    sigma.logout()
    return {"ok": True}


@route("GET", "/api/sigma/tools")
def sigma_tools(q, b):
    ts = _sigma(sigma.tools, force=q.get("force") == "1")
    return [{"name": t["name"], "title": t.get("title") or "", "description": t.get("description") or "",
             "read_only": (t.get("annotations") or {}).get("readOnlyHint") is not False,
             "schema": t.get("inputSchema") or {}} for t in ts]


@route("POST", "/api/sigma/call")
def sigma_call(q, b):
    name, args = b["name"], b.get("args") or {}
    if name == "sigma_login":
        raise ApiError(400, "연결은 '연결' 버튼으로 하세요.")
    t = next((t for t in _sigma(sigma.tools) if t["name"] == name), None)
    if not t:
        raise ApiError(404, f"도구가 없습니다(또는 권한 밖): {name}")
    if (t.get("annotations") or {}).get("readOnlyHint") is False:
        if not APP.s.sigma_allow_write:
            raise ApiError(403, "Sigma 데이터 변경이 꺼져 있습니다. 학원관리 화면에서 '변경 허용'을 켜세요.")
        if name == "apply_change" and not b.get("confirmed"):
            raise ApiError(400, "실행 전에 확인이 필요합니다.")
    return _sigma(sigma.call, name, args)


@route("PUT", "/api/sigma/write")
def sigma_write(q, b):
    APP.s.sigma_allow_write = bool(b.get("allow"))
    save_settings(APP.s)
    return {"allow_write": APP.s.sigma_allow_write}


# ================================================================== HTTP
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status: int, body: bytes, ctype: str):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data):
        self._send(status, json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _sigma_mcp(self, method: str):
        """Claude Code 의 MCP(HTTP) 요청을 Sigma /mcp 로 전달한다. 토큰은 여기서 붙인다(Claude 에게 주지 않는다)."""
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        if not secrets.compare_digest(self.headers.get("X-Grader-Key") or "", APP.sigma_key):
            return self._json(403, {"error": "forbidden"})
        if method != "POST":                     # 서버→클라이언트 SSE 스트림은 쓰지 않는다
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        try:
            msg = json.loads(body or b"{}")
        except ValueError:
            return self._json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON 파싱 오류"}})
        try:
            st, hd, out = sigma.forward(body, self.headers.get("Mcp-Session-Id"))
        except sigma.SigmaError as e:
            rid = msg.get("id") if isinstance(msg, dict) else None
            if rid is None:
                return self._send(202, b"", "application/json")
            if isinstance(msg, dict) and msg.get("method") == "tools/call":
                res = {"content": [{"type": "text", "text": f"{e}\n(학습관리의 Σ 학원관리 화면에서 다시 연결하세요)"}], "isError": True}
                return self._json(200, {"jsonrpc": "2.0", "id": rid, "result": res})
            return self._json(200, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": str(e)}})
        self.send_response(st)
        self.send_header("Content-Type", hd.get("content-type", "application/json"))
        if hd.get("mcp-session-id"):
            self.send_header("Mcp-Session-Id", hd["mcp-session-id"])
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def _dispatch(self, method: str):
        u = urlparse(self.path)
        path = unquote(u.path)
        if path == "/api/sigma/mcp":
            return self._sigma_mcp(method)
        if method == "GET" and not path.startswith("/api/"):
            return self._static(path)
        q = {k: v[-1] for k, v in parse_qs(u.query).items()}
        body = None
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8"))
            except ValueError:
                return self._json(400, {"code": "BAD_JSON", "message": "잘못된 요청"})
        for m, rx, fn in ROUTES:
            if m != method:
                continue
            mt = rx.match(path)
            if mt:
                try:
                    res = fn(q, body, **mt.groupdict())
                    if isinstance(res, tuple):
                        return self._send(200, res[1], res[0])
                    return self._json(200, res)
                except ApiError as e:
                    return self._json(e.status, {"code": e.code, "message": e.message})
                except (FileNotFoundError, service.ServiceError, ValueError, KeyError) as e:
                    msg = f"값이 빠졌습니다: {e}" if isinstance(e, KeyError) else str(e)
                    return self._json(400, {"code": "ERROR", "message": msg})
                except Exception as e:
                    log.error("%s %s\n%s", method, path, traceback.format_exc())
                    return self._json(500, {"code": "INTERNAL", "message": f"{type(e).__name__}: {e}"})
        self._json(404, {"code": "NOT_FOUND", "message": f"없는 주소: {path}"})

    def _static(self, path: str):
        if path in ("", "/"):
            path = "/index.html"
        rel = path.removeprefix("/static/").lstrip("/")
        f = (STATIC_DIR / rel).resolve()
        if not f.is_relative_to(STATIC_DIR.resolve()) or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(200, f.read_bytes(), ctype)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")


def free_port(preferred: int = 8891) -> int:
    for port in (preferred, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise OSError("빈 포트가 없습니다.")


def start(port: int | None = None) -> str:
    """서버를 백그라운드 스레드로 시작하고 주소를 돌려준다."""
    global APP
    APP = App()
    port = port or free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    APP.url = f"http://127.0.0.1:{port}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    SERVER_FILE.parent.mkdir(parents=True, exist_ok=True)
    SERVER_FILE.write_text(json.dumps({"url": APP.url, "version": VERSION}), encoding="utf-8")
    return APP.url
