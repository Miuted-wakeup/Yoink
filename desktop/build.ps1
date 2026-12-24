# -GuiOnly rebuilds just the desktop executable.
param([switch]$GuiOnly)

$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $ProjectDir ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $PythonExe)) {
    Write-Error "No se encontró el entorno virtual en: $PythonExe"
}

Push-Location $ProjectDir
try {
    $CommonArgs = @(
        "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        # Folders of the assets and of the icon are relative to the one of the spec.
        "--specpath", "desktop",
        "--paths", ".",
        "--collect-all", "yt_dlp",
        "--collect-all", "yt_dlp_ejs",
        "--collect-all", "gallery_dl",
        "--collect-submodules", "gallery_dl",
        "--collect-data", "certifi",
        "--collect-submodules", "mutagen",
        "--exclude-module", "numpy",
        "--exclude-module", "onnxruntime",
        "--exclude-module", "ctranslate2",
        "--exclude-module", "faster_whisper",
        "--exclude-module", "sympy",
        "--exclude-module", "av",
        "--exclude-module", "huggingface_hub",
        "--exclude-module", "tokenizers",
        "--exclude-module", "torch",
        "--exclude-module", "rich",
        "--exclude-module", "typer",
        "--exclude-module", "scipy",
        "--exclude-module", "matplotlib"
    )

    Write-Host "=== Compilando YTDownloader.exe (GUI) ==="
    & $PythonExe @CommonArgs --windowed --icon "assets\app.ico" --add-data "assets;assets" --hidden-import PIL._tkinter_finder --name YTDownloader desktop\gui.py
    if ($LASTEXITCODE -ne 0) {
        throw "Falló la compilación de YTDownloader.exe"
    }

    if (-not $GuiOnly) {
        Write-Host "=== Compilando ytdl.exe (CLI) ==="
        & $PythonExe @CommonArgs --console --name ytdl desktop\cli.py
        if ($LASTEXITCODE -ne 0) {
            throw "Falló la compilación de ytdl.exe"
        }
    }

    Write-Host "`n=== Compilación completada ==="
    Get-ChildItem -LiteralPath (Join-Path $ProjectDir "dist") | Select-Object Name, Length, LastWriteTime
}
finally {
    Pop-Location
}
