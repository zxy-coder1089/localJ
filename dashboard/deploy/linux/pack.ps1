# Build the Linux deployment bundle.
$ErrorActionPreference = 'Stop'
$repo = 'D:\MCIBench-main'
$out  = Join-Path $repo 'local\dashboard\dist-linux'
$stage = Join-Path $out 'stage'

if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage | Out-Null

# binary and static assets
Copy-Item (Join-Path $out 'mcibench-server') $stage
Copy-Item (Join-Path $repo 'local\dashboard\packages\web\dist') (Join-Path $stage 'web') -Recurse

# deploy scripts
foreach ($name in 'install.sh', 'mcibench.service', 'README.md') {
    Copy-Item (Join-Path $repo "local\dashboard\deploy\linux\$name") (Join-Path $stage $name)
}
New-Item -ItemType Directory -Path (Join-Path $stage 'config') | Out-Null
Copy-Item (Join-Path $repo 'local\dashboard\deploy\linux\config\config.yaml') (Join-Path $stage 'config\config.yaml')

# python lab tree (code only: no docs, no results, no dashboard build outputs)
$local = Join-Path $stage 'local'
New-Item -ItemType Directory -Path $local | Out-Null
foreach ($file in 'common.py', 'judge.py', '__init__.py') {
    Copy-Item (Join-Path $repo "local\$file") $local
}
foreach ($dir in 'lab', 'harness', 'gen_testcases', 'docker', 'testcases') {
    Copy-Item (Join-Path $repo "local\$dir") (Join-Path $local $dir) -Recurse
}
Get-ChildItem -Path $local -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force

# problem metadata the catalogue validates against
$bench = Join-Path $stage 'MCIBench-test'
New-Item -ItemType Directory -Path $bench | Out-Null
Copy-Item (Join-Path $repo 'MCIBench-test\solutions') (Join-Path $bench 'solutions') -Recurse
New-Item -ItemType Directory -Path (Join-Path $bench 'metadata\problems') -Force | Out-Null
Copy-Item (Join-Path $repo 'MCIBench-test\metadata\problems\descriptions') (Join-Path $bench 'metadata\problems\descriptions') -Recurse

$size = (Get-ChildItem $stage -Recurse -File | Measure-Object -Property Length -Sum)
'{0:N1} MB in {1} files' -f ($size.Sum / 1MB), $size.Count

$archive = Join-Path $out 'mcibench-linux-amd64.tar.gz'
if (Test-Path $archive) { Remove-Item $archive -Force }
Push-Location $stage
tar -czf $archive *
Pop-Location
'{0:N1} MB -> {1}' -f ((Get-Item $archive).Length / 1MB), $archive
