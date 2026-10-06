# Local judge image: 8 language toolchains + judge entrypoint.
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

WORKDIR /w
COPY judge_exec.sh /judge_exec.sh
RUN chmod +x /judge_exec.sh

# No default user: the image runs disposable containers with --network none and
# cgroup limits applied by the runner. Sources are mounted read-write at /w.
# The runner calls /judge_exec.sh explicitly (no ENTRYPOINT, so `bash -c` overrides work).
