$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$dir=Join-Path $PSScriptRoot '.local\qdrant'
if(!(Test-Path "$dir\qdrant.exe")){throw 'Install Qdrant in .local/qdrant first'}
if((Get-Content .env) -notcontains 'QDRANT_URL=http://127.0.0.1:6333'){throw 'Expected local Qdrant configuration'}
$env:QDRANT__SERVICE__HOST='127.0.0.1'
$env:QDRANT__TELEMETRY_DISABLED='true'
$env:QDRANT__SERVICE__API_KEY=((Get-Content .env | Where-Object {$_ -match '^QDRANT_API_KEY='}) -split '=',2)[1]
if(!$env:QDRANT__SERVICE__API_KEY){throw 'Set QDRANT_API_KEY'}
try {
 Start-Process -WindowStyle Hidden -FilePath "$dir\qdrant.exe" -WorkingDirectory $dir -RedirectStandardOutput "$dir\server.log" -RedirectStandardError "$dir\errors.log"
} finally { Remove-Item Env:QDRANT__SERVICE__API_KEY }
