# 학습관리 (개발용 안내)

- 구조: dbmgr 와 같은 방식. `grader/desktop.py`(WebView2 창) → `grader/server.py`(127.0.0.1 HTTP, /api) → `grader/static/`(화면).
- Claude: Claude API 를 쓰지 않는다. `grader/claude_runner.py` 가 이 PC 의 Claude Code(`claude -p`)를 실행하고,
  Claude 는 `claude-plugin/grader/server/grader_mcp.py`(MCP, 표준 라이브러리만) 도구로 /api/mcp/* 를 호출해 채점한다.
- Σ 학원관리: `grader/sigma.py`(Sigma edu.ptec.kr OAuth·MCP 클라이언트, 토큰은 sigma-academy 플러그인과 공유
  `~/.sigma-academy/credentials.json`), 화면 `grader/static/sigma.js`. Claude 대화 패널에는 `/api/sigma/mcp`
  (앱이 토큰을 붙여 전달하는 MCP HTTP 프록시, 실행마다 바뀌는 X-Grader-Key 필요)를 `sigma` 서버로 넘긴다.
  변경(prepare_change/apply_change)은 설정 `sigma_allow_write` 가 켜져 있을 때만.
- 채점 결과 저장·재시험지·보고서: `grader/service.py`, `grader/pdfout.py`, 기록·히스토리: `grader/storage.py`.
- 일부 출력: 쪽 뽑기·문제 모으기 `grader/printout.py`, 문제 네모 찾기 `grader/problems.py`(책마다 번호 글꼴을 익힘), QR `grader/stamp.py`.
- 개발 실행: `.venv\Scripts\python.exe app.py` (창) / `app.py --server` (서버만) / `--selftest`.
- 배포본: `powershell -ExecutionPolicy Bypass -File build.ps1` → `dist\학습관리\` + zip.
- 학생 사진·채점 기록은 개인정보다. 카톡은 자동 전송하지 않는다(반자동).
