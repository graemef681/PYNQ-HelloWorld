#!/usr/bin/env python3
"""Repeated, phase-level Overlay loading benchmark for the TECS revision."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pynq_helloworld" / "notebooks"))


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=30,
                        help="measured loads (minimum 30)")
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--results", type=Path, default=REPO / "results")
    parser.add_argument("--cache-state", default="warm-runtime",
                        choices=("warm-runtime", "cold-after-reboot"))
    parser.add_argument("--load-timeout", type=float, default=120,
                        help="seconds allowed for one fresh-process load")
    parser.add_argument("--single-output", type=Path, help=argparse.SUPPRESS)
    return parser.parse_args()


def write_csv(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def summary(rows):
    phases = (
        "path_setup_ms", "metadata_parse_ms", "host_setup_ms",
        "device_download_ms", "post_download_ms",
        "overlay_total_ms",
    )
    result = []
    groups = (
        ("all", rows),
        ("parser_cache_hit", [row for row in rows if row["metadata_from_cache"]]),
        ("parser_cache_miss", [row for row in rows if not row["metadata_from_cache"]]),
    )
    for group, group_rows in groups:
        if not group_rows:
            continue
        for phase in phases:
            values = [row[phase] for row in group_rows]
            ordered = sorted(values)
            result.append({
                "cache_group": group,
                "phase": phase.removesuffix("_ms"),
                "mean_ms": statistics.mean(values),
                "median_ms": statistics.median(values),
                "std_ms": statistics.pstdev(values),
                "p95_ms": ordered[max(0, int(0.95 * len(ordered)) - 1)],
                "samples": len(values),
            })
    return result


def measure_once(args):
    from helloworld_config import configure
    config = configure()
    from pynq import Device, Overlay, __version__ as pynq_version

    device = Device.active_device
    phases = {}
    original_metadata = device.get_bitfile_metadata

    def timed_metadata(*call_args, **call_kwargs):
        started = time.perf_counter()
        phases["metadata_started"] = started
        result = original_metadata(*call_args, **call_kwargs)
        phases["metadata_ended"] = time.perf_counter()
        phases["metadata_parse_ms"] = (phases["metadata_ended"] - started) * 1000
        phases["metadata_from_cache"] = bool(getattr(result, "_from_cache", False))
        return result

    device.get_bitfile_metadata = timed_metadata
    original_download = device.download

    def timed_download(*call_args, **call_kwargs):
        started = time.perf_counter()
        phases["download_started"] = started
        result = original_download(*call_args, **call_kwargs)
        phases["download_ended"] = time.perf_counter()
        phases["device_download_ms"] = (phases["download_ended"] - started) * 1000
        return result

    device.download = timed_download
    total_started = time.perf_counter()
    try:
        Overlay(str(config.overlay), device=device)
    finally:
        device.get_bitfile_metadata = original_metadata
        device.download = original_download
    completed = time.perf_counter()

    return {
        "board": config.board,
        "mode": config.mode,
        "remote_device": config.remote_device or "",
        "pynq_version": pynq_version,
        "overlay": str(config.overlay),
        "path_setup_ms": (phases["metadata_started"] - total_started) * 1000,
        "metadata_parse_ms": phases["metadata_parse_ms"],
        "host_setup_ms": (phases["download_started"] - phases["metadata_ended"]) * 1000,
        "device_download_ms": phases["device_download_ms"],
        "post_download_ms": (completed - phases["download_ended"]) * 1000,
        "overlay_total_ms": (completed - total_started) * 1000,
        "metadata_from_cache": phases["metadata_from_cache"],
        "cache_state": args.cache_state,
    }


def main():
    args = arguments()
    if args.single_output:
        args.single_output.write_text(json.dumps(measure_once(args)) + "\n")
        return
    if args.frames < 30:
        raise ValueError("--frames is the measured-load count and must be at least 30")

    from helloworld_config import configure
    config = configure()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = args.results / f"{stamp}_{config.board}_{config.mode}_overlay"
    path.mkdir(parents=True)
    metadata = {
        "run_id": path.name,
        "created_utc": stamp,
        "experiment": "overlay_loading",
        "review_comments": ["1.2", "3.2", "4.7"],
        "board": config.board,
        "mode": config.mode,
        "remote_device": config.remote_device or "",
        "python": platform.python_version(),
        "overlay": str(config.overlay),
        "overlay_bytes": config.overlay.stat().st_size,
        "overlay_sha256": hashlib.sha256(config.overlay.read_bytes()).hexdigest(),
        "measured_loads": args.frames,
        "warmup_loads": args.warmup,
        "cache_state": args.cache_state,
        "python_restart_between_loads": True,
        "boundary": "fresh process: Overlay(path), matching the notebook cell",
        "status": "running",
        "unavailable_without_server_instrumentation": [
            "remote_upload_ms", "server_queue_ms", "server_handler_ms",
            "server_cpp_ms", "fpga_manager_program_ms",
        ],
    }
    (path / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    rows = []
    try:
        for index in range(args.warmup + args.frames):
            single_output = path / f".load-{index:03d}.json"
            command = [
                sys.executable, str(Path(__file__).resolve()),
                "--single-output", str(single_output),
                "--cache-state", args.cache_state,
            ]
            subprocess.run(command, cwd=REPO, check=True,
                           timeout=args.load_timeout)
            row = json.loads(single_output.read_text())
            single_output.unlink()
            metadata["pynq_version"] = row.pop("pynq_version")
            row.pop("board"); row.pop("mode"); row.pop("remote_device"); row.pop("overlay")
            row["run"] = index - args.warmup
            if index >= args.warmup:
                rows.append(row)
                write_csv(path / "overlay_runs.csv", rows)
                write_csv(path / "overlay_summary.csv", summary(rows))
                print(f"{len(rows):02d}/{args.frames}: {row['overlay_total_ms']:.2f} ms")
    except (subprocess.SubprocessError, KeyboardInterrupt) as error:
        metadata["status"] = "incomplete"
        metadata["failed_load"] = index - args.warmup
        metadata["failure"] = type(error).__name__
        raise
    else:
        metadata["status"] = "complete"
    finally:
        metadata["completed_loads"] = len(rows)
        (path / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print("Saved", path)


if __name__ == "__main__":
    main()
