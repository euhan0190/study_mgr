"""채점 결과 저장·결과물 만들기·카톡 준비 (화면과 MCP 도구가 같이 쓴다)."""
from __future__ import annotations

import logging
import os
import subprocess
from datetime import datetime
from pathlib import Path

from . import docloader, exams as exams_mod, pdfout, storage
from .config import Settings
from .guidelines import find_guide
from .models import ERROR_TYPES, GradingResult, Question, Record, RecordMeta


log = logging.getLogger(__name__)


class ServiceError(RuntimeError):
    pass


# ---------------------------------------------------------------- 제출 사진
def submissions(s: Settings, student: str) -> list[dict]:
    """제출함/<학생>/ 아래 사진 폴더 목록(최신순). 학생 폴더 바로 아래 사진도 하나의 묶음."""
    base = s.inbox / student
    out = []
    if not base.exists():
        return out
    dirs = [p for p in base.iterdir() if p.is_dir() and not p.name.startswith(".")]
    for d in [base, *dirs]:
        photos = docloader.list_images(d)
        if photos:
            out.append({"folder": str(d), "name": d.name if d != base else "(학생 폴더)",
                        "photos": [str(p) for p in photos],
                        "mtime": max(p.stat().st_mtime for p in photos)})
    out.sort(key=lambda x: (x["name"] if x["name"][0].isdigit() else "", x["mtime"]), reverse=True)
    return out


def default_photo_dir(s: Settings, student: str) -> Path:
    subs = submissions(s, student)
    if not subs:
        raise ServiceError(f"제출함에 '{student}' 학생 사진이 없습니다: {s.inbox / student}")
    return Path(subs[0]["folder"])


# ---------------------------------------------------------------- 채점 결과 저장
def save_result(s: Settings, student: str, guide: str, exam_folder: str, photo_dir: str,
                result: dict) -> dict:
    res = GradingResult.model_validate(result)
    exam_path = Path(exam_folder)
    if not exam_path.exists():
        raise ServiceError(f"시험 폴더가 없습니다: {exam_folder}")
    photos = docloader.list_images(Path(photo_dir)) if photo_dir else []
    checks = check_result(res, exam_path, photos)
    res.teacher_notes = [n for n in res.teacher_notes if not n.startswith(CHECK_TAG)] + [CHECK_TAG + c for c in checks]
    st = storage.load_student(s.students, student)
    exam_name = exam_path.relative_to(s.exams).as_posix() if exam_path.is_relative_to(s.exams) else exam_path.name
    folder = storage.new_record_dir(st, exam_path.name)
    rec = Record(meta=RecordMeta(student=student, date=datetime.now().strftime("%Y-%m-%d"),
                                 exam_name=exam_name, exam_folder=str(exam_path), guide=guide,
                                 photos=[str(p) for p in photos], engine="claude-code"),
                 result=res)
    storage.save_record(rec, folder)
    files = build_outputs(s, folder)
    return {"folder": str(folder), "total_score": res.total_score, "max_score": res.max_score,
            "wrong": [q.number for q in rec.wrong],
            "needs_review": [q.number for q in res.questions if q.needs_review],
            "auto_checks": checks,
            "files": {k: str(v) for k, v in files.items()}}


# ---------------------------------------------------------------- 자동 점검 (신뢰성)
CHECK_TAG = "[자동 점검] "


def _flag(q: Question, reason: str) -> None:
    q.needs_review = True
    if reason not in q.review_reason:
        q.review_reason = f"{q.review_reason} / {reason}" if q.review_reason else reason


