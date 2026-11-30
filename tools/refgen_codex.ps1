# 用 Codex 批量生成参考解；断点续跑、可分片、配额感知（用满就等）、逐题记录。
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File local\tools\refgen_codex.ps1 -Langs arkts -Shard 1 -Shards 3 -Model gpt-6-luna
param(
    [string]$Langs = "arkts",
    [int]$Shard = 1,
    [int]$Shards = 1,
    [string]$Skill = "$env:USERPROFILE\.codex\skills\ref-solution\SKILL.md",
    [string]$Codex = "codex",
    [string]$Model = "",
    [int]$QuotaWaitMinutes = 15,
    [int]$MaxAttempts = 2
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $root
$logDir = Join-Path $root "local\results\refgen"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$runLog = Join-Path $logDir ("codex-shard{0}.log" -f $Shard)
$summary = Join-Path $logDir ("codex-summary-shard{0}.csv" -f $Shard)
if (-not (Test-Path $summary)) {
    "qid,lang,result,seconds,tokens" | Set-Content -Path $summary -Encoding UTF8
}
$labels = @{ cangjie = "Cangjie"; arkts = "ArkTS" }

$todoFile = Join-Path $root "local\refgen_todo.txt"
python -m local.tools.refgen_todo --langs $Langs --out $todoFile | Out-Null
$all = @(Get-Content $todoFile | Where-Object { $_ -match ',' })
$mine = @()
for ($i = 0; $i -lt $all.Count; $i++) { if (($i % $Shards) -eq ($Shard - 1)) { $mine += $all[$i] } }
Write-Host ("[codex] model=" + $Model + " 待办 " + $all.Count + "，本分片 " + $mine.Count)

# 分片错峰启动：三个分片同时打同一账号容易撞限流
if ($Shard -gt 1) { Start-Sleep -Seconds (($Shard - 1) * 20) }

$done = 0; $failed = 0; $skipped = 0
foreach ($line in $mine) {
    $parts = $line -split ','
    $qid = [int]$parts[0]
    $lang = $parts[1].Trim()
    $label = $labels[$lang]; if (-not $label) { $label = $lang }
    $relRef = "MCIBench-test\solutions\reference\" + $qid + "\" + $qid + "_" + $label + "_ans1.txt"
    $refPath = Join-Path $root $relRef
    if (Test-Path $refPath) { $skipped++; continue }

    $prompt = "请先读 " + $Skill + " ，然后严格按它完成 qid=" + $qid + " lang=" + $lang + " 的参考解：写实现、用 python -m local.tools.ref_check 跑到 Accepted、再归档到 " + $relRef + " ，最后一行汇报结果。"
    $modelArgs = @()
    if ($Model) { $modelArgs = @("-m", $Model) }

    $attempt = 0
    $ok = $false
    while ($true) {
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        Write-Host ("[{0}/{1}] q{2} {3} ..." -f ($done + $failed + 1), $mine.Count, $qid, $lang) -NoNewline
        $prev = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            $out = & $Codex exec @modelArgs -C $root -s danger-full-access -c approval_policy="never" $prompt 2>&1
        } catch {
            $out = @("EXCEPTION: " + $_.Exception.Message)
        } finally { $ErrorActionPreference = $prev }
        $text = ($out | ForEach-Object { "$_" }) -join [Environment]::NewLine
        Add-Content -Path $runLog -Value $text -Encoding UTF8
        $sw.Stop()
        $seconds = [int]$sw.Elapsed.TotalSeconds
        $tokens = ""
        $m = [regex]::Match($text, "tokens used\s+([0-9,]+)")
        if ($m.Success) { $tokens = $m.Groups[1].Value -replace ",", "" }

        if (Test-Path $refPath) {
            $ok = $true
            $done++
            Write-Host (" ok {0}s" -f $seconds)
            ("{0},{1},ok,{2},{3}" -f $qid, $lang, $seconds, $tokens) | Add-Content -Path $summary -Encoding UTF8
            break
        }
        # 限流/过载也算"可再生"错误：等一会儿重试，不要记成失败
        if ($text -match "usage limit|rate.?limit|\b429\b|too many requests|overloaded|capacity") {
            Write-Host (" 配额/限流，等待 " + $QuotaWaitMinutes + " 分钟")
            Start-Sleep -Seconds ($QuotaWaitMinutes * 60)
            continue
        }
        $attempt++
        if ($attempt -ge $MaxAttempts) {
            $failed++
            Write-Host (" 未产出 {0}s" -f $seconds)
            ("{0},{1},fail,{2},{3}" -f $qid, $lang, $seconds, $tokens) | Add-Content -Path $summary -Encoding UTF8
            break
        }
        Add-Content -Path $runLog -Value ("--- retry q" + $qid) -Encoding UTF8
    }
}
Write-Host ("[codex] ok=" + $done + " fail=" + $failed + " skip=" + $skipped + "; 汇总 " + $summary)
