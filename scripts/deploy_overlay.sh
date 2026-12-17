#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 ]]; then
    echo "Usage: $0 <user@board-address> [remote-repository] [board]" >&2
    exit 1
fi
target="$1"
remote_repo="${2:-PYNQ-HelloWorld}"
board="${3:-RFSoC4x2}"
local_overlay="boards/${board}/resizer"
remote_overlay="${remote_repo}/overlays/${board}"

if [[ ! -f "${local_overlay}/resizer.bit" || ! -f "${local_overlay}/resizer.hwh" ]]; then
    echo "Missing ${local_overlay}/resizer.bit or resizer.hwh; build the overlay first." >&2
    exit 1
fi

ssh "${target}" "mkdir -p '${remote_overlay}'"
scp "${local_overlay}/resizer.bit" "${local_overlay}/resizer.hwh" "${target}:${remote_overlay}/"
echo "Deployed ${board} overlay to ${target}:${remote_overlay}"
