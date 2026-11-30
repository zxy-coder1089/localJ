# Local judge image: 10 language toolchains + judge entrypoint.
# Offline deployment: docker build (online, once) -> docker save -> docker load.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 \
    DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc g++ make \
        openjdk-21-jdk-headless \
        nodejs \
        python3 python3-pip \
        golang-go \
        rustc cargo \
        dotnet-sdk-8.0 \
        time \
        coreutils \
    && rm -rf /var/lib/apt/lists/*

# LeetCode's Python 3 environment ships `sortedcontainers`; without it a correct
# submission using SortedList fails to import and is blamed with a spurious
# Runtime Error. Measured: q2080 (RangeFreqQuery) had 3 such slots.
# Ubuntu 24.04 marks the system interpreter externally managed.
RUN pip3 install --no-cache-dir --break-system-packages sortedcontainers

# LeetCode's C runner provides uthash; bundle the single header ourselves.
COPY uthash.h /usr/include/uthash.h

# Offline NuGet: clear all package sources. Judged projects have zero
# PackageReferences, so restore completes instantly with no network access.
RUN mkdir -p /root/.nuget/NuGet \
    && printf '%s' '<configuration><packageSources><clear /></packageSources></configuration>' \
       > /root/.nuget/NuGet/NuGet.Config

# --- 仓颉 Cangjie -----------------------------------------------------------
# The SDK is a self-contained native toolchain (cjc + runtime + cjpm):
# 268 MB packed / 837 MB on disk. Everything it needs is inside the tarball,
# so judging stays fully offline. The three variables below are exactly what
# the shipped `envsetup.sh` exports; setting them here avoids sourcing a bash
# script for every one of the ~40k judge invocations.
ENV CANGJIE_HOME=/opt/cangjie \
    LD_LIBRARY_PATH=/opt/cangjie/runtime/lib/linux_x86_64_cjnative:/opt/cangjie/tools/lib
ENV PATH=/opt/cangjie/bin:/opt/cangjie/tools/bin:$PATH
COPY vendor/cangjie-sdk-linux-x64-1.0.5.tar.gz /tmp/cangjie-sdk.tar.gz
RUN mkdir -p /opt \
    && tar xzf /tmp/cangjie-sdk.tar.gz -C /opt \
    && rm /tmp/cangjie-sdk.tar.gz \
    # 判题进程以 UID 65534 运行：SDK 必须全局可读可执行
    && chown -R root:root /opt/cangjie \
    && chmod -R a+rX /opt/cangjie \
    && cjc -v

# --- ArkTS ------------------------------------------------------------------
# ArkTS is Huawei's static dialect of TypeScript; the official compiler frontend
# is published as `ohos-typescript` (a TypeScript 4.9.5 fork, pure JS, zero
# runtime deps). Vendoring the npm tarball keeps the image buildable and the
# judge offline; `node bin/tsc` is what DevEco's ets-loader drives as well.
# ArkTS bytecode execution (es2abc + ark_js_vm) needs the 2.2 GB HarmonyOS CLI
# tools and is NOT part of this image -- ArkTS submissions run on node after the
# official frontend compiles them.
COPY vendor/ohos-typescript-4.9.5-r10.tgz /tmp/ohos-typescript.tgz
RUN mkdir -p /opt/arkts/node_modules \
    && tar xzf /tmp/ohos-typescript.tgz -C /opt/arkts/node_modules \
    && mv /opt/arkts/node_modules/package /opt/arkts/node_modules/ohos-typescript \
    && rm /tmp/ohos-typescript.tgz \
    && node /opt/arkts/node_modules/ohos-typescript/bin/tsc --version

WORKDIR /w
COPY judge_exec.sh /judge_exec.sh
RUN chmod +x /judge_exec.sh

# No default user: the image runs disposable containers with --network none and
# cgroup limits applied by the runner. Sources are mounted read-write at /w.
# The runner calls /judge_exec.sh explicitly (no ENTRYPOINT, so `bash -c` overrides work).
