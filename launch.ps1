param(
    [Parameter(Position=0)]
    [string]$Document
)

$ErrorActionPreference = 'Stop'
$Project = $PSScriptRoot
$EnvPath = Join-Path $Project '.venv'
$Python = Join-Path $EnvPath 'Scripts/python.exe'
$Requirements = Join-Path $Project 'requirements-editor.txt'
$BaseRequirements = Join-Path $Project 'requirements.txt'
$Stamp = Join-Path $EnvPath '.sto-requirements'

if ($Document) {
    $Document = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Document)
}

if (!(Test-Path -LiteralPath $Python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $Bootstrap = 'py'
        $PythonArgs = @('-3')
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $Bootstrap = 'python'
        $PythonArgs = @()
    } else {
        throw 'Install Python 3.11 or newer and run this script again.'
    }
    & $Bootstrap @PythonArgs -c 'import sys; sys.exit(sys.version_info < (3, 11))'
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 or newer is required.' }
    & $Bootstrap @PythonArgs -m venv $EnvPath
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python environment.' }
}

if (!(Test-Path -LiteralPath $Stamp) -or
    ((Get-FileHash -LiteralPath $Stamp).Hash -ne (Get-FileHash -LiteralPath $Requirements).Hash) -or
    ((Get-Item -LiteralPath $BaseRequirements).LastWriteTimeUtc -gt (Get-Item -LiteralPath $Stamp).LastWriteTimeUtc)) {
    & $Python -m pip install -r $Requirements
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the editor dependencies.' }
    Copy-Item -LiteralPath $Requirements -Destination $Stamp
    (Get-Item -LiteralPath $Stamp -Force).LastWriteTimeUtc = [DateTime]::UtcNow
}

$Pango = 'C:\msys64\ucrt64\bin'
if (!$env:WEASYPRINT_DLL_DIRECTORIES -and (Test-Path -LiteralPath $Pango)) {
    $env:WEASYPRINT_DLL_DIRECTORIES = $Pango
}
& $Python -c 'import weasyprint'
if ($LASTEXITCODE -ne 0) { throw 'See README.md for system dependencies.' }

$Editor = Join-Path $Project 'src/editor.py'
Push-Location -LiteralPath $Project
try {
    if ($Document) { & $Python $Editor $Document } else { & $Python $Editor }
    $Result = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $Result