def check_result(res: GradingResult, exam_path: Path, photos: list[Path]) -> list[str]:
    """채점 결과가 서로 맞는지 점검한다. 고칠 수 있는 것은 고치고, 애매한 문항은 needs_review 로 돌린다.
    돌려주는 것: 선생님께 보일 점검 메시지."""
    out: list[str] = []
    seen: dict[str, int] = {}
    names = {p.name for p in photos}
    for q in res.questions:
        seen[q.number] = seen.get(q.number, 0) + 1
        if q.max_score < 0:
            q.max_score = 0
        if q.score < 0 or q.score > q.max_score:
            out.append(f"{q.number}번 점수 {q.score:g} 가 0~{q.max_score:g} 밖이라 맞췄습니다.")
            q.score = min(max(q.score, 0), q.max_score)
            _flag(q, "점수가 배점 밖이었음")
        if q.result == "정답" and q.score != q.max_score:
            _flag(q, "정답인데 점수가 배점과 다름")
        elif q.result in ("오답", "무응답") and q.score > 0:
            _flag(q, f"{q.result}인데 점수가 있음")
        elif q.result == "부분정답" and q.max_score and q.score in (0, q.max_score):
            _flag(q, "부분정답인데 점수가 0 또는 만점")
        elif q.result == "판독불가":
            _flag(q, q.review_reason or "글씨를 읽지 못함")
        if q.result == "정답":
            q.error_type = ""
        elif q.error_type and q.error_type not in ERROR_TYPES:
            q.error_type = ""
        if q.result == "무응답" and not q.error_type:
            q.error_type = "무응답"
        if not q.question_text.strip():
            _flag(q, "문제 원문이 비어 있음(재시험지에 문제가 빠짐)")
        if q.has_figure and q.source_file and not ((exam_path / q.source_file).exists() or q.source_file in names
                                                    or (exam_path / ".cache" / (Path(q.source_file).stem + ".pdf")).exists()):
            out.append(f"{q.number}번 그림 출처 '{q.source_file}' 파일을 찾지 못해 재시험지에 그림이 빠집니다.")
        if q.answer_photo and q.answer_photo not in names:
            q.answer_photo = ""
    dup = [n for n, c in seen.items() if c > 1]
    if dup:
        out.append(f"같은 문항 번호가 여러 번 있습니다: {', '.join(dup)}")
    total = round(sum(q.score for q in res.questions), 2)
    full = round(sum(q.max_score for q in res.questions), 2)
    if abs(total - res.total_score) > 0.01:
        out.append(f"총점을 문항 점수 합계({total:g})로 맞췄습니다(보낸 값 {res.total_score:g}).")
        res.total_score = total
    if full and abs(full - res.max_score) > 0.01:
        out.append(f"만점을 배점 합계({full:g})로 맞췄습니다(보낸 값 {res.max_score:g}).")
        res.max_score = full
    n = sum(1 for q in res.questions if q.needs_review)
    if n:
        out.append(f"선생님 확인이 필요한 문항 {n}개 — 검토 화면에서 확인한 뒤 카톡을 보내세요.")
    return out


# ---------------------------------------------------------------- 선생님 검토 (고치기)
Q_FIELDS = {"result", "score", "max_score", "student_answer", "correct_answer", "feedback", "topic", "kind",
            "error_type", "question_text", "needs_review", "teacher_checked", "review_reason", "has_figure",
            "figure_box", "source_page"}
TEXT_FIELDS = {"parent_summary", "strengths", "weaknesses", "study_advice", "teacher_notes", "exam_title"}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _recount(rec: Record) -> None:
    r = rec.result
    r.total_score = round(sum(q.score for q in r.questions), 2)
    r.max_score = round(sum(q.max_score for q in r.questions), 2)


