# Running the complete experiment suite

Formal performance tests use deterministic synthetic frames or prepared image
datasets. The USB webcam is demonstration-only; its complete setup and usage are
contained in `resizer_remote_cam.ipynb`.

Run Classic and PYNQ.remote sequentially because both control the same FPGA.
Use the same overlay hash, prepared dataset manifest, resolutions, frame count,
warmup and polling interval. Every measured image test uses at least 30 frames.

## Execution selection

The normal flow has no application mode switch. `PYNQ_REMOTE_DEVICES` must be
set before importing `pynq`: when it contains a target address, PYNQ.remote is
used. Classic PYNQ runs on the board and must not execute that assignment. Its
absence lets the local device tree select the board. Restart the kernel after
changing environment variables or targets.

Classic PYNQ always runs on the board's Linux image. The PYNQ.remote client,
dataset preparation, result analysis and JupyterLab can run on a Linux or
Windows host. Use `pathlib`/repository-relative paths in notebooks rather than
hard-coded slash-separated paths.

## Linux workstation and PYNQ.remote

On the first run, create the environment with `setup_host.sh`. See
[host setup](host-setup.md) for what it installs.

```bash
cd /path/to/PYNQ-HelloWorld
export PYNQ_REMOTE_SOURCE=/path/to/PYNQ.remote/applications/PYNQ
./scripts/setup_host.sh
source .venv/bin/activate
export PYNQ_REMOTE_DEVICES=<board-address>
export PYNQ_HELLOWORLD_BOARD=RFSoC4x2
```

Restart the Python kernel before any notebook overlay load. Reboot the board
before Test 1; its runner starts a fresh Python process for every normal
`Overlay(path)` call.

### Test 1: repeated overlay loading

```bash
python scripts/run_overlay_benchmark.py --frames 30 --warmup 3 \
    --cache-state cold-after-reboot
```

### Test 2: MMIO and polling

```bash
python scripts/run_mmio_benchmark.py
```

### Test 3: changing synthetic images

```bash
python scripts/run_characterization.py --frames 30 --warmup 5 \
    --resolutions 160x120,320x240,640x480,1280x720,1920x1080 \
    --condition baseline
```

### Test 4: prepared real images

Prepare `datasets/prepared` as described below before running this test.

```bash
python scripts/run_image_dataset.py datasets/prepared --frames 30 --warmup 5 \
    --resolutions 160x120,320x240,640x480,1280x720,1920x1080
```

### Run all baseline tests

Reboot the target first and ensure `datasets/prepared` exists. This stops at the
first failure while preserving results already written by completed tests.

```bash
set -e
python scripts/run_overlay_benchmark.py --frames 30 --warmup 3 --cache-state cold-after-reboot
python scripts/run_mmio_benchmark.py
python scripts/run_characterization.py --frames 30 --warmup 5 \
    --resolutions 160x120,320x240,640x480,1280x720,1920x1080 \
    --condition baseline
python scripts/run_image_dataset.py datasets/prepared --frames 30 --warmup 5 \
    --resolutions 160x120,320x240,640x480,1280x720,1920x1080
```

After the baseline is complete, inspect the planned network conditions and run
at least three repetitions. `--interface` must be the dedicated board-facing
host interface; `--apply-netem` changes its egress qdisc and requires sudo.

```bash
cat experiments/network_conditions.json
python scripts/run_network_campaign.py --dry-run --repetitions 5 --frames 30
python scripts/run_network_campaign.py --apply-netem --interface <interface> \
    --repetitions 5 --frames 30 --warmup 5 \
    --resolutions 160x120,320x240,640x480
```

The campaign removes its qdisc in a `finally` block. Verify `tc -s qdisc` before
and after the run, and do not shape an interface used for unrelated access.
Linux `tc netem` is not available natively on Windows. For Windows-host network
experiments, apply impairment on a Linux bridge/router or another external
network emulator and run the campaign without `--apply-netem`, recording the
external settings in the result metadata.

## Windows workstation and PYNQ.remote

Run the same Python scripts from PowerShell. Create and activate the environment:

