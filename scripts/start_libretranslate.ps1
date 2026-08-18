$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimeRoot = Join-Path $projectRoot "data\libretranslate"
$libreTranslateExecutable = Join-Path $projectRoot ".venv-libretranslate\Scripts\libretranslate.exe"

if (-not (Test-Path -LiteralPath $libreTranslateExecutable)) {
    throw "LibreTranslate 尚未安装。请先在项目根目录运行：.\.venv-libretranslate\Scripts\python.exe -m pip install libretranslate"
}

$env:XDG_DATA_HOME = Join-Path $runtimeRoot "data"
$env:XDG_CONFIG_HOME = Join-Path $runtimeRoot "config"
$env:XDG_CACHE_HOME = Join-Path $runtimeRoot "cache"

New-Item -ItemType Directory -Force -Path $env:XDG_DATA_HOME, $env:XDG_CONFIG_HOME, $env:XDG_CACHE_HOME | Out-Null

& $libreTranslateExecutable `
    --host 127.0.0.1 `
    --port 5000 `
    --load-only en,zh `
    --disable-files-translation `
    --disable-web-ui
