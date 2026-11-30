# 批量生成参考解（Agent + Skill）：两段式（先 flash，后 pro 补）、配额感知、断点续跑。
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File local\tools\refgen_run.ps1 -Langs cangjie -TwoPass -Shard 1 -Shards 3
#   powershell -ExecutionPolicy Bypass -File local\tools\refgen_run.ps1 -Langs arkts -Model glm-5.3-flash
#
# 说明：
#   -TwoPass    先全量跑 glm-5.3-flash，再对仍然缺失的题用 glm-5.3 补一遍。
#   配额不足时（5 小时限额）自动等待并探测，恢复后继续，不需要人工介入。
param(
    [string]$Langs = "cangjie,arkts",
    [int]$Shard = 1,
    [int]$Shards = 1,
    [string]$Model = "",
    [string]$Claude = "claude",
    [string]$TodoFile = "",
    [switch]$Json,
    [switch]$TwoPass,
    [int]$QuotaWaitMinutes = 10,
    [int]$MaxTaskAttempts = 3
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $root

$logDir = Join-Path $root "local\results\refgen"
$runLog = Join-Path $logDir ("agent-shard{0}.log" -f $Shard)
$summary = Join-Path $logDir ("summary-shard{0}.csv" -f $Shard)
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$labels = @{ cangjie = "Cangjie"; arkts = "ArkTS" }

function Get-TodoLines([string]$langs) {
    if ($TodoFile) { return @(Get-Content $TodoFile | Where-Object { $_ -match ',' }) }
    $tf = Join-Path $root "local\refgen_todo.txt"
    python -m local.tools.refgen_todo --langs $langs --out $tf | Out-Null
    return @(Get-Content $tf | Where-Object { $_ -match ',' })
}

function Invoke-Agent([string]$prompt, [string]$model, [string]$allowed) {
    $args = @("-p", $prompt, "--allowedTools", $allowed,
              "--permission-mode", "acceptEdits",
              "--output-format", $(if ($Json) { "json" } else { "text" }))
    if ($model) { $args += @("--model", $model) }
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { $lines = & $Claude @args 2>&1 } catch { $lines = @("EXCEPTION: " + $_.Exception.Message) }
    finally { $ErrorActionPreference = $prev }
    $text = ($lines | ForEach-Object { "$_" }) -join [Environment]::NewLine
    $cost = ""; $inTok = ""; $outTok = ""
    $jsonLine = $lines | Where-Object { "$_" -like '{"*' } | Select-Object -Last 1
    if ($jsonLine) {
        try {
            $payload = "$jsonLine" | ConvertFrom-Json
            $cost = [string]$payload.total_cost_usd
            $inTok = [string]$payload.usage.input_tokens
            $outTok = [string]$payload.usage.output_tokens
        } catch { }
    }
    return [pscustomobject]@{ Text = $text; Cost = $cost; In = $inTok; Out = $outTok }
}

function Test-QuotaError([string]$text) {
    if (-not $text) { return $false }
    $patterns = @("额度", "限额", "quota", "rate.?limit", "429", "insufficient", "余额不足", "too many requests")
    foreach ($p in $patterns) { if ($text -match $p) { return $true } }
    return $false
}

function Wait-Quota([string]$why) {
    # 不再发探测请求：探测本身要走 Claude Code 的完整系统提示，白烧额度。
    # 直接睡一段时间，醒来后由外层重试真实任务——真实的配额失败不消耗额度。
    Write-Host (" 配额已用尽（{0}），等待 {1} 分钟后重试..." -f $why, $QuotaWaitMinutes)
    Start-Sleep -Seconds ($QuotaWaitMinutes * 60)
    return $true
}

$allowed = "Read,Grep,Glob,Write,Edit,Bash(python:*),Bash(mkdir:*),Bash(cp:*),Bash(ls:*)"
$phases = @()
if ($TwoPass) { $phases = @("glm-5.3-flash", "glm-5.3") } elseif ($Model) { $phases = @($Model) } else { $phases = @("") }

if (-not (Test-Path $summary)) {
    "qid,lang,phase,model,result,seconds,cost_usd,in_tokens,out_tokens" | Set-Content -Path $summary -Encoding UTF8
}

foreach ($phase in $phases) {
    $todo = Get-TodoLines $Langs
    $mine = @()
    for ($i = 0; $i -lt $todo.Count; $i++) {
        if (($i % $Shards) -eq ($Shard - 1)) { $mine += $todo[$i] }
    }
    Write-Host ("[phase {0}] 待办 {1}，本分片 {2} 个任务" -f ($(if ($phase) { $phase } else { "default" })), $todo.Count, $mine.Count)
    if ($mine.Count -eq 0) { continue }

    $done = 0; $failed = 0; $skipped = 0
    foreach ($line in $mine) {
        $parts = $line -split ','
        $qid = [int]$parts[0]
        $lang = $parts[1].Trim()
        $label = $labels[$lang]
        if (-not $label) { $label = $lang }
        $refPath = Join-Path $root ("MCIBench-test\solutions\reference\{0}\{0}_{1}_ans1.txt" -f $qid, $label)
        if (Test-Path $refPath) { $skipped++; continue }

        $ok = $false
        # 配额等待不算"任务失败重试"：否则一次窗口耗尽就会把 3 次机会烧光、
        # 把题误记成 fail（实测 12 题被这样误判）。这里用真实重试计数。
        $realAttempt = 0
        while ($true) {
            $realAttempt++
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            Write-Host ("[{0}/{1}] q{2} {3} ({4}, attempt {5}) ..." -f ($done + 1), $mine.Count, $qid, $lang, $(if ($phase) { $phase } else { "default" }), $realAttempt) -NoNewline
            $res = Invoke-Agent "/ref-solution $qid $lang" $phase $allowed
            Add-Content -Path $runLog -Value ($res.Text) -Encoding UTF8
            $sw.Stop()
            $seconds = [int]$sw.Elapsed.TotalSeconds

            if (Test-Path $refPath) {
                $ok = $true
                Write-Host (" ok {0}s" -f $seconds)
                ("{0},{1},{2},{3},ok,{4},{5},{6},{7}" -f $qid, $lang, $phase, $phase, $seconds, $res.Cost, $res.In, $res.Out) | Add-Content -Path $summary -Encoding UTF8
                break
            }
            if (Test-QuotaError $res.Text) {
                Write-Host (" 配额错误 {0}s" -f $seconds)
                $realAttempt--   # 配额等待不消耗重试次数
                if (-not (Wait-Quota "q$qid $lang")) { break }
                continue
            }
            Write-Host (" 未产出 {0}s" -f $seconds)
            ("{0},{1},{2},{3},fail,{4},{5},{6},{7}" -f $qid, $lang, $phase, $phase, $seconds, $res.Cost, $res.In, $res.Out) | Add-Content -Path $summary -Encoding UTF8
            break
        }
        if ($ok) { $done++ } elseif (-not (Test-Path $refPath)) { $failed++ }
    }
    Write-Host ("[phase {0}] ok={1} fail={2} skip={3}" -f ($(if ($phase) { $phase } else { "default" })), $done, $failed, $skipped)
}

Write-Host ("[done] 汇总 {0}" -f $summary)
