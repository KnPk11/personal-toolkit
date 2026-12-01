<#
.SYNOPSIS
    Audit, repair, and export collections of Windows shortcuts (.lnk).

.DESCRIPTION
    Combines Repair-Shortcuts.ps1 and Copy-ShortcutTargets.ps1 into one tool
    with three commands:

    audit   Reports healthy, broken, folder, and empty shortcuts. Read-only.

    repair  Re-points broken shortcuts at files that were moved or renamed,
            then renames the .lnk to "<target name> - Shortcut.lnk".
            Match tiers, tried in order:
              1. Exact filename
              2. Normalised filename (spaces and punctuation ignored)
              3. Timestamp prefix (YYYY-MM-DD HH-MM-SS.mmm)
            A tier with more than one candidate is flagged for manual review
            and the later tiers are not tried. The search folders are indexed
            once up front, so each lookup is a hashtable hit rather than a
            fresh recursive disk scan.

    export  Copies each healthy shortcut's target file either next to the
            shortcut (-InPlace) or into a single folder (-Destination).
            Name clashes get " (1)", " (2)" suffixes. Targets that already
            sit in the destination folder are skipped.

    repair and export support -WhatIf for a dry run.

.PARAMETER Command
    audit, repair, or export. Prompted for if omitted.

.PARAMETER ShortcutPath
    Folder that contains the shortcuts. Searched recursively.

.PARAMETER SearchPath
    repair only. One or more folders to search for moved target files.

.PARAMETER Destination
    export only. Folder to copy all target files into. Created if missing.

.PARAMETER InPlace
    export only. Copy each target file into its shortcut's own folder.

.EXAMPLE
    .\Shortcut-Manager.ps1 audit -ShortcutPath "D:\Albums"

.EXAMPLE
    .\Shortcut-Manager.ps1 repair -ShortcutPath "D:\Albums" -SearchPath "D:\Photos" -WhatIf

.EXAMPLE
    .\Shortcut-Manager.ps1 export -ShortcutPath "D:\Albums" -InPlace

.EXAMPLE
    .\Shortcut-Manager.ps1 export -ShortcutPath "D:\Albums" -Destination "E:\Export"
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Position = 0)]
    [ValidateSet('audit', 'repair', 'export')]
    [string]$Command,

    [string]$ShortcutPath,

    [string[]]$SearchPath,

    [string]$Destination,

    [switch]$InPlace
)

$TimestampPattern = '^(\d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2}\.\d{3})'

# --- Helpers -----------------------------------------------------------------

function Read-PathInput([string]$Prompt) {
    return (Read-Host $Prompt).Trim().Trim('"').Trim("'")
}

function Resolve-ExistingFolder([string]$Path, [string]$Label) {
    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -LiteralPath $Path -PathType Container)) {
        throw "$Label folder does not exist: '$Path'"
    }
    return (Resolve-Path -LiteralPath $Path).ProviderPath
}

function Get-NormalisedName([string]$Name) {
    # Keep letters from any script plus digits; preserve extension boundary separately.
    $base = [System.IO.Path]::GetFileNameWithoutExtension($Name)
    $ext  = [System.IO.Path]::GetExtension($Name).ToLowerInvariant()
    $cleanBase = ($base -replace '[^\p{L}\p{Nd}]', '').ToLowerInvariant()
    if ([string]::IsNullOrEmpty($cleanBase)) { return $null }
    return "$cleanBase|$ext"
}

function Get-TimestampKey([string]$Name) {
    if ($Name -match $TimestampPattern) { return $Matches[1] }
    return $null
}

function Add-IndexEntry([hashtable]$Table, [string]$Key, [System.IO.FileInfo]$File) {
    if ([string]::IsNullOrEmpty($Key)) { return }
    if (-not $Table.ContainsKey($Key)) {
        $Table[$Key] = New-Object System.Collections.Generic.List[System.IO.FileInfo]
    }
    $Table[$Key].Add($File)
}

function New-SearchIndex([string[]]$Paths) {
    # Hashtables are case-insensitive, which matches Windows filename rules.
    $index = @{ Exact = @{}; Loose = @{}; Timestamp = @{} }
    $count = 0
    foreach ($path in $Paths) {
        Write-Host "Indexing: $path" -ForegroundColor Gray
        foreach ($file in Get-ChildItem -LiteralPath $path -Recurse -File -ErrorAction SilentlyContinue) {
            Add-IndexEntry $index.Exact $file.Name $file
            Add-IndexEntry $index.Loose (Get-NormalisedName $file.Name) $file
            Add-IndexEntry $index.Timestamp (Get-TimestampKey $file.Name) $file
            $count++
        }
    }
    Write-Host "Indexed $count files." -ForegroundColor Gray
    return $index
}

