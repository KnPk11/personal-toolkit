<#
.SYNOPSIS
    Unified config-driven yt-dlp media archiver for video channels, audio/DJ mixes, and ad-hoc URLs (v1.1).

.DESCRIPTION
    Consolidates tiered video channel archival (1440p/1080p/720p), platform-agnostic
    audio/DJ-mix feed extraction (SoundCloud, Mixcloud, Bandcamp, YouTube, etc.),
    and one-off URL downloads around a local git-ignored channels.json file
    (copy channels.example.json to channels.json).

    Supports focused runtime CLI overrides (-Mode, -Url, -Resolution, -AudioOnly,
    -After, -Before, -Items, -Max, -NoUpdate) and native PowerShell -WhatIf previews.

.EXAMPLE
    .\Save-MediaArchive.ps1 -WhatIf
    Previews all configured video and audio subscription commands without downloading.

.EXAMPLE
    .\Save-MediaArchive.ps1 -Mode Video -After 20260101 -Resolution 1080
    Archives configured video channels uploaded on/after 2026-01-01, capped at 1080p.

.EXAMPLE
    .\Save-MediaArchive.ps1 -Mode Audio
    Archives configured audio / DJ mix feeds only.

.EXAMPLE
    .\Save-MediaArchive.ps1 -Url "https://soundcloud.com/artist/mix" -AudioOnly
    Downloads a one-off URL directly as highest-quality audio.
#>

[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [ValidateSet("All", "Video", "Audio")]
    [string]$Mode = "All",

    [string[]]$Url,

    [ValidateSet(2160, 1440, 1080, 720, 480, 360)]
    [int]$Resolution,

    [switch]$AudioOnly,

    [ValidateSet("mp3", "m4a", "opus", "flac", "wav")]
    [string]$AudioFormat,

    [string]$AudioQuality,

    [string]$After,

    [string]$Before,

    [string]$Items,

    [int]$Max,

    [string]$Config,

    [switch]$NoUpdate,

    [switch]$NoPause
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# --- 1. Load Configuration ---
if (-not $Config) {
    if (Test-Path ".\channels.json") {
        $Config = ".\channels.json"
    } elseif (Test-Path (Join-Path $PSScriptRoot "channels.json")) {
        $Config = Join-Path $PSScriptRoot "channels.json"
    }
}

if ($Config) {
    $resolvedConfig = (Resolve-Path $Config).Path
    $baseDir = Split-Path -Parent $resolvedConfig
    $cfg = Get-Content -Path $resolvedConfig -Raw -Encoding UTF8 | ConvertFrom-Json
} elseif ($Url) {
    $baseDir = (Get-Location).Path
    $cfg = [PSCustomObject]@{ paths = [PSCustomObject]@{}; defaults = [PSCustomObject]@{} }
} else {
    throw "No channels.json found. Copy channels.example.json to channels.json, pass -Config <path>, or pass -Url <url>."
}

function Get-CfgValue($Obj, [string]$Name, $Default) {
    if ($null -ne $Obj -and $Obj.PSObject.Properties.Match($Name).Count -gt 0 -and $null -ne $Obj.$Name -and "$($Obj.$Name)" -ne "") {
        return $Obj.$Name
    }
    return $Default
}

function Resolve-LocalPath([string]$RelOrAbs) {
    if ([System.IO.Path]::IsPathRooted($RelOrAbs)) { return $RelOrAbs }
    return Join-Path $baseDir $RelOrAbs
}

$downloadsDir   = Resolve-LocalPath (Get-CfgValue $cfg.paths "downloads_dir" "downloads")
$logsDir        = Resolve-LocalPath (Get-CfgValue $cfg.paths "logs_dir" "logs")
$archivesDir    = Join-Path $logsDir "archives"
$cookiesBrowser = Get-CfgValue $cfg.paths "cookies_browser" "Firefox"

$ytDlpCandidate = Resolve-LocalPath (Get-CfgValue $cfg.paths "yt_dlp" "bin\yt-dlp.exe")
$ffmpegPath     = Resolve-LocalPath (Get-CfgValue $cfg.paths "ffmpeg" "bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe")
$denoPath       = Resolve-LocalPath (Get-CfgValue $cfg.paths "deno" "bin\deno.exe")

$ytDlpUrl     = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
$denoZipUrl   = "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip"
$ffmpegZipUrl = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl-shared.zip"

# Effective runtime defaults + CLI overrides
$effAudioFmt   = if ($AudioFormat)  { $AudioFormat }  else { Get-CfgValue $cfg.defaults "audio_format" "mp3" }
$effAudioQual  = if ($AudioQuality) { $AudioQuality } else { [string](Get-CfgValue $cfg.defaults "audio_quality" "0") }
$effDefaultRes = [int](Get-CfgValue $cfg.defaults "default_resolution" 1080)
$effMaxSize    = Get-CfgValue $cfg.defaults "max_filesize" "4G"
$effMaxCount   = if ($PSBoundParameters.ContainsKey("Max")) { $Max } else { [int](Get-CfgValue $cfg.defaults "max_downloads" 100) }
$effAfter      = if ($PSBoundParameters.ContainsKey("After"))  { if ($After -in @("none", "clear", "")) { $null } else { $After } }  else { Get-CfgValue $cfg.defaults "date_after" $null }
$effBefore     = if ($PSBoundParameters.ContainsKey("Before")) { if ($Before -in @("none", "clear", "")) { $null } else { $Before } } else { Get-CfgValue $cfg.defaults "date_before" $null }

function Invoke-DownloadFile([string]$DownloadUrl, [string]$OutFile) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $parent = Split-Path -Parent $OutFile
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $tmpFile = "$OutFile.tmp"
    $prevProgress = $ProgressPreference
    try {
        $ProgressPreference = "SilentlyContinue"
        Invoke-WebRequest -Uri $DownloadUrl -OutFile $tmpFile -UseBasicParsing
        Move-Item -LiteralPath $tmpFile -Destination $OutFile -Force
    } finally {
        $ProgressPreference = $prevProgress
        if (Test-Path -LiteralPath $tmpFile) {
            Remove-Item -LiteralPath $tmpFile -Force -ErrorAction SilentlyContinue
        }
    }
}

