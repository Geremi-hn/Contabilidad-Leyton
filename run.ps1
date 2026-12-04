$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Find-PythonBase {
    $candidates = Get-ChildItem -Path "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending
    foreach ($c in $candidates) {
        return $c.FullName
    }
    foreach ($cmd in @("py", "python3", "python")) {
        $found = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($found -and $found.Source -notlike "*WindowsApps*") {
            return $found.Source
        }
    }
    throw "No se encontró Python 3.11+ instalado. Instálalo desde https://www.python.org/downloads/"
}

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "[1/3] Creando entorno virtual .venv..."
    $basePython = Find-PythonBase
    if ((Split-Path $basePython -Leaf) -eq "py.exe") {
        & $basePython -3 -m venv (Join-Path $PSScriptRoot ".venv")
    } else {
        & $basePython -m venv (Join-Path $PSScriptRoot ".venv")
    }
}

& $venvPython -c "import streamlit, sklearn, openpyxl, pydantic, reportlab, webview" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[2/3] Instalando dependencias..."
    & $venvPython -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")
    & $venvPython -m pip install -e $PSScriptRoot --no-deps
}

Write-Host "[3/3] Iniciando Contabilidad PCGE (escritorio)..."
& $venvPython (Join-Path $PSScriptRoot "launcher_exe.py")
if ($LASTEXITCODE -ne 0) {
    Write-Host "La aplicacion finalizo con codigo $LASTEXITCODE" -ForegroundColor Red
    Read-Host "Presiona Enter para cerrar"
}