function Find-Candidates([hashtable]$Table, [string]$Key) {
    if ([string]::IsNullOrEmpty($Key) -or -not $Table.ContainsKey($Key)) { return @() }
    # De-duplicate in case overlapping search folders indexed the same file twice.
    $seen = @{}
    $unique = foreach ($file in $Table[$Key]) {
        if (-not $seen.ContainsKey($file.FullName)) {
            $seen[$file.FullName] = $true
            $file
        }
    }
    return @($unique)
}

function Get-ShortcutItems([string]$Root, $Shell) {
    foreach ($lnk in Get-ChildItem -LiteralPath $Root -Filter *.lnk -Recurse -File -ErrorAction SilentlyContinue) {
        $object = $null
        $target = $null
        try {
            $object = $Shell.CreateShortcut($lnk.FullName)
            $target = $object.TargetPath
            if ([string]::IsNullOrWhiteSpace($target))                     { $state = 'Empty' }
            elseif (Test-Path -LiteralPath $target -PathType Leaf)         { $state = 'Healthy' }
            elseif (Test-Path -LiteralPath $target -PathType Container)    { $state = 'Folder' }
            else                                                           { $state = 'Broken' }
        } catch {
            $state = 'Error'
        }
        [pscustomobject]@{
            File     = $lnk
            Object   = $object
            Target   = $target
            State    = $state
            Relative = $lnk.FullName.Substring($Root.Length).TrimStart('\')
        }
    }
}

# --- Input -------------------------------------------------------------------

Write-Host "--- Shortcut Manager ---" -ForegroundColor Cyan

if (-not $Command) {
    # Validate before assigning: $Command carries [ValidateSet] and would throw on a bad value.
    $choice = (Read-Host "Choose a command (audit / repair / export)").Trim().ToLowerInvariant()
    if ($choice -notin 'audit', 'repair', 'export') {
        Write-Error "Unknown command: '$choice'"
        exit 1
    }
    $Command = $choice
}

try {
    if (-not $ShortcutPath) { $ShortcutPath = Read-PathInput "Enter the folder containing the SHORTCUTS" }
    $ShortcutRoot = Resolve-ExistingFolder $ShortcutPath 'Shortcut'

    if ($Command -eq 'repair') {
        if (-not $SearchPath) {
            $raw = Read-PathInput "Enter the folder(s) to SEARCH for moved files (separate several with ';')"
            $SearchPath = $raw -split ';' | ForEach-Object { $_.Trim().Trim('"').Trim("'") } | Where-Object { $_ }
        }
        $SearchRoots = @($SearchPath | ForEach-Object { Resolve-ExistingFolder $_ 'Search' })
    }

    if ($Command -eq 'export') {
        if ($InPlace -and $Destination) {
            throw "Use either -InPlace or -Destination, not both."
        }
        if (-not $InPlace -and -not $Destination) {
            $answer = Read-Host "Copy each target next to its shortcut (in place)? [Y/n]"
            if ($answer -match '^(n|no)$') {
                $Destination = Read-PathInput "Enter the folder to COPY the target files into"
            } else {
                $InPlace = $true
            }
        }
        if (-not $InPlace) {
            if ([string]::IsNullOrWhiteSpace($Destination)) { throw "No destination folder given." }
            if (-not (Test-Path -LiteralPath $Destination -PathType Container)) {
                New-Item -ItemType Directory -Path $Destination -Force | Out-Null
                Write-Host "Created folder: $Destination" -ForegroundColor Gray
            }
            $DestinationRoot = if (Test-Path -LiteralPath $Destination) {
                (Resolve-Path -LiteralPath $Destination).ProviderPath
            } else {
                $Destination  # -WhatIf: folder was not created
            }
        }
    }
} catch {
    Write-Error $_.Exception.Message
    exit 1
}

# --- Scan shortcuts ----------------------------------------------------------

$shell = New-Object -ComObject WScript.Shell
Write-Host "`nScanning shortcuts in: $ShortcutRoot" -ForegroundColor Green
$items = @(Get-ShortcutItems $ShortcutRoot $shell)
Write-Host "Found $($items.Count) shortcuts."

# --- Commands ----------------------------------------------------------------

switch ($Command) {

    'audit' {
        foreach ($item in $items | Where-Object { $_.State -ne 'Healthy' }) {
            switch ($item.State) {
                'Broken' { Write-Host "[Broken] $($item.Relative) -> $($item.Target)" -ForegroundColor Red }
                'Folder' { Write-Host "[Folder] $($item.Relative) -> $($item.Target)" -ForegroundColor DarkYellow }
                'Empty'  { Write-Host "[No file target] $($item.Relative)" -ForegroundColor DarkGray }
                'Error'  { Write-Host "[Unreadable] $($item.Relative)" -ForegroundColor Magenta }
            }
        }

        Write-Host "`n------------------------------------------------"
        foreach ($state in 'Healthy', 'Broken', 'Folder', 'Empty', 'Error') {
            $n = @($items | Where-Object { $_.State -eq $state }).Count
            if ($n -gt 0) { Write-Host ("{0,-8} {1}" -f "${state}:", $n) }
        }
    }

    'repair' {
        $broken = @($items | Where-Object { $_.State -eq 'Broken' })
        $stats = @{ Fixed = 0; Review = 0; Failed = 0; Renamed = 0 }

        if ($broken.Count -eq 0) {
            Write-Host "No broken shortcuts found." -ForegroundColor Green
        } else {
            Write-Host "$($broken.Count) broken shortcuts. Building search index..." -ForegroundColor Green
            $index = New-SearchIndex $SearchRoots

            foreach ($item in $broken) {
                $brokenName = [System.IO.Path]::GetFileName($item.Target)
                $tiers = @(
                    @{ Name = 'Exact';     Table = $index.Exact;     Key = $brokenName },
                    @{ Name = 'Loose';     Table = $index.Loose;     Key = (Get-NormalisedName $brokenName) },
                    @{ Name = 'Timestamp'; Table = $index.Timestamp; Key = (Get-TimestampKey $brokenName) }
                )

                $match = $null
                $matchTier = $null
                $ambiguousTier = $null
                foreach ($tier in $tiers) {
                    $candidates = @(Find-Candidates $tier.Table $tier.Key)
                    if ($candidates.Count -eq 1) { $match = $candidates[0]; $matchTier = $tier.Name; break }
                    if ($candidates.Count -gt 1) { $ambiguousTier = $tier.Name; break }
                }

                if ($ambiguousTier) {
                    Write-Host "[Manual Review] Multiple $($ambiguousTier.ToLower()) matches for: $($item.Relative)" -ForegroundColor Yellow
                    $stats.Review++
                    continue
                }
                if (-not $match) {
                    Write-Host "[Failed] No match found for: $($item.Relative)" -ForegroundColor Red
                    $stats.Failed++
                    continue
                }

                if ($PSCmdlet.ShouldProcess($item.Relative, "Re-point shortcut to '$($match.FullName)'")) {
                    try {
                        $item.Object.TargetPath = $match.FullName
                        $item.Object.Save()
                        $stats.Fixed++
                        Write-Host "[Fixed - $matchTier] $($item.Relative) (Matched: $($match.Name))" -ForegroundColor Green

                        $newName = "$($match.Name) - Shortcut.lnk"
                        if ($item.File.Name -ne $newName) {
                            $newPath = Join-Path $item.File.DirectoryName $newName
                            if (Test-Path -LiteralPath $newPath) {
                                Write-Host "    Link fixed, but '$newName' already exists; shortcut not renamed." -ForegroundColor Magenta
                            } else {
                                Rename-Item -LiteralPath $item.File.FullName -NewName $newName
                                $stats.Renamed++
                                Write-Host "    Renamed: $($item.File.Name) -> $newName" -ForegroundColor Gray
                            }
                        }
                    } catch {
                        Write-Error "Error fixing $($item.Relative): $($_.Exception.Message)"
                        $stats.Failed++
                    }
                }
            }
        }

        Write-Host "`n------------------------------------------------"
        Write-Host "Fixed:         $($stats.Fixed)" -ForegroundColor Green
        Write-Host "Renamed:       $($stats.Renamed)"
        Write-Host "Manual review: $($stats.Review)" -ForegroundColor Yellow
        Write-Host "Failed:        $($stats.Failed)" -ForegroundColor Red
    }

    'export' {
        $copied = 0
        $skipped = 0
        $errors = 0

        foreach ($item in $items) {
            if ($item.State -ne 'Healthy') {
                Write-Host "[Skipped] $($item.State.ToLower()) shortcut: $($item.Relative)" -ForegroundColor DarkGray
                $skipped++
                continue
            }

            try {
                $source = Get-Item -LiteralPath $item.Target
                $destDir = if ($InPlace) { $item.File.DirectoryName } else { $DestinationRoot }

                if ($source.DirectoryName -eq $destDir) {
                    Write-Host "[Skipped] Target already in destination: $($source.Name)" -ForegroundColor DarkGray
                    $skipped++
                    continue
                }

                $destFile = Join-Path $destDir $source.Name
                $n = 1
                while (Test-Path -LiteralPath $destFile) {
                    $destFile = Join-Path $destDir ("{0} ({1}){2}" -f $source.BaseName, $n, $source.Extension)
                    $n++
                }

                if ($PSCmdlet.ShouldProcess($destFile, "Copy '$($source.FullName)'")) {
                    Copy-Item -LiteralPath $source.FullName -Destination $destFile
                    Write-Host "[Copied] $($source.Name) -> $destFile" -ForegroundColor Cyan
                    $copied++
                }
            } catch {
                Write-Error "Error copying target of $($item.Relative): $($_.Exception.Message)"
                $errors++
            }
        }

        Write-Host "`n------------------------------------------------"
        Write-Host "Copied:  $copied" -ForegroundColor Green
        Write-Host "Skipped: $skipped"
        if ($errors -gt 0) { Write-Host "Errors:  $errors" -ForegroundColor Red }
    }
}

[void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
