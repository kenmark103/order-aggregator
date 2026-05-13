param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
)

$ErrorActionPreference = "Stop"

$runtimeDir = Join-Path $ProjectRoot ".python"
$pythonExe = Join-Path $runtimeDir "tools\python.exe"

if (Test-Path $pythonExe) {
    & $pythonExe --version
    exit 0
}

$version = "3.12.10"
$pkg = Join-Path $env:TEMP "python-$version.nupkg"
$zip = Join-Path $env:TEMP "python-$version.zip"
$extract = Join-Path $env:TEMP "python-$version-nuget"

if (Test-Path $extract) {
    Remove-Item -LiteralPath $extract -Recurse -Force
}

if (-not (Test-Path $pkg)) {
    Invoke-WebRequest -Uri "https://www.nuget.org/api/v2/package/python/$version" -OutFile $pkg
}

Copy-Item -LiteralPath $pkg -Destination $zip -Force
New-Item -ItemType Directory -Force -Path $extract | Out-Null
Expand-Archive -LiteralPath $zip -DestinationPath $extract -Force

if (Test-Path $runtimeDir) {
    Remove-Item -LiteralPath $runtimeDir -Recurse -Force
}

Move-Item -LiteralPath $extract -Destination $runtimeDir
& $pythonExe --version
