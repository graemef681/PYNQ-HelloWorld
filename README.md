# PYNQ-HelloWorld

A USB webcam and synthetic RGB image-resizing demo for **PYNQ.remote** on
**ZCU104** and **RFSoC4x2**. A workstation sends fixed-size RGB frames to the
board's FPGA and displays the half-size result in Jupyter. Start/Stop controls
provide a sequential live view; there is no image-upload mode.

The primary workflow assumes a PYNQ.remote image on the board. Clearly labelled
classic PYNQ instructions below run the same notebooks locally using the board
image's native Python environment. This also lets the same RFSoC4x2 compare
classic PYNQ with PYNQ.remote under the current network conditions.

![](./demo.png)

## PYNQ.remote setup — default workflow

1. Boot a PYNQ.remote image for ZCU104 or RFSoC4x2 and connect the board and
   workstation to the network. The remote server must be reachable on TCP 7967.
2. Clone this repository on the workstation and provide a PYNQ.remote-enabled
   PYNQ source checkout for the host installation.
3. For ZCU104, use the provided matching `resizer.bit` and `resizer.hwh` pair.
   For RFSoC4x2, build the overlay with Vivado 2025.2 using the instructions
   below; RFSoC4x2 binaries are not hosted in this repository. Place the pair
   together under `overlays/<board>/` in the workstation clone.

```sh
git clone https://github.com/graemef681/PYNQ-HelloWorld.git
cd PYNQ-HelloWorld
export PYNQ_REMOTE_SOURCE=/path/to/PYNQ.remote/applications/PYNQ
./scripts/setup_host.sh
source .venv/bin/activate
export PYNQ_REMOTE_DEVICES=<board-IP-or-hostname>
export PYNQ_HELLOWORLD_BOARD=RFSoC4x2  # or ZCU104
jupyter lab
```

`setup_host.sh` creates `.venv` with JupyterLab, webcam/plotting dependencies,
and the **PYNQ-HelloWorld** kernel. On the development workstation its default
PYNQ source is `/workspace/phd/PYNQ.remote-dev/applications/PYNQ`; set
`PYNQ_REMOTE_SOURCE` elsewhere. Activate `.venv` again before later sessions.

The first notebook cell calls `helloworld_config.configure()` before importing
PYNQ and reports the mode, board and overlay. `PYNQ_REMOTE_DEVICES` selects remote
execution; without it, a classic board is detected from its device tree.
`PYNQ_HELLOWORLD_MODE=local|remote` can explicitly select a mode, and
`PYNQ_HELLOWORLD_OVERLAY=/absolute/path/resizer.bit` selects an explicit overlay.
Restart the kernel when changing targets. See [overlay deployment](overlays/README.md)
for the host-versus-board file locations.

## Classic PYNQ — local execution on the board

Use the board image's native PYNQ 4.0 Python environment. Clone this repository
onto the board, then run:

```sh
cd PYNQ-HelloWorld
source /usr/local/share/pynq-venv/bin/activate
./scripts/setup_classic_board.sh
unset PYNQ_REMOTE_DEVICES
export PYNQ_HELLOWORLD_MODE=local
```

Keep this environment active when running `scripts/run_characterization.py`
from SSH; use `sudo -E env PATH="$PATH"` before that command so overlay loading
has root access without losing the PYNQ/XRT paths. The board Jupyter service
already uses the same PYNQ environment.

Enter the image's `xilinx` password if `sudo` prompts. The script registers the
**PYNQ-HelloWorld** kernel in the board Jupyter environment and checks notebook
dependencies. It does not replace native PYNQ. The classic image's Jupyter
service runs as root, which is required for overlay clock/MMIO access.

For RFSoC4x2, build the overlay with Vivado 2025.2 first, then copy the generated
`resizer.bit` and `resizer.hwh` from the build workstation into the board clone:

```sh
./scripts/deploy_overlay.sh xilinx@192.168.2.197 PYNQ-HelloWorld RFSoC4x2
```

For ZCU104, deploy the provided matching pair instead. Substitute the target
address and `ZCU104` when appropriate. Open the clone's
`pynq_helloworld/notebooks/` directory through the board Jupyter server, select
**PYNQ-HelloWorld**, and run the notebooks. The device tree normally supplies
the board name; `PYNQ_HELLOWORLD_BOARD` can override it.

### Classic PYNQ with a PYNQ.remote server installed

The RFSoC4x2 at `192.168.2.197` also has the cross-compiled server and its isolated
runtime libraries in `/opt/pynq-remote/`. Its `pynq-remote.service` listens on TCP
7967 and starts at boot. Check it over SSH with:

