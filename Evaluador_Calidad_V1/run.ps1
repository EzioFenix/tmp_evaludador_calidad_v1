# Arranca el evaluador en http://127.0.0.1:8001 (Ctrl+C para detenerlo).
$backend = Join-Path $PSScriptRoot 'backend'
$venvPython = Join-Path (Split-Path $PSScriptRoot -Parent) '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
    Write-Host 'Primero ejecuta .\setup.ps1' -ForegroundColor Red
    exit 1
}

$puerto = '8001'
$archivoEnv = Join-Path $PSScriptRoot '.env'
if (Test-Path $archivoEnv) {
    $linea = Select-String -Path $archivoEnv -Pattern '^\s*CALIDAD_PUERTO\s*=\s*(\d+)' | Select-Object -Last 1
    if ($linea) { $puerto = $linea.Matches[0].Groups[1].Value }
}
if ($env:CALIDAD_PUERTO) { $puerto = $env:CALIDAD_PUERTO }
$navegador = Start-Job -ArgumentList "http://127.0.0.1:$puerto" -ScriptBlock {
    param($url)
    Start-Sleep -Seconds 6
    Start-Process $url
}

Push-Location $backend
try {
    & $venvPython run.py
}
finally {
    Pop-Location
    Remove-Job $navegador -Force
}
