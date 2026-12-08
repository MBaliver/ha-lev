#!/bin/sh
# Cross-compile lev-painel (static, ARMv7) with KOReader's Bookeen toolchain image.
set -e
cd "$(dirname "$0")"
podman run --rm --userns=keep-id -v "$PWD:/src:Z" -w /src docker.io/koreader/kobookeen:5.0.0-22.04 \
    /opt/x-tools/bin/arm-bookeen-linux-gnueabi-gcc -O2 -Wall -Wextra -static -s \
    -o lev-painel lev-painel.c
file lev-painel 2>/dev/null || ls -l lev-painel
