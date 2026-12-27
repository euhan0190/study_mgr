# 학습관리 배포본 만들기:  powershell -ExecutionPolicy Bypass -File build.ps1
# 결과: dist\학습관리\ (학습관리.exe, _internal, claude-plugin, README.txt) 와 dist\study_mgr-<버전>.zip
# GitHub 에 배포: powershell -ExecutionPolicy Bypass -File release.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    python -m venv .venv
    & $py -m pip install -r requirements.txt pyinstaller
}
$ver = (& $py -c "from grader.config import VERSION; print(VERSION)").Trim()
$name = "학습관리"
$work = Join-Path $env:TEMP "grader-build"
# 빌드는 dist\학습관리 를 지우고 새로 만들어 zip 으로 묶는다. 그 안에 작업 자료가 있으면 지워지거나 배포본에 섞이므로 멈춘다.
if (Test-Path "dist\$name\data") { throw "dist\$name\data 에 작업 자료가 있습니다. 다른 곳으로 옮긴 뒤 다시 빌드하세요." }
Get-Process -Name $name -ErrorAction SilentlyContinue | Stop-Process -Force -PassThru | Wait-Process -Timeout 15 -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1   # WebView2 하위 프로세스가 DLL 을 놓을 때까지

# 1) MCP 서버 exe (표준 라이브러리만, 콘솔)
& $py -m PyInstaller --noconfirm --onefile --console --name grader-mcp `
    --distpath claude-plugin\grader\bin --workpath $work --specpath $work `
    claude-plugin\grader\server\grader_mcp.py
if ($LASTEXITCODE) { throw "grader-mcp 빌드 실패" }

# 2) 프로그램 (폴더형: exe + _internal)
& $py -m PyInstaller --noconfirm --onedir --windowed --name $name --icon "$PSScriptRoot\app.ico" `
    --distpath "$work\dist" --workpath $work --specpath $work `
    --add-data "$PSScriptRoot\grader\static;grader\static" --add-data "$PSScriptRoot\지침;지침_기본" `
    --collect-all webview --collect-all clr_loader --collect-all pythonnet --collect-data reportlab `
    --collect-submodules reportlab.graphics.barcode `
    --hidden-import win32timezone --collect-all zxingcpp app.py
if ($LASTEXITCODE) { throw "프로그램 빌드 실패" }

# 3) 플러그인·안내문 복사, zip
$out = "$work\dist\$name"          # 임시 폴더에서 다 만든 뒤 dist 로 옮긴다(dist 폴더를 탐색기로 열어 두어도 된다)
Copy-Item claude-plugin "$out\claude-plugin" -Recurse
Get-ChildItem "$out\claude-plugin" -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
Copy-Item README.txt "$out\README.txt"
$zip = "dist\study_mgr-$ver.zip"          # GitHub Releases 첨부용(영문 이름)
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive -Path $out -DestinationPath $zip
robocopy $out "dist\$name" /MIR /R:5 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "dist\$name 에 복사하지 못했습니다." }
$global:LASTEXITCODE = 0
Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
"완료: dist\$name , $zip"
