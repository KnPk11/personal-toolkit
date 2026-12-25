# SnapFrame (v1.0) build and self-test script (uses built-in .NET Framework 4.x csc.exe).
param(
    [switch]$Test
)

$ErrorActionPreference = "Stop"

$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

if (-not (Test-Path $csc)) {
    Write-Error "C# compiler not found at $csc"
    exit 1
}

$manifest = Join-Path $projectDir "app.manifest"
$outExe = Join-Path $projectDir "SnapFrame.exe"
$sources = Get-ChildItem (Join-Path $projectDir "src") -Filter "*.cs" | Sort-Object Name | ForEach-Object { $_.FullName }

Write-Host "Building SnapFrame.exe ($($sources.Count) source files)..."
& $csc `
    /nologo `
    /target:winexe `
    /optimize+ `
    /platform:anycpu `
    "/win32manifest:$manifest" `
    "/out:$outExe" `
    /reference:System.dll `
    /reference:System.Drawing.dll `
    /reference:System.Windows.Forms.dll `
    $sources

if ($LASTEXITCODE -ne 0) {
    Write-Host "Build FAILED with exit code $LASTEXITCODE" -ForegroundColor Red
    exit $LASTEXITCODE
}

$sizeKB = [math]::Round((Get-Item $outExe).Length / 1KB, 1)
Write-Host "Build SUCCEEDED: $outExe ($sizeKB KB)" -ForegroundColor Green

if ($Test) {
    $bytes = [System.IO.File]::ReadAllBytes($outExe)
    $hasPmV2 = [System.Text.Encoding]::ASCII.GetString($bytes).Contains("PerMonitorV2")
    Write-Host "PerMonitorV2 embedded: $hasPmV2"

    $log = Join-Path $env:TEMP ("snapframe_selftest_" + [guid]::NewGuid().ToString("N") + ".log")
    try {
        $proc = Start-Process -FilePath $outExe -ArgumentList "--selftest", $log -Wait -PassThru
        Write-Host "SelfTest exit code: $($proc.ExitCode)"
        if (Test-Path $log) {
            Get-Content $log
        } else {
            Write-Error "Self-test log file was not created."
            exit 1
        }
        if (-not $hasPmV2 -or $proc.ExitCode -ne 0) {
            exit 1
        }
    }
    finally {
        if (Test-Path $log) {
            Remove-Item $log -Force -ErrorAction SilentlyContinue
        }
    }
}

exit 0
