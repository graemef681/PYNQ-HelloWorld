# PYNQ-HelloWorld

A USB webcam demo that sends fixed-size RGB frames to a remote PYNQ FPGA for
resizing and displays the results in a Jupyter notebook. Start/Stop controls
provide a sequential pseudo-live view. There is no image upload mode.

![](./demo.png)

## Setup

The repository supports a workstation controlling a PYNQ.remote board and
local execution on a classic PYNQ 4.0 board. The USB webcam must be connected
to the machine running the notebook kernel.

For workstation/PYNQ.remote execution:

```sh
cd /workspace/phd/PYNQ-HelloWorld
./scripts/setup_host.sh
source .venv/bin/activate
jupyter lab
```

`setup_host.sh` uses the editable PYNQ 4.0.0 checkout at
`/workspace/phd/PYNQ.remote-dev/applications/PYNQ`. Set `PYNQ_REMOTE_SOURCE`
when it lives elsewhere. The resulting `.venv` contains JupyterLab, webcam and
plotting dependencies, and the **PYNQ-HelloWorld** kernel.

For local execution after cloning onto a classic PYNQ board:

```sh
git clone -b Remote_HelloWorld https://github.com/graemef681/PYNQ-HelloWorld.git
cd PYNQ-HelloWorld
./scripts/setup_classic_board.sh
```

Enter the classic image's `xilinx` password if `sudo` prompts. The kernel is
installed into the board Jupyter environment because its notebook service runs
as root.

Keep the board image's native PYNQ installation. From the build host, deploy
the ignored overlay binaries into the clone:

```sh
./scripts/deploy_overlay.sh petalinux@192.168.2.197 PYNQ-HelloWorld RFSoC4x2
```

The notebooks auto-detect local execution from the board device tree. For
PYNQ.remote execution, set the standard remote-device variable and board before
launching Jupyter:

```sh
export PYNQ_HELLOWORLD_MODE=remote
export PYNQ_REMOTE_DEVICES=<remote-IP-or-hostname>
export PYNQ_HELLOWORLD_BOARD=<board-name>
```

`PYNQ_HELLOWORLD_OVERLAY` can select an explicit `.bit` file. Local RFSoC4x2
execution looks first in `overlays/RFSoC4x2/`. Its live webcam notebook requires
a webcam attached to the RFSoC4x2; synthetic benchmarks do not.

## Notebook workflow

Run these notebooks in order, selecting the **PYNQ-HelloWorld** kernel:

1. `resizer_remote_cam.ipynb` — live C920 input and FPGA output, with displayed
   FPS as the main metric and extractable latency/throughput history.
2. `resizer_resolution_sweep.ipynb` — measured FPS versus resolution and raw
   RGB payload, with tables and plots.
3. `resizer_pipeline_profile.ipynb` — camera, colour conversion, DMA/RPC and
   JPEG stage timings.
4. `resizer_rpc_study.ipynb` — measured 43-call path versus the proposed
   four-RPC DMA driver, including projected speedup graphs.
5. `resizer_network_conditions.ipynb` — FPS, latency distribution, jitter,
   throughput and failures under controlled delay, loss and bandwidth limits.

The benchmark notebooks contain the measured ZCU104 baseline as Markdown and
executable cells to regenerate tables and graphs. The network notebook can
export per-frame and summary CSV files for further analysis.
`resizer_benchmark.ipynb` provides the resolution, stage and RPC experiments in
one combined notebook when a single report is more convenient.

Build or deploy a matching `resizer.bit` and `resizer.hwh`, then open
`pynq_helloworld/notebooks/resizer_remote_cam.ipynb`. Its first cell calls
`helloworld_config.configure()` before importing PYNQ and reports the selected
local/remote mode, board and overlay. Restart the kernel when changing targets.

## Using the webcam

1. Run the setup and UI cells, then click **Snapshot** to test a single frame.
2. Check the image colours and the 640×480 input / 320×240 output dimensions.
3. Click **Start** for repeated capture → transfer → resize → display.
4. Click **Stop** to finish the current frame and pause. Start resumes with the
   same buffers. The notebook includes an optional 100-frame check.
