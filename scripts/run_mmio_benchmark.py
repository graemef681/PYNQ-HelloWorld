#!/usr/bin/env python3
"""MMIO and polling benchmark with explicit timing boundaries."""

import argparse
import csv
import json
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pynq_helloworld" / "notebooks"))


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=1000)
    parser.add_argument("--warmup", type=int, default=100)
    parser.add_argument("--poll-reads", type=int, default=100)
    parser.add_argument("--poll-repetitions", type=int, default=30)
    parser.add_argument("--results", type=Path, default=REPO / "results")
    return parser.parse_args()


def write_csv(path, rows):
    if not rows:
        return
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def summarize(samples):
    rows = []
    for operation in sorted({row["operation"] for row in samples}):
        values = [row["latency_us"] for row in samples if row["operation"] == operation]
        ordered = sorted(values)
        rows.append({
            "operation": operation,
            "samples": len(values),
            "mean_us": statistics.mean(values),
            "median_us": statistics.median(values),
            "std_us": statistics.pstdev(values),
            "p95_us": ordered[max(0, int(0.95 * len(ordered)) - 1)],
        })
    return rows


def ping_samples(host, count=30):
    if platform.system() == "Windows":
        command = ["ping", "-n", str(count), host]
    else:
        command = ["ping", "-n", "-c", str(count), "-i", "0.1", host]
    result = subprocess.run(
        command,
        text=True, capture_output=True, check=False)
    return [
        {"operation": "icmp_ping_rtt", "sample": index, "latency_us": float(value) * 1000}
        for index, value in enumerate(re.findall(r"time[=<]([0-9.]+)\s*ms", result.stdout))
    ]


def main():
    args = arguments()
    if args.samples < 30 or args.poll_repetitions < 30:
        raise ValueError("use at least 30 MMIO samples and 30 polling repetitions")

    from helloworld_config import configure
    config = configure()
    from pynq import Overlay, __version__ as pynq_version

    load_started = time.perf_counter()
    overlay = Overlay(str(config.overlay))
    overlay_load_ms = (time.perf_counter() - load_started) * 1000
    control = overlay.resize_accel_0
    value = control.read(0x10)

    for _ in range(args.warmup):
        control.read(0x00)
        control.write(0x10, value)
        _ = overlay.resize_accel_0

    samples = []
    operations = (
        ("raw_read", lambda: control.read(0x00)),
        ("raw_write", lambda: control.write(0x10, value)),
        ("cached_driver_lookup", lambda: overlay.resize_accel_0),
    )
    for operation, function in operations:
        for index in range(args.samples):
            started = time.perf_counter_ns()
            function()
            elapsed = time.perf_counter_ns() - started
            samples.append({
                "operation": operation,
                "sample": index,
                "latency_us": elapsed / 1000,
            })

    if config.mode == "remote" and config.remote_device:
        samples.extend(ping_samples(config.remote_device.split(":")[0]))

    polling = []
    for repetition in range(args.poll_repetitions):
        started = time.perf_counter()
        for _ in range(args.poll_reads):
            control.read(0x00)
        elapsed = time.perf_counter() - started
        polling.append({
            "repetition": repetition,
            "reads": args.poll_reads,
            "elapsed_ms": elapsed * 1000,
            "reads_per_second": args.poll_reads / elapsed,
        })

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = args.results / f"{stamp}_{config.board}_{config.mode}_mmio"
    path.mkdir(parents=True)
    metadata = {
        "run_id": path.name,
        "created_utc": stamp,
        "experiment": "mmio_and_polling",
        "review_comments": ["1.3", "3.2", "4.2", "4.3", "4.4"],
        "board": config.board,
        "mode": config.mode,
        "remote_device": config.remote_device or "",
        "pynq_version": pynq_version,
        "python": platform.python_version(),
        "overlay": str(config.overlay),
        "overlay_load_ms_excluded_from_samples": overlay_load_ms,
        "samples_per_operation": args.samples,
        "warmup_operations": args.warmup,
        "poll_reads_per_repetition": args.poll_reads,
        "poll_repetitions": args.poll_repetitions,
        "timed_boundary": "one cached driver lookup or one raw register method call",
        "unavailable_without_server_instrumentation": [
            "grpc_codec_us", "network_transit_us", "server_queue_us",
            "server_handler_us", "server_cpp_mmio_us",
        ],
    }
    (path / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    write_csv(path / "mmio_samples.csv", samples)
    write_csv(path / "mmio_summary.csv", summarize(samples))
    write_csv(path / "polling_runs.csv", polling)
    print("Saved", path)


if __name__ == "__main__":
    main()
