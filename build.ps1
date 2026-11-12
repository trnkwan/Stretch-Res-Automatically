param([switch]$RebuildMusic)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($RebuildMusic -or !(Test-Path -LiteralPath 'music-overlay/publish-vasr/MusicOverlay.exe')) {
        dotnet publish music-overlay/MusicOverlay.csproj -c Release -o music-overlay/publish-vasr --nologo
        if ($LASTEXITCODE -ne 0) { throw 'Music overlay build failed' }
    }
    python -m PyInstaller --noconfirm --distpath . --workpath .work VASR_Driver.spec
    if ($LASTEXITCODE -ne 0) { throw 'VASR package build failed' }
    Write-Output "Ready: $PSScriptRoot\VASR_Driver.exe"
} finally {
    Pop-Location
}
