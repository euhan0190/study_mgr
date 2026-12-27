"""설정과 경로.

- 프로그램 설정·로그: %APPDATA%\\StudyGrader (settings.json, server.json, mcp.json, grader.log)
- 작업 자료(지침·문제은행·제출함·학생): 설정의 data_root (기본: 문서\\학습관리)
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_NAME = "학습관리"
VERSION = "2.4.1"

FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
RES_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))          # 묶인 리소스(static, 기본 지침)
STATIC_DIR = (RES_DIR / "grader" / "static") if FROZEN else Path(__file__).resolve().parent / "static"
DEFAULT_GUIDES = (RES_DIR / "지침_기본") if FROZEN else APP_DIR / "지침"
PLUGIN_DIR = APP_DIR / "claude-plugin"                       # 배포본: exe 옆 / 개발: 프로젝트 안

DATA_DIR = Path(os.environ.get("GRADER_DATA_DIR") or Path(os.environ.get("APPDATA", Path.home())) / "StudyGrader")
SETTINGS_FILE = DATA_DIR / "settings.json"
SERVER_FILE = DATA_DIR / "server.json"
LOG_FILE = DATA_DIR / "grader.log"


def documents_dir() -> Path:
    try:
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)   # CSIDL_PERSONAL
        if buf.value:
            return Path(buf.value)
    except Exception:
        pass
    return Path.home() / "Documents"


@dataclass
class Settings:
    data_root: str = ""                 # 비우면 문서\학습관리
    theme: str = "light"
    claude_path: str = ""               # 비우면 자동으로 찾음
    claude_model: str = ""              # "", opus, sonnet, haiku
    kakao_exe: str = ""                 # 비우면 자동으로 찾음
    academy_name: str = ""
    teacher_name: str = ""
    sigma_url: str = "https://edu.ptec.kr/app/#/login"   # 상단 SIGMA 버튼
    sigma_allow_write: bool = False     # Σ 학원관리: Sigma 데이터 변경(prepare_change → apply_change) 허용
    print_dpi: int = 150                # 일부 출력 '가볍게' 해상도 (72~600)
    print_stamp: bool = True            # 일부 출력 아래에 QR·코드 꼬리말(사진 채점 때 교재·쪽을 찾는다)
    print_out_dir: str = ""             # 만든 PDF 보관 폴더 (비우면 작업폴더\출력)
    print_keep_days: int = 7            # 만든 PDF 보관 일수 (0 = 지우지 않음)
    print_footer: str = "{날짜} {학원} {학생}"   # 일부 출력 꼬리말 글 틀 ({날짜} {학원} {학생} {선생님})
    extra: dict = field(default_factory=dict)

    @property
    def root(self) -> Path:
        return Path(self.data_root) if self.data_root.strip() else documents_dir() / APP_NAME

    @property
    def guides(self) -> Path:
        return self.root / "지침"

    @property
    def exams(self) -> Path:
        return self.root / "문제은행"

    @property
    def inbox(self) -> Path:
        return self.root / "제출함"

    @property
    def students(self) -> Path:
        return self.root / "학생"

    @property
    def print_dir(self) -> Path:
        """일부 출력으로 만든 PDF 를 두는 폴더."""
        return Path(self.print_out_dir) if self.print_out_dir.strip() else self.root / "출력"

    def public(self) -> dict:
        d = asdict(self)
        d["root"] = str(self.root)
        d["print_dir"] = str(self.print_dir)
        d["app_dir"] = str(APP_DIR)
        return d


SETTINGS_BACKUP = DATA_DIR / "settings.bak.json"     # 마지막으로 잘 읽힌 설정


def _read_settings(f: Path) -> dict | None:
    try:
        d = json.loads(f.read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def load_settings() -> Settings:
    """설정을 읽는다. 파일이 깨졌으면 기본값으로 덮어쓰지 않고 마지막으로 잘 읽힌 설정(settings.bak.json)을 쓴다."""
    s = Settings()
    data = _read_settings(SETTINGS_FILE)
    if data is not None:
        backup_settings()
    else:
        if SETTINGS_FILE.exists():
            try:
                shutil.copy2(SETTINGS_FILE, DATA_DIR / "settings.broken.json")
            except OSError:
                pass
        data = _read_settings(SETTINGS_BACKUP) or {}
    for k, v in data.items():
        if k in Settings.__dataclass_fields__:
            setattr(s, k, v)
    return s


def backup_settings() -> None:
    if _read_settings(SETTINGS_FILE) is not None:
        try:
            shutil.copy2(SETTINGS_FILE, SETTINGS_BACKUP)
        except OSError:
            pass


def save_settings(s: Settings) -> None:
    """임시 파일에 다 쓴 뒤 바꾼다(쓰다가 꺼져도 깨지지 않게). 이 판이 모르는 항목(다른 판에서 만든 것)은 그대로 둔다."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    other = {k: v for k, v in (_read_settings(SETTINGS_FILE) or {}).items() if k not in Settings.__dataclass_fields__}
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({**other, **asdict(s)}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(SETTINGS_FILE)


def ensure_folders(s: Settings) -> None:
    for p in (s.guides, s.exams, s.inbox, s.students):
        p.mkdir(parents=True, exist_ok=True)
    if DEFAULT_GUIDES.exists() and DEFAULT_GUIDES.resolve() != s.guides.resolve() and not any(s.guides.glob("*.md")):
        for f in DEFAULT_GUIDES.glob("*.md"):
            shutil.copy2(f, s.guides / f.name)
    common = DEFAULT_GUIDES / "_공통규칙.md"          # 이전 판 사용자에게도 공통 규칙은 넣어 준다
    if common.exists() and not (s.guides / common.name).exists():
        shutil.copy2(common, s.guides / common.name)
    for folder, text in ((s.exams, "문제은행\\<과목>\\<시험이름>\\ 폴더에 문제지와 답안지를 넣으세요.\n"
                                    "파일 이름에 정답·답안·해설이 들어가면 답안지로 인식합니다.\n"),
                         (s.inbox, "제출함\\<학생이름>\\<날짜>\\ 폴더에 답안 사진(JPEG)을 넣으세요.\n")):
        f = folder / "_사용법.txt"
        if not f.exists():
            f.write_text(text, encoding="utf-8")
