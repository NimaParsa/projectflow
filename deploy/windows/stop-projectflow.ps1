# Stops nginx, the Django API (uvicorn) and MariaDB started by start-projectflow.ps1
$nginx = 'C:\pf-tools\nginx-x\nginx-1.28.3'
if (Get-Process nginx -ErrorAction SilentlyContinue) { Start-Process "$nginx\nginx.exe" -WorkingDirectory $nginx -ArgumentList '-s','quit' -Wait -WindowStyle Hidden }
Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
$e  = Get-Content 'C:\PMIS Project\run\projectflow\projectflow\.env.windows'
$rp = ($e | Where-Object { $_ -like 'DB_ROOT_PASSWORD=*' }) -replace '^[^=]+=', ''
& 'C:\pf-tools\mariadb-x\mariadb-11.4.14-winx64\bin\mariadb-admin.exe' --user=root "--password=$rp" --host=127.0.0.1 shutdown
'ProjectFlow stopped.'
