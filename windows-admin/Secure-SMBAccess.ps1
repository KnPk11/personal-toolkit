<#
.SYNOPSIS
    Audit Windows Firewall Port 445 (SMB) exposure and toggle strict IP-allowlist mode.

.DESCRIPTION
    Scans Windows Firewall for enabled inbound/outbound rules allowing TCP port 445
    and provides an interactive toggle between:
      1. SECURE Mode   - Disables open SMB rules and enables a dedicated allowlist
                         rule restricted to $TrustedIPs across all firewall profiles.
      2. STANDARD Mode - Restores the built-in "File and Printer Sharing" rule group
                         and disables the custom allowlist rule.

.NOTES
    Run in an elevated PowerShell session (Run as Administrator).
    Update $TrustedIPs below with your own LAN/VPN client IP addresses before running.
#>

# Run as Administrator
# ---------------------------------------------------------------------------
# CONFIGURATION: Replace with your trusted LAN/VPN IPs or CIDR ranges
$TrustedIPs = @(
    "192.168.1.10",  # Primary Workstation
    "192.168.1.20",  # Laptop
    "192.168.1.30",  # Mobile Device
    "10.0.0.2",      # VPN Client 1
    "10.0.0.3"       # VPN Client 2
)
# Note: Access over overlay VPNs (e.g. Tailscale) may still work via their own firewall rules
$WhitelistRuleName = "Secure LAN - SMB Access"
# ---------------------------------------------------------------------------

Clear-Host
Write-Host "--- SMB Security Diagnostic ---" -ForegroundColor Cyan

# 1. DIAGNOSTIC LOGIC: Find what is currently open
# We look for ANY rule that is Enabled, Allow, and on Port 445
$ActiveLeaks = Get-NetFirewallRule | Where-Object { $_.Enabled -eq $True -and $_.Action -eq "Allow" } | Where-Object { $_ | Get-NetFirewallPortFilter | Where-Object { $_.LocalPort -eq 445 } } | Select-Object DisplayName, Profile, Direction

if ($ActiveLeaks) {
    Write-Host "WARNING: The following rules are CURRENTLY exposing SMB:" -ForegroundColor Red
    $ActiveLeaks | Format-Table -AutoSize
} else {
    Write-Host "SECURE: No open SMB rules found (Port 445 is closed to the public)." -ForegroundColor Green
}

Write-Host "--------------------------------" -ForegroundColor Gray
Write-Host "1. Enable SECURE Mode (Disable leaks, Whitelist IPs only)"
Write-Host "2. Enable STANDARD Mode (Allow local LAN/Printing)"
$choice = Read-Host "`nSelect an option (1 or 2)"

# Ensure the Whitelist rule exists (Created if missing)
$ExistingWhitelist = Get-NetFirewallRule -DisplayName $WhitelistRuleName -ErrorAction SilentlyContinue
if (-not $ExistingWhitelist) {
    New-NetFirewallRule -DisplayName $WhitelistRuleName `
                        -Direction Inbound `
                        -Action Allow `
                        -Protocol TCP `
                        -LocalPort 445 `
                        -RemoteAddress $TrustedIPs `
                        -Enabled False `
                        -Description "Strict Whitelist for SMB." | Out-Null
}

if ($choice -eq "1") {
    Write-Host "`nSwitching to SECURE Mode..." -ForegroundColor Yellow
    
    # A. Disable the leaks found in the scan
    if ($ActiveLeaks) {
        foreach ($rule in $ActiveLeaks) {
            # Don't disable our own whitelist rule if it appeared in the scan!
            if ($rule.DisplayName -ne $WhitelistRuleName) {
                Set-NetFirewallRule -DisplayName $rule.DisplayName -Enabled False
                Write-Host "Disabled Rule: $($rule.DisplayName)" -ForegroundColor Gray
            }
        }
    }

    # B. Enable our strict Whitelist Rule & Force IP Update
    Set-NetFirewallRule -DisplayName $WhitelistRuleName `
                        -Enabled True `
                        -Profile Any `
                        -RemoteAddress $TrustedIPs
                        
    Write-Host "Enabled: $WhitelistRuleName (Applied to ALL profiles)" -ForegroundColor Green
    Write-Host "Access restricted to trusted IPs only." -ForegroundColor Green
}

elseif ($choice -eq "2") {
    Write-Host "`nSwitching to STANDARD Mode..." -ForegroundColor Yellow

    # A. Re-enable standard Windows File Sharing group
    # This fixes the issue where we couldn't find them if they were already off.
    Enable-NetFirewallRule -DisplayGroup "File and Printer Sharing"
    Write-Host "Restored: Standard Windows File & Printer Sharing rules" -ForegroundColor Gray

    # B. Disable our strict Whitelist Rule (to avoid confusion)
    Set-NetFirewallRule -DisplayName $WhitelistRuleName -Enabled False
    Write-Host "Disabled: $WhitelistRuleName" -ForegroundColor Cyan
    Write-Host "Standard file sharing is now active." -ForegroundColor Green
} 
else {
    Write-Host "Invalid selection. No changes made." -ForegroundColor Red
}

Write-Host "`nOperation Complete." -ForegroundColor White
Pause
