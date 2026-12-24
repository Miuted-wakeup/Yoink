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

    # The licences ask to travel with the program.
    $Folder = Join-Path $ProjectDir "dist\Yoink"
    Copy-Item LICENSE (Join-Path $Folder "LICENSE.txt")
    New-Item -ItemType Directory -Force (Join-Path $Folder "licenses") | Out-Null
    Copy-Item licenses\GPL-2.0.txt (Join-Path $Folder "licenses")

    Write-Host "`n=== Compilación completada ==="
    Get-ChildItem -LiteralPath $Folder | Select-Object Name, Length, LastWriteTime
}
finally {
    Pop-Location
}
