"""GitHub 에서 최신 판으로 갱신 + 내려받은 폴더에서 기본 설정.

지키는 것(갱신해도 그대로 둔다):
- 작업 자료: 설정의 작업 폴더(기본설정이면 <프로그램 폴더>\\data) — 지침·문제은행·제출함·학생 기록·출력기록
- 프로그램 설정·로그: %APPDATA%\\StudyGrader
- 프로그램 폴더 안의 data, .venv, dist, _업데이트백업, claude-plugin\\grader\\bin
갱신 방법:
- 프로그램 폴더가 git 저장소면  git pull --ff-only  (고친 파일이 있으면 멈춘다)
- 아니면(ZIP 으로 받은 경우) main 브랜치 ZIP 을 받아 코드 파일만 덮어쓴다. 바뀌는 파일은 먼저 _업데이트백업\\<시각>\\ 에 둔다.
- exe 배포본은 GitHub Releases 최신 zip 을 받아 두고, 프로그램을 끈 뒤 프로그램 파일만 바꾸고 다시 띄운다.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from .config import APP_DIR, DATA_DIR, FROZEN, VERSION, backup_settings, ensure_folders, save_settings, Settings

log = logging.getLogger("grader")

REPO = "euhan0190/study_mgr"
BRANCH = "main"
REPO_URL = f"https://github.com/{REPO}"
SHA_FILE = APP_DIR / ".installed_commit"       # ZIP 으로 갱신했을 때 받은 커밋
BACKUP_DIR = APP_DIR / "_업데이트백업"
# 프로그램 폴더 안에서 절대 덮어쓰거나 지우지 않는 곳 (첫 폴더 이름, 소문자)
PROTECTED = {"data", ".venv", "venv", "dist", "_업데이트백업", ".git", "__pycache__"}
PROTECTED_PATHS = {"claude-plugin/grader/bin"}
_NO_WINDOW = 0x08000000


def _get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "study-mgr-updater",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _git(*args: str, timeout: int = 120) -> tuple[int, str]:
    try:
        p = subprocess.run(["git", "-C", str(APP_DIR), *args], capture_output=True, timeout=timeout,
                           creationflags=_NO_WINDOW)
        return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace").strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


def is_git() -> bool:
    return (APP_DIR / ".git").exists() and shutil.which("git") is not None


def local_commit() -> str:
    if is_git():
        code, out = _git("rev-parse", "HEAD")
        if code == 0:
            return out.strip()
    try:
        return SHA_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _remote_version() -> str:
    try:
        txt = _get(f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/grader/config.py").decode("utf-8", "replace")
        m = re.search(r'^VERSION\s*=\s*"([^"]+)"', txt, re.M)
        return m.group(1) if m else ""
    except Exception:
        return ""


def _vtuple(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", v or "0"))


def _latest_release() -> dict:
    """GitHub Releases 의 최신 exe 배포본 (zip 첨부)."""
    rel = json.loads(_get(f"https://api.github.com/repos/{REPO}/releases/latest"))
    asset = next((a for a in rel.get("assets", []) if a.get("name", "").lower().endswith(".zip")), None)
    return {"version": (rel.get("tag_name") or "").lstrip("vV"), "name": rel.get("name") or "",
            "date": rel.get("published_at") or "", "notes": (rel.get("body") or "")[:600],
            "url": asset.get("browser_download_url") if asset else "", "size": asset.get("size", 0) if asset else 0}


def _check_exe() -> dict:
    try:
        r = _latest_release()
    except Exception as e:
        return {"ok": False, "error": f"GitHub 배포본(Releases)을 찾지 못했습니다: {e}", "version": VERSION, "repo": REPO_URL}
    return {"ok": True, "version": VERSION, "remote_version": r["version"], "remote_commit": "",
            "local_commit": "", "message": r["name"], "notes": r["notes"], "date": r["date"],
            "newer": bool(r["url"]) and _vtuple(r["version"]) > _vtuple(VERSION),
            "has_asset": bool(r["url"]), "size_mb": round(r["size"] / 1048576), "method": "exe",
            "repo": REPO_URL, "app_dir": str(APP_DIR)}


def check() -> dict:
    """GitHub 의 최신 판과 비교."""
    if FROZEN:
        return _check_exe()
    try:
        info = json.loads(_get(f"https://api.github.com/repos/{REPO}/commits/{BRANCH}"))
    except Exception as e:
        return {"ok": False, "error": f"GitHub 에 연결하지 못했습니다: {e}", "version": VERSION, "repo": REPO_URL}
    sha = info.get("sha", "")
    msg = (info.get("commit", {}).get("message") or "").splitlines()[0:1]
    date = info.get("commit", {}).get("committer", {}).get("date", "")
    rver = _remote_version()
    mine = local_commit()
    if mine:
        newer = mine != sha
    else:                                   # 받은 커밋을 모르면 버전 번호로
        newer = bool(rver) and _vtuple(rver) > _vtuple(VERSION)
    return {"ok": True, "version": VERSION, "remote_version": rver, "remote_commit": sha[:7],
            "local_commit": mine[:7], "message": msg[0] if msg else "", "date": date,
            "newer": newer, "method": "exe" if FROZEN else ("git" if is_git() else "zip"),
            "repo": REPO_URL, "app_dir": str(APP_DIR)}


def _protected(rel: str) -> bool:
    rel = rel.replace("\\", "/").strip("/")
    first = rel.split("/", 1)[0].lower()
    if first in PROTECTED or "__pycache__" in rel.split("/"):
        return True
    return any(rel == p or rel.startswith(p + "/") for p in PROTECTED_PATHS)


def _same(a: Path, data: bytes) -> bool:
    """내용이 같은가 (줄바꿈 CRLF/LF 차이는 같다고 본다)."""
    try:
        cur = a.read_bytes()
    except OSError:
        return False
    if cur == data:
        return True
    norm = lambda b: hashlib.sha1(b.replace(b"\r\n", b"\n")).digest()
    return norm(cur) == norm(data)


def _apply_zip() -> dict:
    data = _get(f"https://codeload.github.com/{REPO}/zip/refs/heads/{BRANCH}", timeout=180)
    try:
        sha = json.loads(_get(f"https://api.github.com/repos/{REPO}/commits/{BRANCH}")).get("sha", "")
    except Exception:
        sha = ""
    zf = zipfile.ZipFile(io.BytesIO(data))
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = BACKUP_DIR / stamp
    changed, added, kept = [], [], []
    for info in zf.infolist():
        if info.is_dir():
            continue
        parts = info.filename.split("/", 1)        # study_mgr-main/<경로>
        if len(parts) < 2 or not parts[1]:
            continue
        rel = parts[1]
        if ".." in rel.split("/"):
            continue
        if _protected(rel):
            kept.append(rel)
            continue
        dst = APP_DIR / rel
        body = zf.read(info)
        if dst.exists():
            if _same(dst, body):
                continue
            b = backup / rel                        # 덮어쓰기 전에 지금 파일을 둔다
            b.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst, b)
            changed.append(rel)
        else:
            added.append(rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(body)
    if sha:
        SHA_FILE.write_text(sha, encoding="utf-8")
    return {"changed": changed, "added": added, "backup": str(backup) if changed else "",
            "output": f"바뀐 파일 {len(changed)}개, 새 파일 {len(added)}개"}


def _apply_git() -> dict:
    code, out = _git("status", "--porcelain", "--untracked-files=no")
    if code != 0:
        raise RuntimeError("git 상태를 읽지 못했습니다: " + out)
    if out.strip():
        raise RuntimeError("프로그램 폴더에 고친 파일이 있어 갱신을 멈췄습니다(덮어쓰지 않음).\n"
                           "커밋하거나 되돌린 뒤 다시 하세요:\n" + out)
    before = local_commit()
    code, out = _git("pull", "--ff-only", "origin", BRANCH, timeout=300)
    if code != 0:
        raise RuntimeError("git pull 실패:\n" + out)
    code2, files = _git("diff", "--name-only", before, "HEAD") if before else (0, "")
    return {"changed": [f for f in files.splitlines() if f], "added": [], "backup": "", "output": out}


# ---------------------------------------------------------------- exe 배포본 갱신
STAGE_DIR = Path(os.environ.get("TEMP", str(DATA_DIR))) / "study_mgr_update"
_pending: dict = {}


def _apply_exe() -> dict:
    """최신 zip 을 받아 임시 폴더에 풀어 둔다. 실제 교체는 프로그램을 끈 뒤 restart() 가 한다."""
    r = _latest_release()
    if not r["url"]:
        raise RuntimeError("GitHub 배포본에 zip 이 없습니다.")
    shutil.rmtree(STAGE_DIR, ignore_errors=True)
    STAGE_DIR.mkdir(parents=True, exist_ok=True)
    zpath = STAGE_DIR / "update.zip"
    zpath.write_bytes(_get(r["url"], timeout=1800))
    out = STAGE_DIR / "new"
    with zipfile.ZipFile(zpath) as zf:
        for n in zf.namelist():
            if n.startswith(("/", "\\")) or ".." in n.replace("\\", "/").split("/"):
                raise RuntimeError("zip 안 경로가 올바르지 않습니다.")
        zf.extractall(out)
    zpath.unlink(missing_ok=True)
    exe_name = Path(sys.executable).name
    found = [p for p in out.rglob(exe_name) if (p.parent / "_internal").is_dir()]
    if not found:
        raise RuntimeError(f"받은 zip 에 {exe_name} 이 없습니다.")
    _pending.update(src=str(found[0].parent), version=r["version"])
    return {"ok": True, "changed": [exe_name], "added": [], "backup": "", "restart": True, "exe": True,
            "output": f"{r['version']} 을 받았습니다. 다시 시작하면 바뀝니다."}


# 프로그램을 끈 뒤 파일을 바꾸고 다시 띄우는 배치. 경로는 환경 변수로 넘긴다(한글 경로 안전).
# _internal 만 통째로 맞추고(/MIR), 나머지는 덮어쓰기만 한다(/E) → 프로그램 폴더의 data 등은 지우지도 덮어쓰지도 않는다.
_SWAP_BAT = r"""@echo off
:wait
tasklist /FI "PID eq %OLD_PID%" 2>nul | find "%OLD_PID%" >nul && (timeout /t 1 /nobreak >nul & goto wait)
timeout /t 2 /nobreak >nul
robocopy "%SRC%\_internal" "%DST%\_internal" /MIR /R:15 /W:2 /NFL /NDL /NJH /NJS /NP > "%LOGF%" 2>&1
robocopy "%SRC%" "%DST%" /E /XD "%SRC%\_internal" "%SRC%\data" /R:15 /W:2 /NFL /NDL /NJH /NJS /NP >> "%LOGF%" 2>&1
start "" "%DST%\%EXE%"
"""


def _swap_and_restart() -> None:
    bat = STAGE_DIR / "swap.bat"
    bat.write_text(_SWAP_BAT.replace("\n", "\r\n"), encoding="ascii")
    env = {**os.environ, "OLD_PID": str(os.getpid()), "SRC": _pending["src"], "DST": str(APP_DIR),
           "EXE": Path(sys.executable).name, "LOGF": str(DATA_DIR / "update.log")}
    subprocess.Popen(["cmd", "/c", str(bat)], cwd=str(STAGE_DIR), env=env, creationflags=_NO_WINDOW,
                     close_fds=True)


def apply() -> dict:
    backup_settings()                       # 설정은 갱신이 건드리지 않지만, 만약을 위해 한 벌 둔다
    if FROZEN:
        return _apply_exe()
    res = _apply_git() if is_git() else _apply_zip()
    req = [str(Path(sys.executable).with_name("python.exe")) if Path(sys.executable).name.lower() == "pythonw.exe"
           else sys.executable, "-m", "pip", "install", "-q", "-r", str(APP_DIR / "requirements.txt")]
    if "requirements.txt" in res["changed"] + res["added"]:
        try:
            p = subprocess.run(req, capture_output=True, timeout=900, creationflags=_NO_WINDOW)
            res["pip"] = (p.stdout + p.stderr).decode("utf-8", "replace")[-1500:]
            res["pip_ok"] = p.returncode == 0
        except (OSError, subprocess.TimeoutExpired) as e:
            res["pip"], res["pip_ok"] = str(e), False
    res["ok"] = True
    res["restart"] = bool(res["changed"] or res["added"])
    log.info("update: %s", res.get("output"))
    return res


def restart() -> None:
    """2초 뒤 새로 띄우고 지금 프로그램을 끝낸다. exe 는 받아 둔 새 판으로 파일을 바꾼 뒤 띄운다."""
    import threading
    if FROZEN and _pending.get("src"):
        _swap_and_restart()
        threading.Timer(0.5, lambda: os._exit(0)).start()
        return
    if FROZEN:
        cmd = f'timeout /t 2 /nobreak >nul & start "" "{sys.executable}"'
    else:
        py = Path(sys.executable)
        pyw = py.with_name("pythonw.exe") if py.with_name("pythonw.exe").exists() else py
        cmd = f'timeout /t 2 /nobreak >nul & start "" "{pyw}" "{APP_DIR / "app.py"}"'
    subprocess.Popen(["cmd", "/c", cmd], cwd=str(APP_DIR), creationflags=_NO_WINDOW,
                     close_fds=True)
    threading.Timer(0.5, lambda: os._exit(0)).start()


# ---------------------------------------------------------------- 기본 설정
def default_root() -> Path:
    return APP_DIR / "data"


def default_setup(s: Settings, shortcut: bool = True) -> dict:
    """내려받은 폴더(<프로그램 폴더>\\data)를 작업 폴더로 정하고 기본 폴더·지침을 만든다.
    이미 있는 자료는 지우거나 덮어쓰지 않는다(기본 지침은 없는 것만 넣는다)."""
    steps = []
    old = s.root
    new = default_root()
    new.mkdir(parents=True, exist_ok=True)
    s.data_root = str(new)
    save_settings(s)
    ensure_folders(s)
    steps.append({"step": "작업 폴더", "ok": True, "output": str(new)})
    if old.resolve() != new.resolve() and old.exists() and any(old.iterdir()):
        steps.append({"step": "이전 작업 폴더", "ok": True,
                      "output": f"{old} 의 자료는 그대로 두었습니다(옮기지 않음). 필요하면 직접 옮기세요."})
    if shortcut:
        steps.append(_make_shortcut())
    return {"ok": all(x["ok"] for x in steps), "steps": steps, "root": str(new)}


def _make_shortcut() -> dict:
    if FROZEN:
        target, args = Path(sys.executable), ""
    else:
        py = Path(sys.executable)
        target = py.with_name("pythonw.exe") if py.with_name("pythonw.exe").exists() else py
        args = f'"{APP_DIR / "app.py"}"'
    icon = APP_DIR / "app.ico" if (APP_DIR / "app.ico").exists() else target
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut("
          "[Environment]::GetFolderPath('Desktop')+'\\학습관리.lnk');"
          f"$s.TargetPath='{target}';$s.Arguments='{args}';"
          f"$s.WorkingDirectory='{APP_DIR}';$s.IconLocation='{icon}';$s.Save()")
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=60,
                           creationflags=_NO_WINDOW)
        ok = p.returncode == 0
        return {"step": "바탕화면 바로가기", "ok": ok,
                "output": "바탕화면에 '학습관리' 바로가기를 만들었습니다." if ok else p.stderr.decode("utf-8", "replace")[-400:]}
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"step": "바탕화면 바로가기", "ok": False, "output": str(e)}
