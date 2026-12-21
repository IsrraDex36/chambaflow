# 1. Activar venv
# 2. Abrir Brave en modo depuración (puerto 9222)
# 3. Esperar a que esté listo
# 4. Ejecutar el bot de Computrabajo (conectado a ese navegador)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$venvActivate = ".\venv\Scripts\Activate.ps1"
if (Test-Path $venvActivate) {
    Write-Host "Activando venv..."
    & $venvActivate
} else {
    Write-Host "⚠ No se encontró '$venvActivate' — crea el venv primero (ver docs/EJECUCION.md)." -ForegroundColor Yellow
}

Write-Host "Abriendo Brave con depuración remota (puerto 9222)..."
$braveProfileComputrabajo = Join-Path (Get-Location) "session_data_brave_computrabajo"
Start-Process -FilePath "C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe" -ArgumentList '--remote-debugging-port=9222',"--user-data-dir=$braveProfileComputrabajo"

Write-Host "Esperando 6 segundos a que Brave inicie..."
Start-Sleep -Seconds 6

Write-Host "Ejecutando bot de Computrabajo..."
chambaflow run --config config.yaml --sitio computrabajo
