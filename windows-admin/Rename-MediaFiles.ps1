<#
.SYNOPSIS
    Unified photo and media archive renamer, extension standardiser, and Thumbs.db cleaner (v2.1).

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

.PARAMETER DryRun
    Preview all changes without renaming or deleting anything; prints relative old -> new paths,
    a per-folder summary, and unmatched media files. -WhatIf behaves the same way.

.PARAMETER NoPause
    Skip the interactive pause prompt when launched interactively.

.EXAMPLE
    .\Rename-MediaFiles.ps1 -Path "D:\Photos" -Mode All -Recurse -DryRun
    Previews recursive renaming, Thumbs.db cleanup, per-folder counts, and unmatched media files.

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

    [Alias("Preview")]
    [switch]$DryRun,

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

    if ((-not $PSBoundParameters.ContainsKey("DryRun")) -and (-not $PSBoundParameters.ContainsKey("WhatIf"))) {
        $dryAns = (Read-Host "Dry-run preview only (change nothing)? [y/n, default Y]").Trim()
        if (-not $dryAns -or $dryAns -match '^[Yy]') { $DryRun = $true }
    }
}

$doThumbs     = $Mode -in @("Thumbs", "Hygiene", "All")
$doCamera     = $Mode -in @("Camera", "All")
$doCapture    = $Mode -in @("Capture", "All")
$doExtensions = ($Mode -in @("Extensions", "Hygiene", "All")) -or [bool]$LowercaseExtensions
$isDryRun     = [bool]$DryRun -or [bool]$WhatIfPreference

if ($isDryRun) {
    Write-Host "`n*** DRY-RUN: no files will be renamed or deleted ***" -ForegroundColor Magenta
}

