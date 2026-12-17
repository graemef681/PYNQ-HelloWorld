#!/usr/bin/env python3
"""Run the resizer on fixed image sets using Classic PYNQ or PYNQ.remote."""

import argparse
import asyncio
import hashlib
import io
import json
from pathlib import Path
import platform
import sys
import time

import numpy as np
from PIL import Image


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pynq_helloworld" / "notebooks"))


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path,
                        help="prepared dataset root containing <width>x<height>/images")
    parser.add_argument("--resolutions", default="160x120,320x240,640x480,1280x720")
    parser.add_argument("--frames", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--poll-ms", type=float, default=10)
    parser.add_argument("--results", type=Path, default=REPO / "results")
    return parser.parse_args()


def resolutions(value):
    return [tuple(map(int, item.lower().split("x"))) for item in value.split(",")]


def load_set(root, width, height):
    directory = root / f"{width}x{height}" / "images"
    paths = sorted(path for path in directory.iterdir()
                   if path.suffix.lower() in {".png", ".jpg", ".jpeg"})
    if not paths:
        raise FileNotFoundError(f"No images in {directory}")
    images, rows = [], []
    for path in paths:
        started = time.perf_counter()
        encoded = path.read_bytes()
        read_ended = time.perf_counter()
        with Image.open(io.BytesIO(encoded)) as source:
            image = np.asarray(source.convert("RGB"), dtype=np.uint8)
        decoded = time.perf_counter()
        if image.shape != (height, width, 3):
            raise ValueError(f"{path} has shape {image.shape}; prepare {width}x{height} first")
        images.append((path.name, image))
        rows.append({
            "resolution": f"{width}x{height}", "image": path.name,
            "encoded_bytes": len(encoded), "raw_bytes": image.nbytes,
            "read_ms": (read_ended - started) * 1000,
            "decode_ms": (decoded - read_ended) * 1000,
            "sha256": hashlib.sha256(encoded).hexdigest(),
        })
    return images, rows


async def main():
    args = arguments()
    if args.frames < 30:
        raise ValueError("--frames must be at least 30")
    from helloworld_config import configure
    config = configure()
    from pynq import Overlay, __version__ as pynq_version
    from helloworld_benchmark import benchmark_image_frames, save_run

    overlay = Overlay(str(config.overlay))
    summaries, frames, dataset_rows = [], [], []
    for width, height in resolutions(args.resolutions):
        images, loaded = load_set(args.dataset, width, height)
        summary, samples = await benchmark_image_frames(
            overlay, images, width, height, frames=args.frames,
            warmup=args.warmup, poll_interval=args.poll_ms / 1000)
        summaries.append(summary)
        frames.extend(samples)
        dataset_rows.extend(loaded)
        print(f"{width}x{height}: {summary['application_fps']:.2f} FPS, "
              f"{summary['mean_latency_ms']:.2f} ms, "
              f"{summary['payload_throughput_mbps']:.2f} Mbit/s")

    preparation = args.dataset / "metadata.json"
    metadata = {
        "experiment": "resizer_image_dataset",
        "review_comments": ["2.1", "2.2", "3.2", "3.4", "4.1", "4.9"],
        "board": config.board, "mode": config.mode,
        "remote_device": config.remote_device or "",
        "pynq_version": pynq_version, "python": platform.python_version(),
        "overlay": str(config.overlay),
        "overlay_sha256": hashlib.sha256(config.overlay.read_bytes()).hexdigest(),
        "dataset": str(args.dataset.resolve()),
        "dataset_metadata": json.loads(preparation.read_text()) if preparation.exists() else None,
        "resolutions": [f"{w}x{h}" for w, h in resolutions(args.resolutions)],
        "frames": args.frames, "warmup": args.warmup,
        "poll_interval_ms": args.poll_ms,
        "image_io_boundary": "images decoded and preloaded before measured frames",
        "timing_boundary": "preloaded image selection through returned resized host array",
        "unavailable_without_server_instrumentation": [
            "grpc_codec_ms", "network_ms", "server_queue_ms",
            "server_handler_ms", "server_c_backend_ms", "fpga_compute_ms",
        ],
    }
    path = save_run(args.results, metadata, summaries, frames, dataset=dataset_rows)
    print("Saved", path)


if __name__ == "__main__":
    asyncio.run(main())
