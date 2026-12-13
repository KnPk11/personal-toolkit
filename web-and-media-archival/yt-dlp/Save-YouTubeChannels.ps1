<#
.SYNOPSIS
    Batch-downloads new videos from YouTube channels grouped by resolution tier (v2.0).

.DESCRIPTION
    Updates a local portable yt-dlp.exe binary, iterates over YouTube channels
    grouped into 1440p, 1080p, and 720p tiers, and downloads only new uploads
    within a configured date range using per-channel --download-archive files
    and --break-on-existing for fast incremental runs.

    Designed for a portable Windows folder layout containing:
      - bin\yt-dlp.exe
      - bin\deno.exe
      - bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe

.NOTES
    Version: 2.0 (sanitised baseline; edit channel dictionaries before running)
    Enable PowerShell scripts if needed:
      Set-ExecutionPolicy RemoteSigned -Scope CurrentUser
    Example manual invocation:
      powershell.exe -NoProfile -ExecutionPolicy Bypass -File "Save-YouTubeChannels.ps1"
#>

# Update yt-dlp
Write-Host "Updating yt-dlp..."
& bin\yt-dlp.exe -U

# Create dated download directory and logs directory
$today = Get-Date -Format "yyyy-MM-dd"
$downloadFolder = "downloads\$today"
$logsFolder = "logs\youtube"

if (!(Test-Path $downloadFolder)) {
    New-Item -ItemType Directory -Path $downloadFolder -Force | Out-Null
}
if (!(Test-Path $logsFolder)) {
    New-Item -ItemType Directory -Path $logsFolder -Force | Out-Null
}

# Channels grouped by maximum resolution and mapped to per-channel archive files
$channels_1440p = @{
    "https://www.youtube.com/@ExampleScienceChannel" = "$logsFolder/Example Science Channel.txt"
    "https://www.youtube.com/@ExampleDocChannel"     = "$logsFolder/Example Doc Channel.txt"
}

$channels_1080p = @{
    "https://www.youtube.com/@ExampleTechChannel"                               = "$logsFolder/Example Tech Channel.txt"
    # "https://www.youtube.com/playlist?list=PL_EXAMPLE_PLAYLIST_ID"            = "$logsFolder/Example Playlist.txt"
}

$channels_720p = @{
    "https://www.youtube.com/@ExamplePodcastChannel" = "$logsFolder/Example Podcast Channel.txt"
}

# Common yt-dlp options (anti-throttle jitter, metadata/chapters, Deno EJS solver)
$options = @(
    "-o", "$downloadFolder/%(uploader)s/%(upload_date>%Y)s/%(upload_date>%Y-%m-%d)s - %(title)s.%(ext)s",
    "--dateafter", "20250901",
    "--datebefore", "20260101",
    "--sleep-interval", "20",
    "--max-sleep-interval", "60",
    "--sleep-requests", "1",
    "--max-downloads", "100",
    "--max-filesize", "4G",
    "--limit-rate", "5M",
    "--throttled-rate", "1M",
    "--concurrent-fragments", "1",
    "--merge-output-format", "mp4",
    "--embed-thumbnail",
    "--embed-metadata",
    "--embed-chapters",
    "--break-on-existing",
    "--cookies-from-browser", "Firefox",
    "--ffmpeg-location", "bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe",
    "--js-runtimes", "deno:bin\deno.exe",
    "--remote-components", "ejs:github"
)

# Record session transcript
Start-Transcript -Path "logs\console_log.txt" -Append

# Download new uploads for each resolution tier
foreach ($channel in $channels_1440p.Keys) {
    $archiveFile = $channels_1440p[$channel]
    & bin\yt-dlp.exe @options "--format" "(bestvideo[height<=1440]+bestaudio/best)" "--download-archive" $archiveFile $channel
}

foreach ($channel in $channels_1080p.Keys) {
    $archiveFile = $channels_1080p[$channel]
    & bin\yt-dlp.exe @options "--format" "(bestvideo[height<=1080]+bestaudio/best)" "--download-archive" $archiveFile $channel
}

foreach ($channel in $channels_720p.Keys) {
    $archiveFile = $channels_720p[$channel]
    & bin\yt-dlp.exe @options "--format" "(bestvideo[height<=720]+bestaudio/best)" "--download-archive" $archiveFile $channel
}

# Stop session transcript
Stop-Transcript

# Keep PowerShell window open after completion
pause
