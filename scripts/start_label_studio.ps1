param(
    [string]$PythonPath = $env:DATELOOP_PYTHON
)

$ErrorActionPreference = 'Stop'

function Resolve-PythonInterpreter {
    param(
        [string]$RequestedPath,
        [string]$BundledPath = (Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe')
    )

    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($RequestedPath)) {
        if (Test-Path -LiteralPath $RequestedPath -PathType Leaf) {
            $candidates += (Resolve-Path -LiteralPath $RequestedPath).ProviderPath
        } else {
            $command = Get-Command -Name $RequestedPath -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($command) { $candidates += $command.Source }
        }
        if (-not $candidates) { throw "Requested Python interpreter not found: $RequestedPath" }
    } else {
        if (Test-Path -LiteralPath $BundledPath -PathType Leaf) { $candidates += $BundledPath }
        foreach ($name in @('python', 'python3', 'py')) {
            foreach ($command in @(Get-Command -Name $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
                # Windows Store aliases can open a UI instead of running Python.
                if ($command.Source -notmatch '\\Microsoft\\WindowsApps\\python(?:3)?\.exe$') {
                    $candidates += $command.Source
                }
            }
        }
    }

    foreach ($candidate in @($candidates | Select-Object -Unique)) {
        try {
            $null = & $candidate -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 and sys.version_info >= (3, 9) else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { return $candidate }
        } catch {
            # Try another installed interpreter only when none was explicitly requested.
        }
    }
    if (-not [string]::IsNullOrWhiteSpace($RequestedPath)) {
        throw "Requested interpreter cannot run Python 3.9 or newer: $RequestedPath"
    }
    throw 'No usable Python 3.9+ found. Pass -PythonPath or set DATELOOP_PYTHON to an installed interpreter.'
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$studioRoot = Join-Path $projectRoot 'data\label_studio'
$env:PYTHONPATH = Join-Path $studioRoot 'python_packages'
$env:LABEL_STUDIO_BASE_DATA_DIR = Join-Path $studioRoot 'runtime'
$env:LABEL_STUDIO_LOCAL_FILES_SERVING_ENABLED = 'true'
$env:LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT = $studioRoot
$env:LATEST_VERSION_CHECK = 'false'
$env:COLLECT_ANALYTICS = 'false'
$env:SENTRY_DSN = ''
$env:FRONTEND_SENTRY_DSN = ''
# Django's Windows color detection may try to read a protected registry key.
# Mark the process as a non-color terminal so startup stays local and headless.
if (-not $env:TERM_PROGRAM) { $env:TERM_PROGRAM = 'vscode' }
$python = Resolve-PythonInterpreter -RequestedPath $PythonPath
$env:PYTHONUTF8 = '1'
& $python -c 'from label_studio.server import main; main()' start --no-browser --port 8080 --internal-host 127.0.0.1
