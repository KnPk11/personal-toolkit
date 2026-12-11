<#
.SYNOPSIS
    Audit Windows Firewall Port 445 (SMB) exposure and harden SMB rules to a trusted IP allowlist (v2.0).

.DESCRIPTION
    Scans active inbound Windows Firewall rules allowing TCP port 445, reports
    RemoteAddress exposure (flagging LocalSubnet or unrestricted rules), and
    provides an interactive toggle between:
      1. SECURE Mode   - Recreates a master allowlist rule for $TrustedIPs and
                         hijacks existing inbound Port 445 rules (restricting
                         their RemoteAddress to $TrustedIPs and disabling them)
                         so Windows cannot silently widen LAN access.
      2. STANDARD Mode - Disables the custom allowlist rule and restores built-in
                         "File and Printer Sharing" Port 445 rules to LocalSubnet.

.NOTES
    Run in an elevated PowerShell session (Run as Administrator):
        & ".\Secure-SMBAccess.ps1"
    Update $TrustedIPs below with your own LAN/VPN client IP addresses before running.
#>

# Run as Administrator
# Right-click PowerShell -> Run as Administrator -> & ".\Secure-SMBAccess.ps1"
# ---------------------------------------------------------------------------
# CONFIGURATION: Replace with your trusted LAN/VPN IPs or CIDR ranges
$TrustedIPs = @(
    "192.168.1.10",  # Primary Workstation
    "192.168.1.20",  # Laptop
    "192.168.1.30",  # Mobile Device
    "10.0.0.2",      # VPN Client 1
    "10.0.0.3"       # VPN Client 2
)

$WhitelistRuleName = "Secure LAN - SMB Access"
# ---------------------------------------------------------------------------

Clear-Host
Write-Host "--- IRONCLAD SMB Security Manager v2.0 ---" -ForegroundColor Cyan

# Function to find relevant rules to avoid code duplication
function Get-SMBRules {
    $rules = Get-NetFirewallRule -Direction Inbound -Action Allow -Enabled True -ErrorAction SilentlyContinue | 
             Where-Object { 
                $portParams = $_ | Get-NetFirewallPortFilter
                $portParams.LocalPort -eq 445 
             }
    return $rules
}

# 1. DIAGNOSTIC SCAN
$ActiveRules = Get-SMBRules
if ($ActiveRules) {
    Write-Host "`nCurrent SMB Exposure (Enabled Rules):" -ForegroundColor Yellow
    foreach ($rule in $ActiveRules) {
        $addrParams = $rule | Get-NetFirewallAddressFilter
        $ips = $addrParams.RemoteAddress
        
        if ($ips -eq "LocalSubnet") { $ips = "ENTIRE LAN (Dangerous)" }
        if (-not $ips) { $ips = "ANYONE (Critical)" }
        
        Write-Host " - [$($rule.DisplayName)] allows: $ips"
    }
} else {
    Write-Host "No active SMB rules found." -ForegroundColor Green
}

Write-Host "--------------------------------" -ForegroundColor Gray
Write-Host "1. SECURE Mode (Restrict ALL SMB rules to Trusted IPs only)"
Write-Host "2. STANDARD Mode (Reset Windows defaults - Allow Local LAN)"
$choice = Read-Host "`nSelect an option (1 or 2)"

# --- OPTION 1: SECURE MODE ---
if ($choice -eq "1") {
    Write-Host "`nLocking down SMB..." -ForegroundColor Yellow
    
    # 1. Clean up old rule
    Remove-NetFirewallRule -DisplayName $WhitelistRuleName -ErrorAction SilentlyContinue

    # 2. Create Master Whitelist Rule using Splatting (No backticks!)
    $NewRuleParams = @{
        DisplayName   = $WhitelistRuleName
        Direction     = "Inbound"
        Action        = "Allow"
        Protocol      = "TCP"
        LocalPort     = 445
        RemoteAddress = $TrustedIPs
        Profile       = "Any"
    }
    New-NetFirewallRule @NewRuleParams -ErrorAction SilentlyContinue | Out-Null
    
    Write-Host "Created Master Whitelist Rule." -ForegroundColor Gray

    # 3. HIJACK existing built-in rules
    $AllSMBRules = Get-NetFirewallRule -Direction Inbound | Where-Object { 
        ($_ | Get-NetFirewallPortFilter).LocalPort -eq 445 
    }

    foreach ($rule in $AllSMBRules) {
        if ($rule.DisplayName -ne $WhitelistRuleName) {
            # Modify rule to ONLY allow trusted IPs
            Set-NetFirewallRule -Name $rule.Name -RemoteAddress $TrustedIPs
            
            # Disable it as a secondary measure
            Set-NetFirewallRule -Name $rule.Name -Enabled False
            
            Write-Host "Hijacked & Secured: $($rule.DisplayName)" -ForegroundColor Gray
        }
    }
    
    Write-Host "`nSECURE MODE ACTIVE." -ForegroundColor Green
    Write-Host "ALL SMB rules are now restricted to Trusted IPs."
}

# --- OPTION 2: STANDARD MODE ---
elseif ($choice -eq "2") {
    Write-Host "`nRestoring Standard Access..." -ForegroundColor Yellow

    # 1. Disable Custom Rule
    Set-NetFirewallRule -DisplayName $WhitelistRuleName -Enabled False -ErrorAction SilentlyContinue

    # 2. Find and Fix Built-in Rules
    $BuiltInRules = Get-NetFirewallRule -DisplayGroup "File and Printer Sharing" -Direction Inbound | Where-Object { 
        ($_ | Get-NetFirewallPortFilter).LocalPort -eq 445 
    }
    
    foreach ($rule in $BuiltInRules) {
        # Restore to default LocalSubnet
        Set-NetFirewallRule -Name $rule.Name -RemoteAddress "LocalSubnet" -Enabled True
        Write-Host "Restored Default: $($rule.DisplayName)" -ForegroundColor Gray
    }

    Write-Host "`nSTANDARD MODE ACTIVE." -ForegroundColor Cyan
    Write-Host "SMB is open to the Local LAN."
}

Write-Host "`nDone." -ForegroundColor White
Pause
