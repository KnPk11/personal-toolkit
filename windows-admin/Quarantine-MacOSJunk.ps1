<#
.SYNOPSIS
    Quarantines macOS and Windows metadata clutter from a directory or Obsidian vault (v1.0).

.DESCRIPTION
    Recursively scans a target folder for macOS Finder/Spotlight/AppleDouble
    artefacts (.DS_Store, ._*, .Spotlight-V100, .Trashes, .fseventsd, __MACOSX,
    etc.) and Thumbs.db files—excluding .obsidian\ configuration folders—and
    moves them non-destructively into a timestamped .junk_quarantine\<timestamp>
    directory alongside an original_paths.log audit trail for easy inspection
    or restoration.

.PARAMETER vaultPath
    Target directory or Obsidian vault path to scan.
#>

[CmdletBinding(SupportsShouldProcess=$true, ConfirmImpact="Medium")]
param (
    [Parameter(Mandatory=$true)]
    [string]$vaultPath
)

$vaultPath = $vaultPath.Trim('"').Trim()

if (-not (Test-Path -Path $vaultPath -PathType Container)) {
    Write-Error "Invalid directory."
    return
}

$resolvedPath = (Resolve-Path $vaultPath).Path
if ($resolvedPath.Length -lt 10 -or $resolvedPath -match '^[A-Z]:\\?$') {
    Write-Error "Refusing to run on root or suspicious path."
    return
}

# Create flat quarantine folder
$timestamp = Get-Date -Format "yyyy-MM-dd_HHmmss"
$quarantinePath = Join-Path $vaultPath ".junk_quarantine\$timestamp"
New-Item -ItemType Directory -Path $quarantinePath -Force | Out-Null

# Optional log file for traceability
$logFile = Join-Path $quarantinePath "original_paths.log"

$junkPatterns = @(
    ".DS_Store", "._*", ".Spotlight-V100",
    ".Trashes", ".fseventsd", ".TemporaryItems",
    ".AppleDouble", ".LSOverride",
    "Thumbs.db", "__MACOSX", ".apdisk"
)

$totalMoved = 0

foreach ($pattern in $junkPatterns) {

    $items = Get-ChildItem -Path $resolvedPath -Recurse -Force -ErrorAction SilentlyContinue |
             Where-Object { $_.Name -like $pattern } |
             Where-Object { $_.FullName -notmatch '\\\.obsidian\\' }

    foreach ($item in $items) {

        $baseName = $item.Name
        $destination = Join-Path $quarantinePath $baseName
        $counter = 1

        # Auto-increment if name exists
        while (Test-Path $destination) {
            $destination = Join-Path $quarantinePath "$baseName`_$counter"
            $counter++
        }

        if ($PSCmdlet.ShouldProcess($item.FullName, "Move to flat quarantine")) {
            try {
                Move-Item -Path $item.FullName -Destination $destination -Force

                # Log original location
                Add-Content -Path $logFile -Value "$($item.FullName) -> $destination"

                Write-Host "Quarantined: $($item.Name)" -ForegroundColor Green
                $totalMoved++
            }
            catch {
                Write-Warning "Failed to move $($item.FullName): $($_.Exception.Message)"
            }
        }
    }
}

Write-Host "`nCompleted. $totalMoved items moved."
Write-Host "Location: $quarantinePath" -ForegroundColor Cyan
pause
