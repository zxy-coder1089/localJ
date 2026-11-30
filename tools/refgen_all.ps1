# 按「先仓颉、后 ArkTS」的顺序跑完整批量；每个语言内部先 flash 全量、再用 glm-5.3 补缺。
# 用法（3 个窗口各跑一个分片）：
#   powershell -ExecutionPolicy Bypass -File local\tools\refgen_all.ps1 -Shard 1 -Shards 3
param(
    [int]$Shard = 1,
    [int]$Shards = 1,
    [int]$QuotaWaitMinutes = 10,
    [switch]$Json
)

$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$runner = Join-Path $PSScriptRoot "refgen_run.ps1"

foreach ($lang in @("cangjie", "arkts")) {
    Write-Host ("==== {0} 开始 ====" -f $lang)
    $extra = @()
    if ($Json) { $extra += "-Json" }
    & powershell -ExecutionPolicy Bypass -File $runner -Langs $lang -TwoPass -Shard $Shard -Shards $Shards -QuotaWaitMinutes $QuotaWaitMinutes @extra
    Write-Host ("==== {0} 结束 ====" -f $lang)
}
