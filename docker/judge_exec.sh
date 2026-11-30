#!/bin/bash
# Inside-container entrypoint: judge_exec.sh <compile|run> <lang> [limit] [asan]
# compile: builds driver.* (mounted at /w) into /w/driver_bin; exit 0 on success.
# run:     executes the built artifact with the case limit as argv[1].
#
# `asan` (optional 4th arg, value "asan") adds -fsanitize=address for C/C++.
# LeetCode reports RE for out-of-bounds reads that a plain build silently
# tolerates (measured: q1550's C reference reads arr[-1] on every n>=3 input),
# so an ASan confirmation pass is what aligns the two. ASan is only used as a
# confirmation of an otherwise-accepted C/C++ run, never for the first verdict.
set -u

mode="$1"
lang="$2"
limit="${3:-1000000000}"
asan="${4:-}"
SAN=""
[ "$asan" = "asan" ] && SAN="-fsanitize=address"

# GCC 14 起 -Wimplicit-int 与 -Wimplicit-function-declaration **默认就是错误**，
# 而 LeetCode 用的是更新的工具链；本镜像里是 GCC 13，只报警告。
# 后果：`int cmp(const void* a, const* b)`（漏了类型，隐式 int）这类写法在本地
# 能编过、在 LeetCode 却是 Compile Error —— 实测这一项造成 253 个假 false_ac，
# 占全部 false_ac 的 48.5%。显式打开这两个错误即可对齐。
STRICT="-Werror=implicit-int -Werror=implicit-function-declaration"

if [ "$mode" = "compile" ]; then
    case "$lang" in
        python3|javascript) exit 0 ;;
        c)   gcc  -O2 $STRICT $SAN -o driver_bin driver.c -lm ;;
        cpp) g++  -O2 $STRICT $SAN -o driver_bin driver.cpp ;;
        java) javac -encoding UTF-8 Judge.java ;;
        golang) go build -o driver_bin driver.go ;;
        rust) rustc -O --edition 2021 -o driver_bin driver.rs ;;
        csharp) dotnet build -c Release -v q --ignore-failed-sources runner.csproj ;;
        # 仓颉：cjc 直接产出原生可执行文件；--skip-check 会跳过类型检查，
        # 这里**不能**加，否则与 LeetCode 的“编译即类型检查”口径不一致。
        cangjie) cjc -O2 driver.cj -o driver_bin ;;
        # ArkTS：用华为官方编译器前端（ohos-typescript，DevEco 同源）转成 JS。
        # --noEmitOnError 保证类型错误算 Compile Error，而不是跑起来再崩。
        arkts) node /opt/arkts/node_modules/ohos-typescript/bin/tsc \
                   --target ES2020 --module commonjs --outDir . --skipLibCheck \
                   --noEmitOnError driver.ts ;;
        *) echo "unknown lang: $lang" >&2; exit 2 ;;
    esac
    exit $?
fi

# run mode. detect_leaks=0 is required: judging is not a leak check, and a
# correct-but-leaky solution must not be reported as Runtime Error.
case "$lang" in
    python3)    exec /usr/bin/time -v python3 driver.py "$limit" ;;
    javascript) exec /usr/bin/time -v node driver.js "$limit" ;;
    java)       exec /usr/bin/time -v java -cp . Judge "$limit" ;;
    csharp)     exec /usr/bin/time -v dotnet bin/Release/net8.0/driver_bin.dll "$limit" ;;
    c|cpp|golang|rust|cangjie) exec env ASAN_OPTIONS=detect_leaks=0:abort_on_error=0 \
                          /usr/bin/time -v ./driver_bin "$limit" ;;
    arkts)      exec /usr/bin/time -v node driver.js "$limit" ;;
    *) echo "unknown lang: $lang" >&2; exit 2 ;;
esac
