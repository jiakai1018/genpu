<#
安裝「跟譜幫手程式」的開機排程。以系統管理員身分執行：

  .\install_worker_task.ps1                 # 原生 Windows（預設）
  .\install_worker_task.ps1 -Mode Wsl       # 在 WSL2 內執行

環境變數從 %USERPROFILE%\genpu-worker.env 讀取，每行 KEY=VALUE：
  SUPABASE_URL=...
  SUPABASE_SERVICE_ROLE_KEY=...
金鑰只放在這個檔案，不要放進 repo。
幫手程式的輸出（stdout／stderr）附加寫入 %USERPROFILE%\genpu-worker.log。
#>
param(
    [ValidateSet("Native", "Wsl")][string]$Mode = "Native",
    [string]$RepoDir = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path,
    [string]$TaskName = "genpu-worker"
)

$ErrorActionPreference = "Stop"
$EnvFile = Join-Path $env:USERPROFILE "genpu-worker.env"
$LogFile = Join-Path $env:USERPROFILE "genpu-worker.log"
if (-not (Test-Path $EnvFile)) {
    throw "找不到 $EnvFile，請先建立並填入 SUPABASE_URL 與 SUPABASE_SERVICE_ROLE_KEY"
}

if ($Mode -eq "Native") {
    # 啟動前把 env 檔的每一行設成環境變數，再執行幫手程式
    $Inner = "Get-Content '$EnvFile' | Where-Object { `$_ -match '^\s*[^#=\s]+=' } | ForEach-Object { `$k, `$v = `$_ -split '=', 2; Set-Item -Path ('Env:' + `$k.Trim()) -Value `$v.Trim() }; " +
             "Set-Location '$RepoDir'; python -u -m worker.main *>> '$LogFile'"
    $Action = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument "-NoProfile -ExecutionPolicy Bypass -Command `"$Inner`""
} else {
    # WSL2：幫手程式是長時間執行的程序，它在跑的時候 WSL 不會被自動關閉，所以不需另外保活。
    # 環境變數：用 WSLENV 無法帶入檔案內容，所以在 bash 裡自己 source。
    # env 檔與 log 都在 Windows 的 %USERPROFILE%，在 bash 裡用 wslpath 轉成 /mnt/c/... 路徑。
    $WslEnv = "`$(wslpath '$EnvFile')"
    $WslLog = "`$(wslpath '$LogFile')"
    $Bash = "set -a; source <(tr -d '\r' < $WslEnv); set +a; cd ~/genpu && source .venv/bin/activate && python -u -m worker.main >> $WslLog 2>&1"
    $Action = New-ScheduledTaskAction -Execute "wsl.exe" -Argument "-e bash -lc `"$Bash`""
}

$Trigger = New-ScheduledTaskTrigger -AtStartup
# 失敗時每 1 分鐘重試；不限次數、不設執行時間上限
$Settings = New-ScheduledTaskSettingsSet -RestartInterval (New-TimeSpan -Minutes 1) -RestartCount 999 `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType S4U -RunLevel Highest

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings `
    -Principal $Principal -Force | Out-Null
Write-Host "已建立排程 $TaskName（模式：$Mode）。重開機後自動執行，或用 Start-ScheduledTask -TaskName $TaskName 立刻啟動。"
