"""화면 안 Claude 대화 패널: 이 PC 의 Claude Code(claude -p)를 실행한다.

Claude 는 학습관리 MCP 도구(mcp__grader__*)만 쓴다. 파일 읽기·명령 실행 같은 다른 도구는 막는다.
사용량·요금은 이 PC 에 로그인한 Claude 계정 기준이다(Claude API 키를 따로 쓰지 않는다).
"""
from __future__ import annotations

import itertools
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import sigma
from .config import APP_DIR, DATA_DIR, FROZEN, PLUGIN_DIR, Settings

NO_WINDOW = 0x08000000
MCP_PREFIX = "mcp__grader__"
SIGMA_PREFIX = "mcp__sigma__"
PLUGIN_ID = "grader@grader-local"
MARKETPLACE = "grader-local"
BLOCKED_TOOLS = ["Bash", "PowerShell", "Edit", "Write", "MultiEdit", "NotebookEdit", "Read", "Glob", "Grep",
                 "WebFetch", "WebSearch", "Task", "Agent"]

SYSTEM_PROMPT = """당신은 '학습관리' 프로그램 안의 Claude 입니다. 선생님을 도와 학생 답안 사진을 채점합니다.
반드시 학습관리 도구(grader_*, list_*, read_*, view_*, save_*, get_*, update_* 등)만 사용합니다.

채점 순서:
1. grader_status 로 지금 화면 상태(선택한 학생·지침·사진 폴더·문제 폴더)를 확인한다.
2. read_guide 로 지침을 끝까지 읽는다. 지침 뒤에 붙은 '공통 규칙'(정확성·틀린 원인·문제 뽑기·리포트 근거)도 반드시 지킨다.
3. list_photos 로 사진 목록을 보고, view_photo 로 사진을 모두 본다.
   학생 확인: 출력물 QR 의 '받는 학생'(출력 기록) > 사진 아래 꼬리말 글(예: "20261212 시그마수학 홍길동") > 화면에서 고른 학생 순으로 믿는다.
   셋이 서로 다르면 채점하기 전에 선생님께 누구로 저장할지 묻는다. 한 폴더에 여러 학생의 사진이 섞였으면 학생별로 나눠 따로 채점·저장한다.
4. 시험 찾기: list_photos 결과에 '출력물 QR 로 찾은 시험지'가 있으면 그 파일과 원본 쪽이 시험이다(가장 확실).
   QR 을 못 읽었는데 사진 아래에 'HG F:xxxx p37 · P:xxxx' 글자가 보이면 find_by_code 로 찾는다(끝의 '2/5' 까지 넣는다).
   '출력한 문제' 가 나오면 문제만 골라 모은 시험지다: 그 문제만 채점하고, 원본 쪽의 다른 문제는 넣지 않는다(무응답이 아님).
   그다음, 선생님이 시험지 파일(exam_files, 여러 개일 수 있음)을 골랐으면 그 파일들을 쓴다.
   문제지·답안지·틀린 문제를 뽑을 문제지 등이 섞여 있을 수 있으니 각 파일을 읽어 역할을 판단하고,
   애매하면 선생님께 묻는다. save_grading 의 exam_folder 는 문제지가 든 폴더로 한다.
   고른 파일이 없으면 list_exams(hint) 로 찾고, 후보가 여럿이면
   view_exam_page·read_exam_text 로 사진과 비교해 고른다. 확신이 없으면 후보를 보여주고 선생님께 묻는다.
5. 문제지·답안지를 read_exam_text 와 view_exam_page(그림·수식이 있으면 꼭)로 읽는다.
   get_history 로 이전 기록이 있으면 최근 기록 1~2건을 get_record 로 보고 단원 이름(topic)과 되풀이되는 약점을 맞춘다.
6. 채점해서 save_grading 을 호출한다. 문제지의 모든 문항을 넣는다('출력한 문제' 가 있으면 그 문제만).
   - question_text 는 재시험지에 그대로 인쇄되므로 원문(보기 포함)을 정확히 옮긴다. 그림 문제는 source_file·source_page·figure_box.
   - 정답이 아닌 문항은 error_type, 학생 답이 보이는 사진은 answer_photo.
   - 글씨·판단이 애매하면 추측하지 말고 needs_review=true + review_reason(까닭 한 줄). 확실한 문항에는 표시하지 않는다.
   - 학부모 글은 이번 결과에 근거한 내용만, 근거 문항·단원과 함께.
   - 저장 전에 공통 규칙의 '저장 전 스스로 점검'을 한다.
7. 저장 결과(점수, 틀린 문항, 확인 필요 문항, 자동 점검)를 짧게 알려준다.
   확인 필요 문항이 있으면 화면의 '🔎 검토' 에서 사진과 함께 확인해 달라고 한다. 카톡은 선생님이 화면에서 직접 보낸다.

선생님이 검토 화면에서 채점을 고친 뒤 보고서 글을 다시 써 달라고 하면:
get_record 로 지금 결과와 고친 이력(edits)을 읽고, update_report_text 로 학부모 요약·잘한 점·보완할 점·가정에서 도와주실 점만 고친다.
문항 결과·점수는 바꾸지 않는다.

답은 한국어로, 짧고 분명하게 쓴다.

답 화면 형식: 대화 패널은 HTML 을 그대로 그려 준다.
채점 결과·기록 목록·비교처럼 표나 정리된 화면이 나은 답은 ```html 코드 블록 하나에 HTML 조각(<body> 안 내용)으로 쓴다.
- 표(<table>), 제목(<h3>), 색 강조(인라인 style: 정답 초록 #16a34a, 오답 빨강 #dc2626, 확인 필요 주황 #d97706) 를 쓴다.
- <script> 는 쓰지 않는다(실행되지 않음). 외부 CSS·글꼴·이미지 주소도 쓰지 않는다.
- 짧은 대답·질문은 HTML 없이 보통 글(마크다운)로 쓴다."""

