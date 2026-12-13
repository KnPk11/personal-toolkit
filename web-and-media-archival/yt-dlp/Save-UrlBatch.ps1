<#
.SYNOPSIS
    Batch-downloads an ad-hoc list of video or playlist URLs via yt-dlp (v2.0).

.DESCRIPTION
    Updates a local portable yt-dlp.exe binary and downloads each URL listed in
    $videos at up to 1080p MP4 with embedded thumbnails, metadata, chapters,
    higher throughput limits (25 MB/s), shorter sleep jitter (2-10s), Firefox
    cookies, and portable Deno EJS challenge solving.

.NOTES
    Version: 2.0 (sanitised baseline; populate $videos before running)
    Designed for a portable Windows folder layout containing:
      - bin\yt-dlp.exe
      - bin\deno.exe
      - bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe
#>

# Update yt-dlp
Write-Host "Updating yt-dlp..."
& bin\yt-dlp.exe -U

# Prepare output and log directories
# $today = Get-Date -Format "yyyy-MM-dd"
$downloadFolder = "downloads/urls/"
$logsFolder = "logs"

if (!(Test-Path $downloadFolder)) {
    New-Item -ItemType Directory -Path $downloadFolder -Force | Out-Null
}
if (!(Test-Path $logsFolder)) {
    New-Item -ItemType Directory -Path $logsFolder -Force | Out-Null
}

# Ad-hoc video or playlist URLs to download
$videos = @(
    "https://www.youtube.com/watch?v=EXAMPLE_VIDEO_ID"
)

# Common yt-dlp options
$options = @(
    "-o", "$downloadFolder/%(upload_date>%Y-%m-%d)s - %(title)s.%(ext)s",
    "--dateafter", "20250101",
    "--datebefore", "20260101",
    "--sleep-interval", "2",
    "--max-sleep-interval", "10",
    "--sleep-requests", "1",
    "--max-downloads", "100",
    "--max-filesize", "4G",
    "--limit-rate", "25M",
    "--throttled-rate", "10M",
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
Start-Transcript -Path "$logsFolder\console_log.txt" -Append

# Download each queued URL
foreach ($video in $videos) {
    & bin\yt-dlp.exe @options "--format" "(bestvideo[height<=1080]+bestaudio/best)" $video
}

# Stop session transcript
Stop-Transcript

# Keep PowerShell window open after completion
pause
