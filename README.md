# PYNQ-HelloWorld

An RGB image-resizing example for **PYNQ.remote** and Classic PYNQ on
**ZCU104** and **RFSoC4x2**. The FPGA accepts fixed-size RGB frames and returns
half-width, half-height RGB output through AXI DMA.

Formal experiments use deterministic synthetic frames or reproducibly prepared
image datasets. A separate notebook provides a USB webcam demonstration; the
webcam is not part of the performance methodology.

![](./demo.png)

## Execution modes

The same Python code supports both modes:

- A populated `PYNQ_REMOTE_DEVICES` environment variable selects PYNQ.remote.
- Classic PYNQ runs on the board and does not set that variable; the local board
  is detected from its device tree.

Set the environment before importing `pynq`, and restart the notebook kernel
when changing targets. Linux and Windows can host PYNQ.remote experiments and
analysis. Classic PYNQ runs in the board image's native Linux environment.

## Supported boards and overlays

- **ZCU104:** the matching `.bit` and `.hwh` files are provided.
- **RFSoC4x2:** build the overlay locally with Vivado 2025.2; generated binaries
  are not hosted in this repository.

Place a matching `resizer.bit`/`resizer.hwh` pair under `overlays/<board>/` or
`boards/<board>/`, or set `PYNQ_HELLOWORLD_OVERLAY` to the `.bit` file. See
[overlay deployment](overlays/README.md), the
[RFSoC4x2 build files](boards/RFSoC4x2/resizer/), and the
[exported resize IP instructions](boards/ip/README.md).

## Notebooks

Select the **PYNQ-HelloWorld** kernel.

| Notebook | Purpose |
|---|---|
| `resizer_remote_cam.ipynb` | The only USB webcam demo; hardware and usage instructions are contained in the notebook. |
| `resizer_characterization.ipynb` | Synthetic-frame Classic/remote characterization and saved results. |
| `resizer_image_dataset.ipynb` | Matching real images at several payload sizes and Classic/remote comparison. |
| `resizer_resolution_sweep.ipynb` | Synthetic RGB payload scaling. |
| `resizer_rpc_study.ipynb` | Measured RPC calls and the explicitly labelled four-RPC projection. |
| `resizer_network_conditions.ipynb` | Latency, jitter, loss and bandwidth experiments. |
| `resizer_results_analysis.ipynb` | Offline timing-budget and Classic/remote analysis. |
| `resizer_paper_results.ipynb` | Reviewer-aligned paper tables and figures. |

## Documentation

The README intentionally contains no machine-specific paths, addresses or
campaign commands. Use the focused guides:

- [Complete test procedure](docs/running-tests.md) — Linux/Windows remote hosts,
  Classic PYNQ, overlay/MMIO/application/network campaigns and analysis.
- [Host setup](docs/host-setup.md) — create the Linux or Windows environment,
  install PYNQ.remote and register the Jupyter kernel.
- [Image datasets](docs/image-datasets.md) — public or replaceable images,
  multi-resolution preparation, manifests and hashes.
- [Benchmark methodology](docs/benchmarking.md) — timed boundaries, output files
  and repeatability requirements.
- [Timing model](docs/timing-model.md) — exploded frame budget and attribution
  limits.
- [Data flow](docs/data-flow.md) — buffers, DMA, MMIO and RPC boundaries.
- [Paper experiments](docs/paper-experiments.md) — reviewer-comment-to-evidence
  matrix and figure-generation procedure.
- [Overlay deployment](overlays/README.md) — board-specific artifact locations.
- [Vivado/HLS IP build](boards/ip/README.md) — resize IP export and Vivado 2025.2
  integration.

## Result format

Each campaign writes a timestamped directory under `results/`, containing raw
CSV samples and JSON metadata. Results retain board/mode identity, overlay hash,
dataset manifest, dimensions, repetition counts and network-condition labels.
Generated datasets and result directories are intentionally excluded from the
normal source commit.

## License

**PYNQ** License: [BSD 3-Clause License](https://github.com/Xilinx/PYNQ/blob/master/LICENSE)
