# Run from Windows PowerShell. Child processes share this console and stop together.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$front = Join-Path $root 'frontend'
$back = Join-Path $root 'backend'
$python = Join-Path $back '.venv\Scripts\python.exe'
$vite = Join-Path $front 'node_modules\vite\bin\vite.js'
$envFile = Join-Path $root '.env'

if (-not (Test-Path -LiteralPath $envFile)) {
    Copy-Item -LiteralPath (Join-Path $root '.env.example') -Destination $envFile
}
foreach ($port in @(8000, 5173)) {
    if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
        throw "Port $port is already in use. Close the previous development session and retry."
    }
}
$node = (Get-Command node -ErrorAction Stop).Source
$uv = (Get-Command uv -ErrorAction Stop).Source
& $uv sync --project $back --python 3.11 --locked
if ($LASTEXITCODE) { throw 'Backend dependency setup failed.' }
Push-Location $front
try {
    # npm ci also restores the correct dependencies after a lockfile change.
    $lock = (Get-FileHash -LiteralPath 'package-lock.json').Hash
    $stamp = 'node_modules\.synapbox-lock'
    if (-not (Test-Path -LiteralPath $vite) -or -not (Test-Path $stamp) -or ((Get-Content $stamp -Raw).Trim() -ne $lock)) {
        & npm.cmd ci --prefer-offline --registry=https://registry.npmjs.org --no-audit --no-fund
        if ($LASTEXITCODE) { throw 'Frontend dependency setup failed.' }
        Set-Content -LiteralPath $stamp -Value $lock -Encoding ascii
    }
} finally { Pop-Location }

$children = @()
try {
    $children += Start-Process -FilePath $python -WorkingDirectory $root -NoNewWindow -PassThru -ArgumentList @(
        '-m', 'uvicorn', 'backend.app:app', '--host', '127.0.0.1', '--port', '8000')
    $children += Start-Process -FilePath $node -WorkingDirectory $front -NoNewWindow -PassThru -ArgumentList @(
        'node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5173', '--strictPort')
    Write-Host 'Console http://127.0.0.1:5173   API http://127.0.0.1:8000   Ctrl+C to stop.'
    while (-not ($children | Where-Object HasExited)) { Start-Sleep -Milliseconds 400 }
    foreach ($child in $children) {
        if ($child.HasExited -and $child.ExitCode -ne 0) { throw "Service exited with code $($child.ExitCode)." }
    }
} finally {
    foreach ($child in $children) {
        if (-not $child.HasExited) { Stop-Process -Id $child.Id -ErrorAction SilentlyContinue }
    }
}
