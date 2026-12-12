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
Get-Process -Name $name -ErrorAction SilentlyContinue | Stop-Process -Force -PassThru | Wait-Process -Timeout 15 -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1   # WebView2 하위 프로세스가 DLL 을 놓을 때까지

# 1) MCP 서버 exe (표준 라이브러리만, 콘솔)
& $py -m PyInstaller --noconfirm --onefile --console --name grader-mcp `
    --distpath claude-plugin\grader\bin --workpath $work --specpath $work `
    claude-plugin\grader\server\grader_mcp.py
if ($LASTEXITCODE) { throw "grader-mcp 빌드 실패" }

# 2) 프로그램 (폴더형: exe + _internal)
& $py -m PyInstaller --noconfirm --onedir --windowed --name $name --icon "$PSScriptRoot\app.ico" `
    --distpath dist --workpath $work --specpath $work `
    --add-data "$PSScriptRoot\grader\static;grader\static" --add-data "$PSScriptRoot\지침;지침_기본" `
    --collect-all webview --collect-all clr_loader --collect-all pythonnet --collect-data reportlab `
    --collect-submodules reportlab.graphics.barcode `
    --hidden-import win32timezone --collect-all zxingcpp app.py
if ($LASTEXITCODE) { throw "프로그램 빌드 실패" }

# 3) 플러그인·안내문 복사, zip
$out = "dist\$name"
Remove-Item "$out\claude-plugin" -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item claude-plugin "$out\claude-plugin" -Recurse
Get-ChildItem "$out\claude-plugin" -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
Copy-Item README.txt "$out\README.txt"
$zip = "dist\study_mgr-$ver.zip"          # GitHub Releases 첨부용(영문 이름)
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive -Path $out -DestinationPath $zip
Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
"완료: $out , $zip"
