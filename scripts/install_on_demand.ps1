$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$webRoot = Join-Path $projectRoot "web"
$managerPath = Join-Path $PSScriptRoot "runtime_manager.py"
$pythonwPath = Join-Path $projectRoot ".venv\Scripts\pythonw.exe"
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
$chromePath = Join-Path $env:LOCALAPPDATA "Google\Chrome\Application\chrome.exe"
$shortcutIconPath = Join-Path $webRoot "public\widget-icon.ico"
$backupRoot = Join-Path $projectRoot "data\shortcut-backup"
$backupManifest = Join-Path $backupRoot "manifest.json"

function Resolve-NodeExecutable {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\nodejs\node.exe"),
        "C:\Program Files\nodejs\node.exe"
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return $candidate
        }
    }
    throw "Node.js was not found in the supported user or system locations."
}

function Resolve-StablePythonExecutable {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
        "C:\Program Files\Python312\python.exe"
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            & $candidate -c "import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)"
            if ($LASTEXITCODE -eq 0) {
                return $candidate
            }
        }
    }
    throw "A stable Python 3.12 installation was not found."
}

function Invoke-NodeTool {
    param(
        [Parameter(Mandatory = $true)][string]$Node,
        [Parameter(Mandatory = $true)][string]$Script,
        [Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments
    )
    if (-not (Test-Path -LiteralPath $Script -PathType Leaf)) {
        throw "The frontend build tool is missing: $Script"
    }
    & $Node $Script @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "The frontend build command failed: $Script"
    }
}

function Backup-Shortcut {
    param(
        [Parameter(Mandatory = $true)][string]$Original,
        [Parameter(Mandatory = $true)][string]$BackupName,
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][System.Collections.ArrayList]$Records
    )
    if (-not (Test-Path -LiteralPath $Original -PathType Leaf)) {
        return
    }
    $backup = Join-Path $backupRoot $BackupName
    Move-Item -LiteralPath $Original -Destination $backup -Force
    [void]$Records.Add([ordered]@{ original = $Original; backup = $backup })
}

