#!/usr/bin/env bash
set -euo pipefail

# Run inside a repository clone on a classic PYNQ 4.0 image. Keep the image's
# board-native PYNQ installation. The notebooks add their repository helpers to
# sys.path directly, avoiding pynqutils' package-time overlay download hook.
PYNQ_PYTHON=/usr/local/share/pynq-venv/bin/python
sudo -E "$PYNQ_PYTHON" -m ipykernel install --sys-prefix \
    --name pynq-helloworld --display-name "PYNQ-HelloWorld"
mkdir -p "overlays/ZCU104" "overlays/RFSoC4x2"

"$PYNQ_PYTHON" - <<'PY'
import importlib.util
required = ("cv2", "ipywidgets", "matplotlib", "numpy", "pandas", "PIL", "pynq")
missing = [name for name in required if importlib.util.find_spec(name) is None]
if missing:
    print("Missing optional notebook packages:", ", ".join(missing))
    print("Install them for the full notebook suite before launching Jupyter.")
else:
    print("All notebook Python dependencies are available.")
PY

cat <<'EOF'
Repository installed for local PYNQ execution.

Place the matching resizer.bit and resizer.hwh pair in overlays/<board>/.
The ZCU104 pair is provided; build the RFSoC4x2 pair with Vivado 2025.2.

Then open pynq_helloworld/notebooks/resizer_resolution_sweep.ipynb using the
board's Jupyter server. The notebooks auto-detect local RFSoC4x2 execution.
The live webcam notebook requires a webcam connected to this board.
EOF
