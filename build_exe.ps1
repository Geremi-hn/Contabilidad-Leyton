$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "No se encontró .venv. Ejecuta primero .\run.ps1 o crea .venv e instala requirements.txt."
}

# Los ejecutables nativos escriben en stderr (avisos, progreso); con "Stop" PowerShell 5.1
# lo convierte en error fatal. Se usa "Continue" y se valida con $LASTEXITCODE.
$ErrorActionPreference = "Continue"

& $venvPython -c "import PyInstaller" *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[1/4] Instalando PyInstaller en .venv..."
    & $venvPython -m pip install "pyinstaller>=6.0,<7.0"
    if ($LASTEXITCODE -ne 0) { throw "No se pudo instalar PyInstaller." }
}

$icono = Join-Path $PSScriptRoot "assets\icono.ico"
if (-not (Test-Path $icono)) {
    Write-Host "[2/4] Generando iconos..."
    & $venvPython (Join-Path $PSScriptRoot "tools\generar_icono.py")
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $icono)) { throw "No se pudo generar el icono." }
}

if (Get-Process -Name "ContabilidadPCGE" -ErrorAction SilentlyContinue) {
    throw "ContabilidadPCGE.exe está abierto. Ciérralo antes de compilar (evita corromper la base de datos)."
}

# Respaldo de datos del usuario (PyInstaller --clean sobrescribe dist\ContabilidadPCGE)
$datosDist = Join-Path $PSScriptRoot "dist\ContabilidadPCGE\datos_contabilidad"
$respaldo = Join-Path ([System.IO.Path]::GetTempPath()) ("datos_contabilidad_bak_" + [guid]::NewGuid().ToString("N"))
$hayRespaldo = $false
if (Test-Path $datosDist) {
    Write-Host "[3/4] Respaldando datos existentes en $respaldo ..."
    Copy-Item -Path $datosDist -Destination $respaldo -Recurse -Force -ErrorAction Stop
    $hayRespaldo = $true
}

try {
    Write-Host "[4/4] Compilando ejecutable ContabilidadPCGE.exe..."
    & $venvPython -m PyInstaller --noconfirm --clean (Join-Path $PSScriptRoot "contabilidad.spec")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller finalizó con código $LASTEXITCODE." }
}
finally {
    if ($hayRespaldo) {
        $destino = Join-Path $PSScriptRoot "dist\ContabilidadPCGE\datos_contabilidad"
        New-Item -ItemType Directory -Force -Path $destino | Out-Null
        Copy-Item -Path (Join-Path $respaldo "*") -Destination $destino -Recurse -Force
        Remove-Item -Path $respaldo -Recurse -Force -ErrorAction SilentlyContinue
        Write-Host "Datos de usuario restaurados en $destino"
    }
}

$exePath = Join-Path $PSScriptRoot "dist\ContabilidadPCGE\ContabilidadPCGE.exe"
Write-Host "Listo. Ejecutable generado en: $exePath"
