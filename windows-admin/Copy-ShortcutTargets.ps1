# Script to replace shortcuts with their target files in their current directories

Write-Host "--- Shortcut Media Replacer ---" -ForegroundColor Cyan

# 1. Ask for input folder (Shortcuts)
$shortcutPath = Read-Host "Enter the path to the folder containing SHORTCUTS"
$shortcutPath = $shortcutPath.Trim('"').Trim("'")

if (-not (Test-Path $shortcutPath)) {
    Write-Error "Source path does not exist."
    pause
    exit
}

Write-Host "`nProcessing files..." -ForegroundColor Green

# Get all shortcuts
$shortcuts = Get-ChildItem -Path $shortcutPath -Filter *.lnk -Recurse
$shell = New-Object -ComObject WScript.Shell
$count = 0
$errors = 0

foreach ($shortcut in $shortcuts) {
    try {
        $shortcutObject = $shell.CreateShortcut($shortcut.FullName)
        $targetPath = $shortcutObject.TargetPath
        
        # Unique feature: Set destination to the directory of the current shortcut
        $destPath = $shortcut.DirectoryName 

        # Check if the file the shortcut points to actually exists
        if ($targetPath -and (Test-Path $targetPath)) {
            
            $fileItem = Get-Item $targetPath
            $destinationFile = Join-Path $destPath $fileItem.Name

            # --- DUPLICATE HANDLING ---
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
            Write-Host -ForegroundColor Cyan "[Copied] $($fileItem.Name) to $destPath"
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
Write-Host "Press 'q' to close..."
do {
    $key = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")
} while ($key.Character -ne 'q')