# Start OpenTab.exe with --smoke-test and fail unless it opened its window.
# Usage: Create_Binaries\smoke_test.ps1 path\to\OpenTab.exe
param([Parameter(Mandatory)][string]$Exe)
$Log = Join-Path $env:LOCALAPPDATA "OpenTab\opentab.log"
if (Test-Path $Log) { Remove-Item $Log }
$p = Start-Process -FilePath $Exe -ArgumentList "--smoke-test" -PassThru
if (-not $p.WaitForExit(120000)) { $p.Kill(); $code = "timeout" } else { $code = $p.ExitCode }
$text = if (Test-Path $Log) { Get-Content $Log -Raw } else { "(no log written)" }
Write-Host $text
$one = ($text -replace "`r", "") -replace "`n", "%0A"
if ($code -eq 0 -and $text -match "smoke test passed") {
    Write-Host "::notice title=OpenTab started on Windows::$one"
} else {
    Write-Host "::error title=OpenTab did not start on Windows (exit $code)::$one"
    exit 1
}
