# Running the complete experiment suite

Formal performance tests use deterministic synthetic frames or prepared image
datasets. The USB webcam is demonstration-only; its complete setup and usage are
contained in `resizer_remote_cam.ipynb`.

Run Classic and PYNQ.remote sequentially because both control the same FPGA.
Use the same overlay hash, prepared dataset manifest, resolutions, frame count,
warmup and polling interval. Every measured image test uses at least 30 frames.

## Workstation and PYNQ.remote

```bash
cd /workspace/phd/PYNQ-HelloWorld
source .venv/bin/activate
export PYNQ_REMOTE_DEVICES=192.168.2.197
export PYNQ_HELLOWORLD_BOARD=RFSoC4x2
export PYNQ_HELLOWORLD_MODE=remote
```

Restart the Python kernel before any notebook overlay load. Reboot the board
before the repeated overlay test; its runner starts a fresh Python process for
every normal `Overlay(path)` call.

```bash
python scripts/run_overlay_benchmark.py --frames 30 --warmup 3 \
    --cache-state cold-after-reboot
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

On the board, activate the native PYNQ environment and stop the remote service:

```bash
cd /home/xilinx/PYNQ-HelloWorld
source /usr/local/share/pynq-venv/bin/activate
unset PYNQ_REMOTE_DEVICES
export PYNQ_HELLOWORLD_MODE=local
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
