# Windows (PowerShell): crea el entorno e instala dependencias. Solo necesita Python 3.12 o superior.
$backend = Join-Path $PSScriptRoot 'backend'
$raiz = Split-Path $PSScriptRoot -Parent   # un solo .venv para todas las versiones
$venv = Join-Path $raiz '.venv'
$venvPython = Join-Path $venv 'Scripts\python.exe'
$prueba = 'import sys; sys.exit(sys.version_info < (3, 12))'

function Test-Python($exe, $opciones) {
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $false }
    & $exe @opciones -c $prueba 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}

function Invoke-Paso($exe, $argumentos) {
    & $exe @argumentos
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Fallo: $exe $argumentos" -ForegroundColor Red
        exit 1
    }
}

$python = $null
if (Test-Python 'py' @('-3.12')) { $python = 'py'; $opciones = @('-3.12') }
elseif (Test-Python 'py' @('-3.13')) { $python = 'py'; $opciones = @('-3.13') }
elseif (Test-Python 'python' @()) { $python = 'python'; $opciones = @() }

if (-not $python) {
    Write-Host 'Se necesita Python 3.12 o superior: https://www.python.org/downloads/' -ForegroundColor Red
    exit 1
}

Write-Host '[1/3] Creando entorno virtual...'
Invoke-Paso $python ($opciones + @('-m', 'venv', $venv))
Invoke-Paso $venvPython @('-m', 'pip', 'install', '-q', '--upgrade', 'pip')

Write-Host '[2/3] Instalando dependencias (un minuto aprox.)...'
Invoke-Paso $venvPython @('-m', 'pip', 'install', '--require-hashes', '-r', (Join-Path $raiz 'requirements.txt'))

Write-Host '[3/3] Comprobando la instalacion...'
Push-Location $backend
Invoke-Paso $venvPython @('descargar_modelos.py')
Invoke-Paso $venvPython @('-m', 'pytest', '-q')
Pop-Location
Write-Host 'Listo. Ejecuta .\run.ps1'