function New-ManagedShortcut {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][ValidateSet("web", "widget")][string]$Mode,
        [Parameter(Mandatory = $true)][string]$Description
    )
    $parent = Split-Path -Parent $Path
    New-Item -ItemType Directory -Force -Path $parent | Out-Null
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($Path)
    $shortcut.TargetPath = $pythonwPath
    $shortcut.Arguments = "`"$managerPath`" --mode $Mode"
    $shortcut.WorkingDirectory = $projectRoot
    $shortcut.Description = $Description
    $shortcut.IconLocation = "$shortcutIconPath,0"
    $shortcut.Save()
}

foreach ($required in @($managerPath, $pythonwPath, $pythonPath, $chromePath, $shortcutIconPath)) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) {
        throw "A required on-demand runtime file is missing: $required"
    }
}

# Stop an existing on-demand session so the production output can be replaced safely.
& $pythonPath $managerPath --shutdown 2>$null
Start-Sleep -Milliseconds 800

$stablePython = Resolve-StablePythonExecutable
& $stablePython -m venv --upgrade (Join-Path $projectRoot ".venv")
if ($LASTEXITCODE -ne 0) {
    throw "Failed to migrate the application environment to stable Python 3.12."
}
& $stablePython -m venv --upgrade (Join-Path $projectRoot ".venv-libretranslate")
if ($LASTEXITCODE -ne 0) {
    throw "Failed to migrate the LibreTranslate environment to stable Python 3.12."
}
& $pythonPath -c "import fastapi, httpx, uvicorn"
if ($LASTEXITCODE -ne 0) {
    throw "Application environment dependencies are incomplete."
}
$librePython = Join-Path $projectRoot ".venv-libretranslate\Scripts\python.exe"
& $librePython -c "import libretranslate"
if ($LASTEXITCODE -ne 0) {
    throw "LibreTranslate environment dependencies are incomplete."
}
& $librePython -c "import chardet, sys; sys.exit(0 if int(chardet.__version__.split('.')[0]) < 6 else 1)"
if ($LASTEXITCODE -ne 0) {
    & $librePython -m pip install --disable-pip-version-check "chardet>=5,<6"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install a requests-compatible chardet version."
    }
}

$nodePath = Resolve-NodeExecutable
$typescriptPath = Join-Path $webRoot "node_modules\typescript\bin\tsc"
$vitePath = Join-Path $webRoot "node_modules\vite\bin\vite.js"
Invoke-NodeTool -Node $nodePath -Script $typescriptPath -Arguments @("--noEmit", "-p", (Join-Path $webRoot "tsconfig.app.json"))
Invoke-NodeTool -Node $nodePath -Script $typescriptPath -Arguments @("--noEmit", "-p", (Join-Path $webRoot "tsconfig.node.json"))
Push-Location $webRoot
try {
    Invoke-NodeTool -Node $nodePath -Script $vitePath -Arguments @("build", "--configLoader", "runner")
} finally {
    Pop-Location
}

$desktop = [Environment]::GetFolderPath("Desktop")
$programs = [Environment]::GetFolderPath("Programs")
$appName = -join @([char]0x8F9E, [char]0x955C, [char]0x7FFB, [char]0x8BD1)
$webSuffix = -join @([char]0x7F51, [char]0x9875)
$widgetSuffix = -join @([char]0x5C0F, [char]0x7EC4, [char]0x4EF6)
$appsSuffix = -join @([char]0x5E94, [char]0x7528)
$webName = "$appName$webSuffix"
$widgetName = "$appName$widgetSuffix"
$managedPrograms = Join-Path $programs $appName
$desktopWeb = Join-Path $desktop "$webName.lnk"
$desktopWidget = Join-Path $desktop "$widgetName.lnk"
$startWeb = Join-Path $managedPrograms "$webName.lnk"
$startWidget = Join-Path $managedPrograms "$widgetName.lnk"
$legacyChromeWeb = Join-Path (Join-Path $programs "Chrome $appsSuffix") "$webName.lnk"
$legacyChromeWidget = Join-Path (Join-Path $programs "Chrome $appsSuffix") "$widgetName.lnk"

New-Item -ItemType Directory -Force -Path $backupRoot | Out-Null
if (-not (Test-Path -LiteralPath $backupManifest -PathType Leaf)) {
    $records = New-Object System.Collections.ArrayList
    Backup-Shortcut -Original $desktopWeb -BackupName "desktop-web-original.lnk" -Records $records
    Backup-Shortcut -Original $desktopWidget -BackupName "desktop-widget-original.lnk" -Records $records
    Backup-Shortcut -Original $startWeb -BackupName "start-web-original.lnk" -Records $records
    Backup-Shortcut -Original $startWidget -BackupName "start-widget-original.lnk" -Records $records
    Backup-Shortcut -Original $legacyChromeWeb -BackupName "chrome-web-original.lnk" -Records $records
    Backup-Shortcut -Original $legacyChromeWidget -BackupName "chrome-widget-original.lnk" -Records $records
    ConvertTo-Json -InputObject @($records) -Depth 4 | Set-Content -LiteralPath $backupManifest -Encoding UTF8
}

New-ManagedShortcut -Path $desktopWeb -Mode "web" -Description "Start Cijing Translator on demand"
New-ManagedShortcut -Path $desktopWidget -Mode "widget" -Description "Start Cijing Translator widget on demand"
New-ManagedShortcut -Path $startWeb -Mode "web" -Description "Start Cijing Translator on demand"
New-ManagedShortcut -Path $startWidget -Mode "widget" -Description "Start Cijing Translator widget on demand"

Write-Host "Cijing on-demand launch has been installed." -ForegroundColor Green
Write-Host "Web shortcut: $desktopWeb"
Write-Host "Widget shortcut: $desktopWidget"
Write-Host "No scheduled task, Windows service, or startup entry was created."