SIGMA_PROMPT = """
[Sigma 학원관리 연결됨]
sigma 도구(mcp__sigma__*)로 Sigma 학원관리(edu.ptec.kr)의 학원 현황·통계·학생·반·출결·학습·미납을 조회할 수 있다.
연결은 로그인한 직원의 학원·권한 범위 안에서만 동작한다.
- 통계·리포트: academy_overview, monthly_trend, class_stats, find_students, student_report, attendance_alerts,
  learning_alerts, unpaid_invoices 를 먼저 쓴다. 그 밖의 조회는 api_catalog(query) 로 찾고 api_get 으로 부른다.
- 특정 학생이면 find_students 로 studentId 를 찾고 student_report 를 부른다. 동명이인은 학년·반으로 구분해 묻는다.
- 학습관리의 채점 기록(get_history 등)과 Sigma 정보를 함께 보여 달라고 하면 두 도구를 같이 써서 정리한다.
- 숫자와 사실은 도구 결과에만 근거한다. 비율은 소수 첫째 자리, 금액은 원 단위 천 단위 쉼표.
- 연결 오류("연결되어 있지 않습니다", "만료")가 나면 상단 '학원관리' 화면에서 '🔑 로그인'을 눌러 다시 로그인하라고 안내한다.
"""

SIGMA_WRITE_PROMPT = """수정(등록·변경·삭제)은 반드시 두 번에 나눈다:
1. api_catalog 로 요청 모양을 확인하고 prepare_change 로 준비한다(아무것도 바뀌지 않는다).
2. 바뀌는 내용(현재 값 → 새 값, 건수)과 changeId 를 보여 주고 "실행할까요?" 라고 묻고 이번 답을 끝낸다.
3. 선생님이 다음 메시지에서 분명히 동의했을 때만 apply_change(changeId) 를 부른다. 같은 답 안에서 prepare 와 apply 를 함께 하지 않는다.
   changeId 는 10분 뒤 만료된다. 여러 건이면 한꺼번에 보여 주고 한 번 동의받은 뒤 하나씩 실행하고, 실패한 건은 사유와 함께 알린다.
- 직원·권한·구독·결제·현금영수증·문자 발송·연동 설정은 Claude 로 바꿀 수 없다. Sigma 화면에서 하라고 안내한다.
"""

SIGMA_READONLY_PROMPT = """이 프로그램에서는 Sigma 데이터 변경이 꺼져 있다(조회만). 변경을 부탁받으면
'Σ 학원관리' 화면에서 '변경 허용'을 켜야 한다고 안내한다. prepare_change·apply_change 는 쓰지 않는다.
"""


