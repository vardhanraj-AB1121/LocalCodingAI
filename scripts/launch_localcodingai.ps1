# Windows launcher for the LOCAL installation only.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root 'backend\.venv\Scripts\python.exe'
$Backend = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'
$Logs = Join-Path $Root 'data\launcher'
New-Item -ItemType Directory -Path $Logs -Force | Out-Null
if (-not (Test-Path $Python) -or -not (Test-Path (Join-Path $Frontend 'package.json'))) {
    Write-Host 'ERROR: Missing Python venv or frontend. Check D:\LocalCodingAI.'
    exit 1
}
function Ready([int]$Port) {
    try {
        $connection = New-Object System.Net.Sockets.TcpClient
        $connection.Connect('127.0.0.1', $Port)
        $connection.Close()
        return $true
    } catch { return $false }
}
Write-Host 'Starting LocalCodingAI (local-only)...'
if (-not (Ready 11434)) {
    $OllamaCmd = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($OllamaCmd) {
        Start-Process -FilePath $OllamaCmd.Source -ArgumentList @('serve') -WindowStyle Hidden `
          -RedirectStandardOutput (Join-Path $Logs 'ollama.out.log') `
          -RedirectStandardError (Join-Path $Logs 'ollama.err.log') | Out-Null
    } else { Write-Host 'WARNING: Ollama executable not found. Launch Ollama manually.' }
}
try {
    & docker info --format '{{.OSType}}' 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { Write-Host 'WARNING: Start Docker Desktop in Linux mode for testing.' }
} catch { Write-Host 'WARNING: Docker CLI unavailable. Code generation can run, but tests will not.' }
if (-not (Ready 8000)) {
    Start-Process -FilePath $Python -ArgumentList @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000') `
      -WorkingDirectory $Backend -WindowStyle Hidden -RedirectStandardOutput (Join-Path $Logs 'backend.out.log') `
      -RedirectStandardError (Join-Path $Logs 'backend.err.log') | Out-Null
}
if (-not (Ready 3000)) {
    $Npm = (Get-Command npm.cmd -ErrorAction Stop).Source
    $Cmd = Join-Path $env:SystemRoot 'System32\cmd.exe'
    Start-Process -FilePath $Cmd -ArgumentList @('/d','/c', ('"' + $Npm + '" run dev -- --hostname 127.0.0.1')) `
      -WorkingDirectory $Frontend -WindowStyle Hidden -RedirectStandardOutput (Join-Path $Logs 'frontend.out.log') `
      -RedirectStandardError (Join-Path $Logs 'frontend.err.log') | Out-Null
}
for ($i = 0; $i -lt 50; $i++) {
    if ((Ready 3000) -and (Ready 8000)) { break }
    Start-Sleep -Milliseconds 500
}
if ((Ready 3000) -and (Ready 8000)) {
    Start-Process 'http://127.0.0.1:3000/'
    Write-Host 'LocalCodingAI opened in one browser window.'
    Write-Host "Service logs: $Logs"
} else {
    Write-Host 'Startup did not finish. Inspect backend.err.log and frontend.err.log.'
    exit 1
}
