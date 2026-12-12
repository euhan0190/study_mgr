@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [학습관리] 설치를 시작합니다. (파이썬 3.11 이상 필요)
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv || (echo 파이썬을 찾지 못했습니다. https://www.python.org 에서 설치하세요 [Add to PATH 체크]. & pause & exit /b 1)
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo 패키지 설치 실패 & pause & exit /b 1)
echo.
echo 설치 완료. 실행.bat 으로 시작한 뒤 [설정] - [기본설정] 을 누르세요.
pause