def update_question(folder: Path, number: str, changes: dict) -> Record:
    """문항 하나를 고친다(결과·점수·답·코멘트·단원 …). 고친 이력을 남기고 총점을 다시 계산한다.
    보고서·재시험지는 finish_review 나 build_outputs 때 다시 만든다."""
    rec = storage.load_record(folder)
    q = next((x for x in rec.result.questions if x.number == str(number)), None)
    if q is None:
        raise ServiceError(f"{number}번 문항이 없습니다.")
    bad = set(changes) - Q_FIELDS
    if bad:
        raise ServiceError(f"고칠 수 없는 항목: {', '.join(sorted(bad))}")
    before = q.model_dump()
    data = {**before, **changes}
    if "result" in changes and "score" not in changes:   # 결과만 바꾸면 점수를 따라 바꾼다
        data["score"] = {"정답": data["max_score"], "부분정답": data["score"] if 0 < data["score"] < data["max_score"]
                         else round(data["max_score"] / 2, 2)}.get(data["result"], 0)
    if data["result"] == "정답":
        data["error_type"] = ""
    nq = Question.model_validate(data)
    nq.score = min(max(nq.score, 0), nq.max_score)
    after = nq.model_dump()
    at = _now()
    for k in after:
        if after[k] != before[k] and k != "teacher_checked":
            rec.meta.edits.append({"at": at, "number": q.number, "field": k, "before": before[k], "after": after[k]})
    rec.result.questions[rec.result.questions.index(q)] = nq
    _recount(rec)
    if after != before:
        rec.meta.outputs_stale = True
    storage.save_record(rec, folder)
    return rec


def update_texts(folder: Path, changes: dict, by: str = "선생님") -> Record:
    """보고서 글(학부모 요약·잘한 점·보완할 점·가정에서 …)을 고친다."""
    rec = storage.load_record(folder)
    bad = set(changes) - TEXT_FIELDS
    if bad:
        raise ServiceError(f"고칠 수 없는 항목: {', '.join(sorted(bad))}")
    r = rec.result.model_dump()
    at = _now()
    for k, v in changes.items():
        if isinstance(r[k], list) and isinstance(v, str):
            v = [x.strip(" -•\t") for x in v.splitlines() if x.strip(" -•\t")]
        if r[k] != v:
            rec.meta.edits.append({"at": at, "number": "", "field": k, "before": r[k], "after": v, "by": by})
            r[k] = v
    rec.result = GradingResult.model_validate(r)
    rec.meta.outputs_stale = True
    storage.save_record(rec, folder)
    return rec


def finish_review(s: Settings, folder: Path) -> dict:
    """검토 끝: 남은 확인 필요 문항을 '확인함'으로 두고 보고서·재시험지·카톡 메시지를 다시 만든다."""
    rec = storage.load_record(folder)
    for q in rec.result.questions:
        if q.needs_review:
            q.teacher_checked = True
    rec.result.teacher_notes = [n for n in rec.result.teacher_notes if not n.startswith(CHECK_TAG)]
    rec.meta.reviewed_at = _now()
    storage.save_record(rec, folder)
    files = build_outputs(s, folder)
    return {k: str(v) for k, v in files.items()}


def pending_reviews(s: Settings) -> list[dict]:
    """검토가 남은 기록: 확인 필요 문항이 있거나, 고친 뒤 결과물을 다시 만들지 않은 기록. 최신순."""
    out = []
    for name in storage.list_students(s.students):
        st = storage.load_student(s.students, name, create=False)
        for h in storage.history(st):
            rec = h.record
            if not rec or rec.meta.reviewed_at and not rec.meta.outputs_stale:
                continue
            pend = rec.pending_review
            if pend or rec.meta.outputs_stale:
                out.append({"student": name, "folder": str(h.folder), "date": h.date,
                            "title": rec.result.exam_title or rec.meta.exam_name, "score": h.score_text,
                            "review": [q.number for q in pend], "stale": rec.meta.outputs_stale,
                            "kakao_sent": rec.meta.kakao_sent})
    out.sort(key=lambda x: (x["date"], x["folder"]), reverse=True)
    return out


