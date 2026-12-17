param(
    [string]$PythonExe = ".\.venv\Scripts\python.exe",
    [string]$ConfigFile = ".\build_release.toml",
    [string]$SpecFile = "",
    [string]$InstallerScript = "",
    [switch]$VerifyStartup,
    [switch]$NoClean
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectRoot

# 旧的 PowerShell 入口。
# 真正的构建逻辑在 build_release.py 和 build_release.toml。
if (-not (Test-Path -LiteralPath $PythonExe)) {
    $resolvedPython = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $resolvedPython) {
        throw "Python executable not found: $PythonExe"
    }
    $PythonExe = $resolvedPython.Source
}

$arguments = @(
    ".\build_release.py",
    "--config", $ConfigFile,
    "--python-exe", $PythonExe
)

if ($SpecFile) {
    $arguments += @("--spec-file", $SpecFile)
}

if ($InstallerScript) {
    $arguments += @("--installer-script", $InstallerScript)
}

if ($VerifyStartup) {
    $arguments += "--verify-startup"
}

if ($NoClean) {
    $arguments += "--no-clean"
}

& $PythonExe @arguments
if ($LASTEXITCODE -ne 0) {
    throw "Build failed"
}
