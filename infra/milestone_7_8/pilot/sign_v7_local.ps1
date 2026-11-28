# Local detached signing and review sealing. Invoke from the repository root.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
$python = Join-Path $root '.venv/Scripts/python.exe'
$work = Join-Path $root '.runtime/milestone_7_8/s7g'
$trusted = Join-Path $root '.runtime/milestone_7_8/full-closure-prerequisites/signing'
$cosign = Join-Path $trusted 'cosign-windows-amd64.exe'
$public = Join-Path $work 'opencanvas-m78-release.pub'
$key = Join-Path $trusted 'opencanvas-m78-release.key'
$config = Join-Path $work 'offline-signing-config.json'
Push-Location -LiteralPath $root
try {
    & $python -m infra.milestone_7_8.pilot.prepare_v7_release check-inputs
    if ($LASTEXITCODE -ne 0) { throw 'Frozen package or signing inputs differ' }
    $targetsPath = Join-Path $work 'signing-targets.json'
    if ((Get-FileHash -LiteralPath $targetsPath).Hash -ne '4302ab831a990f49014f614089ce634710acc785f3ccdccfc8370004c665a8f8') {
        throw 'Signing target list differs'
    }
    $targets = Get-Content -LiteralPath $targetsPath -Raw | ConvertFrom-Json
    $password = $null
    $buffer = [IntPtr]::Zero
    try {
        foreach ($target in $targets) {
            $subject = Join-Path $work $target.relative
            $bundle = Join-Path $work ($target.id + '.bundle.json')
            $pending = $bundle + '.pending'
            if ((Get-FileHash -LiteralPath $subject).Hash -ne $target.sha256) { throw 'Frozen signing subject differs' }
            if (!(Test-Path -LiteralPath $bundle)) {
                if (!(Test-Path -LiteralPath $pending)) {
                    if ($null -eq $password) {
                        $password = Read-Host 'Release signing passphrase (local input only)' -AsSecureString
                        $buffer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($password)
                    }
                    try {
                        $env:COSIGN_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($buffer)
                        & $cosign sign-blob --key $key --signing-config $config --bundle $pending $subject
                        if ($LASTEXITCODE -ne 0) { throw ('Signing failed for ' + $target.id) }
                    } finally {
                        Remove-Item -LiteralPath Env:COSIGN_PASSWORD -ErrorAction SilentlyContinue
                    }
                }
                & $cosign verify-blob --key $public --bundle $pending --insecure-ignore-tlog $subject
                if ($LASTEXITCODE -ne 0) { throw ('Pending bundle requires reconciliation for ' + $target.id) }
                Move-Item -LiteralPath $pending -Destination $bundle
            } else {
                & $cosign verify-blob --key $public --bundle $bundle --insecure-ignore-tlog $subject
                if ($LASTEXITCODE -ne 0) { throw ('Existing bundle differs for ' + $target.id) }
            }
        }
    } finally {
        if ($buffer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($buffer) }
        if ($null -ne $password) { $password.Dispose() }
    }
    & $python -m infra.milestone_7_8.pilot.prepare_v7_release seal
    if ($LASTEXITCODE -ne 0) { throw 'Local package sealing failed' }
} finally {
    Pop-Location
}