```powershell
cd C:\path\to\PYNQ-HelloWorld
$env:PYNQ_REMOTE_SOURCE = "C:\path\to\PYNQ.remote\applications\PYNQ"
.\scripts\setup_host.ps1
.\.venv\Scripts\Activate.ps1
$env:PYNQ_REMOTE_DEVICES = "<board-address>"
$env:PYNQ_HELLOWORLD_BOARD = "RFSoC4x2"
```

Then run any individual test above with Windows path separators. To run all
baseline tests, reboot the target first, ensure `datasets\prepared` exists, and
use:

```powershell
$ErrorActionPreference = "Stop"
python scripts\run_overlay_benchmark.py --frames 30 --warmup 3 --cache-state cold-after-reboot
python scripts\run_mmio_benchmark.py
python scripts\run_characterization.py --frames 30 --warmup 5 `
    --resolutions 160x120,320x240,640x480,1280x720,1920x1080 `
    --condition baseline
python scripts\run_image_dataset.py datasets\prepared --frames 30 --warmup 5 `
    --resolutions 160x120,320x240,640x480,1280x720,1920x1080
```

The MMIO benchmark selects the correct Windows or Unix `ping` arguments.
Overlay, MMIO, synthetic/image campaigns and analysis are host-portable. Only
the included automatic network impairment uses Linux-specific `tc netem`.

## Prepared image data

Put an STL-10 export, another public dataset, or replaceable images in
`datasets/source`, then create matching, manifest-hashed resolution sets once:

```bash
python scripts/prepare_image_dataset.py datasets/source datasets/prepared \
    --limit 100 \
    --resolutions 160x120,320x240,640x480,1280x720,1920x1080 \
    --policy letterbox
```

Copy the complete `datasets/prepared` directory to the Classic board. Do not
regenerate it independently: both modes must use the same metadata, manifest
and image hashes.

## Classic PYNQ

On the first run, register the repository kernel with
`scripts/setup_classic_board.sh`. Then activate the native PYNQ environment and
stop the remote service:

```bash
cd ~/PYNQ-HelloWorld
source /usr/local/share/pynq-venv/bin/activate
./scripts/setup_classic_board.sh
unset PYNQ_REMOTE_DEVICES
export PYNQ_HELLOWORLD_BOARD=RFSoC4x2
sudo systemctl stop pynq-remote
```

Reboot before the overlay campaign, then run the same commands through the
native environment:

```bash
sudo -E env -u PYNQ_REMOTE_DEVICES PATH="$PATH" python \
    scripts/run_overlay_benchmark.py --frames 30 --warmup 3 \
    --cache-state cold-after-reboot
sudo -E env -u PYNQ_REMOTE_DEVICES PATH="$PATH" python \
    scripts/run_mmio_benchmark.py
sudo -E env -u PYNQ_REMOTE_DEVICES PATH="$PATH" python \
    scripts/run_characterization.py --frames 30 --warmup 5 \
    --resolutions 160x120,320x240,640x480,1280x720,1920x1080 \
    --condition baseline
sudo -E env -u PYNQ_REMOTE_DEVICES PATH="$PATH" python \
    scripts/run_image_dataset.py datasets/prepared --frames 30 --warmup 5 \
    --resolutions 160x120,320x240,640x480,1280x720,1920x1080
sudo systemctl start pynq-remote
```

Copy each `results/<run-id>/` directory back to the workstation. Never combine
rows from different runs without retaining their metadata.

## Analysis and graphs

Start `jupyter lab` from the workstation virtual environment, then use:

- `resizer_image_dataset.ipynb` for image payload scaling.
- `resizer_results_analysis.ipynb` for Classic/remote stage comparisons.
- `resizer_paper_results.ipynb` for overlay, MMIO, application and network
  figures; incomplete overlay campaigns are excluded.
- `resizer_rpc_study.ipynb` for current calls and the four-RPC projection.
- `resizer_network_conditions.ipynb` for latency, jitter, loss and bandwidth.

Edit analysis cells when changing grouping, error bars, graph style or output;
do not edit raw results. Save paper figures as PDF and 300-dpi PNG under
`results/figures/`.

## Software checks

These do not use a board:

```bash
python -m unittest discover -s tests -v
python -m compileall -q pynq_helloworld scripts
```
