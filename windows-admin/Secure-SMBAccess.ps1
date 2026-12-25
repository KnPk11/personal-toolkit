<#
.SYNOPSIS
    Audit Windows Firewall Port 445 (SMB) exposure and enforce a config-driven IP allowlist.

.DESCRIPTION
    Evolution of IRONCLAD SMB Security Manager (v2.1):
      - Loads trusted LAN/VPN IP addresses and human-readable labels from an external
        JSON config file (default: trusted-ips.json beside this script) so private
        network topology never lives inside the script itself.
      - Validates all IP/CIDR entries before touching firewall rules to prevent lockouts.
      - Supports non-interactive CLI modes (-Mode Status | Secure | Standard),
        -WhatIf dry runs, and an interactive menu fallback when run without arguments.
      - In Secure mode, creates a master allowlist rule AND hijacks/disables existing
        built-in inbound Port 445 rules so Windows cannot silently widen access.

.PARAMETER Mode
    Status   - Read-only diagnostic scan of active inbound TCP 445 exposure.
    Secure   - Restrict all inbound SMB rules to trusted IPs from ConfigPath.
    Standard - Restore built-in "File and Printer Sharing" Port 445 rules to LocalSubnet.

.PARAMETER ConfigPath
    Path to the JSON configuration file. Defaults to "trusted-ips.json" in the
    same directory as this script.

.EXAMPLE
    .\Secure-SMBAccess.ps1 -Mode Status

.EXAMPLE
    .\Secure-SMBAccess.ps1 -Mode Secure -WhatIf

.EXAMPLE
    .\Secure-SMBAccess.ps1 -Mode Secure -ConfigPath "C:\Tools\private\trusted-ips.json"
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [ValidateSet('Status', 'Secure', 'Standard')]
    [string]$Mode,

    [string]$ConfigPath
)

if ([string]::IsNullOrWhiteSpace($ConfigPath)) {
    $scriptDir = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
    $ConfigPath = Join-Path $scriptDir "trusted-ips.json"
}

$DefaultRuleName = "Secure LAN - SMB Access"

# --- Helpers -----------------------------------------------------------------

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Test-ValidIpOrCidr([string]$Value) {
    if ([string]::IsNullOrWhiteSpace($Value)) { return $false }
    $parts = $Value.Split('/')
    if ($parts.Count -gt 2) { return $false }

    $ipObj = $null
    if (-not [System.Net.IPAddress]::TryParse($parts[0], [ref]$ipObj)) {
        return $false
    }

    if ($parts.Count -eq 2) {
        $prefix = 0
        if (-not [int]::TryParse($parts[1], [ref]$prefix)) { return $false }
        $maxBits = if ($ipObj.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork) { 32 } else { 128 }
        if ($prefix -lt 0 -or $prefix -gt $maxBits) { return $false }
    }
    return $true
}

function Import-TrustedIpConfig([string]$Path, [bool]$Required = $true) {
    $result = [pscustomobject]@{
        Loaded    = $false
        RuleName  = $DefaultRuleName
        IPs       = @()
        LabelMap  = @{}
    }

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        if ($Required) {
            throw "Config file not found: '$Path'. Copy 'trusted-ips.example.json' to 'trusted-ips.json' and add your trusted IPs first."
        }
        return $result
    }

    try {
        $raw = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        throw "Failed to parse JSON config '$Path': $($_.Exception.Message)"
    }

    if ($raw.whitelistRuleName -and -not [string]::IsNullOrWhiteSpace([string]$raw.whitelistRuleName)) {
        $result.RuleName = [string]$raw.whitelistRuleName
    }

    $ips = New-Object System.Collections.Generic.List[string]
    $seen = @{}

    foreach ($entry in @($raw.trustedIPs)) {
        $ip = $null
        $label = $null

        if ($entry -is [string]) {
            $ip = $entry.Trim()
        } elseif ($null -ne $entry -and $entry.PSObject.Properties['ip']) {
            $ip = ([string]$entry.ip).Trim()
            if ($entry.PSObject.Properties['label'] -and $entry.label) {
                $label = ([string]$entry.label).Trim()
            }
        }

        if (-not (Test-ValidIpOrCidr $ip)) {
            throw "Invalid IP or CIDR entry in '$Path': '$ip'"
        }

        if (-not $seen.ContainsKey($ip)) {
            $seen[$ip] = $true
            $ips.Add($ip)
        }
        if ($label) {
            $result.LabelMap[$ip] = $label
        }
    }

    if ($Required -and $ips.Count -eq 0) {
        throw "Config '$Path' contains no trustedIPs entries. Aborting to prevent SMB lockout."
    }

    $result.IPs = @($ips)
    $result.Loaded = $true
    return $result
}

