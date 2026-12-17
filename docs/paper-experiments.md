# TECS revision experiments

This suite is organised by reviewer comment and keeps raw samples separate from
paper figures. All reported tests use at least 30 measured observations after
warmup. Classic PYNQ and PYNQ.remote use the same RFSoC4x2 overlay pair and run
sequentially because they control the same FPGA.

## Reviewer-to-evidence matrix

| Comments | Evidence produced | Command/notebook |
|---|---|---|
| 1.2, 4.7 | Repeated overlay metadata parsing, object construction, device download and total load | `run_overlay_benchmark.py`, `resizer_paper_results.ipynb` |
| 1.3, 4.2-4.4 | Raw MMIO read/write distribution, cached driver lookup, ICMP RTT and polling rate | `run_mmio_benchmark.py`, `resizer_paper_results.ipynb` |
| 2.1-2.2, 3.4 | End-to-end changing-image resize, FPS, latency and exploded host/DMA/RPC budget | `run_characterization.py`, `resizer_characterization.ipynb` |
| 3.2 | Counts, versions, overlay hash, raw rows, warmup and network metadata | every result directory |
| 4.9 | Repeated application FPS/latency under the paper's delay, jitter, loss and rate points | `run_network_campaign.py` |
| 4.1 (first stage) | Matching fixed image sets, FPGA resize and payload scaling | `prepare_image_dataset.py`, `run_image_dataset.py`, `resizer_image_dataset.ipynb` |
| 4.1 (later) | One identical host classifier applied to resized images | reserved extension of the image pipeline |

The new application results do not replace the paper's generic ZCU104 gRPC
streaming experiment. They are an RFSoC4x2 application case study with RGB
payloads and must be labelled separately.

## Runtime setup

Create the workstation environment once with `scripts/setup_host.sh` on Linux
or `scripts/setup_host.ps1` on Windows, following [host setup](host-setup.md).
Then activate the normal PYNQ.remote environment:

```sh
source .venv/bin/activate
export PYNQ_REMOTE_DEVICES=<board-address>
export PYNQ_HELLOWORLD_BOARD=RFSoC4x2
```

On Classic PYNQ, use the board environment and root access while preserving its
PYNQ/XRT path:

```sh
source /usr/local/share/pynq-venv/bin/activate
sudo -E env -u PYNQ_REMOTE_DEVICES PATH="$PATH" PYNQ_HELLOWORLD_MODE=local COMMAND
```

Stop `pynq-remote.service` while Classic PYNQ owns the FPGA, then restart it.
For the overlay-loading comparison, power-cycle the board between the complete
remote and Classic campaigns. A fresh Python process clears host interpreter
state but does not clear target XRT/FPGA-manager state left by the other mode.

## Overlay loading: comments 1.2 and 4.7

```sh
python scripts/run_overlay_benchmark.py --frames 30 --warmup 3
```

Each warmup and measured repetition starts a fresh Python process for both
Classic PYNQ and PYNQ.remote, equivalent to restarting the Jupyter kernel before
running the load cell. Each child runs the normal `Overlay(path)` call used in
the notebook. Wrappers measure path setup, metadata parsing, host-side object and
clock setup before the device call, device download, post-download work and the
complete constructor without changing its control flow.

Each child load has a 120-second timeout. If the board or runtime disappears,
the result is retained with `status: incomplete`, the completed row count and
the failing load index. The paper notebook uses only complete runs with the
normal `Overlay(path)` boundary.

The default campaign is explicitly `warm-runtime`: parser metadata and the
remote firmware upload may be cached. A cold-after-reboot run is a different
estimand and must be kept in a separate result directory. The following cannot
be separated from the host without server tracing and remain blank: remote
upload, server queue/handler, PYNQ.cpp, and FPGA-manager programming time. The
paper's 0.71 s PYNQ.cpp result is still a non-equivalent programming-only
reference and should not be stacked into this Python decomposition.

The runner writes every completed measured load immediately. Repeated Classic
reconfiguration has previously left the RFSoC4x2 unreachable, so collect its
kernel/serial log and use a board watchdog or reboot-separated repetitions for
the paper campaign. Do not treat a requested 30-load run as complete unless
`metadata.json` says `status: complete` and the CSV contains all 30 rows.

## MMIO and polling: comments 1.3 and 4.2-4.4

```sh
python scripts/run_mmio_benchmark.py --samples 1000 --warmup 100 \
  --poll-reads 100 --poll-repetitions 30
```

Overlay loading occurs once and is recorded but excluded from every MMIO sample.
This directly corrects the ambiguous timed-boundary description beside Table 1.
Remote results also record ICMP RTT. Client-observed MMIO time cannot by itself
separate gRPC codec, transport, server dispatch, PYNQ.cpp and AXI access; those
columns require correlated server instrumentation. Polling rate demonstrates
the practical cost discussed in comments 1.3 and 4.4.

## Resizer application: comments 2.1-2.2 and 3.4

```sh
python scripts/run_characterization.py --frames 30 --warmup 5 \
  --resolutions 160x120,320x240,640x480 --condition baseline
```

The timer begins with generation of a changing RGB frame and ends when the
resized host array is available. `frames.csv` separates generation, host copies,
DMA/control calls, polling, waits/output synchronisation, and complete pipeline
latency. RPC observations are nested within those stages and are not added again.

## Network campaign: comment 4.9

The supplied condition file uses the paper's bandwidth, delay, jitter and loss
points. Preview the campaign first:

```sh
python scripts/run_network_campaign.py --dry-run --repetitions 5
```

On a dedicated host-to-board interface, `--apply-netem --interface IFACE`
applies host-egress conditions and records the exact `tc` qdisc text. This is
one-way shaping, not the paper's claimed symmetric impairment. Symmetric tests
must apply and record the corresponding board-egress qdisc as well. The runner
deletes the host root qdisc on exit, so do not use it on an interface carrying
unrelated traffic or an existing qdisc configuration.

## Later ML and SDR claims

The ML extension should use a fixed, redistributable image manifest and the same
host classifier for both software-resize and FPGA-resize paths. Record decode,
resize, host-to-accelerator copy, inference, result and end-to-end timing, plus
classification agreement. Model load and overlay load remain setup costs.

For SDR, cite and precisely scope the RFSoC4x2 PYNQ.remote spectrum-analyser
tutorial and other executed SDR examples. They demonstrate compatibility; they
do not provide performance evidence unless the same reproducible timing and
network metadata are collected.
