<#
.SYNOPSIS
    Normalises camera/smartphone photo & video filenames and game/capture screenshots (v1.1).

.DESCRIPTION
    Interactive PowerShell utility offering two batch-renaming modes for a target folder:
      1. Camera Naming (PXL_*, IMG_*, VID_* with optional millisecond timestamps and suffixes like .NIGHT or .MP)
         e.g. PXL_20251126_104132610.NIGHT.jpg -> 2025-11-26 - 104132-610.NIGHT.jpg
              VID_20251126_143532.mp4          -> 2025-11-26 - 143532.mp4
      2. Game / Capture Screenshot Naming (<App>_YYYY-MM-DD_HH-MM-SS.mmm_<Width>x<Height>)
         e.g. Capture_2025-11-28_19-00-11.161_3840x2160.png -> 2025-11-28 19-00-11.161 (3840x2160).png

.NOTES
    Version: 1.1
#>

# ===============================
# Photo Renaming Utility
# V1.1
# Modes:
# 1 = Camera IMG_*, VID_*, PXL_* Format (Supports .NIGHT, .MP suffixes)
# 2 = Game / capture screenshot format
# ===============================

$mode = Read-Host "Choose rename mode (1 = Camera, 2 = Capture)"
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
    # MODE 1 — Camera Naming
    # From: PXL_20251126_104132610.NIGHT
    # To:   2025-11-26 - 104132-610.NIGHT
    # ---------------------------
    "1" {
        Get-ChildItem -File | ForEach-Object {
            # Added VID_ and made milliseconds (\d{3}) optional with ?
            if ($_.BaseName -match '^(?:PXL_|IMG_|VID_)(\d{4})(\d{2})(\d{2})_(\d{6})(\d{3})?(.*)$') {

                $year   = $Matches[1]
                $month  = $Matches[2]
                $day    = $Matches[3]
                $time   = $Matches[4]
                $millis = $Matches[5]
                $suffix = $Matches[6]

                # Format conditionally to prevent a dangling dash (e.g., 143532-)
                $timePart = if ($millis) { "$time-$millis" } else { $time }

                $newName = "$year-$month-$day - $timePart$suffix$($_.Extension)"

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
