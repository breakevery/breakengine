# Dot-source in PowerShell to prefer an optional project-local toolchain for this session.
$beRoot = Split-Path -Parent $PSScriptRoot
if (Test-Path -LiteralPath "$beRoot\.local\rustup") {
    $env:RUSTUP_HOME = "$beRoot\.local\rustup"
    $env:CARGO_HOME = "$beRoot\.local\cargo"
    $env:Path = "$env:CARGO_HOME\bin;$env:Path"
}
if (Test-Path -LiteralPath "$beRoot\.local\gh\bin\gh.exe") {
    $env:Path = "$beRoot\.local\gh\bin;$env:Path"
}
$env:PYTHONUTF8 = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:CARGO_BUILD_JOBS = "2"
