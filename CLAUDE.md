# 학습관리 (개발용 안내)

- 구조: dbmgr 와 같은 방식. `grader/desktop.py`(WebView2 창) → `grader/server.py`(127.0.0.1 HTTP, /api) → `grader/static/`(화면).
- Claude: Claude API 를 쓰지 않는다. `grader/claude_runner.py` 가 이 PC 의 Claude Code(`claude -p`)를 실행하고,
  Claude 는 `claude-plugin/grader/server/grader_mcp.py`(MCP, 표준 라이브러리만) 도구로 /api/mcp/* 를 호출해 채점한다.
- 채점 결과 저장·재시험지·보고서: `grader/service.py`, `grader/pdfout.py`, 기록·히스토리: `grader/storage.py`.
- 개발 실행: `.venv\Scripts\python.exe app.py` (창) / `app.py --server` (서버만) / `--selftest`.
- 배포본: `powershell -ExecutionPolicy Bypass -File build.ps1` → `dist\학습관리\` + zip.
- 학생 사진·채점 기록은 개인정보다. 카톡은 자동 전송하지 않는다(반자동).
