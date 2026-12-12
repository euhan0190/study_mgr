# 학습관리 (study_mgr)

학생 답안 사진 채점 · 재시험지 · 학부모 보고서를 만드는 Windows 데스크톱 프로그램입니다.
채점은 이 PC 에 설치·로그인된 **Claude Code** 로 합니다(Claude API 키를 따로 쓰지 않습니다).
자세한 사용법은 [README.txt](README.txt) 를 보세요.

---

## 1. 내려받아 쓰기 (처음 쓰는 사람)

### 준비물
- Windows 10/11
- [Python 3.11 이상](https://www.python.org/downloads/) — 설치할 때 **Add python.exe to PATH** 를 체크
- [Claude Code](https://claude.com/claude-code) — 설치 후 한 번 로그인
- (선택) [Git](https://git-scm.com/download/win) — 있으면 업데이트가 `git pull` 로 됩니다

### 받기 — 둘 중 하나
- **Git**: 원하는 폴더에서
  ```
  git clone https://github.com/euhan0190/study_mgr.git
  ```
- **ZIP**: GitHub 화면의 초록색 **Code → Download ZIP** → 원하는 폴더(예: `D:\학습관리`)에 압축 풀기

### 설치와 첫 실행
1. 받은 폴더에서 **`설치.bat`** 더블클릭 (가상환경 `.venv` 를 만들고 필요한 패키지를 설치)
2. **`실행.bat`** 더블클릭 → 프로그램 창이 뜹니다
3. 상단 **⚙ 설정 → 🛠 기본설정** 클릭
   - 작업 폴더를 **받은 폴더\data** 로 정하고 지침·문제은행·제출함·학생 폴더와 기본 지침을 만듭니다
   - 바탕화면에 '학습관리' 바로가기를 만듭니다(선택)
   - Claude 플러그인 설치(선택)
4. 상단 **🧩 플러그인** 에서 Claude Code 상태를 확인합니다

> 받은 폴더가 어디든(`C:\projects\python\study` 가 아니어도) 그 폴더 기준으로 설정됩니다.

## 2. 최신 판으로 업데이트

상단 **⟳ 업데이트** → GitHub 최신 판과 비교 → **최신 판으로 갱신** → **다시 시작**.

**업데이트해도 지워지지 않는 것**
| 무엇 | 어디 |
|---|---|
| 학생 기록·제출 사진·문제은행·지침·출력 기록 | 작업 폴더 (기본설정이면 `받은 폴더\data`) |
| 프로그램 설정·로그 | `%APPDATA%\StudyGrader` |
| 파이썬 패키지 | `받은 폴더\.venv` |

- **git 으로 받은 경우**: `git pull --ff-only` 로 갱신합니다. 프로그램 파일을 직접 고친 게 있으면 덮어쓰지 않고 멈춥니다.
- **ZIP 으로 받은 경우**: 최신 ZIP 을 받아 프로그램 파일만 덮어씁니다. `data`, `.venv` 등은 건드리지 않고,
  바뀌는 파일의 이전 판은 `_업데이트백업\<날짜_시각>\` 에 남깁니다.
- `requirements.txt` 가 바뀌었으면 필요한 패키지도 자동으로 설치합니다.
- 작업 자료는 `data` 폴더와 `.gitignore` 로 GitHub 에 **올라가지 않습니다**(개인정보).

---

## 3. GitHub 에 올리기 (관리자용)

저장소: <https://github.com/euhan0190/study_mgr>

### 처음 한 번
```powershell
cd C:\projects\python\study
git init
git add .
git status            # data\, .venv\, dist\ 가 목록에 없는지 꼭 확인 (학생 개인정보)
git commit -m "first commit"
git branch -M main
git remote add origin https://github.com/euhan0190/study_mgr.git
git push -u origin main
```
처음 push 할 때 GitHub 로그인 창이 뜨면 로그인합니다(Git Credential Manager).

### 고친 뒤 올리기
1. 사용자에게 업데이트를 알리려면 `grader/config.py` 의 `VERSION` 을 올립니다(예: `2.1.0` → `2.1.1`).
   `claude-plugin/grader/.claude-plugin/plugin.json` 의 `version` 도 같이 맞춥니다.
2. 올리기
   ```powershell
   git add .
   git status         # 개인정보 파일이 없는지 확인
   git commit -m "무엇을 고쳤는지"
   git push
   ```
3. 사용자는 프로그램의 **⟳ 업데이트** 로 받습니다(커밋이 바뀌면 새 판으로 알립니다).

### 올리면 안 되는 것 (`.gitignore` 에 들어 있음)
- `data/` — 학생 사진·채점 기록·문제은행 (개인정보·저작물)
- `.venv/`, `dist/`, `claude-plugin/grader/bin/` — 설치·빌드 결과
- 실수로 올렸다면 `git rm -r --cached data` 후 커밋하고, 이미 공개됐다면 GitHub 에서 저장소 기록 정리가 필요합니다.

### exe 배포본 (선택)
```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```
`dist\학습관리-<버전>.zip` 이 생깁니다. GitHub 저장소의 **Releases → Draft a new release** 에 zip 을 첨부해 배포할 수 있습니다.
exe 배포본은 프로그램 안에서 갱신하지 않고, 업데이트 버튼이 GitHub 페이지를 엽니다.

## 개발
- 실행: `.venv\Scripts\python.exe app.py` (창) / `app.py --server` (서버만) / `app.py --selftest`
- 구조: `grader/desktop.py`(WebView2 창) → `grader/server.py`(127.0.0.1 HTTP) → `grader/static/`(화면)
- 업데이트·기본설정: `grader/updater.py`
