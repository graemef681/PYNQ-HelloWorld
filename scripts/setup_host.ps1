param(
    [string]$PynqRemoteSource = $env:PYNQ_REMOTE_SOURCE
)

$ErrorActionPreference = "Stop"
if (-not $PynqRemoteSource) {
    throw "Set PYNQ_REMOTE_SOURCE or pass -PynqRemoteSource with the PYNQ.remote PYNQ checkout."
}
if (-not (Test-Path (Join-Path $PynqRemoteSource "setup.py"))) {
    throw "PYNQ.remote source not found at $PynqRemoteSource"
}

py -3 -m venv .venv
$env:PYNQ_REMOTE = "1"
& .\.venv\Scripts\python.exe -m pip install -e $PynqRemoteSource -r requirements.txt
& .\.venv\Scripts\python.exe -m ipykernel install `
    --prefix .venv --name pynq-helloworld --display-name "PYNQ-HelloWorld"
Remove-Item Env:PYNQ_REMOTE

Write-Host "Host environment ready. Run:"
Write-Host "  .\.venv\Scripts\Activate.ps1"
Write-Host "  jupyter lab"
