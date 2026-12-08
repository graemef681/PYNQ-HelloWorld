# Benchmark workflow

The first comparison uses the same deterministic, changing RGB frames in both
execution modes. Frame generation happens before the timer. The measured region
is one `FixedFrameResizer.resize()` call: host-buffer copy, accelerator register
writes, DMA setup, completion polling, both waits, cache synchronization and the
returned output copy. It is an application transfer measurement, not pure FPGA
kernel time or Ethernet wire throughput.

## Repeatable baseline

Use the same overlay, resolutions, frame count, warm-up and polling interval.
Run one client at a time. From either the workstation virtual environment or a
classic PYNQ terminal in the repository:

```sh
./scripts/run_characterization.py --frames 50 --warmup 5 --condition baseline
```

On a classic PYNQ 4.0 image, first run
`source /usr/local/share/pynq-venv/bin/activate`. Overlay loading requires root,
so invoke the command as `sudo -E env PATH="$PATH" ./scripts/run_characterization.py ...`.
On the workstation, activate the repository `.venv` instead.

For remote mode, set `PYNQ_REMOTE_DEVICES` and `PYNQ_HELLOWORLD_BOARD` before
running. Classic mode is detected from the board device tree when
`PYNQ_REMOTE_DEVICES` is unset.

Each run creates `results/<timestamp>_<board>_<mode>/`:

- `metadata.json` — board, mode, versions, overlay hash and configured network condition;
- `summary.csv` — FPS, latency distribution, logical RGB payload throughput and failures;
- `frames.csv` — one application-transfer observation per frame;
- `rpcs.csv` — one warmed-frame RPC profile in remote mode, when applicable;
- `mmio.csv` — control-register read and write timing.

The main branch contains this small reproducible baseline. A separate `testing`
branch can later add network-control scripts and captured datasets without
making ordinary demo use depend on those experiments. Keep a short README with
every published dataset describing topology, interface, image version and the
command used.

## Network conditions

The current command records, but does not impose, these parameters:

```text
delay_ms, jitter_ms, loss_pct, bandwidth_mbit
```

Apply conditions externally, for example with `tc netem`, and pass the same
values to the command. Configured packet loss is not the same as an application
failure: gRPC uses TCP, so loss commonly appears as retransmission latency and
jitter. Later automation should save the active qdisc configuration alongside
each run and shape one direction at a time before testing both directions.

## Webcam comparison

Classic PYNQ can use a USB UVC webcam when it appears as `/dev/videoN` and
OpenCV can open it. In classic mode capture, colour conversion and DMA all run
on the board. In remote mode the webcam is attached to the workstation running
the notebook kernel; raw RGB crosses the network to the board and resized RGB
returns. Use the synthetic benchmark for controlled architecture comparisons,
then use the webcam profile to quantify capture, conversion, JPEG and notebook
update overhead separately.
