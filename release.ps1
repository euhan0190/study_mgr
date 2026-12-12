# 학습관리 exe 배포본을 GitHub Releases 에 올리기
#   1) build.ps1 로 dist\study_mgr-<버전>.zip 을 만든 뒤
#   2) powershell -ExecutionPolicy Bypass -File release.ps1  [-Notes "바뀐 점"]
# 프로그램의 ⟳ 업데이트 는 Releases 의 최신 zip 을 받는다. 버전(grader\config.py VERSION)을 올린 뒤 배포할 것.
param([string]$Notes = "")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$repo = "euhan0190/study_mgr"
$py = ".\.venv\Scripts\python.exe"
$ver = (& $py -c "from grader.config import VERSION; print(VERSION)").Trim()
$tag = "v$ver"
$zip = "dist\study_mgr-$ver.zip"
if (-not (Test-Path $zip)) { throw "$zip 이 없습니다. 먼저 build.ps1 을 실행하세요." }
if (git status --porcelain --untracked-files=no) { throw "커밋하지 않은 변경이 있습니다. 먼저 커밋·push 하세요." }
git push origin main
if ($LASTEXITCODE) { throw "git push 실패" }
if (-not $Notes) { $Notes = (git log -1 --pretty=%B) -join "`n" }

if (Get-Command gh -ErrorAction SilentlyContinue) {
    gh release create $tag $zip --repo $repo --title "학습관리 $ver" --notes $Notes --target main
    if ($LASTEXITCODE) { throw "gh release 실패" }
    "완료: https://github.com/$repo/releases/tag/$tag"
    return
}
# gh 가 없으면 git 에 저장된 GitHub 로그인(Git Credential Manager)으로 API 호출
$psi = New-Object System.Diagnostics.ProcessStartInfo "git", "credential fill"
$psi.RedirectStandardInput = $true; $psi.RedirectStandardOutput = $true; $psi.UseShellExecute = $false
$psi.EnvironmentVariables["GIT_TERMINAL_PROMPT"] = "0"
$p = [Diagnostics.Process]::Start($psi)
$in = [Text.Encoding]::ASCII.GetBytes("protocol=https`nhost=github.com`n`n")
$p.StandardInput.BaseStream.Write($in, 0, $in.Length); $p.StandardInput.Close()
$cred = $p.StandardOutput.ReadToEnd() -split "`n"; $p.WaitForExit()
$token = "$(@($cred | Where-Object { $_ -like "password=*" })[0])" -replace "^password=", ""
$token = $token.Trim()
if (-not $token) { throw "GitHub 로그인 정보를 찾지 못했습니다. 한 번 git push 로 로그인하거나 gh 를 설치하세요." }
$h = @{ Authorization = "Bearer $token"; Accept = "application/vnd.github+json"; "X-GitHub-Api-Version" = "2022-11-28" }
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$body = @{ tag_name = $tag; target_commitish = "main"; name = "학습관리 $ver"; body = $Notes } | ConvertTo-Json
$rel = Invoke-RestMethod -Method Post -Uri "https://api.github.com/repos/$repo/releases" -Headers $h `
    -Body ([Text.Encoding]::UTF8.GetBytes($body)) -ContentType "application/json; charset=utf-8"
$name = Split-Path $zip -Leaf
$up = "https://uploads.github.com/repos/$repo/releases/$($rel.id)/assets?name=$name"
Invoke-RestMethod -Method Post -Uri $up -Headers $h -InFile $zip -ContentType "application/zip" -TimeoutSec 3600 | Out-Null
"완료: $($rel.html_url)"
