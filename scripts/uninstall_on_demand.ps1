$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$managerPath = Join-Path $PSScriptRoot "runtime_manager.py"
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
$backupRoot = Join-Path $projectRoot "data\shortcut-backup"
$backupManifest = Join-Path $backupRoot "manifest.json"
$desktop = [Environment]::GetFolderPath("Desktop")
$programs = [Environment]::GetFolderPath("Programs")
$appName = -join @([char]0x8F9E, [char]0x955C, [char]0x7FFB, [char]0x8BD1)
$webSuffix = -join @([char]0x7F51, [char]0x9875)
$widgetSuffix = -join @([char]0x5C0F, [char]0x7EC4, [char]0x4EF6)
$webName = "$appName$webSuffix"
$widgetName = "$appName$widgetSuffix"
$managedPrograms = Join-Path $programs $appName

if ((Test-Path -LiteralPath $pythonPath) -and (Test-Path -LiteralPath $managerPath)) {
    & $pythonPath $managerPath --shutdown 2>$null
    Start-Sleep -Milliseconds 800
}

$managedShortcuts = @(
    (Join-Path $desktop "$webName.lnk"),
    (Join-Path $desktop "$widgetName.lnk"),
    (Join-Path $managedPrograms "$webName.lnk"),
    (Join-Path $managedPrograms "$widgetName.lnk")
)
foreach ($shortcutPath in $managedShortcuts) {
    if (Test-Path -LiteralPath $shortcutPath -PathType Leaf) {
        Remove-Item -LiteralPath $shortcutPath -Force
    }
}
if ((Test-Path -LiteralPath $managedPrograms -PathType Container) -and -not (Get-ChildItem -LiteralPath $managedPrograms -Force)) {
    Remove-Item -LiteralPath $managedPrograms -Force
}

if (Test-Path -LiteralPath $backupManifest -PathType Leaf) {
    $records = @(Get-Content -LiteralPath $backupManifest -Raw | ConvertFrom-Json)
    foreach ($record in $records) {
        $original = [string]$record.original
        $backup = [string]$record.backup
        if ($original -and $backup -and (Test-Path -LiteralPath $backup -PathType Leaf)) {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $original) | Out-Null
            Copy-Item -LiteralPath $backup -Destination $original -Force
        }
    }
}

Write-Host "Managed shortcuts were removed and original shortcuts were restored." -ForegroundColor Green