function Get-InboundSmbRules([switch]$EnabledOnly) {
    $params = @{
        Direction   = "Inbound"
        ErrorAction = "SilentlyContinue"
    }
    if ($EnabledOnly) {
        $params.Action  = "Allow"
        $params.Enabled = "True"
    }

    return @(Get-NetFirewallRule @params | Where-Object {
        $portFilter = $_ | Get-NetFirewallPortFilter
        @($portFilter.LocalPort) -contains "445"
    })
}

function Format-AddressList([string[]]$Addresses, [hashtable]$LabelMap) {
    if (-not $Addresses -or $Addresses.Count -eq 0 -or ($Addresses -contains "Any")) {
        return "ANYONE (Critical)"
    }

    $formatted = foreach ($addr in $Addresses) {
        if ($addr -eq "LocalSubnet") {
            "ENTIRE LAN (Dangerous)"
        } elseif ($LabelMap -and $LabelMap.ContainsKey($addr)) {
            "$addr ($($LabelMap[$addr]))"
        } else {
            $addr
        }
    }
    return ($formatted -join ", ")
}

function Show-SmbStatus([hashtable]$LabelMap) {
    $activeRules = Get-InboundSmbRules -EnabledOnly
    if ($activeRules.Count -gt 0) {
        Write-Host "`nCurrent SMB Exposure (Enabled Inbound Port 445 Rules):" -ForegroundColor Yellow
        foreach ($rule in $activeRules) {
            $addrFilter = $rule | Get-NetFirewallAddressFilter
            $summary = Format-AddressList @($addrFilter.RemoteAddress) $LabelMap
            Write-Host " - [$($rule.DisplayName)] allows: $summary"
        }
    } else {
        Write-Host "`nNo active inbound SMB (Port 445) allow rules found." -ForegroundColor Green
    }
}

# --- Main Execution ----------------------------------------------------------

$interactive = [string]::IsNullOrEmpty($Mode)

if ($interactive) {
    Clear-Host
}
Write-Host "--- IRONCLAD SMB Security Manager v2.1 ---" -ForegroundColor Cyan

# Best-effort config load for labelling IPs during the initial diagnostic scan
$config = $null
try {
    $config = Import-TrustedIpConfig -Path $ConfigPath -Required:$false
} catch {
    Write-Warning $_.Exception.Message
    $config = [pscustomobject]@{ Loaded = $false; RuleName = $DefaultRuleName; IPs = @(); LabelMap = @{} }
}

Show-SmbStatus -LabelMap $config.LabelMap

if ($interactive) {
    Write-Host "--------------------------------" -ForegroundColor Gray
    Write-Host "1. SECURE Mode   (Restrict ALL inbound SMB rules to Trusted IPs only)"
    Write-Host "2. STANDARD Mode (Reset Windows defaults - Allow Local LAN)"
    Write-Host "3. STATUS only   (Exit without changes)"
    $choice = (Read-Host "`nSelect an option (1, 2, or 3)").Trim()

    switch ($choice) {
        "1" { $Mode = "Secure" }
        "2" { $Mode = "Standard" }
        "3" { $Mode = "Status" }
        default {
            Write-Host "Invalid selection. No changes made." -ForegroundColor Red
            Pause
            exit 1
        }
    }
}