function Get-RelPath([string]$Full) {
    $r = $Full.Substring($resolvedPath.Length).TrimStart('\', '/')
    if (-not $r) { return "." }
    return $r
}

$gciParams = @{
    LiteralPath = $resolvedPath
    ErrorAction = "SilentlyContinue"
}
if ($Recurse) { $gciParams["Recurse"] = $true }

$deletedCount = 0
$renamedCount = 0
$skippedCount = 0
$folderStats  = @{}
$unmatched    = New-Object System.Collections.Generic.List[object]

function Add-FolderStat([string]$RelDir, [string]$Field) {
    if (-not $folderStats.ContainsKey($RelDir)) {
        $folderStats[$RelDir] = [PSCustomObject]@{ Rename = 0; Unmatched = 0 }
    }
    $folderStats[$RelDir].$Field++
}

# --- 1. Thumbs.db Cleanup ---
if ($doThumbs) {
    Write-Host "`n--- Cleaning Thumbs.db ---" -ForegroundColor Yellow
    $thumbsFiles = @(Get-ChildItem @gciParams -Force -File | Where-Object { $_.Name -ieq "Thumbs.db" })
    foreach ($thumb in $thumbsFiles) {
        if ($isDryRun) {
            Write-Host "[DRY-RUN] Would delete: $(Get-RelPath $thumb.FullName)" -ForegroundColor DarkGray
            $deletedCount++
        } elseif ($PSCmdlet.ShouldProcess($thumb.FullName, "Delete Thumbs.db")) {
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
    $files = @(Get-ChildItem @gciParams -File)
    $plannedTargets = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    $mediaExt = @('.jpg', '.jpeg', '.png', '.heic', '.heif', '.gif', '.webp', '.dng', '.mp4', '.mov', '.mkv', '.avi', '.3gp', '.m4v')

    foreach ($file in $files) {
        $relDir         = Get-RelPath $file.DirectoryName
        $newBase        = $file.BaseName
        $newExt         = if ($doExtensions) { $file.Extension.ToLowerInvariant() } else { $file.Extension }
        $patternMatched = $false

        if ($doCamera -and ($newBase -match '^(?:PXL_|IMG_|VID_)(\d{4})(\d{2})(\d{2})_(\d{6})(\d{3})?(.*)$')) {
            $year           = $Matches[1]
            $month          = $Matches[2]
            $day            = $Matches[3]
            $time           = $Matches[4]
            $millis         = $Matches[5]
            $suffix         = $Matches[6]
            $timePart       = if ($millis) { "$time-$millis" } else { $time }
            $newBase        = "$year-$month-$day - $timePart$suffix"
            $patternMatched = $true
        } elseif ($doCapture -and ($newBase -match '^[A-Za-z0-9]+_(\d{4}-\d{2}-\d{2})_(\d{2}-\d{2}-\d{2}\.\d{3})_(\d+x\d+)$')) {
            $newBase        = "$($Matches[1]) $($Matches[2]) ($($Matches[3]))"
            $patternMatched = $true
        }

        if (($doCamera -or $doCapture) -and (-not $patternMatched) -and ($file.Extension.ToLowerInvariant() -in $mediaExt) -and ($file.BaseName -notmatch '^\d{4}-\d{2}-\d{2}')) {
            $unmatched.Add([PSCustomObject]@{
                RelFolder = $relDir
                Name      = $file.Name
            })
            Add-FolderStat -RelDir $relDir -Field "Unmatched"
        }

        $newName = "$newBase$newExt"

        # Case-sensitive check (-cne) so uppercase extension renames (.JPG -> .jpg) are applied
        if ($file.Name -cne $newName) {
            $targetFull = Join-Path $file.DirectoryName $newName
            $isCaseOnlyRename = ($file.Name -ieq $newName)

            if ((-not $isCaseOnlyRename) -and ((Test-Path -LiteralPath $targetFull) -or $plannedTargets.Contains($targetFull))) {
                Write-Warning "Skipped (target already exists): $($file.Name) -> $newName"
                $skippedCount++
                continue
            }

            [void]$plannedTargets.Add($targetFull)

            if ($isDryRun) {
                Write-Host "[DRY-RUN] $(Get-RelPath $file.FullName) -> $newName" -ForegroundColor Green
                $renamedCount++
                Add-FolderStat -RelDir $relDir -Field "Rename"
            } elseif ($PSCmdlet.ShouldProcess($file.FullName, "Rename to '$newName'")) {
                try {
                    Rename-Item -LiteralPath $file.FullName -NewName $newName -ErrorAction Stop
                    Write-Host "Renamed: $($file.Name) -> $newName" -ForegroundColor Green
                    $renamedCount++
                    Add-FolderStat -RelDir $relDir -Field "Rename"
                } catch {
                    Write-Warning "Could not rename $($file.Name): $($_.Exception.Message)"
                }
            }
        }
    }
}

if ($isDryRun) {
    Write-Host "`nWould rename: $renamedCount | Would delete Thumbs.db: $deletedCount | Skipped (collisions): $skippedCount" -ForegroundColor Cyan
} else {
    Write-Host "`nDone! Renamed: $renamedCount | Thumbs.db deleted: $deletedCount | Skipped: $skippedCount" -ForegroundColor Cyan
}

if ($folderStats.Count -gt 0) {
    $maxFolderLen = 6
    foreach ($k in $folderStats.Keys) {
        if ($k.Length -gt $maxFolderLen) { $maxFolderLen = $k.Length }
    }
    $folderCol = $maxFolderLen + 2
    Write-Host "`n--- Per-Folder Summary ---" -ForegroundColor Cyan
    Write-Host ("{0}{1,6}  {2,9}" -f "Folder".PadRight($folderCol), "Rename", "Unmatched")
    Write-Host ("-" * ($folderCol + 17))
    foreach ($k in ($folderStats.Keys | Sort-Object)) {
        $st = $folderStats[$k]
        Write-Host ("{0}{1,6}  {2,9}" -f $k.PadRight($folderCol), $st.Rename, $st.Unmatched)
    }
}

if ($unmatched.Count -gt 0) {
    Write-Host "`nUnmatched media files (no Camera/Capture pattern, not already YYYY-MM-DD...): $($unmatched.Count)" -ForegroundColor Yellow
    $grouped = @($unmatched | Group-Object -Property RelFolder | Sort-Object -Property Name)
    $shown = 0
    $maxListed = 200
    foreach ($grp in $grouped) {
        if ($shown -ge $maxListed) { break }
        Write-Host "  $($grp.Name)\" -ForegroundColor DarkYellow
        foreach ($item in $grp.Group) {
            if ($shown -ge $maxListed) { break }
            Write-Host "    $($item.Name)"
            $shown++
        }
    }
    if ($unmatched.Count -gt $maxListed) {
        Write-Host "  ... and $($unmatched.Count - $maxListed) more" -ForegroundColor Yellow
    }
}

if (-not $Recurse) {
    $subDirs = @(Get-ChildItem -LiteralPath $resolvedPath -Directory -ErrorAction SilentlyContinue)
    if ($subDirs.Count -gt 0) {
        Write-Host "`nNote: $($subDirs.Count) subfolder(s) were not scanned. Add -Recurse to include them." -ForegroundColor Yellow
    }
}

if ($isInteractive -and -not $NoPause) {
    pause
}
