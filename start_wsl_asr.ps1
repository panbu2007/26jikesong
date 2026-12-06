$ErrorActionPreference = 'Stop'
$port = if ($env:QWEN_ASR_PORT) { [int]$env:QWEN_ASR_PORT } else { 8001 }
if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
    throw "Port $port is already listening. Check the existing service before starting ASR."
}

$overrides = foreach ($name in 'QWEN_ASR_HOST','QWEN_ASR_PORT','QWEN_ASR_MODEL','QWEN_ASR_SOURCE','HF_ENDPOINT') {
    $value = [Environment]::GetEnvironmentVariable($name)
    if ($value) { "${name}=$value" }
}
$serviceDir = Join-Path $PSScriptRoot 'wsl_asr'
& wsl.exe -d Ubuntu-22.04 --cd $serviceDir -- env @overrides bash ./setup_wsl.sh --serve
exit $LASTEXITCODE
