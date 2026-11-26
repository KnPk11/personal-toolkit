# Script to collect files pointed to by shortcuts and copy them to a single folder

Write-Host "--- Shortcut Media Collector ---" -ForegroundColor Cyan

# 1. Ask for input folder (Shortcuts)
$shortcutPath = Read-Host "Enter the path to the folder containing SHORTCUTS (without quotes)"
if (-not (Test-Path $shortcutPath)) {
    Write-Error "Source path does not exist."
    pause
    exit
}

# 2. Ask for output folder (Destination)
$destPath = Read-Host "Enter the path where you want to COPY the images to (without quotes)"
if (-not (Test-Path $destPath)) {
    # Create directory if it doesn't exist
    New-Item -ItemType Directory -Force -Path $destPath | Out-Null
    Write-Host "Created new folder: $destPath" -ForegroundColor Gray
}

Write-Host "`nCollecting files..." -ForegroundColor Green

# Get all shortcuts
$shortcuts = Get-ChildItem -Path $shortcutPath -Filter *.lnk -Recurse
$shell = New-Object -ComObject WScript.Shell
$count = 0
$errors = 0

foreach ($shortcut in $shortcuts) {
    try {
        $shortcutObject = $shell.CreateShortcut($shortcut.FullName)
        $targetPath = $shortcutObject.TargetPath

        # Check if the file the shortcut points to actually exists
        if (Test-Path $targetPath) {
            
            $fileItem = Get-Item $targetPath
            $destinationFile = Join-Path $destPath $fileItem.Name

            # --- DUPLICATE HANDLING ---
            # If a file with this name already exists in the destination, rename the copy
            # e.g. "photo.png" becomes "photo (1).png"
            if (Test-Path $destinationFile) {
                $baseName = $fileItem.BaseName
                $extension = $fileItem.Extension
                $increment = 1
                
                do {
                    $newName = "$baseName ($increment)$extension"
                    $destinationFile = Join-Path $destPath $newName
                    $increment++
                } while (Test-Path $destinationFile)
                
                Write-Host -ForegroundColor Yellow "   Duplicate name found. Renaming to: $newName"
            }

            # Copy the file
            Copy-Item -Path $targetPath -Destination $destinationFile
            Write-Host -ForegroundColor Cyan "[Copied] $($fileItem.Name)"
            $count++

        } else {
            Write-Host -ForegroundColor Red "[Skipped] Broken link: $($shortcut.Name)"
            $errors++
        }
    } catch {
        Write-Error "Error processing $($shortcut.Name): $($_.Exception.Message)"
    }
}

Write-Host "`n------------------------------------------------"
Write-Host "Process complete."
Write-Host "Successfully copied: $count files" -ForegroundColor Green
if ($errors -gt 0) {
    Write-Host "Broken links skipped: $errors" -ForegroundColor Red
}
Write-Host "Files are located in: $destPath"
Write-Host "Press 'q' to close..."
do {
    $key = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")
} while ($key.Character -ne 'q')