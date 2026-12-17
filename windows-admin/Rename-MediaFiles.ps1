<#
.SYNOPSIS
    Unified photo and media archive renamer, extension standardiser, and Thumbs.db cleaner (v2.0).

.DESCRIPTION
    Combines camera/screenshot filename normalisation (Rename-MediaFiles v1.1) and
    recursive archive hygiene (Optimize-PhotoArchive v1.0) into a single PowerShell
    CLI with interactive fallback and native -WhatIf dry-run previews:

      - Camera     : Normalises PXL_*, IMG_*, and VID_* filenames (preserving optional
                     milliseconds and suffixes like .NIGHT or .MP) into YYYY-MM-DD - HHMMSS[-mmm]
      - Capture    : Normalises <App>_YYYY-MM-DD_HH-MM-SS.mmm_<Width>x<Height> screenshots
                     into YYYY-MM-DD HH-MM-SS.mmm (WxH)
      - Extensions : Standardises uppercase file extensions (.JPG, .MOV, .MP4) to lowercase
      - Thumbs     : Deletes legacy Windows Explorer Thumbs.db cache files
      - Hygiene    : Runs both Thumbs.db cleanup and lowercase extension standardisation
      - All        : Runs Thumbs.db cleanup, Camera + Capture renaming, and lowercase extensions

    Falls back to an interactive menu when launched without -Path / -Mode parameters.

.PARAMETER Path
    Target directory to process. Prompts interactively if omitted.

.PARAMETER Mode
    Operation mode: Camera, Capture, Extensions, Thumbs, Hygiene, or All.

.PARAMETER Recurse
    Process subdirectories recursively.

.PARAMETER LowercaseExtensions
    Also lowercase the file extension when running Camera or Capture modes.

.PARAMETER NoPause
    Skip the interactive pause prompt when launched interactively.

.EXAMPLE
    .\Rename-MediaFiles.ps1 -Path "D:\Photos\Import" -Mode Camera -LowercaseExtensions -WhatIf
    Previews Pixel/camera filename normalisation + lowercase extensions without renaming.

.EXAMPLE
    .\Rename-MediaFiles.ps1 -Path "D:\Photos" -Mode Hygiene -Recurse -WhatIf
    Previews recursive Thumbs.db removal and lowercase extension standardisation.

.EXAMPLE
    .\Rename-MediaFiles.ps1
    Launches the interactive menu prompt.
#>

[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Position = 0)]
    [string]$Path,

    [Parameter(Position = 1)]
    [ValidateSet("Camera", "Capture", "Extensions", "Thumbs", "Hygiene", "All")]
    [string]$Mode,

    [switch]$Recurse,

    [switch]$LowercaseExtensions,

    [switch]$NoPause
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$isInteractive = (-not $Path) -or (-not $Mode)

if (-not $Path) {
    $Path = Read-Host "Enter directory path to process (e.g. D:\Photos)"
}
$Path = $Path.Trim('"').Trim()

if (-not $Path -or -not (Test-Path -LiteralPath $Path -PathType Container)) {
    Write-Warning "Directory not found: '$Path'"
    if ($isInteractive -and -not $NoPause) { pause }
    return
}

$resolvedPath = (Resolve-Path -LiteralPath $Path).Path

if (-not $Mode) {
    Write-Host "`nSelect an Action:" -ForegroundColor Cyan
    Write-Host "  1. Camera filenames (PXL_*, IMG_*, VID_* incl. .NIGHT / .MP)"
    Write-Host "  2. Game / capture screenshots (<App>_YYYY-MM-DD_HH-MM-SS.mmm_WxH)"
    Write-Host "  3. Make file extensions lowercase only (.JPG -> .jpg)"
    Write-Host "  4. Delete Thumbs.db cache files only"
    Write-Host "  5. Archive hygiene (Delete Thumbs.db + lowercase extensions)"
    Write-Host "  6. Run all (Thumbs.db + Camera/Capture rename + lowercase extensions)"
    $choice = (Read-Host "Enter choice (1-6)").Trim()

    $Mode = switch ($choice) {
        "1" { "Camera" }
        "2" { "Capture" }
        "3" { "Extensions" }
        "4" { "Thumbs" }
        "5" { "Hygiene" }
        "6" { "All" }
        default { $null }
    }

    if (-not $Mode) {
        Write-Warning "Invalid selection. Aborting."
        if (-not $NoPause) { pause }
        return
    }

    if (-not $PSBoundParameters.ContainsKey("Recurse")) {
        $defaultRec = if ($Mode -in @("Extensions", "Thumbs", "Hygiene")) { "Y" } else { "N" }
        $recAns = (Read-Host "Include subfolders recursively? [y/n, default $defaultRec]").Trim()
        if (-not $recAns) { $recAns = $defaultRec }
        if ($recAns -match '^[Yy]') { $Recurse = $true }
    }
}