```sh
sudo systemctl status pynq-remote
sudo journalctl -u pynq-remote -f
```

For a classic measurement, run the notebook in the board Jupyter environment
with `PYNQ_REMOTE_DEVICES` unset. For a remote measurement, run it in the
workstation `.venv` with `PYNQ_REMOTE_DEVICES=192.168.2.197` and
`PYNQ_HELLOWORLD_BOARD=RFSoC4x2`. Run these measurements sequentially: both
processes control the same FPGA and DMA resources. Finish and close one run
before the other reloads the overlay.

## Notebook workflow and measurements

Select the **PYNQ-HelloWorld** kernel. The simple notebooks are the everyday
workflow on `main`; the `testing` branch is for later campaign scripts, network
condition sweeps, captured datasets and generated reports.

| Notebook | Purpose |
|---|---|
| `resizer_remote_cam.ipynb` | Live webcam input and FPGA output, displayed FPS and per-frame latency/throughput history. |
| `resizer_characterization.ipynb` | Changing synthetic frames, classic/remote processing, RPC/buffer/MMIO measurements and saved run files. |
| `resizer_image_dataset.ipynb` | Matching real images at several sizes, payload scaling, stage timing and saved datasets. |
| `resizer_results_analysis.ipynb` | Offline classic/remote comparisons and exploded timing-budget plots from saved runs. |
| `resizer_paper_results.ipynb` | Reviewer-aligned overlay, MMIO, application and network figures from raw result directories. |
| `resizer_resolution_sweep.ipynb` | Synthetic RGB payload scaling, reusable buffers, FPS, latency, tables and plots. |
| `resizer_pipeline_profile.ipynb` | Camera capture, colour conversion, resize/DMA and JPEG stage timings. |
| `resizer_rpc_study.ipynb` | Current RPC methods/counts and the proposed four-RPC DMA-driver projection. Remote mode only. |
| `resizer_network_conditions.ipynb` | Per-frame and summary measurements labelled with network conditions. Remote mode only. |
| `resizer_benchmark.ipynb` | Combined resolution, pipeline and RPC experiments. |

For the repeatable command-line equivalent, use `scripts/run_characterization.py`.
See [benchmarking](docs/benchmarking.md) for setup, parameters and result fields,
[data flow](docs/data-flow.md) for the DMA/RPC boundary, and the
[timing model](docs/timing-model.md) for the exploded pipeline budget and its
attribution limits.
The [TECS revision experiment matrix](docs/paper-experiments.md) maps every
paper-facing test and figure to the relevant reviewer comments.

Recorded ZCU104 results in existing notebooks are historical examples, not
measurements of the current board or network. Run the cells to regenerate them.
The four-RPC comparison is a projection in which each transfer or wait driver
call maps to one RPC; it is not a measurement of an implemented replacement
driver. Count the actual RPCs for each run rather than assuming a fixed count.

The controlled comparison uses the same changing RGB `uint8` frames, dimensions,
frame count and overlay in classic and remote mode. Its processing boundary
starts when a ready RGB frame is handed to the resizer and ends when the resized
output is available to Python. The boundary includes buffer population, DMA
control/completion, accelerator control and output synchronization. Buffer
allocation and overlay download are setup costs and should be reported
separately from steady-state frame processing.

```text
synthetic: changing RGB frame ────────────────────────────┐
webcam:    capture → BGR-to-RGB conversion/normalisation ──┤
                                                        ↓
                    RGB input → DMA/FPGA resize → RGB output
                                                        ↓
webcam display:                              JPEG → widget → browser
```

The remote path additionally transports input/output buffer data and control
RPCs across the network. Report MMIO/control RPC time, buffer-stream RPC time,
RPC method counts and payload bytes alongside the total frame boundary. RPC
timings can overlap or include serialization and transport; their sum is not a
direct measure of FPGA execution time. Raw RGB payload throughput is useful
application data divided by elapsed time, not Ethernet wire throughput.

Synthetic results isolate the processing boundary from camera capture and
display work. Webcam results describe the complete application and therefore
have a lower displayed FPS. Compare classic and remote on the same board for
architectural conclusions; comparing ZCU104 with RFSoC4x2 also changes hardware.

### Results and later network campaigns

Each run writes `results/<run-id>/metadata.json`, `frames.csv`, `summary.csv`,
`rpcs.csv` and `mmio.csv`. Include the board, classic/remote mode, software
versions, overlay identity, frame shape, warmup/measured counts, input/output
payload sizes, timestamps and failure details with each run. Retain raw samples
so FPS, latency percentiles, frame-time jitter and useful-data throughput can be
recalculated and plotted. Keep large campaign datasets and generated reports on
`testing`, with a small manifest that describes each run.

