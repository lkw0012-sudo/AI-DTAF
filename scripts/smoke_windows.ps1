param([string]$Exe, [string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$resolvedExe = (Resolve-Path -LiteralPath $Exe).Path
if (!$OutputDirectory) { $OutputDirectory = Join-Path $env:TEMP ('DTAFAI-release-smoke-' + [Guid]::NewGuid().ToString('N')) }
$resolvedOutput = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Path $resolvedOutput -Force | Out-Null
$info = New-Object Diagnostics.ProcessStartInfo
$info.FileName = $resolvedExe
$info.Arguments = '--smoke-test "' + $resolvedOutput + '"'
$info.WorkingDirectory = $resolvedOutput
$info.UseShellExecute = $false
$info.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
$info.EnvironmentVariables['PATH'] = "$env:SystemRoot\System32;$env:SystemRoot"
$info.EnvironmentVariables.Remove('PYTHONPATH')
$info.EnvironmentVariables.Remove('PYTHONHOME')
$info.EnvironmentVariables.Remove('QT_QPA_PLATFORM')
$process = [Diagnostics.Process]::Start($info)
if (!$process.WaitForExit(60000)) {
    $process.Kill()
    throw 'Packaged smoke test timed out; inspect startup.log in the application data directory.'
}
if ($process.ExitCode -ne 0) { throw "Packaged smoke test failed (exit $($process.ExitCode)): $resolvedOutput" }
$result = Get-Content -LiteralPath (Join-Path $resolvedOutput 'smoke-result.json') -Raw | ConvertFrom-Json
if (!$result.frozen -or !$result.checks.success -or !$result.checks.window_closed) { throw 'Incomplete packaged smoke result' }
Write-Host "Isolated packaged smoke test passed: $resolvedOutput"
Write-Output $resolvedOutput
