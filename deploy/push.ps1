<#
Push current code to the Ubuntu server and restart the service.
Usage:
  .\deploy\push.ps1 -Server <server-ip> -User <ssh-user>
  # 或先设置环境变量 CW_SERVER / CW_USER，再直接运行
Options:
  -Port 22
  -KeyFile <private key path>
#>
param(
    [string]$Server = $env:CW_SERVER,
    [string]$User = $env:CW_USER,
    [int]$Port = 22,
    [string]$KeyFile = ""
)

if (-not $Server -or -not $User) {
    throw "请指定 -Server / -User，或设置环境变量 CW_SERVER / CW_USER"
}

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

if (-not $KeyFile) {
    $candidates = @(
        (Join-Path (Split-Path -Parent $root) ".deploy-keys\campus_wall_deploy"),
        (Join-Path $env:USERPROFILE ".ssh\campus_wall_deploy")
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { $KeyFile = $c; break }
    }
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$workDir = Join-Path (Split-Path -Parent $root) ".deploy-keys"
if (-not (Test-Path $workDir)) { New-Item -ItemType Directory -Force -Path $workDir | Out-Null }
$pkg = Join-Path $workDir "campus-wall-$stamp.tar.gz"
$remotePkg = "/tmp/campus-wall-$stamp.tar.gz"
$knownHosts = Join-Path $workDir "known_hosts"

if ($KeyFile) {
    # Windows OpenSSH 拒绝权限过宽的私钥
    icacls $KeyFile /inheritance:r /grant:r "$($env:USERNAME):F" 2>$null | Out-Null
}

Write-Host "[1/3] Packing project ..."
Push-Location $root
try {
    tar -czf $pkg `
        --exclude=.venv --exclude=data `
        --exclude=.git --exclude=__pycache__ `
        --exclude=*.pyc --exclude=server.log .
} finally {
    Pop-Location
}

$scpArgs = @("-P", "$Port", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new", "-o", "UserKnownHostsFile=$knownHosts")
$sshArgs = @("-p", "$Port", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new", "-o", "UserKnownHostsFile=$knownHosts")
if ($KeyFile) {
    $scpArgs += @("-i", $KeyFile)
    $sshArgs += @("-i", $KeyFile)
}

Write-Host "[2/3] Uploading package ..."
scp @scpArgs $pkg "${User}@${Server}:$remotePkg"
if ($LASTEXITCODE -ne 0) { throw "Upload failed" }

Write-Host "[3/3] Updating on server ..."
ssh @sshArgs "${User}@${Server}" "sudo /opt/campus-wall/deploy/update.sh $remotePkg; rc=`$?; rm -f $remotePkg; exit `$rc"
if ($LASTEXITCODE -ne 0) { throw "Remote update failed" }

Remove-Item $pkg -Force -ErrorAction SilentlyContinue
Write-Host ""
Write-Host "Done: http://${Server}:3000/"
