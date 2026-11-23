$ErrorActionPreference = 'Stop'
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
$python = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "Bundled Python runtime not found: $python"
}
$env:PYTHONUTF8 = '1'
& $python -c 'from label_studio.server import main; main()' start --no-browser --port 8080 --internal-host 127.0.0.1
