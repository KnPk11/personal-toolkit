<#
.SYNOPSIS
    Batch-downloads new audio tracks from SoundCloud channels/playlists via yt-dlp (v2.0).

.DESCRIPTION
    Updates a local yt-dlp.exe binary, iterates over configured SoundCloud URLs,
    and extracts best-quality MP3 audio with embedded cover artwork, metadata,
    and info JSON sidecars while tracking downloaded tracks per source using
    --download-archive files.

.NOTES
    Version: 2.0 (sanitised baseline; edit $soundcloudChannels before running)
    Expects yt-dlp.exe and ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe
    in the working directory.
#>

Write-Host "Updating yt-dlp..."
& .\yt-dlp.exe -U

# Create dated music download directory and archive log directory
$today = Get-Date -Format "yyyy-MM-dd"
$downloadFolder = "downloads\music\$today"
$logsFolder = "download_logs"

if (!(Test-Path $downloadFolder)) {
    New-Item -ItemType Directory -Path $downloadFolder -Force | Out-Null
}
if (!(Test-Path $logsFolder)) {
    New-Item -ItemType Directory -Path $logsFolder -Force | Out-Null
}

# SoundCloud channels/playlists mapped to per-source archive files
$soundcloudChannels = @{
    "https://soundcloud.com/example-artist" = "$logsFolder/example-artist.txt"
}

# Common options for SoundCloud (audio-only MP3 extraction)
$options = @(
    "--ffmpeg-location", ".\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe",
    "-o", "$downloadFolder/%(uploader)s/%(title)s.%(ext)s",
    "--download-archive", "",  # Replaced dynamically per source in the loop
    "--sleep-interval", "5",
    "--max-sleep-interval", "5",
    "--sleep-requests", "1",
    "--limit-rate", "5M",
    "--embed-thumbnail",
    "--write-info-json",
    "--add-metadata",
    "--extract-audio",
    "--audio-format", "mp3",
    "--audio-quality", "0",  # Best VBR quality
    "--cookies-from-browser", "Firefox"
)

Start-Transcript -Path "console_log_music.txt" -Append

foreach ($channel in $soundcloudChannels.Keys) {
    $archiveFile = $soundcloudChannels[$channel]
    $opts = $options.Clone()
    $opts[$opts.IndexOf("--download-archive") + 1] = $archiveFile
    & .\yt-dlp.exe @opts $channel
}

Stop-Transcript
pause
