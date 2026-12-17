# 题库版本与恢复

GitHub 上的 `localJ` 是公开代码仓库。默认分支保留历史 100 题的基准用例。1,260 题评测清单、接口模板和参考解分布在多个目录，仅克隆仓库无法还原正式题库。团队成员可通过私有存储取得对应版本的数据包。

## 2026-12-17 快照

已在代码提交 `4cecebded4b37c4d703907b9bbdc7ae4f3c33500` 上核验。该版本读取 1,260 道题，其中 100 道属于历史基准。题目顺序由包内的 `SFT/data/eval_materials/generation_eval1260.jsonl` 决定。仓库中的 `eval_bank.txt` 沿用早期的 500 题范围。

| 文件 | 内容 | 字节数 |
| --- | --- | ---: |
| `localJ-bank-1260-20261217.tar.gz` | 正式题库，含 30,379 个数据文件、逐文件摘要和缺项清单 | 77,369,196 |
| `localJ-extra-262-20261217.zip` | 另外 262 题的用例和元数据，独立归档，不参与本版评测 | 247,440,772 |

SHA-256 校验值

```text
9e12783de4af71b54e0cc10e12db8716d8103a9cce39ff4481b63911655f9920  localJ-bank-1260-20261217.tar.gz
494136f7c8e0cf40b6626c0903b1f6c0313331eaaa2f5065608e32fae4d8c772  localJ-extra-262-20261217.zip
```

正式包包含 1,260 组 `cases.json` 和 `meta.json`、历史准入清单、FT100 清单、生成评测记录、12,596 个语言模板以及 15,260 份参考源码。部分题目有多份参考源码，文件数量不能直接换算为可用语言数。

**已知缺项**　题号 26 和 1431 均缺少仓颉、ArkTS 的模板及生成提示，故有 12,596 个题目与语言组合。按项目默认选解规则还有 46 个组合缺参考源码，详见包内的 `gaps.csv`。题目就绪表示用例通过准入，翻译前仍需验证源语言参考解。没有通过验证的参考解应跳过。

## 在新目录恢复正式题库

使用 Python 3.12 和 Git。下列命令从已同步的代码仓库执行。先将正式包放在仓库的 `private-data/20261217/` 下。给每次恢复选择一个全新的同级目录，避免覆盖工作中的用例。以下为 PowerShell 示例。

```powershell
$bank = (Resolve-Path 'private-data/20261217/localJ-bank-1260-20261217.tar.gz').Path
$dest = New-Item -ItemType Directory -Path ../localJ-restore-20261217 -ErrorAction Stop
git archive --format=zip --prefix=local/ -o "$($dest.FullName)/code.zip" 4cecebded4b37c4d703907b9bbdc7ae4f3c33500
if ($LASTEXITCODE -ne 0) { throw 'Git archive failed' }
Set-Location $dest.FullName
py -3.12 -m zipfile -e code.zip .
if ($LASTEXITCODE -ne 0) { throw 'Code extraction failed' }
@'
import hashlib, sys, tarfile
from pathlib import Path

archive = Path(sys.argv[1])
if hashlib.sha256(archive.read_bytes()).hexdigest() != "9e12783de4af71b54e0cc10e12db8716d8103a9cce39ff4481b63911655f9920":
    raise SystemExit("Unexpected archive checksum")
with tarfile.open(archive, "r:gz") as tar:
    tar.extractall(filter="data")
lines = Path("manifest.sha256").read_text(encoding="utf-8").splitlines()
if len(lines) != 30379:
    raise SystemExit("Unexpected manifest length")
for line in lines:
    digest, path = line.split("  ", 1)
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest:
        raise SystemExit("Checksum mismatch: " + path)
from local.lab.catalog import catalog
counts = catalog()["counts"]
print(counts)
if counts["total"] != 1260 or counts["ready"] != 1260:
    raise SystemExit("Unexpected catalog coverage")
'@ | py -3.12 -B -X utf8 - $bank
```

恢复后 `local/`、`MCIBench-test/`、`SFT/` 应位于同一层。校验只读取数据，不调用模型。数据包不含 Docker 镜像、离线 SDK、凭据、运行数据库、历史批次或模型输出。完整部署仍需配置运行环境。需要旧批次或依赖主库的功能时，另行恢复对应数据库。

## 日常更新

- 代码更新时逐项暂存改动。提交前用 `git diff --cached --stat` 核对范围。忽略规则不会保护已跟踪的文件，尤其要检查基准用例与配置文件。
- 脚本 `gen_remaining.py` 和 `refix_empty.py` 从环境变量 `MCIBENCH_API_KEY` 读取凭据。不要把真实密钥写入受版本控制的 YAML 或脚本。
- 题库变化时另存新版本，保留原包和 SHA-256。以当次清单确定题号，按目录选择对应的用例、元数据、模板、参考解及评测记录。将代码提交号、文件摘要和缺项写入版本说明。
- 私有备份至少保留在两处独立存储。发布代码前检查数据授权范围，不要把私有包作为公开仓库的 Release 附件上传。
