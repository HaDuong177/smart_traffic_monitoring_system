param(
    [switch]$Minimal,
    [switch]$SkipLfs
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $RepoRoot

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code ${LASTEXITCODE}: $FilePath $($Arguments -join ' ')"
    }
}

if (-not $SkipLfs) {
    Invoke-Checked "git" @("lfs", "install", "--local")
    Invoke-Checked "git" @("lfs", "pull")
}

$Venv = if ($Minimal) { ".venv-minimal" } else { ".venv" }
if (-not (Test-Path -LiteralPath $Venv)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        Invoke-Checked "py" @("-3.11", "-m", "venv", $Venv)
    } else {
        Invoke-Checked "python" @("-m", "venv", $Venv)
    }
}

$Python = Join-Path $RepoRoot "$Venv\Scripts\python.exe"
Invoke-Checked $Python @("-m", "pip", "install", "--upgrade", "pip")
if (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
    throw "This project requires an NVIDIA GPU and driver (nvidia-smi was not found)."
}
Invoke-Checked $Python @("-m", "pip", "install", "-r", "requirements.txt")
if ($Minimal) {
    Invoke-Checked $Python @("-m", "pip", "install", "-e", "pipeline_minimal")
    Invoke-Checked $Python @("scripts\preflight.py", "--minimal")
} else {
    Invoke-Checked $Python @("-m", "pip", "install", "-e", "pipeline")
    Invoke-Checked $Python @("scripts\preflight.py")
}

Write-Host "Setup completed: $Venv (PyTorch 2.6.0, CUDA 12.4)"

