#!/usr/bin/env bash
set -euo pipefail

pynq_source="${PYNQ_REMOTE_SOURCE:-}"
if [[ -z "${pynq_source}" ]]; then
    echo "Set PYNQ_REMOTE_SOURCE to the PYNQ.remote PYNQ checkout." >&2
    exit 1
fi
if [[ ! -f "${pynq_source}/setup.py" ]]; then
    echo "PYNQ.remote source not found at ${pynq_source}." >&2
    echo "Set PYNQ_REMOTE_SOURCE to the PYNQ checkout." >&2
    exit 1
fi

python3 -m venv .venv
PYNQ_REMOTE=1 .venv/bin/pip install -e "${pynq_source}" -r requirements.txt
.venv/bin/python -m ipykernel install \
    --prefix .venv --name pynq-helloworld --display-name "PYNQ-HelloWorld"

echo "Host environment ready. Run:"
echo "  source .venv/bin/activate"
echo "  jupyter lab"