def figure_jpeg(folder: Path, number: str) -> bytes | None:
    """검토 화면용: 문항의 그림 영역(figure_box) 또는 출처 쪽 전체."""
    import io
    rec = storage.load_record(folder)
    q = next((x for x in rec.result.questions if x.number == str(number)), None)
    if q is None:
        return None
    src = pdfout.find_source(rec, q.source_file)
    img = pdfout.source_image(src, q.source_page or 1, q.figure_box or None, 1400) if src else None
    if img is None:
        return None
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def build_outputs(s: Settings, folder: Path) -> dict[str, Path]:
    rec = storage.load_record(folder)
    st = storage.load_student(s.students, rec.meta.student)
    out: dict[str, Path] = {}
    answer = True
    try:
        answer = find_guide(s.guides, rec.meta.guide).flag("재시험정답지", True)
    except FileNotFoundError:
        pass
    for old in (storage.RETEST_FILE, storage.RETEST_ANSWER_FILE):
        (folder / old).unlink(missing_ok=True)
    retest = pdfout.make_retest(rec, folder / storage.RETEST_FILE,
                                folder / storage.RETEST_ANSWER_FILE if answer else None)
    if retest:
        out["재시험지"] = retest
        if answer:
            out["재시험 정답지"] = folder / storage.RETEST_ANSWER_FILE
    past = [(h.date, h.exam, h.percent) for h in storage.history(st)
            if h.folder != folder and h.percent is not None]
    out["보고서"] = pdfout.make_report(rec, folder / storage.REPORT_FILE, past,
                                     academy=s.academy_name, teacher=s.teacher_name)
    msg = pdfout.kakao_message(rec, parent=st.parent, academy=s.academy_name, teacher=s.teacher_name)
    (folder / storage.KAKAO_FILE).write_text(msg, encoding="utf-8")
    out["카톡 메시지"] = folder / storage.KAKAO_FILE
    if rec.meta.outputs_stale:
        rec.meta.outputs_stale = False
        storage.save_record(rec, folder)
    return out


# ---------------------------------------------------------------- 카톡(반자동)·파일 열기
def kakao_name(info: dict) -> str:
    """카카오톡 친구 이름: 학생 정보의 '카톡이름', 없으면 '학부모'(단, '보호자'·'학부모' 같은 일반 말은 빼고)."""
    n = (info.get("카톡이름") or "").strip()
    if n:
        return n
    p = (info.get("학부모") or "").strip()
    return "" if p in ("", "보호자", "학부모") else p


def kakao(s: Settings, folder: Path) -> dict:
    """메시지 글(화면이 클립보드에 복사) + 보고서를 탐색기에서 선택 + 카카오톡에서 학부모 대화창 열기."""
    from . import kakao as kk
    msg_file = folder / storage.KAKAO_FILE
    if not msg_file.exists():
        build_outputs(s, folder)
    rec = storage.load_record(folder)
    st = storage.load_student(s.students, rec.meta.student)
    name = kakao_name(st.info)
    subprocess.Popen(["explorer", "/select,", str(folder / storage.REPORT_FILE)])
    try:
        r = kk.open_chat(name, s.kakao_exe)
    except Exception as e:  # noqa: BLE001
        log.warning("카톡 대화창 열기 실패: %s", e)
        r = {"ok": False, "message": f"카카오톡 대화창을 열지 못했습니다: {e}"}
    return {"message": msg_file.read_text(encoding="utf-8"), "kakao_name": name, "chat": r}


def allowed_path(s: Settings, p: Path) -> bool:
    try:
        p = p.resolve()
        return any(p.is_relative_to(r.resolve()) for r in (s.root, s.exams, s.inbox, s.students, s.guides, s.print_dir))
    except OSError:
        return False


def open_path(s: Settings, p: Path) -> None:
    if not allowed_path(s, p):
        raise ServiceError("작업 폴더 밖의 파일은 열 수 없습니다.")
    if not p.exists():
        raise ServiceError(f"파일이 없습니다: {p}")
    os.startfile(str(p))  # noqa: S606


def exam_list(s: Settings, hint: str = "") -> list[dict]:
    return [{"name": e.name, "folder": str(e.folder),
             "problem_files": [f.name for f in e.problem_files],
             "answer_files": [f.name for f in e.answer_files]}
            for e in exams_mod.match_exams(exams_mod.scan_exams(s.exams), hint)]
