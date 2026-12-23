# Modo dev en http://127.0.0.1:8002 (Ctrl+C para detenerlo). Antes: Evaluador_Calidad_V3\setup.ps1
$venvPython = Join-Path (Split-Path $PSScriptRoot -Parent) '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
    Write-Host 'Primero ejecuta ..\Evaluador_Calidad_V3\setup.ps1' -ForegroundColor Red
    exit 1
}

$puerto = if ($env:CALIDAD_DEV_PUERTO) { $env:CALIDAD_DEV_PUERTO } else { '8002' }
$navegador = Start-Job -ArgumentList "http://127.0.0.1:$puerto" -ScriptBlock {
    param($url)
    Start-Sleep -Seconds 6
    Start-Process $url
}

Push-Location $PSScriptRoot
try {
    & $venvPython run.py
}
finally {
    Pop-Location
    Remove-Job $navegador -Force
}
