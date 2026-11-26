# Script to find broken shortcuts, fix the link, AND rename the shortcut file to match
# Tier 1: Exact Match
# Tier 2: Loose/Normalized Match (Ignores punctuation/spaces)
# Tier 3: Fuzzy Match (Timestamp Regex)

Write-Host "--- Broken Shortcut Fixer ---" -ForegroundColor Cyan

# 1. Ask for the folder containing the shortcuts
$shortcutPath = Read-Host "Enter the full path to your SHORTCUTS folder (without quotes)"
if (-not (Test-Path $shortcutPath)) {
    Write-Error "The shortcut path does not exist. Script aborted."
    pause
    exit
}

# 2. Ask for the folder containing the original images
$searchPathInput = Read-Host "Enter the full path to your IMAGES/SEARCH folder (without quotes)"
if (-not (Test-Path $searchPathInput)) {
    Write-Error "The search path does not exist. Script aborted."
    pause
    exit
}
# We put this in an array to match the logic of the previous script
$searchPaths = @($searchPathInput)

Write-Host "`nScanning..." -ForegroundColor Green

$shortcuts = Get-ChildItem -Path $shortcutPath -Filter *.lnk -Recurse
$shell = New-Object -ComObject WScript.Shell

foreach ($shortcut in $shortcuts) {
    try {
        $shortcutObject = $shell.CreateShortcut($shortcut.FullName)

        # Check if broken
        if (-not (Test-Path $shortcutObject.TargetPath)) {
            
            $relativePath = $shortcut.FullName.Substring($shortcutPath.Length).TrimStart("\")
            $brokenTargetName = Split-Path $shortcutObject.TargetPath -Leaf
            $fixed = $false 
            $newTargetFile = $null

            # --- TIER 1: EXACT MATCH ---
            $exactMatches = @()
            foreach ($path in $searchPaths) {
                $exactMatches += Get-ChildItem -Path $path -Filter $brokenTargetName -Recurse -File
            }

            if ($exactMatches.Count -eq 1) {
                $newTargetFile = $exactMatches[0]
                $fixed = $true
                Write-Host -ForegroundColor Green "[Fixed - Exact] $relativePath"
            }
            elseif ($exactMatches.Count -gt 1) {
                Write-Host -ForegroundColor Yellow "[Manual Review] Multiple exact matches for: $relativePath"
                $fixed = "Skipped" 
            }

            # --- TIER 2: LOOSE / NORMALIZED MATCH (Ignores punctuation) ---
            # This fixes cases where "File 01.jpg" became "File (01).jpg"
            if (-not $fixed) {
                # Create a "clean" string: remove spaces, parens, dashes, underscores
                $cleanBrokenName = $brokenTargetName -replace '[^a-zA-Z0-9]', ''
                
                # Get the extension to limit the search scope (performance)
                $targetExt = [System.IO.Path]::GetExtension($brokenTargetName)
                if (-not $targetExt) { $targetExt = "*" }

                $looseMatches = @()
                foreach ($path in $searchPaths) {
                    # Get all files with same extension, then compare 'clean' names in memory
                    $candidates = Get-ChildItem -Path $path -Filter "*$targetExt" -Recurse -File
                    foreach ($cand in $candidates) {
                        $cleanCandName = $cand.Name -replace '[^a-zA-Z0-9]', ''
                        if ($cleanCandName -eq $cleanBrokenName) {
                            $looseMatches += $cand
                        }
                    }
                }

                if ($looseMatches.Count -eq 1) {
                    $newTargetFile = $looseMatches[0]
                    $fixed = $true
                    Write-Host -ForegroundColor Cyan "[Fixed - Loose] $relativePath (Matched: $($newTargetFile.Name))"
                }
                elseif ($looseMatches.Count -gt 1) {
                    Write-Host -ForegroundColor Yellow "[Manual Review] Multiple loose matches for: $relativePath"
                    $fixed = "Skipped"
                }
            }

            # --- TIER 3: FUZZY MATCH (Timestamp Regex) ---
            if (-not $fixed) {
                if ($brokenTargetName -match "^(\d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2}\.\d{3})") {
                    $timestamp = $matches[1]
                    $fuzzyFilter = "$timestamp*"
                    
                    $fuzzyMatches = @()
                    foreach ($path in $searchPaths) {
                        $fuzzyMatches += Get-ChildItem -Path $path -Filter $fuzzyFilter -Recurse -File
                    }

                    if ($fuzzyMatches.Count -eq 1) {
                        $newTargetFile = $fuzzyMatches[0]
                        $fixed = $true
                        Write-Host -ForegroundColor DarkCyan "[Fixed - Timestamp] $relativePath"
                    }
                    elseif ($fuzzyMatches.Count -gt 1) {
                        Write-Host -ForegroundColor Yellow "[Manual Review] Multiple timestamp matches for: $relativePath"
                        $fixed = "Skipped"
                    }
                }
            }

            # --- APPLY FIX AND RENAME SHORTCUT ---
            if ($fixed -eq $true) {
                # 1. Update the internal target path
                $shortcutObject.TargetPath = $newTargetFile.FullName
                $shortcutObject.Save()

                # 2. Rename the actual .lnk file to match the new target filename
                $oldShortcutName = $shortcut.Name
                $newShortcutName = $newTargetFile.Name + " - Shortcut" + ".lnk"
                
                # Check if the names are actually different before renaming
                if ($oldShortcutName -ne $newShortcutName) {
                    $newShortcutPath = Join-Path $shortcut.Directory.FullName $newShortcutName
                    
                    if (-not (Test-Path $newShortcutPath)) {
                        Rename-Item -Path $shortcut.FullName -NewName $newShortcutName
                        Write-Host -ForegroundColor Gray "    Renamed shortcut file: $oldShortcutName -> $newShortcutName"
                    } else {
                        Write-Host -ForegroundColor Magenta "    Link fixed, but could not rename shortcut file (Destination already exists): $newShortcutName"
                    }
                }
            }
            elseif ($fixed -eq $false){
                Write-Host -ForegroundColor Red "[Failed] No match found for: $relativePath"
            }

        } 
    } catch {
        Write-Error "Error processing $($shortcut.FullName): $($_.Exception.Message)"
    }
}

Write-Host "`n------------------------------------------------"
Write-Host "Script execution complete. Press 'q' to close..."
do {
    $key = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")
} while ($key.Character -ne 'q')