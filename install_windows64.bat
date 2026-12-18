@echo off
setlocal
cd /d "%~dp0"
set "NOVELOS_SETUP=%~dp0"
echo NovelOS - Windows x64 setup
echo Preparing private Python runtime from www.python.org ...
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $root=$env:NOVELOS_SETUP; $stage=Join-Path $env:TEMP ('novelos-'+[guid]::NewGuid()); New-Item -ItemType Directory -Path $stage | Out-Null; $zip=Join-Path $stage 'python.zip'; $bin=Join-Path $stage 'runtime'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip' -OutFile $zip; if((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne '76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0'){throw 'Invalid Python download'}; Expand-Archive -LiteralPath $zip -DestinationPath $bin; $python=Join-Path $bin 'python.exe'; & $python (Join-Path $root 'windows_setup.py') $bin; if($LASTEXITCODE -ne 0){throw 'Setup stopped'}; Remove-Item -LiteralPath $stage -Recurse -Force"
if errorlevel 1 echo Setup did not complete. Check the message above.
pause
