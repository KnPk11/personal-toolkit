<#
.SYNOPSIS
    Create Windows Firewall inbound allow rules restricting local AI backends to a single LAN server IP.

.DESCRIPTION
    Configures inbound TCP firewall rules on a Windows GPU host running local inference
    services (ComfyUI and LM Studio) so only a designated LAN frontend/orchestrator
    server (for example, a homelab host running Open WebUI) is permitted to connect
    on those ports.

.NOTES
    Version: 1.0
    Run in an elevated PowerShell session (Run as Administrator).
    Update $AIServer_IP and port variables below to match your network before running.
#>

# --- CONFIGURATION ---
# IP address of the frontend/orchestrator server (e.g. host running Open WebUI)
$AIServer_IP = "192.168.1.50"

# Local AI Backend Ports (ComfyUI default: 8188, Gradio/A1111: 7860, LM Studio default: 1234)
$ComfyUI_Port  = 8188
$LMStudio_Port = 1234

# --- SCRIPT EXECUTION ---
Write-Host "Securing AI service connections for $AIServer_IP..." -ForegroundColor Cyan

# 1. Remove old rules if they exist
Remove-NetFirewallRule -DisplayName "ComfyUI (Secure LAN)" -ErrorAction SilentlyContinue
Remove-NetFirewallRule -DisplayName "LM Studio (Secure LAN)" -ErrorAction SilentlyContinue

# 2. Create the ComfyUI Rule
New-NetFirewallRule -DisplayName "Secure LAN - ComfyUI" `
    -Direction Inbound `
    -Action Allow `
    -Protocol TCP `
    -LocalPort $ComfyUI_Port `
    -RemoteAddress $AIServer_IP `
    -Description "Allows ComfyUI access only from the designated LAN server."

Write-Host "OPENED: ComfyUI on port $ComfyUI_Port (Allowed: $AIServer_IP)" -ForegroundColor Green

# 3. Create the LM Studio Rule
New-NetFirewallRule -DisplayName "Secure LAN - LM Studio" `
    -Direction Inbound `
    -Action Allow `
    -Protocol TCP `
    -LocalPort $LMStudio_Port `
    -RemoteAddress $AIServer_IP `
    -Description "Allows LM Studio access only from the designated LAN server."

Write-Host "OPENED: LM Studio on port $LMStudio_Port (Allowed: $AIServer_IP)" -ForegroundColor Green
Write-Host "Done! Local AI services now accept inbound connections from $AIServer_IP." -ForegroundColor Cyan

Pause
