#!/bin/bash
# Inside-container entrypoint: judge_exec.sh <compile|run> <lang> [limit]
# compile: builds driver.* (mounted at /w) into /w/driver_bin; exit 0 on success.
# run:     executes the built artifact with the case limit as argv[1].
set -u

mode="$1"
lang="$2"
limit="${3:-1000000000}"

if [ "$mode" = "compile" ]; then
    case "$lang" in
        python3|javascript) exit 0 ;;
        c)   gcc  -O2 -o driver_bin driver.c -lm ;;
        cpp) g++  -O2 -o driver_bin driver.cpp ;;
        java) javac -encoding UTF-8 Judge.java ;;
        golang) go build -o driver_bin driver.go ;;
        rust) rustc -O --edition 2021 -o driver_bin driver.rs ;;
        csharp) dotnet build -c Release -v q --ignore-failed-sources runner.csproj ;;
        *) echo "unknown lang: $lang" >&2; exit 2 ;;
    esac
    exit $?
fi

# run mode
case "$lang" in
    python3)    exec /usr/bin/time -v python3 driver.py "$limit" ;;
    javascript) exec /usr/bin/time -v node driver.js "$limit" ;;
    java)       exec /usr/bin/time -v java -cp . Judge "$limit" ;;
    csharp)     exec /usr/bin/time -v dotnet bin/Release/net8.0/driver_bin.dll "$limit" ;;
    c| cpp|golang|rust) exec /usr/bin/time -v ./driver_bin "$limit" ;;
    *) echo "unknown lang: $lang" >&2; exit 2 ;;
esac
