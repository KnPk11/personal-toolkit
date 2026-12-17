<#
.SYNOPSIS
    Photo archive maintenance utility to remove Thumbs.db caches and standardise file extensions to lowercase (v1.0).

.DESCRIPTION
    Interactive PowerShell script for recursive photo and media archive hygiene:
      1. Delete legacy Windows Explorer Thumbs.db cache files only
      2. Standardise uppercase file extensions (e.g. .JPG, .MOV, .MP4) to lowercase only
      3. Run both cleanup and extension standardisation in one pass

.NOTES
    Version: 1.0
#>

# Photo Archive Maintenance Utility
# 1. Deletes Thumbs.db
# 2. Standardizes extensions to lowercase

# Prompt for the directory
$rootPath = Read-Host "Enter the directory path to process (e.g., D:\Photos)"

# Validate input
if (-not (Test-Path $rootPath)) {
    Write-Warning "The path '$rootPath' does not exist."
    exit
}

Write-Host "`nSelect an Action:" -ForegroundColor Cyan
Write-Host "1. Delete Thumbs.db files only"
Write-Host "2. Make all file extensions lowercase only"
Write-Host "3. Run both (Clean & Standardize)"
$choice = Read-Host "Enter choice (1, 2, or 3)"

# --- MODE 1: Delete Thumbs.db ---
if ($choice -eq "1" -or $choice -eq "3") {
    Write-Host "`n--- Cleaning Thumbs.db ---" -ForegroundColor Yellow
    Get-ChildItem -Path $rootPath -Recurse -Force -ErrorAction SilentlyContinue -Include "Thumbs.db" |
    ForEach-Object {
        try {
            Remove-Item $_.FullName -Force -ErrorAction Stop
            Write-Host "Deleted: $($_.FullName)" -ForegroundColor DarkGray
        } catch {
            Write-Warning "Could not delete: $($_.FullName)"
        }
    }
}

# --- MODE 2: Lowercase Extensions ---
if ($choice -eq "2" -or $choice -eq "3") {
    Write-Host "`n--- Lowercasing Extensions ---" -ForegroundColor Yellow
    # Get all files except directories
    $files = Get-ChildItem -Path $rootPath -Recurse -File -ErrorAction SilentlyContinue

    foreach ($file in $files) {
        $ext = $file.Extension
        # Check if the extension contains any uppercase letters
        if ($ext -cmatch '[A-Z]') {
            $newExt = $ext.ToLower()
            $newName = $file.BaseName + $newExt
            $destination = Join-Path $file.DirectoryName $newName

            try {
                # Rename the file
                Rename-Item -Path $file.FullName -NewName $newName -ErrorAction Stop
                Write-Host "Renamed: $($file.Name) -> $newName" -ForegroundColor Green
            } catch {
                Write-Warning "Could not rename: $($file.Name)"
            }
        }
    }
}

Write-Host "`nMaintenance complete." -ForegroundColor Cyan
pause
