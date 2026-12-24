# Builds the Android app and leaves it in dist/Descargador.apk
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $env:JAVA_HOME) { $env:JAVA_HOME = 'C:\Program Files\Android\Android Studio\jbr' }
$properties = Join-Path $PSScriptRoot 'local.properties'
if (-not (Test-Path $properties)) {
    $sdk = "$env:LOCALAPPDATA\Android\Sdk" -replace '\\', '/' -replace ':', '\:'
    Set-Content -Path $properties -Value "sdk.dir=$sdk"
}
Push-Location $PSScriptRoot
try {
    & .\gradlew.bat :app:assembleRelease --console=plain
    if ($LASTEXITCODE -ne 0) { throw 'The Android build failed.' }
} finally {
    Pop-Location
}
New-Item -ItemType Directory -Force (Join-Path $root 'dist') | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'app\build\outputs\apk\release\app-release.apk') (Join-Path $root 'dist\Descargador.apk') -Force
Write-Host 'dist\Descargador.apk'
