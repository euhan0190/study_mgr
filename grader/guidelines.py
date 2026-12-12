"""지침(.md) 파일 관리.

지침 파일 형식:
---
이름: 수학_서술형
과목: 수학
문제폴더:            # 비우면 힌트/자동탐색
재시험정답지: 예
보고서어조: 따뜻하고 구체적으로
---
## 채점 규칙
(자유롭게 작성 — 그대로 Claude에게 전달됨)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

TEMPLATE_NAME = "_지침양식.md"
COMMON_NAME = "_공통규칙.md"     # 모든 지침에 함께 붙는 규칙 (read_guide 때 앞에 붙여 Claude 에게 준다)


@dataclass
class Guide:
    path: Path
    meta: dict = field(default_factory=dict)
    body: str = ""

    @property
    def name(self) -> str:
        return self.meta.get("이름") or self.path.stem

    def get(self, key: str, default: str = "") -> str:
        v = self.meta.get(key, default)
        return v if v is not None else default

    def flag(self, key: str, default: bool = False) -> bool:
        v = str(self.meta.get(key, "")).strip().lower()
        if not v:
            return default
        return v in ("예", "네", "y", "yes", "true", "1", "on", "사용")

    @property
    def full_text(self) -> str:
        return self.path.read_text(encoding="utf-8")


_FM = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.S)


def parse_guide(path: Path) -> Guide:
    text = path.read_text(encoding="utf-8-sig")
    meta: dict = {}
    body = text
    m = _FM.match(text)
    if m:
        body = m.group(2)
        for line in m.group(1).splitlines():
            line = line.split("#", 1)[0].rstrip() if " #" in line else line.rstrip()
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
    return Guide(path=path, meta=meta, body=body.strip())


def list_guides(guide_dir: Path) -> list[Guide]:
    if not guide_dir.exists():
        return []
    return [parse_guide(p) for p in sorted(guide_dir.glob("*.md")) if not p.name.startswith("_")]


def common_text(guide_dir: Path) -> str:
    """공통 규칙 본문 (머리 --- 부분 빼고). 없으면 빈 문자열."""
    p = guide_dir / COMMON_NAME
    return parse_guide(p).body if p.exists() else ""


def with_common(guide_dir: Path, g: Guide) -> str:
    """Claude 에게 줄 지침: 이 지침 전체 + 공통 규칙."""
    common = common_text(guide_dir)
    text = g.full_text
    return text + ("\n\n" + "=" * 40 + "\n(아래는 모든 지침에 함께 적용되는 공통 규칙 — 위 지침과 다르면 위 지침의 채점 규칙이 우선)\n\n" + common
                   if common else "")


def find_guide(guide_dir: Path, name: str) -> Guide:
    name = name.strip().removesuffix(".md")
    for g in list_guides(guide_dir):
        if g.path.stem == name or g.name == name:
            return g
    # 부분 일치
    hits = [g for g in list_guides(guide_dir) if name in g.path.stem or name in g.name]
    if len(hits) == 1:
        return hits[0]
    raise FileNotFoundError(f"지침 '{name}' 을(를) 찾을 수 없습니다. ({guide_dir})")


def new_guide(guide_dir: Path, name: str) -> Path:
    safe = re.sub(r'[\\/:*?"<>|]', "_", name.strip())
    path = guide_dir / f"{safe}.md"
    if path.exists():
        raise FileExistsError(path)
    tpl = guide_dir / TEMPLATE_NAME
    text = tpl.read_text(encoding="utf-8") if tpl.exists() else "---\n이름: \n---\n## 채점 규칙\n"
    text = re.sub(r"^이름:.*$", f"이름: {name}", text, count=1, flags=re.M)
    path.write_text(text, encoding="utf-8")
    return path
