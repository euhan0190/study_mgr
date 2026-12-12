"""문제은행에서 시험(문제+답안 폴더)을 찾는다.

문제은행 아래에서 문서 파일이 들어 있는 폴더 하나 = 시험 하나.
파일 이름에 '답', '정답', '해설' 이 들어 있으면 답안지, 그 밖은 문제지로 본다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .docloader import DOC_EXT, IMAGE_EXT

ANSWER_WORDS = ("정답", "답안", "답지", "해설", "answer", "key")


@dataclass
class Exam:
    folder: Path
    root: Path
    problem_files: list[Path] = field(default_factory=list)
    answer_files: list[Path] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.folder.relative_to(self.root).as_posix() if self.folder != self.root else self.folder.name

    @property
    def short_name(self) -> str:
        return self.folder.name

    @property
    def all_files(self) -> list[Path]:
        return self.problem_files + self.answer_files


def _is_answer(p: Path) -> bool:
    s = p.stem.lower()
    return any(w in s for w in ANSWER_WORDS) or s.endswith("답") or re.search(r"(^|[_\-\s])답($|[_\-\s])", s) is not None


def scan_exams(root: Path) -> list[Exam]:
    exams: list[Exam] = []
    if not root.exists():
        return exams
    for folder in [root, *sorted(p for p in root.rglob("*") if p.is_dir())]:
        if any(part.startswith(".") for part in folder.relative_to(root).parts):
            continue
        files = sorted(p for p in folder.iterdir()
                       if p.is_file() and p.suffix.lower() in DOC_EXT and not p.name.startswith(("~$", ".", "_")))
        if not files:
            continue
        ex = Exam(folder=folder, root=root)
        for f in files:
            (ex.answer_files if _is_answer(f) else ex.problem_files).append(f)
        exams.append(ex)
    return exams


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-\.()\[\]]", "", s.lower())


def match_exams(exams: list[Exam], hint: str) -> list[Exam]:
    """힌트(폴더 이름, 문제지 이름, 경로 일부)로 시험 후보를 좁힌다."""
    hint = hint.strip().strip('"')
    if not hint:
        return exams
    p = Path(hint)
    if p.is_absolute() and p.exists():
        target = p if p.is_dir() else p.parent
        return [e for e in exams if e.folder == target] or [Exam(target, target.parent, *_split(target))]
    words = [_norm(w) for w in re.split(r"[\s,/]+", hint) if w.strip()]

    def score(e: Exam) -> int:
        hay = _norm(e.name) + "|" + "|".join(_norm(f.stem) for f in e.all_files)
        return sum(1 for w in words if w and w in hay)

    scored = [(score(e), e) for e in exams]
    best = max((s for s, _ in scored), default=0)
    return [e for s, e in scored if s == best and s > 0]


def _split(folder: Path) -> tuple[list[Path], list[Path]]:
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in DOC_EXT)
    return [f for f in files if not _is_answer(f)], [f for f in files if _is_answer(f)]


def is_image_only(exam: Exam) -> bool:
    return all(f.suffix.lower() in IMAGE_EXT for f in exam.all_files)


def _natkey(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def bank_tree(root: Path) -> dict:
    """문제은행 폴더 전체를 트리로 (화면의 펼치기·접기 목록용).
    폴더: {"n": 이름, "d": [하위 폴더], "f": [[파일이름, "문제"|"답안", 크기], ...], "c": 하위 전체 파일 수}"""
    def walk(folder: Path) -> dict:
        dirs, files = [], []
        try:
            entries = sorted(folder.iterdir(), key=lambda p: _natkey(p.name))
        except OSError:
            entries = []
        for p in entries:
            if p.name.startswith(("~$", ".", "_")):
                continue
            if p.is_dir():
                dirs.append(walk(p))
            elif p.suffix.lower() in DOC_EXT:
                try:
                    size = p.stat().st_size
                except OSError:
                    size = 0
                files.append([p.name, "답안" if _is_answer(p) else "문제", size])
        return {"n": folder.name, "d": dirs, "f": files, "c": len(files) + sum(d["c"] for d in dirs)}
    if not root.exists():
        return {"n": root.name, "d": [], "f": [], "c": 0, "root": str(root)}
    t = walk(root)
    t["root"] = str(root)
    return t
