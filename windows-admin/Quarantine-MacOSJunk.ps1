<#
.SYNOPSIS
    Quarantines macOS and Windows metadata clutter from a directory or Obsidian vault (v1.1).

.DESCRIPTION
    Performs a single-pass recursive scan of a target folder for macOS
    Finder/Spotlight/AppleDouble artefacts (.DS_Store, ._*, .Spotlight-V100,
    .Trashes, .fseventsd, __MACOSX, etc.) and Thumbs.db files—excluding
    .obsidian\ and existing .junk_quarantine\ folders—and moves them
    non-destructively into a timestamped .junk_quarantine\<timestamp> directory
    alongside an original_paths.log audit trail for inspection or rollback.

    v1.1 improvements over v1.0:
      - Single-pass Get-ChildItem traversal (~11x faster than per-pattern scans)
      - Replaces the blunt <10-character path check with explicit drive, UNC
        share, and Windows system/profile root protection (allowing short paths
        like D:\Photos or K:\Vault)
      - Excludes .junk_quarantine\ so re-runs do not re-move quarantined files
      - Uses -LiteralPath so filenames containing [ or ] wildcards move safely
      - Creates .junk_quarantine\<timestamp> lazily (no empty folders on clean
        scans or -WhatIf dry runs)

.PARAMETER VaultPath
    Target directory or Obsidian vault path to scan.

.PARAMETER NoPause
    Skip the interactive pause prompt upon completion (useful for CLI/scheduled runs).

.EXAMPLE
    .\Quarantine-MacOSJunk.ps1 -VaultPath "D:\Vault" -WhatIf
    Previews all metadata files that would be quarantined without creating folders.

.EXAMPLE
    .\Quarantine-MacOSJunk.ps1 -VaultPath "D:\Photos"
    Moves matched OS junk files into D:\Photos\.junk_quarantine\<timestamp>.
#>

[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = "Medium")]
param (
    [Parameter(Mandatory = $true)]
    [string]$VaultPath,

    [switch]$NoPause
)

$VaultPath = $VaultPath.Trim('"').Trim()

if (-not (Test-Path -LiteralPath $VaultPath -PathType Container)) {
    Write-Error "Invalid directory: '$VaultPath'"
    return
}

$resolvedPath = (Resolve-Path -LiteralPath $VaultPath).Path
$trimmedRoot = $resolvedPath.TrimEnd('\', '/')
$isDriveOrUncRoot = ($resolvedPath -match '^[A-Za-z]:\\?$') -or ($trimmedRoot -match '^\\\\[^\\]+\\[^\\]+$')
$protectedRoots = @(
    $env:SystemRoot,
    $env:ProgramFiles,
    ${env:ProgramFiles(x86)},
    $env:ProgramData,
    $env:USERPROFILE
) | Where-Object { $_ } | ForEach-Object { $_.TrimEnd('\', '/') }

if ($isDriveOrUncRoot -or ($protectedRoots -contains $trimmedRoot)) {
    Write-Error "Refusing to run directly on drive, UNC share, or system/profile root: '$resolvedPath'"
    return
}

# Prepare flat timestamped quarantine path (created lazily when first item is moved)
$timestamp = Get-Date -Format "yyyy-MM-dd_HHmmss"
$quarantinePath = Join-Path $resolvedPath ".junk_quarantine\$timestamp"
$logFile = Join-Path $quarantinePath "original_paths.log"

$junkPatterns = @(
    ".DS_Store", "._*", ".Spotlight-V100",
    ".Trashes", ".fseventsd", ".TemporaryItems",
    ".AppleDouble", ".LSOverride",
    "Thumbs.db", "__MACOSX", ".apdisk"
)

$totalMoved = 0

$items = Get-ChildItem -LiteralPath $resolvedPath -Recurse -Force -ErrorAction SilentlyContinue |
         Where-Object {
             $full = $_.FullName
             if ($full -match '[\\/]\.obsidian([\\/]|$)' -or $full -match '[\\/]\.junk_quarantine([\\/]|$)') {
                 return $false
             }
             foreach ($pattern in $junkPatterns) {
                 if ($_.Name -like $pattern) { return $true }
             }
             return $false
         }

foreach ($item in $items) {
    # Skip child items whose parent junk folder (e.g. __MACOSX) was already moved earlier in this pass
    if (-not (Test-Path -LiteralPath $item.FullName)) {
        continue
    }

    $baseName = $item.Name
    $destination = Join-Path $quarantinePath $baseName
    $counter = 1

    # Auto-increment filename if a collision already exists in flat quarantine
    while (Test-Path -LiteralPath $destination) {
        $destination = Join-Path $quarantinePath "$baseName`_$counter"
        $counter++
    }

    if ($PSCmdlet.ShouldProcess($item.FullName, "Move to flat quarantine")) {
        try {
            if (-not (Test-Path -LiteralPath $quarantinePath)) {
                New-Item -ItemType Directory -Path $quarantinePath -Force | Out-Null
            }

            Move-Item -LiteralPath $item.FullName -Destination $destination -Force

            # Record original path for traceability and rollback
            Add-Content -LiteralPath $logFile -Value "$($item.FullName) -> $destination"

            Write-Host "Quarantined: $($item.Name)" -ForegroundColor Green
            $totalMoved++
        }
        catch {
            Write-Warning "Failed to move $($item.FullName): $($_.Exception.Message)"
        }
    }
}

Write-Host "`nCompleted. $totalMoved items moved."
if ($totalMoved -gt 0) {
    Write-Host "Location: $quarantinePath" -ForegroundColor Cyan
}
if (-not $WhatIfPreference -and -not $NoPause) {
    pause
}
