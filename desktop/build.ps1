$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $ProjectDir ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $PythonExe)) {
    Write-Error "No se encontró el entorno virtual en: $PythonExe"
}

Push-Location $ProjectDir
try {
    & $PythonExe -m PyInstaller --noconfirm --clean desktop\build.spec
    if ($LASTEXITCODE -ne 0) {
        throw "Falló la compilación. Si el programa está abierto, ciérralo y vuelve a intentarlo."
    }

    $Folder = Join-Path $ProjectDir "dist\Yoink"
    Write-Host "`n=== Compilación completada ==="
    Get-ChildItem -LiteralPath $Folder | Select-Object Name, Length, LastWriteTime
}
finally {
    Pop-Location
}
