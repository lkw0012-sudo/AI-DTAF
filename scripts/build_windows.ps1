param([string]$Python = 'python', [switch]$SkipInstall)
$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
Set-Location -LiteralPath $repoRoot
function Invoke-Checked { param([string]$Program,[string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed: $Program (exit $LASTEXITCODE)" }
}
$buildEnv = Join-Path $repoRoot '.venv-build'
$buildPython = Join-Path $buildEnv 'Scripts\python.exe'
if (!(Test-Path -LiteralPath $buildPython)) {
    Invoke-Checked $Python @('scripts/check_build_python.py')
    Invoke-Checked $Python @('-m','venv',$buildEnv)
}
Invoke-Checked $buildPython @('scripts/check_build_python.py')
if (!$SkipInstall) {
    Invoke-Checked $buildPython @('-m','pip','install','--disable-pip-version-check','-r','packaging/requirements-windows.lock')
}
Invoke-Checked $buildPython @('-m','pip','check')
Invoke-Checked $buildPython @('scripts/verify_build_lock.py')
Invoke-Checked $buildPython @('-m','unittest','discover','-s','tests','-q')
Invoke-Checked $buildPython @('scripts/make_icon.py')
# Delete only these exact build products, after resolving and checking containment.
foreach ($relative in @('build\DTAFAI','dist\DTAFAI','dist\DTAFAI-2.1.1-win64.zip')) {
    $targetPath = [IO.Path]::GetFullPath((Join-Path $repoRoot $relative))
    if (!$targetPath.StartsWith($repoRoot + '\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Unsafe cleanup target' }
    if (Test-Path -LiteralPath $targetPath) { Remove-Item -LiteralPath $targetPath -Recurse -Force }
}
$originalBuildPath = $env:PATH
try {
    # Qt uses the Windows ICU API. Unrelated tools on PATH can supply an
    # incompatible icuuc.dll and contaminate PyInstaller's dependency scan.
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
    Remove-Item Env:DTAFAI_DIAGNOSTIC_BUILD -ErrorAction SilentlyContinue
    Invoke-Checked $buildPython @('-m','PyInstaller','--noconfirm','--clean','packaging/DTAFAI.spec')
} finally { $env:PATH = $originalBuildPath }
Copy-Item -LiteralPath 'docs\WINDOWS_RELEASE.md' -Destination 'dist\DTAFAI\README.md'
Invoke-Checked $buildPython @('scripts/collect_release_notices.py','dist/DTAFAI')
Invoke-Checked $buildPython @('scripts/verify_windows_bundle.py','dist/DTAFAI')
$smokeOutput = & (Join-Path $PSScriptRoot 'smoke_windows.ps1') -Exe (Join-Path $repoRoot 'dist\DTAFAI\DTAFAI.exe')
$smokeEvidence = Join-Path $repoRoot 'build\release-verification'
New-Item -ItemType Directory -Path $smokeEvidence -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $smokeOutput 'smoke-result.json') -Destination (Join-Path $smokeEvidence 'smoke-result.json')
Copy-Item -LiteralPath (Join-Path $smokeOutput 'framework.png') -Destination (Join-Path $smokeEvidence 'framework.png')
Invoke-Checked $buildPython @('scripts/archive_windows.py')
Invoke-Checked $buildPython @('scripts/finalize_release_evidence.py')
Write-Host 'Built dist\DTAFAI\DTAFAI.exe and dist\DTAFAI-2.1.1-win64.zip'
