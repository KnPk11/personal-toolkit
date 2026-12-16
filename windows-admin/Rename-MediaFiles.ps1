<#
.SYNOPSIS
    Normalises camera/smartphone photo filenames and high-resolution game/capture screenshots (v1.0).

.DESCRIPTION
    Interactive PowerShell utility offering two batch-renaming modes for a target folder:
      1. Pixel / Camera Naming (PXL_*, IMG_* with millisecond timestamps and suffixes like .NIGHT or .MP)
         e.g. PXL_20251126_104132610.NIGHT.jpg -> 2025-11-26 - 104132-610.NIGHT.jpg
      2. Game / Capture Screenshot Naming (<App>_YYYY-MM-DD_HH-MM-SS.mmm_<Width>x<Height>)
         e.g. Capture_2025-11-28_19-00-11.161_3840x2160.png -> 2025-11-28 19-00-11.161 (3840x2160).png

.NOTES
    Version: 1.0
#>

# ===============================
# Photo Renaming Utility
# Modes:
# 1 = Pixel PXL_* Format (Supports .NIGHT, .MP suffixes)
# 2 = Game / capture screenshot format
# ===============================

$mode = Read-Host "Choose rename mode (1 = PXL, 2 = Capture)"
$folder = Read-Host "Enter directory path to process (without quotes)"

# Verify path exists before trying to enter it
if (-not (Test-Path $folder)) {
    Write-Host "❌ Path not found. Aborting." -ForegroundColor Red
    pause
    exit
}

Set-Location $folder

switch ($mode) {

    # ---------------------------
    # MODE 1 — PXL Naming
    # From: PXL_20251126_104132610.NIGHT
    # To:   2025-11-26 - 104132-610.NIGHT
    # ---------------------------
    "1" {
        Get-ChildItem -File | ForEach-Object {
            # Capture date, time, milliseconds, and trailing suffixes (.NIGHT, .MP, etc.)
            if ($_.BaseName -match '^(?:PXL_|IMG_)(\d{4})(\d{2})(\d{2})_(\d{6})(\d{3})(.*)$') {

                # $Matches Breakdown:
                # [1] Year, [2] Month, [3] Day, [4] Time, [5] Millis, [6] Suffix (.NIGHT)

                $newName = "{0}-{1}-{2} - {3}-{4}{5}{6}" -f $Matches[1], $Matches[2], $Matches[3], $Matches[4], $Matches[5], $Matches[6], $_.Extension

                # Check if name is actually different to avoid errors
                if ($_.Name -ne $newName) {
                    Rename-Item $_ -NewName $newName
                    Write-Host "Renamed → $newName" -ForegroundColor Green
                }
            }
        }
    }

    # ---------------------------
    # MODE 2 — Game / Capture Screenshot Naming
    # From: Capture_2025-11-28_19-00-11.161_3840x2160
    # To:   2025-11-28 19-00-11.161 (3840x2160)
    # ---------------------------
    "2" {
        Get-ChildItem -File | ForEach-Object {
            if ($_.BaseName -match '^[A-Za-z0-9]+_(\d{4}-\d{2}-\d{2})_(\d{2}-\d{2}-\d{2}\.\d{3})_(\d+x\d+)$') {
                $newName = "$($Matches[1]) $($Matches[2]) ($($Matches[3]))$($_.Extension)"
                Rename-Item $_ -NewName $newName
                Write-Host "Renamed → $newName" -ForegroundColor Green
            }
        }
    }

    default {
        Write-Host "❌ Invalid mode selected. Aborting." -ForegroundColor Red
    }
}

Write-Host "Done!"
pause