function Install-PortableZipBinary([string]$Name, [string]$ZipUrl, [string]$TargetExePath, [switch]$CopyAllBinFiles) {
    $tmpDir = Join-Path $env:TEMP ("save_media_bootstrap_" + [guid]::NewGuid().ToString("N"))
    $zipPath = Join-Path $tmpDir "$Name.zip"
    $extractDir = Join-Path $tmpDir "extracted"
    try {
        New-Item -ItemType Directory -Path $extractDir -Force | Out-Null
        Write-Host "Downloading $Name from $ZipUrl..." -ForegroundColor Yellow
        Invoke-DownloadFile -DownloadUrl $ZipUrl -OutFile $zipPath
        Write-Host "Extracting $Name..." -ForegroundColor Yellow
        Expand-Archive -LiteralPath $zipPath -DestinationPath $extractDir -Force

        $exeName = Split-Path -Leaf $TargetExePath
        $foundExe = Get-ChildItem -LiteralPath $extractDir -Recurse -File -Filter $exeName | Select-Object -First 1
        if (-not $foundExe) {
            throw "Could not find '$exeName' inside extracted archive from $ZipUrl."
        }

        $targetDir = Split-Path -Parent $TargetExePath
        if ($targetDir -and -not (Test-Path -LiteralPath $targetDir)) {
            New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
        }

        if ($CopyAllBinFiles) {
            Copy-Item -Path (Join-Path $foundExe.DirectoryName "*") -Destination $targetDir -Force
        } else {
            Copy-Item -LiteralPath $foundExe.FullName -Destination $TargetExePath -Force
        }
        Write-Host "Installed $Name to $TargetExePath" -ForegroundColor Green
    } finally {
        if (Test-Path -LiteralPath $tmpDir) {
            Remove-Item -LiteralPath $tmpDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

function Ensure-ToolBinaries([string]$YtDlpCandidatePath, [string]$FfmpegCandidatePath, [string]$DenoCandidatePath) {
    $freshYtDlp = $false
    $resolvedYtDlp = $YtDlpCandidatePath
    $resolvedFfmpeg = $FfmpegCandidatePath
    $resolvedDeno = $DenoCandidatePath

    if (-not (Test-Path -LiteralPath $resolvedYtDlp -PathType Leaf)) {
        $cmdYt = Get-Command yt-dlp -ErrorAction SilentlyContinue
        if ($cmdYt) {
            $resolvedYtDlp = "yt-dlp"
        } elseif ($PSCmdlet.ShouldProcess($resolvedYtDlp, "Download yt-dlp.exe from $ytDlpUrl")) {
            Write-Host "yt-dlp not found. Downloading yt-dlp.exe from $ytDlpUrl..." -ForegroundColor Yellow
            Invoke-DownloadFile -DownloadUrl $ytDlpUrl -OutFile $resolvedYtDlp
            Write-Host "Installed yt-dlp to $resolvedYtDlp" -ForegroundColor Green
            $freshYtDlp = $true
        }
    }

    if (-not (Test-Path -LiteralPath $resolvedFfmpeg -PathType Leaf)) {
        $cmdFfmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
        if ($cmdFfmpeg) {
            $resolvedFfmpeg = $cmdFfmpeg.Source
        } elseif ($PSCmdlet.ShouldProcess($resolvedFfmpeg, "Download and extract ffmpeg from $ffmpegZipUrl")) {
            try {
                Install-PortableZipBinary -Name "ffmpeg" -ZipUrl $ffmpegZipUrl -TargetExePath $resolvedFfmpeg -CopyAllBinFiles
            } catch {
                Write-Warning "Failed to download ffmpeg automatically: $($_.Exception.Message)"
            }
        }
    }

    if (-not (Test-Path -LiteralPath $resolvedDeno -PathType Leaf)) {
        $cmdDeno = Get-Command deno -ErrorAction SilentlyContinue
        if ($cmdDeno) {
            $resolvedDeno = $cmdDeno.Source
        } elseif ($PSCmdlet.ShouldProcess($resolvedDeno, "Download and extract deno from $denoZipUrl")) {
            try {
                Install-PortableZipBinary -Name "deno" -ZipUrl $denoZipUrl -TargetExePath $resolvedDeno
            } catch {
                Write-Warning "Failed to download deno automatically: $($_.Exception.Message)"
            }
        }
    }

    return [PSCustomObject]@{
        YtDlp                = $resolvedYtDlp
        Ffmpeg               = $resolvedFfmpeg
        Deno                 = $resolvedDeno
        YtDlpFreshlyInstalled = $freshYtDlp
    }
}

$ytDlp = $ytDlpCandidate
$toolOpts = @()

function Add-FilterArgs([string[]]$Opts, $DateAfter, $DateBefore, $ItemSlice, [int]$MaxCount, $MaxSize) {
    if ($DateAfter)         { $Opts += @("--dateafter", $DateAfter) }
    if ($DateBefore)        { $Opts += @("--datebefore", $DateBefore) }
    if ($ItemSlice)         { $Opts += @("--playlist-items", $ItemSlice) }
    if ($MaxCount -gt 0)    { $Opts += @("--max-downloads", "$MaxCount") }
    if ($MaxSize)           { $Opts += @("--max-filesize", $MaxSize) }
    return $Opts
}

function Resolve-SourceEntry([string]$Label, $Entry) {
    if ($Entry -is [string]) {
        $safeName = ($Label -replace '[<>:"/\\|?*]', '_').Trim()
        return @{ Url = $Entry; Archive = (Join-Path $archivesDir "$safeName.txt") }
    }
    $arch = if ($Entry.PSObject.Properties.Match("archive").Count -gt 0 -and $Entry.archive) {
        Resolve-LocalPath $Entry.archive
    } else {
        $safeName = ($Label -replace '[<>:"/\\|?*]', '_').Trim()
        Join-Path $archivesDir "$safeName.txt"
    }
    return @{ Url = $Entry.url; Archive = $arch }
}

function Invoke-YtDlpJob([string]$Label, [string[]]$Arguments) {
    if ($PSCmdlet.ShouldProcess($Label, "$ytDlp $($Arguments -join ' ')")) {
        Write-Host "`n--- $Label ---" -ForegroundColor Cyan
        & $ytDlp @Arguments
    }
}

# --- 2. Session Setup, Bootstrap & Self-Update ---
$today = Get-Date -Format "yyyy-MM-dd"
$transcriptStarted = $false

try {
    if (-not $WhatIfPreference) {
        foreach ($dir in @($downloadsDir, $logsDir, $archivesDir)) {
            if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        }
        Start-Transcript -Path (Join-Path $logsDir "console_log.txt") -Append | Out-Null
        $transcriptStarted = $true
    }

    $tools = Ensure-ToolBinaries -YtDlpCandidatePath $ytDlpCandidate -FfmpegCandidatePath $ffmpegPath -DenoCandidatePath $denoPath
    $ytDlp = $tools.YtDlp

    # Shared browser cookie, ffmpeg, and Deno EJS flags
    $toolOpts = @()
    if ($cookiesBrowser -and $cookiesBrowser -ne "none") { $toolOpts += @("--cookies-from-browser", $cookiesBrowser) }
    if (Test-Path -LiteralPath $tools.Ffmpeg -PathType Leaf) { $toolOpts += @("--ffmpeg-location", $tools.Ffmpeg) }
    if (Test-Path -LiteralPath $tools.Deno -PathType Leaf)   { $toolOpts += @("--js-runtimes", "deno:$($tools.Deno)", "--remote-components", "ejs:github") }

    if (-not $WhatIfPreference -and -not $NoUpdate -and -not $tools.YtDlpFreshlyInstalled) {
        Write-Host "Updating yt-dlp..."
        & $ytDlp -U
    }
    # --- 3A. One-Off Ad-Hoc URL Mode ---
    if ($Url) {
        $urlDir = Join-Path $downloadsDir "urls"
        $adhocAfter  = if ($PSBoundParameters.ContainsKey("After") -and $After -notin @("none", "clear", "")) { $After } else { $null }
        $adhocBefore = if ($PSBoundParameters.ContainsKey("Before") -and $Before -notin @("none", "clear", "")) { $Before } else { $null }
        $adhocMax    = if ($PSBoundParameters.ContainsKey("Max")) { $Max } else { 0 }

        foreach ($targetUrl in $Url) {
            $outTpl = if ($AudioOnly) { "$urlDir/%(uploader)s - %(title)s.%(ext)s" } else { "$urlDir/%(upload_date>%Y-%m-%d)s - %(title)s.%(ext)s" }
            [string[]]$opts = @("-o", $outTpl, "--sleep-interval", "2", "--max-sleep-interval", "10", "--sleep-requests", "1", "--limit-rate", "25M")
            [string[]]$opts = Add-FilterArgs $opts $adhocAfter $adhocBefore $Items $adhocMax $(if ($AudioOnly) { $null } else { $effMaxSize })

            if ($AudioOnly) {
                $opts += @("--extract-audio", "--audio-format", $effAudioFmt, "--audio-quality", $effAudioQual, "--embed-thumbnail", "--add-metadata")
            } else {
                $res = if ($Resolution) { $Resolution } else { $effDefaultRes }
                $opts += @("--throttled-rate", "10M", "--concurrent-fragments", "1", "--merge-output-format", "mp4", "--embed-thumbnail", "--embed-metadata", "--embed-chapters", "--format", "(bestvideo[height<=$res]+bestaudio/best)")
            }
            Invoke-YtDlpJob -Label "Ad-hoc URL: $targetUrl" -Arguments ($opts + $toolOpts + @($targetUrl))
        }
        return
    }

    # --- 3B. Configured Video Subscriptions (Tiered Resolution) ---
    if ($Mode -in @("All", "Video") -and $cfg.PSObject.Properties.Match("video_sources").Count -gt 0 -and $null -ne $cfg.video_sources) {
        $videoOutDir = Join-Path $downloadsDir $today
        foreach ($tier in $cfg.video_sources.PSObject.Properties) {
            $res = if ($Resolution) { $Resolution } else { [int]($tier.Name -replace '[^0-9]', '') }
            foreach ($ch in $tier.Value.PSObject.Properties) {
                $src = Resolve-SourceEntry -Label $ch.Name -Entry $ch.Value
                [string[]]$opts = @(
                    "-o", "$videoOutDir/%(uploader)s/%(upload_date>%Y)s/%(upload_date>%Y-%m-%d)s - %(title)s.%(ext)s",
                    "--sleep-interval", "20", "--max-sleep-interval", "60", "--sleep-requests", "1",
                    "--limit-rate", "5M", "--throttled-rate", "1M", "--concurrent-fragments", "1"
                )
                [string[]]$opts = Add-FilterArgs $opts $effAfter $effBefore $Items $effMaxCount $(if ($AudioOnly) { $null } else { $effMaxSize })

                if ($AudioOnly) {
                    $opts += @("--extract-audio", "--audio-format", $effAudioFmt, "--audio-quality", $effAudioQual, "--embed-thumbnail", "--add-metadata")
                    $tag = "audio"
                } else {
                    $opts += @("--merge-output-format", "mp4", "--embed-thumbnail", "--embed-metadata", "--embed-chapters", "--format", "(bestvideo[height<=$res]+bestaudio/best)")
                    $tag = "${res}p"
                }
                $opts += @("--break-on-existing", "--download-archive", $src.Archive)
                Invoke-YtDlpJob -Label "$($ch.Name) ($tag)" -Arguments ($opts + $toolOpts + @($src.Url))
            }
        }
    }

    # --- 3C. Configured Audio / DJ Mix Subscriptions ---
    if ($Mode -in @("All", "Audio") -and $cfg.PSObject.Properties.Match("audio_sources").Count -gt 0 -and $null -ne $cfg.audio_sources) {
        $audioOutDir = Join-Path (Join-Path $downloadsDir "audio") $today
        $audioAfter  = if ($PSBoundParameters.ContainsKey("After") -and $After -notin @("none", "clear", "")) { $After } else { $null }
        $audioBefore = if ($PSBoundParameters.ContainsKey("Before") -and $Before -notin @("none", "clear", "")) { $Before } else { $null }
        $audioMax    = if ($PSBoundParameters.ContainsKey("Max")) { $Max } else { 0 }

        foreach ($ch in $cfg.audio_sources.PSObject.Properties) {
            $src = Resolve-SourceEntry -Label $ch.Name -Entry $ch.Value
            # Omit --break-on-existing so pinned spotlight mixes do not hide newer uploads below them
            [string[]]$opts = @(
                "-o", "$audioOutDir/%(uploader)s/%(title)s.%(ext)s",
                "--sleep-interval", "5", "--max-sleep-interval", "5", "--sleep-requests", "1", "--limit-rate", "5M",
                "--embed-thumbnail", "--write-info-json", "--add-metadata",
                "--extract-audio", "--audio-format", $effAudioFmt, "--audio-quality", $effAudioQual,
                "--download-archive", $src.Archive
            )
            [string[]]$opts = Add-FilterArgs $opts $audioAfter $audioBefore $Items $audioMax $null
            Invoke-YtDlpJob -Label "$($ch.Name) ($effAudioFmt)" -Arguments ($opts + $toolOpts + @($src.Url))
        }
    }
} finally {
    if ($transcriptStarted) {
        try { Stop-Transcript | Out-Null } catch {}
    }
    if (-not $WhatIfPreference -and -not $NoPause) { pause }
}
