#!/usr/bin/env python3
"""Run the same changing-frame workload with classic PYNQ or PYNQ.remote."""

import argparse
import asyncio
import hashlib
from pathlib import Path
import platform
import subprocess
import sys


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pynq_helloworld" / "notebooks"))


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=30,
                        help="measured frames per resolution (minimum 30)")
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--resolutions", default="160x120,320x240,640x480,1280x720,1920x1080")
    parser.add_argument("--poll-ms", type=float, default=10)
    parser.add_argument("--condition", default="baseline")
    parser.add_argument("--delay-ms", type=float, default=0)
    parser.add_argument("--jitter-ms", type=float, default=0)
    parser.add_argument("--loss-pct", type=float, default=0)
    parser.add_argument("--bandwidth-mbit", type=float)
    parser.add_argument("--results", type=Path, default=REPO / "results")
    return parser.parse_args()


def parse_resolutions(value):
    return [tuple(map(int, item.lower().split("x"))) for item in value.split(",")]


async def main():
    args = arguments()
    from helloworld_config import configure
    config = configure()

    from pynq import Overlay, __version__ as pynq_version
    from helloworld_benchmark import (
        benchmark_mmio_rpc_latency,
        benchmark_mmio_write_latency,
        benchmark_network_condition,
        profile_frame_rpcs,
        save_run,
    )

    overlay = Overlay(str(config.overlay))
    summaries, frames = [], []
    for width, height in parse_resolutions(args.resolutions):
        summary, samples = await benchmark_network_condition(
            overlay, args.condition, width, height,
            frames=args.frames, warmup=args.warmup,
            poll_interval=args.poll_ms / 1000,
            delay_ms=args.delay_ms,
            delay_jitter_ms=args.jitter_ms,
            configured_loss_pct=args.loss_pct,
            rate_mbit=args.bandwidth_mbit,
        )
        summaries.append(summary)
        frames.extend(samples)
        print(f"{width}x{height}: {summary['application_fps']:.2f} pipeline FPS, "
              f"{summary['mean_pipeline_ms']:.2f} ms pipeline, "
              f"{summary['mean_latency_ms']:.2f} ms resize")

    mmio = [
        benchmark_mmio_rpc_latency(overlay),
        benchmark_mmio_write_latency(overlay),
    ]
    rpcs = []
    if config.mode == "remote":
        rpcs, _ = await profile_frame_rpcs(overlay, 640, 480)
        print("Steady-state RPC calls:", sum(row["calls"] for row in rpcs))

    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO, text=True,
        capture_output=True, check=False).stdout.strip()
    metadata = {
        "experiment": "resizer_pipeline",
        "review_comments": ["1.3", "2.1", "2.2", "3.2", "3.4", "4.4", "4.9"],
        "board": config.board,
        "mode": config.mode,
        "remote_device": config.remote_device or "",
        "pynq_version": pynq_version,
        "python": platform.python_version(),
        "overlay": str(config.overlay),
        "overlay_sha256": hashlib.sha256(config.overlay.read_bytes()).hexdigest(),
        "git_commit": commit,
        "frames": args.frames,
        "warmup": args.warmup,
        "poll_interval_ms": args.poll_ms,
        "instrumentation_version": "pipeline-budget-v1",
        "timing_clock": "time.perf_counter monotonic wall; time.process_time client CPU",
        "unavailable_without_server_instrumentation": [
            "grpc_codec_ms", "network_ms", "server_queue_ms",
            "server_handler_ms", "server_c_backend_ms", "fpga_compute_ms",
        ],
        "synthetic_data": "deterministic spatial RGB gradients changing each frame",
        "condition": args.condition,
        "configured_delay_ms": args.delay_ms,
        "configured_jitter_ms": args.jitter_ms,
        "configured_loss_pct": args.loss_pct,
        "configured_bandwidth_mbit": args.bandwidth_mbit or "unlimited",
    }
    path = save_run(args.results, metadata, summaries, frames, rpcs, mmio)
    print("Saved", path)


if __name__ == "__main__":
    asyncio.run(main())