# ---------------------------------------------------------------- Claude Code 찾기
def find_claude(s: Settings) -> str | None:
    if s.claude_path and Path(s.claude_path).exists():
        return s.claude_path
    for name in ("claude", "claude.exe", "claude.cmd"):
        p = shutil.which(name)
        if p:
            return p
    home = Path.home()
    for p in (home / ".local" / "bin" / "claude.exe",
              Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd"):
        if p.exists():
            return str(p)
    return None


def _cmd(exe: str, args: list[str]) -> list[str]:
    return (["cmd", "/c", exe] if exe.lower().endswith((".cmd", ".bat")) else [exe]) + args


def _run(exe: str, args: list[str], timeout: int = 120) -> tuple[int, str]:
    try:
        p = subprocess.run(_cmd(exe, args), capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
                           stdin=subprocess.DEVNULL)
        out = (p.stdout + p.stderr).decode("utf-8", "replace").strip()
        return p.returncode, out
    except subprocess.TimeoutExpired:
        return -1, "시간 초과"
    except OSError as e:
        return -1, str(e)


def mcp_command() -> list[str]:
    """MCP 서버 실행 명령. 배포본은 grader-mcp.exe, 개발 중에는 파이썬 + 스크립트."""
    exe = PLUGIN_DIR / "grader" / "bin" / "grader-mcp.exe"
    if FROZEN or exe.exists():
        return [str(exe)]
    py = Path(sys.executable)
    pyw = py.with_name("python.exe") if py.name.lower() == "pythonw.exe" else py
    return [str(pyw), str(PLUGIN_DIR / "grader" / "server" / "grader_mcp.py")]


def write_mcp_config(url: str, sigma_key: str | None = None) -> Path:
    cmd = mcp_command()
    cfg = {"mcpServers": {"grader": {"command": cmd[0], "args": cmd[1:], "env": {"GRADER_URL": url}}}}
    if sigma_key:     # Sigma 는 학습관리 서버가 토큰을 붙여 전달한다(Claude 에게 토큰을 주지 않는다)
        cfg["mcpServers"]["sigma"] = {"type": "http", "url": f"{url}/api/sigma/mcp",
                                      "headers": {"X-Grader-Key": sigma_key}}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    p = DATA_DIR / "mcp.json"
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


_status_cache: dict = {}


def status(s: Settings, force: bool = False) -> dict:
    if _status_cache and not force and time.time() - _status_cache.get("_at", 0) < 60:
        return {k: v for k, v in _status_cache.items() if k != "_at"}
    exe = find_claude(s)
    st = {"claude": exe, "version": None, "error": None, "plugin_installed": None,
          "plugin_dir": str(PLUGIN_DIR), "mcp": all(Path(c).exists() for c in mcp_command()[:2]),
          "model": s.claude_model}
    if exe:
        code, out = _run(exe, ["--version"], 30)
        if code == 0:
            st["version"] = out.splitlines()[0] if out else "?"
            code, out = _run(exe, ["plugin", "list"], 60)
            if code == 0:
                st["plugin_installed"] = "grader@grader-local" in out or "grader-local" in out
        else:
            st["error"] = out[-300:]
    _status_cache.clear()
    _status_cache.update(st, _at=time.time())
    return st


def install_plugin(s: Settings) -> dict:
    exe = find_claude(s)
    if not exe:
        return {"ok": False, "steps": [{"step": "Claude Code 찾기", "ok": False, "output": "Claude Code 가 없습니다."}]}
    steps = []
    code, out = _run(exe, ["plugin", "marketplace", "add", str(PLUGIN_DIR)], 180)
    if code != 0 and "already" in out.lower():
        code, out = _run(exe, ["plugin", "marketplace", "update", MARKETPLACE], 180)
    steps.append({"step": "마켓플레이스 추가", "ok": code == 0, "output": out})
    code, out = _run(exe, ["plugin", "install", PLUGIN_ID], 180)
    if code != 0 and "already" in out.lower():
        code, out = _run(exe, ["plugin", "update", PLUGIN_ID], 180)
    steps.append({"step": "플러그인 설치", "ok": code == 0, "output": out})
    _status_cache.clear()
    return {"ok": all(x["ok"] for x in steps), "steps": steps}


# ---------------------------------------------------------------- 대화 실행
class Run:
    def __init__(self, rid: str):
        self.id = rid
        self.events: list[dict] = []
        self.session: str | None = None
        self.done = False
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.started = time.time()
        self.stderr = ""

    def add(self, **e):
        with self.lock:
            self.events.append(e)


_runs: dict[str, Run] = {}
_ids = itertools.count(1)


def start_chat(s: Settings, url: str, message: str, session: str | None, sigma_key: str | None = None) -> Run:
    exe = find_claude(s)
    if not exe:
        raise RuntimeError("이 PC 에서 Claude Code 를 찾지 못했습니다. 상단 '플러그인' 에서 설치 안내를 보세요.")
    for k in [k for k, r in _runs.items() if r.done and time.time() - r.started > 3600]:
        _runs.pop(k, None)
    use_sigma = bool(sigma_key) and sigma.status()["connected"]
    mcp = write_mcp_config(url, sigma_key if use_sigma else None)
    allowed, blocked, prompt = ["mcp__grader"], list(BLOCKED_TOOLS), SYSTEM_PROMPT
    if use_sigma:
        allowed.append("mcp__sigma")
        blocked.append(SIGMA_PREFIX + "sigma_login")      # 연결은 화면의 '연결' 버튼으로
        prompt += SIGMA_PROMPT + (SIGMA_WRITE_PROMPT if s.sigma_allow_write else SIGMA_READONLY_PROMPT)
        if not s.sigma_allow_write:
            blocked += [SIGMA_PREFIX + "prepare_change", SIGMA_PREFIX + "apply_change"]
    args = ["-p", "--output-format", "stream-json", "--verbose",
            "--mcp-config", str(mcp), "--strict-mcp-config",
            "--allowedTools", *allowed,
            "--disallowedTools", *blocked,
            "--append-system-prompt", prompt]
    if session:
        args += ["--resume", session]
    if s.claude_model:
        args += ["--model", s.claude_model]
    env = dict(os.environ)
    env.setdefault("MAX_MCP_OUTPUT_TOKENS", "80000")
    run = Run(str(next(_ids)) + "-" + str(int(time.time())))
    _runs[run.id] = run
    cwd = s.root if s.root.exists() else APP_DIR
    run.proc = subprocess.Popen(_cmd(exe, args), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, cwd=str(cwd), env=env, creationflags=NO_WINDOW)
    run.proc.stdin.write(message.encode("utf-8"))
    run.proc.stdin.close()
    threading.Thread(target=_read_stdout, args=(run,), daemon=True).start()
    threading.Thread(target=_read_stderr, args=(run,), daemon=True).start()
    return run


def _tool_text(content) -> str:
    if isinstance(content, str):
        return content
    parts = []
    for c in content or []:
        if c.get("type") == "text":
            parts.append(c.get("text", ""))
        elif c.get("type") == "image":
            parts.append("[이미지]")
    return "\n".join(parts)


def _read_stdout(run: Run):
    first_text = True
    got_result = False
    for raw in run.proc.stdout:
        try:
            m = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            continue
        t = m.get("type")
        if m.get("session_id"):
            run.session = m["session_id"]
        if t == "assistant":
            for b in m.get("message", {}).get("content", []):
                if b.get("type") == "text" and b.get("text"):
                    if not first_text:
                        run.add(t="turn")
                    first_text = False
                    run.add(t="text", d=b["text"])
                elif b.get("type") == "tool_use":
                    name = b.get("name", "")
                    run.add(t="tool", id=b.get("id"), name=name.removeprefix(MCP_PREFIX).replace(SIGMA_PREFIX, "Σ "),
                            input=json.dumps(b.get("input", {}), ensure_ascii=False, indent=1))
        elif t == "user":
            content = m.get("message", {}).get("content", [])
            if isinstance(content, list):
                for b in content:
                    if b.get("type") == "tool_result":
                        txt = _tool_text(b.get("content"))
                        run.add(t="tool_result", id=b.get("tool_use_id"), text=txt[:4000],
                                error=bool(b.get("is_error")))
        elif t == "result":
            got_result = True
            err = bool(m.get("is_error")) or m.get("subtype") not in (None, "success")
            run.add(t="result", ok=not err, text=(m.get("result") or m.get("subtype")) if err else "",
                    ms=m.get("duration_ms"), cost=m.get("total_cost_usd"))
    run.proc.wait()
    time.sleep(0.2)
    if not got_result:
        tail = run.stderr.strip()[-800:]
        run.add(t="result", ok=False, text=tail or f"Claude Code 가 종료되었습니다(코드 {run.proc.returncode}).",
                ms=int((time.time() - run.started) * 1000), cost=None)
    run.done = True


def _read_stderr(run: Run):
    for raw in run.proc.stderr:
        run.stderr += raw.decode("utf-8", "replace")
        if len(run.stderr) > 20000:
            run.stderr = run.stderr[-10000:]


def poll(rid: str, after: int) -> dict | None:
    run = _runs.get(rid)
    if not run:
        return None
    with run.lock:
        ev = run.events[after:]
        nxt = len(run.events)
    return {"events": ev, "next": nxt, "done": run.done and nxt == len(run.events), "session": run.session}


def stop(rid: str) -> None:
    run = _runs.get(rid)
    if run and run.proc and run.proc.poll() is None:
        subprocess.run(["taskkill", "/PID", str(run.proc.pid), "/T", "/F"], capture_output=True,
                       creationflags=NO_WINDOW)
