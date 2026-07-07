#!/usr/bin/env bash
set -euo pipefail

IMAGE_NAME="${IMAGE_NAME:-taxi-test:verilator-5.046}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "$#" -eq 0 ]; then
    set -- "tox -- -n auto --verbose"
fi

docker_env=()
if [ -n "${TESTCASE:-}" ]; then
    docker_env+=(-e "TESTCASE=$TESTCASE")
fi
if [ -n "${WAVES:-}" ]; then
    docker_env+=(-e "WAVES=$WAVES")
fi

docker run --rm --shm-size="${SHM_SIZE:-2g}" \
    -v "$SCRIPT_DIR":/workspace \
    -w /workspace \
    --entrypoint /bin/bash \
    "${docker_env[@]}" \
    "$IMAGE_NAME" \
    -lc "$*"