$doThumbs     = $Mode -in @("Thumbs", "Hygiene", "All")
$doCamera     = $Mode -in @("Camera", "All")
$doCapture    = $Mode -in @("Capture", "All")
$doExtensions = ($Mode -in @("Extensions", "Hygiene", "All")) -or [bool]$LowercaseExtensions

$gciParams = @{
    LiteralPath = $resolvedPath
    ErrorAction = "SilentlyContinue"
}
if ($Recurse) { $gciParams["Recurse"] = $true }

$deletedCount = 0
$renamedCount = 0
$skippedCount = 0

# --- 1. Thumbs.db Cleanup ---
if ($doThumbs) {
    Write-Host "`n--- Cleaning Thumbs.db ---" -ForegroundColor Yellow
    $thumbsFiles = Get-ChildItem @gciParams -Force -File | Where-Object { $_.Name -ieq "Thumbs.db" }
    foreach ($thumb in $thumbsFiles) {
        if ($PSCmdlet.ShouldProcess($thumb.FullName, "Delete Thumbs.db")) {
            try {
                Remove-Item -LiteralPath $thumb.FullName -Force -ErrorAction Stop
                Write-Host "Deleted: $($thumb.FullName)" -ForegroundColor DarkGray
                $deletedCount++
            } catch {
                Write-Warning "Could not delete $($thumb.FullName): $($_.Exception.Message)"
            }
        }
    }
}

# --- 2. Filename & Extension Standardisation ---
if ($doCamera -or $doCapture -or $doExtensions) {
    Write-Host "`n--- Processing Files ($Mode) ---" -ForegroundColor Yellow
    $files = Get-ChildItem @gciParams -File

    foreach ($file in $files) {
        $newBase = $file.BaseName
        $newExt  = if ($doExtensions) { $file.Extension.ToLowerInvariant() } else { $file.Extension }

        if ($doCamera -and ($newBase -match '^(?:PXL_|IMG_|VID_)(\d{4})(\d{2})(\d{2})_(\d{6})(\d{3})?(.*)$')) {
            $year     = $Matches[1]
            $month    = $Matches[2]
            $day      = $Matches[3]
            $time     = $Matches[4]
            $millis   = $Matches[5]
            $suffix   = $Matches[6]
            $timePart = if ($millis) { "$time-$millis" } else { $time }
            $newBase  = "$year-$month-$day - $timePart$suffix"
        } elseif ($doCapture -and ($newBase -match '^[A-Za-z0-9]+_(\d{4}-\d{2}-\d{2})_(\d{2}-\d{2}-\d{2}\.\d{3})_(\d+x\d+)$')) {
            $newBase = "$($Matches[1]) $($Matches[2]) ($($Matches[3]))"
        }

        $newName = "$newBase$newExt"

        # Case-sensitive check (-cne) so uppercase extension renames (.JPG -> .jpg) are applied
        if ($file.Name -cne $newName) {
            $targetFull = Join-Path $file.DirectoryName $newName
            $isCaseOnlyRename = ($file.Name -ieq $newName)

            if ((-not $isCaseOnlyRename) -and (Test-Path -LiteralPath $targetFull)) {
                Write-Warning "Skipped (target already exists): $($file.Name) -> $newName"
                $skippedCount++
                continue
            }

            if ($PSCmdlet.ShouldProcess($file.FullName, "Rename to '$newName'")) {
                try {
                    Rename-Item -LiteralPath $file.FullName -NewName $newName -ErrorAction Stop
                    Write-Host "Renamed: $($file.Name) -> $newName" -ForegroundColor Green
                    $renamedCount++
                } catch {
                    Write-Warning "Could not rename $($file.Name): $($_.Exception.Message)"
                }
            }
        }
    }
}

Write-Host "`nDone! Renamed: $renamedCount | Thumbs.db deleted: $deletedCount | Skipped: $skippedCount" -ForegroundColor Cyan
if ($isInteractive -and (-not $WhatIfPreference) -and (-not $NoPause)) {
    pause
}
