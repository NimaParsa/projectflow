# Starts ProjectFlow on this Windows server without Docker: MariaDB, Django (uvicorn) and nginx.
# App: http://localhost:8080   (stop with stop-projectflow.ps1)
$ErrorActionPreference = 'Stop'
$root    = 'C:\PMIS Project\run\projectflow\projectflow'
$backend = "$root\backend"
$maria   = 'C:\pf-tools\mariadb-x\mariadb-11.4.14-winx64'
$nginx   = 'C:\pf-tools\nginx-x\nginx-1.28.3'
$logs    = 'C:\pf-tools\logs'
New-Item -ItemType Directory -Force $logs | Out-Null

# 1) MariaDB
if (-not (Get-NetTCPConnection -LocalPort 3306 -State Listen -ErrorAction SilentlyContinue)) {
  Start-Process "$maria\bin\mariadbd.exe" -ArgumentList '--defaults-file=C:\pf-tools\mariadb-data\my.ini' -WindowStyle Hidden
  Start-Sleep 5
}

# 2) Django API (uvicorn) with the variables from .env.windows
if (-not (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)) {
  Get-Content "$root\.env.windows" | Where-Object { $_ -match '^[A-Z_]+=' } | ForEach-Object {
    $k, $v = $_ -split '=', 2; [Environment]::SetEnvironmentVariable($k, $v, 'Process')
  }
  Start-Process "$backend\.venv\Scripts\python.exe" -WorkingDirectory $backend -WindowStyle Hidden `
    -ArgumentList '-m','uvicorn','config.asgi:application','--host','127.0.0.1','--port','8000' `
    -RedirectStandardOutput "$logs\backend.out.log" -RedirectStandardError "$logs\backend.err.log"
}

# 3) nginx on port 8080 (frontend + proxy to the API)
if (-not (Get-Process nginx -ErrorAction SilentlyContinue)) {
  Start-Process "$nginx\nginx.exe" -WorkingDirectory $nginx -WindowStyle Hidden -ArgumentList '-c','C:\pf-tools\nginx-x\nginx-1.28.3\conf\projectflow.conf'
}
Start-Sleep 4
Get-NetTCPConnection -State Listen -LocalPort 3306,8000,8080 -ErrorAction SilentlyContinue | Select-Object LocalAddress, LocalPort
'ProjectFlow: http://localhost:8080'
