param([ValidateRange(1, 65535)][int]$Port = 8765, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Python environment missing. Follow README.md setup instructions.' }
if (-not (Test-Path -LiteralPath 'frontend\dist\index.html')) { throw 'Frontend build missing. Run npm.cmd --prefix frontend run build.' }
$serveArgs = @('serve', '--port', $Port)
if ($NoBrowser) { $serveArgs += '--no-browser' }
& $pythonPath -m streamscout @serveArgs
exit $LASTEXITCODE