if ($Mode -eq "Status") {
    if ($interactive) { Pause }
    exit 0
}

if (-not (Test-IsAdministrator)) {
    Write-Error "Mode '$Mode' modifies Windows Firewall rules and requires an elevated PowerShell session (Run as Administrator)."
    if ($interactive) { Pause }
    exit 1
}

# --- SECURE MODE -------------------------------------------------------------
if ($Mode -eq "Secure") {
    try {
        $config = Import-TrustedIpConfig -Path $ConfigPath -Required:$true
    } catch {
        Write-Error $_.Exception.Message
        if ($interactive) { Pause }
        exit 1
    }

    $ruleName   = $config.RuleName
    $trustedIPs = $config.IPs

    Write-Host "`nLocking down SMB using $($trustedIPs.Count) trusted IP(s) from '$ConfigPath'..." -ForegroundColor Yellow

    if ($PSCmdlet.ShouldProcess($ruleName, "Create/replace master Port 445 allowlist rule")) {
        Remove-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue

        $newRuleParams = @{
            DisplayName   = $ruleName
            Direction     = "Inbound"
            Action        = "Allow"
            Protocol      = "TCP"
            LocalPort     = 445
            RemoteAddress = $trustedIPs
            Profile       = "Any"
            Description   = "Strict IP allowlist for SMB (managed by Secure-SMBAccess.ps1)."
        }
        New-NetFirewallRule @newRuleParams -ErrorAction Stop | Out-Null
        Write-Host "Created Master Allowlist Rule: $ruleName" -ForegroundColor Gray
    }

    # Hijack and disable all other inbound Port 445 rules so Windows cannot silently widen access
    $allSmbRules = Get-InboundSmbRules
    foreach ($rule in $allSmbRules) {
        if ($rule.DisplayName -ne $ruleName) {
            if ($PSCmdlet.ShouldProcess($rule.DisplayName, "Restrict RemoteAddress to trusted IPs and disable rule")) {
                Set-NetFirewallRule -Name $rule.Name -RemoteAddress $trustedIPs -Enabled False -ErrorAction Stop
                Write-Host "Hijacked & Disabled: $($rule.DisplayName)" -ForegroundColor Gray
            }
        }
    }

    Write-Host "`nSECURE MODE ACTIVE." -ForegroundColor Green
    Write-Host "All inbound SMB rules are now restricted to Trusted IPs."
}

# --- STANDARD MODE -----------------------------------------------------------
elseif ($Mode -eq "Standard") {
    $ruleName = $config.RuleName
    Write-Host "`nRestoring Standard LAN Access..." -ForegroundColor Yellow

    if ($PSCmdlet.ShouldProcess($ruleName, "Disable custom SMB allowlist rule")) {
        Set-NetFirewallRule -DisplayName $ruleName -Enabled False -ErrorAction SilentlyContinue
    }

    $builtInRules = @(Get-NetFirewallRule -DisplayGroup "File and Printer Sharing" -Direction Inbound -ErrorAction SilentlyContinue | Where-Object {
        $portFilter = $_ | Get-NetFirewallPortFilter
        @($portFilter.LocalPort) -contains "445"
    })

    foreach ($rule in $builtInRules) {
        if ($PSCmdlet.ShouldProcess($rule.DisplayName, "Restore RemoteAddress to LocalSubnet and enable rule")) {
            Set-NetFirewallRule -Name $rule.Name -RemoteAddress "LocalSubnet" -Enabled True -ErrorAction Stop
            Write-Host "Restored Default: $($rule.DisplayName)" -ForegroundColor Gray
        }
    }

    Write-Host "`nSTANDARD MODE ACTIVE." -ForegroundColor Cyan
    Write-Host "SMB is open to the Local LAN (LocalSubnet)."
}

Write-Host "`nDone." -ForegroundColor White
if ($interactive) { Pause }
