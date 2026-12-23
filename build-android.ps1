# Builds the Android app and leaves it in dist/Descargador.apk
$ErrorActionPreference = 'Stop'
if (-not $env:JAVA_HOME) { $env:JAVA_HOME = 'C:\Program Files\Android\Android Studio\jbr' }
$properties = Join-Path $PSScriptRoot 'android\local.properties'
if (-not (Test-Path $properties)) {
    $sdk = "$env:LOCALAPPDATA\Android\Sdk" -replace '\\', '/' -replace ':', '\:'
    Set-Content -Path $properties -Value "sdk.dir=$sdk"
}
Push-Location (Join-Path $PSScriptRoot 'android')
try {
    & .\gradlew.bat :app:assembleRelease --console=plain
    if ($LASTEXITCODE -ne 0) { throw 'The Android build failed.' }
} finally {
    Pop-Location
}
New-Item -ItemType Directory -Force (Join-Path $PSScriptRoot 'dist') | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'android\app\build\outputs\apk\release\app-release.apk') (Join-Path $PSScriptRoot 'dist\Descargador.apk') -Force
Write-Host 'dist\Descargador.apk'
