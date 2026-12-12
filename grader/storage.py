"""학생 정보와 채점 기록(히스토리) 저장/조회.

학생/<이름>/정보.md
학생/<이름>/기록/<날짜>_<시험이름>/채점결과.json, 재시험지.pdf, 보고서.pdf, 카톡메시지.txt
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .models import Record

RESULT_FILE = "채점결과.json"
RETEST_FILE = "재시험지.pdf"
RETEST_ANSWER_FILE = "재시험_정답지.pdf"
REPORT_FILE = "보고서.pdf"
KAKAO_FILE = "카톡메시지.txt"

INFO_FIELDS = ["이름", "번호", "학년", "학교", "반", "학부모", "학부모연락처", "카톡이름", "상태", "메모"]

# 학생 목록 CSV 머리글 → 학생 정보 칸
CSV_MAP = {"이름": "이름", "학생": "이름", "학생명": "이름", "번호": "번호", "학년": "학년", "학교": "학교",
           "수강 반": "반", "수강반": "반", "반": "반", "보호자": "학부모", "학부모": "학부모",
           "보호자 연락처": "학부모연락처", "보호자연락처": "학부모연락처", "학부모 연락처": "학부모연락처",
           "학부모연락처": "학부모연락처", "연락처": "학부모연락처", "상태": "상태", "메모": "메모",
           "카톡이름": "카톡이름", "카톡 이름": "카톡이름", "카카오톡": "카톡이름"}


@dataclass
class Student:
    name: str
    folder: Path
    info: dict = field(default_factory=dict)

    @property
    def records_dir(self) -> Path:
        return self.folder / "기록"

    @property
    def parent(self) -> str:
        return self.info.get("학부모", "")


def _safe(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "_", s).strip() or "이름없음"


def load_student(students_root: Path, name: str, create: bool = True) -> Student:
    folder = students_root / _safe(name)
    if not folder.exists():
        if not create:
            raise FileNotFoundError(folder)
        folder.mkdir(parents=True)
    st = Student(name=name, folder=folder)
    info = folder / "정보.md"
    if info.exists():
        for line in info.read_text(encoding="utf-8-sig").splitlines():
            m = re.match(r"^\s*-?\s*([^:：]+)[:：]\s*(.*)$", line)
            if m:
                st.info[m.group(1).strip()] = m.group(2).strip()
    else:
        st.info = {"이름": name}
        save_student(st)
    return st


def save_student(st: Student) -> None:
    lines = [f"# {st.name} 학생 정보", ""]
    for k in INFO_FIELDS:
        lines.append(f"- {k}: {st.info.get(k, st.name if k == '이름' else '')}")
    for k, v in st.info.items():
        if k not in INFO_FIELDS:
            lines.append(f"- {k}: {v}")
    (st.folder / "정보.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def list_students(students_root: Path) -> list[str]:
    if not students_root.exists():
        return []
    return sorted(p.name for p in students_root.iterdir() if p.is_dir() and not p.name.startswith("."))


def new_record_dir(st: Student, exam_short: str, date: str | None = None) -> Path:
    date = date or datetime.now().strftime("%Y-%m-%d")
    base = st.records_dir / f"{date}_{_safe(exam_short)}"
    d, i = base, 2
    while d.exists():
        d = base.with_name(f"{base.name}_{i}")
        i += 1
    d.mkdir(parents=True)
    return d


def save_record(rec: Record, folder: Path) -> Path:
    p = folder / RESULT_FILE
    p.write_text(rec.model_dump_json(indent=2), encoding="utf-8")
    return p


def load_record(folder_or_file: Path) -> Record:
    p = folder_or_file if folder_or_file.is_file() else folder_or_file / RESULT_FILE
    return Record.model_validate(json.loads(p.read_text(encoding="utf-8-sig")))


@dataclass
class HistoryItem:
    folder: Path
    record: Record | None
    error: str = ""

    @property
    def date(self) -> str:
        return self.record.meta.date if self.record else self.folder.name[:10]

    @property
    def exam(self) -> str:
        return self.record.meta.exam_name if self.record else self.folder.name[11:]

    @property
    def score_text(self) -> str:
        if not self.record:
            return "-"
        r = self.record.result
        return f"{r.total_score:g} / {r.max_score:g}"

    @property
    def percent(self) -> float | None:
        if not self.record or not self.record.result.max_score:
            return None
        return 100 * self.record.result.total_score / self.record.result.max_score

    def file(self, name: str) -> Path | None:
        p = self.folder / name
        return p if p.exists() else None


def history(st: Student) -> list[HistoryItem]:
    """학생의 채점 기록을 날짜 최신순으로."""
    items: list[HistoryItem] = []
    if not st.records_dir.exists():
        return items
    for d in st.records_dir.iterdir():
        if not d.is_dir():
            continue
        try:
            items.append(HistoryItem(d, load_record(d)))
        except Exception as e:  # 손상된 기록도 목록에는 보여준다
            items.append(HistoryItem(d, None, str(e)))
    items.sort(key=lambda h: (h.date, h.folder.name), reverse=True)
    return items


def mark_kakao_sent(folder: Path) -> None:
    rec = load_record(folder)
    rec.meta.kakao_sent = True
    rec.meta.kakao_sent_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    save_record(rec, folder)


def decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def import_students_csv(students_root: Path, text: str) -> dict:
    """학생 목록 CSV(엑셀에서 저장한 것) → 학생 정보. 있는 학생은 CSV 에 값이 있는 칸만 바꾼다."""
    import csv
    import io
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise ValueError("빈 파일입니다.")
    head = [h.strip() for h in rows[0]]
    cols = {i: CSV_MAP[h] for i, h in enumerate(head) if h in CSV_MAP}
    if "이름" not in cols.values():
        raise ValueError(f"'이름' 칸이 없습니다. 머리글: {', '.join(head)}")
    added, updated, skipped = [], [], 0
    for row in rows[1:]:
        vals = {cols[i]: row[i].strip() for i in cols if i < len(row)}
        name = vals.get("이름", "")
        if not name:
            skipped += 1
            continue
        existed = (students_root / _safe(name)).exists()
        st = load_student(students_root, name)
        changed = False
        for k, v in vals.items():
            if v and st.info.get(k) != v:
                st.info[k] = v
                changed = True
        if changed or not existed:
            save_student(st)
        (added if not existed else updated if changed else []).append(name)
    return {"added": added, "updated": updated, "unchanged": len(rows) - 1 - len(added) - len(updated) - skipped,
            "skipped": skipped, "columns": [h for h in head if h in CSV_MAP],
            "ignored_columns": [h for h in head if h and h not in CSV_MAP]}
