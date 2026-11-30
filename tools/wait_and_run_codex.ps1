# 等 Codex 额度恢复后自动启动 ArkTS 批量参考解生成。
# 用法：powershell -ExecutionPolicy Bypass -File local\tools\wait_and_run_codex.ps1 -Model gpt-6-luna
param(
    [string]$Model = "gpt-6-luna",
    [int]$Shards = 3,
    [int]$IntervalMinutes = 15,
    [int]$ProbeTimeoutSeconds = 240,
    [string]$Langs = "arkts"
)
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $root
$runner = Join-Path $PSScriptRoot "refgen_codex.ps1"
$waitLog = Join-Path $root "local\results\refgen\wait-codex.log"

function Invoke-Probe {
    # 用有界作业执行探测：即使 CLI 卡住也不会把 watcher 永久挂死，
    # 否则会错过额度恢复的时间点。
    $job = Start-Job -ScriptBlock {
        param($model, $repo)
        & codex exec -m $model -C $repo -s danger-full-access -c approval_policy="never" "reply with exactly: OK" 2>&1
    } -ArgumentList $Model, $root
    $done = Wait-Job $job -Timeout $ProbeTimeoutSeconds
    if ($done) {
        $text = (Receive-Job $job | ForEach-Object { "$_" }) -join " "
    } else {
        Stop-Job $job -ErrorAction SilentlyContinue
        $text = "PROBE_TIMEOUT"
    }
    Remove-Job $job -Force -ErrorAction SilentlyContinue
    return $text
}

while ($true) {
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $text = Invoke-Probe

    if ($text -match "usage limit") {
        Add-Content -Path $waitLog -Value ($stamp + " 仍受限(usage limit)，" + $IntervalMinutes + " 分钟后重试")
        Start-Sleep -Seconds ($IntervalMinutes * 60)
        continue
    }
    if ($text -match "model_not_found") {
        Add-Content -Path $waitLog -Value ($stamp + " 模型不可用: " + $Model + "，停止")
        break
    }
    if ($text -match "PROBE_TIMEOUT") {
        Add-Content -Path $waitLog -Value ($stamp + " 探测超时(" + $ProbeTimeoutSeconds + "s)，" + $IntervalMinutes + " 分钟后重试")
        Start-Sleep -Seconds ($IntervalMinutes * 60)
        continue
    }
    if ($text -match "\bOK\b") {
        Add-Content -Path $waitLog -Value ($stamp + " 额度已恢复，启动 " + $Shards + " 个分片")
        for ($i = 1; $i -le $Shards; $i++) {
            Start-Process -FilePath "powershell" -WindowStyle Hidden -ArgumentList @(
                "-ExecutionPolicy", "Bypass", "-File", $runner,
                "-Langs", $Langs, "-Shard", $i, "-Shards", $Shards, "-Model", $Model
            )
        }
        break
    }
    Add-Content -Path $waitLog -Value ($stamp + " 探测返回异常，继续等待: " + $text.Substring([Math]::Max(0, $text.Length - 200)))
    Start-Sleep -Seconds ($IntervalMinutes * 60)
}