5. Run `await ui.close()` before replacing a healthy UI or changing dimensions.

The update rate includes network traffic and display encoding. The `fps` setting
caps updates; it is not a guaranteed video rate. OpenCV captures on the kernel
host, which may differ from the computer running your browser.

## DMA lifecycle and debugging

The old UI wrote `0x81` to the accelerator, enabling auto-restart, while allocating
new buffers and potentially changing dimensions on every run. The reference
`origin/master` edge notebook also uses auto-restart, but programs dimensions
once and reuses the buffers. The webcam implementation now uses single-shot
`0x01` starts, fixed dimensions and one reusable input/output buffer pair.

Each capture is normalized to the configured RGB dimensions. The receive DMA
is armed before sending input, and the next frame starts only after both DMA
channels and the accelerator finish. PYNQ's `wait()` is then called to perform
its receive-cache invalidation, including remote-to-host synchronization.

Errors and deadlines stop the loop and show a traceback. After an uncertain
DMA/RPC failure, buffers remain retained and retry is blocked. **Stop/reset the
remote board before restarting the kernel and reloading the overlay.** A kernel
restart alone does not establish that DMA has stopped. Do not manually free
active buffers or clear the fault latch. Reconnect the camera and restart the
kernel after a camera timeout.

Input dimensions must be even and within 3840×2160; output is half-size, with
its RGB byte count divisible by four. DMA buffers must be within the lower
2 GiB of PS DDR mapped by these overlays. Use 640×480 initially. A ZCU104 at
`192.168.2.249` passed a 100-frame fixed-buffer hardware test. The complete UI
also processed 30 changing 640×480 frames from a Logitech C920 USB webcam into
320×240 FPGA output without a DMA fault, at 18 displayed frames/s. Mocked tests
cover transaction ordering, buffer reuse, synchronization, stop/restart and
errors.

Run the mocked regression tests without a board (with UI dependencies installed):

```sh
python -m unittest discover -s tests -v
```

## Supported Boards

Currently this repository is supporting:

* **Zynq-7000 boards**: Pynq-Z2
* **Zynq Ultrascale boards**: ZCU104, RFSoC4x2

## Building the overlay with Vivado 2025.2

The block design scripts target **Vivado 2025.2** for Pynq-Z2, ZCU104,
and RFSoC4x2. Source your Vivado 2025.2 `settings64.sh` before building.
The RFSoC4x2 target uses `xczu48dr-ffvg1517-2-e` and the Real Digital
board part `realdigital.org:rfsoc4x2:part0:1.0`. Install the
[Real Digital board files](https://github.com/RealDigitalOrg/RFSoC4x2-BSP/tree/master/board_files)
in Vivado's board repository if that board part is unavailable. Its preset
supplies the board-specific DDR and peripheral configuration; this overlay
uses the PS and programmable logic only, without RF converter IP.

The exported `xilinx.com:hls:resize_accel:1.0` IP must be available under
`boards/ip` (the build expects `boards/ip/resize/resize/impl/ip/component.xml`).
It must support the target device family, including `zynquplusRFSOC` for
RFSoC4x2. The block design update does not migrate the separate HLS build
flow to Vitis 2025.2; prepare the exported IP before running these commands.

```sh
# Create and validate the block design only:
make -C boards/RFSoC4x2/resizer block_design

# Or build the bitstream and check routed timing from a clean project directory:
make -C boards/RFSoC4x2/resizer
```

Substitute `Pynq-Z2` or `ZCU104` to build either existing target. You can
select a specific executable with `VIVADO=/path/to/Vivado/2025.2/bin/vivado`.
The full build produces `resizer.bit` and `resizer.hwh` in the selected
board's `resizer` directory. Before rerunning a build, `make clean` in that
directory removes the generated Vivado project (including any GUI edits).
The RFSoC4x2 DMA maps the lower 2 GiB of PS DDR, as on ZCU104; runtime DMA
buffers must be allocated within that range.

## License

**PYNQ** License : [BSD 3-Clause License](https://github.com/Xilinx/PYNQ/blob/master/LICENSE)