The network-condition parameters are **latency, jitter, packet loss and bandwidth**
(`delay_ms`, `jitter_ms`, `loss_pct`, `bandwidth_mbit`). They label externally
applied conditions for now. Record requested settings and independently observed
network conditions, with the shaping interface/direction and tool version. A
baseline means the current network without deliberately added impairment, not
zero latency or zero loss. Application/RPC failures are not packet-loss
measurements; TCP retransmissions may hide loss while increasing frame latency.

## USB webcam — classic and remote

A compatible USB UVC webcam can plug directly into a supported board's USB host
port and run this demo using classic PYNQ. Confirm the camera enumerates before
opening the notebook:

```sh
lsusb
ls -l /dev/video*
```

OpenCV captures on the machine running the notebook kernel. With classic PYNQ,
attach the webcam to the board. With the default workstation PYNQ.remote
workflow, attach it to the workstation. A camera attached to the board is not
automatically forwarded to a remote workstation kernel. The browser may be on
a third machine without changing where capture occurs.

1. Run the setup/UI cells and click **Snapshot** to test one frame.
2. Check colours and the initial 640×480 input / 320×240 output dimensions.
3. Click **Start** for repeated capture → resize → display.
4. Click **Stop** to finish the current frame and pause; Start reuses the buffers.
5. Run `await ui.close()` before replacing the UI or changing dimensions.

The `fps` setting caps updates; it does not guarantee a video rate. Displayed
FPS includes capture, RGB conversion, JPEG encoding and notebook updates in
addition to the processing boundary. Synthetic testing needs no webcam.

## DMA lifecycle and debugging

The implementation uses single-shot accelerator starts (`0x01`), fixed
dimensions and one reusable input/output buffer pair. It arms receive DMA
before sending input and starts the next frame after both DMA channels and the
accelerator finish. PYNQ's `wait()` performs receive-cache invalidation,
including remote-to-host synchronization.

Errors and deadlines stop the loop and show a traceback. After an uncertain
DMA/RPC failure, allocations remain retained and retry is blocked. **Stop/reset
the board before restarting the kernel and reloading the overlay.** A kernel
restart alone does not establish that DMA stopped. Do not manually free active
buffers or clear the fault latch. Reconnect the webcam and restart the kernel
after a camera timeout.

Input dimensions must be even and within 3840×2160; output is half-size and its
RGB byte count must be divisible by four. DMA buffers must lie in the lower
2 GiB of PS DDR mapped by these overlays. Start with 640×480.

Run the mocked lifecycle tests without a board after activating the host venv:

```sh
python -m unittest discover -s tests -v
```

## Supported boards and Vivado 2025.2 build

The supported targets are **ZCU104** and **RFSoC4x2**. Source Vivado 2025.2's
`settings64.sh` before building. RFSoC4x2 uses `xczu48dr-ffvg1517-2-e` and the
Real Digital board part `realdigital.org:rfsoc4x2:part0:1.0`. Install the
[Real Digital board files](https://github.com/RealDigitalOrg/RFSoC4x2-BSP/tree/master/board_files)
if that board part is unavailable. Its preset supplies DDR/peripheral
configuration; this overlay uses the PS and PL without RF converter IP.

The exported `xilinx.com:hls:resize_accel:1.0` IP must be available under
`boards/ip`; the build expects
`boards/ip/resize/resize/impl/ip/component.xml`. Its supported families must
include `zynquplusRFSOC` for RFSoC4x2. Prepare the exported HLS IP before running
the block-design commands; see [the HLS sources](boards/ip/README.md).

```sh
# Create and validate only the block design:
make -C boards/RFSoC4x2/resizer block_design

# Build the bitstream and check routed timing:
make -C boards/RFSoC4x2/resizer
```

Set `VIVADO=/path/to/Vivado/2025.2/bin/vivado` to select an executable. The build
produces `resizer.bit` and `resizer.hwh` in the board's `resizer` directory.
`make clean` there removes the generated Vivado project, including GUI edits.
Both targets map the lower 2 GiB of PS DDR for runtime DMA buffers.
The provided ZCU104 `.bit`/`.hwh` pair can be used without rebuilding. RFSoC4x2
users must build and deploy their own pair; its binaries are not hosted.

## License

**PYNQ** License: [BSD 3-Clause License](https://github.com/Xilinx/PYNQ/blob/master/LICENSE)
