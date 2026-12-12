# 학습관리 (study_mgr)

학생 답안 사진 채점 · 재시험지 · 학부모 보고서를 만드는 Windows 데스크톱 프로그램입니다.
채점은 이 PC 에 설치·로그인된 **Claude Code** 로 합니다(Claude API 키를 따로 쓰지 않습니다).
자세한 사용법은 [README.txt](README.txt) 를 보세요.

---

## 1. 내려받아 쓰기 (처음 쓰는 사람) — 파이썬 필요 없음

### 준비물
- Windows 10/11
- [Claude Code](https://claude.com/claude-code) — 설치 후 한 번 로그인 (채점에 씀)

### 받기와 첫 실행
1. **[Releases](https://github.com/euhan0190/study_mgr/releases/latest)** 에서 `study_mgr-<버전>.zip` 을 받습니다.
2. 원하는 폴더(예: `D:\학습관리`)에 압축을 풉니다. 안에 `학습관리\학습관리.exe` 가 있습니다.
3. **`학습관리.exe`** 실행 (Windows 보호 화면이 뜨면 "추가 정보 → 실행")
4. 상단 **⚙ 설정 → 🛠 기본설정** 클릭
   - 작업 폴더를 **exe 가 있는 폴더\data** 로 정하고 지침·문제은행·제출함·학생 폴더와 기본 지침을 만듭니다
   - 바탕화면에 '학습관리' 바로가기를 만듭니다(선택)
   - Claude 플러그인 설치(선택)
5. 상단 **🧩 플러그인** 에서 Claude Code 상태를 확인합니다

> 압축을 어디에 풀어도 그 폴더 기준으로 설정됩니다.

## 2. 최신 판으로 업데이트

상단 **⟳ 업데이트** → GitHub 최신 판과 비교 → **최신 판으로 갱신** → **다시 시작**.
최신 zip 을 받아 두었다가, 프로그램이 꺼진 뒤 **프로그램 파일(학습관리.exe, _internal, claude-plugin, README)만** 바꾸고 다시 띄웁니다.

**업데이트해도 지워지지 않는 것**
| 무엇 | 어디 |
|---|---|
| 학생 기록·제출 사진·문제은행·지침·출력 기록 | 작업 폴더 (기본설정이면 `exe 폴더\data`, 아니면 `문서\학습관리`) |
| 프로그램 설정·로그 | `%APPDATA%\StudyGrader` (업데이트 기록: `update.log`) |

- 작업 자료는 GitHub 에 **올라가지 않습니다**(`.gitignore`, 개인정보).
- 소스(git clone)로 실행하는 개발용 폴더에서는 같은 버튼이 `git pull --ff-only` 로 갱신합니다(고친 파일이 있으면 멈춤).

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

### 고친 뒤 새 판 배포하기
1. `grader/config.py` 의 `VERSION` 을 올립니다(예: `2.2.0` → `2.2.1`).
   `claude-plugin/grader/.claude-plugin/plugin.json` 의 `version` 도 같이 맞춥니다.
   **버전을 올려야 사용자 프로그램이 새 판으로 알아봅니다.**
2. 소스 올리기
   ```powershell
   git add .
   git status         # 개인정보 파일이 없는지 확인
   git commit -m "무엇을 고쳤는지"
   git push
   ```
3. exe 만들기와 Releases 배포
   ```powershell
   powershell -ExecutionPolicy Bypass -File build.ps1      # dist\study_mgr-<버전>.zip
   powershell -ExecutionPolicy Bypass -File release.ps1 -Notes "바뀐 점"
   ```
   `release.ps1` 은 `gh` 가 있으면 그것으로, 없으면 git 에 저장된 GitHub 로그인으로 Release(`v<버전>`)를 만들고 zip 을 첨부합니다.
   (브라우저로 하려면: 저장소 → **Releases → Draft a new release** → 태그 `v<버전>` → zip 첨부 → Publish)
4. 사용자는 프로그램의 **⟳ 업데이트** 로 받습니다.

### 올리면 안 되는 것 (`.gitignore` 에 들어 있음)
- `data/` — 학생 사진·채점 기록·문제은행 (개인정보·저작물)
- `.venv/`, `dist/`, `claude-plugin/grader/bin/` — 설치·빌드 결과 (exe 는 Releases 에만 올림)
- 실수로 올렸다면 `git rm -r --cached data` 후 커밋하고, 이미 공개됐다면 GitHub 에서 저장소 기록 정리가 필요합니다.

## 개발 (소스로 실행)
- 처음: `설치.bat` (파이썬 3.11 이상 필요) → `실행.bat`
- 실행: `.venv\Scripts\python.exe app.py` (창) / `app.py --server` (서버만) / `app.py --selftest`
- 구조: `grader/desktop.py`(WebView2 창) → `grader/server.py`(127.0.0.1 HTTP) → `grader/static/`(화면)
- 업데이트·기본설정: `grader/updater.py`
