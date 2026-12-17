#!/usr/bin/env python3
"""Prepare matching RGB image sets at several sizes for the resizer sweep."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageOps


FORMATS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
DEFAULT_RESOLUTIONS = "160x120,320x240,640x480,1280x720,1920x1080"


def prepare(source, output, resolutions, limit=None, policy="letterbox"):
    source, output = Path(source).resolve(), Path(output).resolve()
    if not source.is_dir():
        raise ValueError(f"Source directory does not exist: {source}")
    if output == source or source in output.parents:
        raise ValueError("Keep the output outside the source directory")
    if policy not in ("center-crop", "letterbox"):
        raise ValueError("Policy must be center-crop or letterbox")
    if limit is not None and limit < 1:
        raise ValueError("Limit must be positive")
    resolutions = list(dict.fromkeys(resolutions))
    if not resolutions or any(w < 2 or h < 2 or w % 2 or h % 2
                              for w, h in resolutions):
        raise ValueError("Use positive even dimensions for half-size RGB output")
    files = sorted(path for path in source.rglob("*")
                   if path.is_file() and path.suffix.lower() in FORMATS)
    files = files[:limit]
    if not files:
        raise ValueError(f"No supported images in {source}")
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for index, path in enumerate(files, 1):
        source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        with Image.open(path) as image:
            rgb = ImageOps.exif_transpose(image).convert("RGB")
            for width, height in resolutions:
                size = (width, height)
                if policy == "center-crop":
                    resized = ImageOps.fit(rgb, size, method=Image.Resampling.LANCZOS)
                else:
                    resized = ImageOps.pad(rgb, size, method=Image.Resampling.LANCZOS,
                                           color=(0, 0, 0))
                target = output / f"{width}x{height}" / "images" / f"{index:06d}.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                resized.save(target, format="PNG")
                rows.append({
                    "source": path.relative_to(source).as_posix(),
                    "source_sha256": source_hash,
                    "image": target.relative_to(output).as_posix(),
                    "image_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                    "width": width, "height": height,
                    "raw_bytes": width * height * 3,
                    "encoded_bytes": target.stat().st_size,
                    "policy": policy,
                })

    def write_manifest(path, records):
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(records)

    write_manifest(output / "manifest.csv", rows)
    for width, height in resolutions:
        write_manifest(output / f"{width}x{height}" / "manifest.csv",
                       [row for row in rows if (row["width"], row["height"]) == (width, height)])
    metadata = {
        "schema": "pynq-helloworld-images-v1", "source_directory": str(source),
        "selection": "sorted relative paths, first limit images",
        "image_count": len(files), "limit": limit,
        "resolutions": [f"{w}x{h}" for w, h in resolutions],
        "policy": policy, "mode": "RGB", "format": "PNG",
        "exif_orientation": "applied", "resampling": "LANCZOS",
        "letterbox_color": [0, 0, 0],
        "manifest_sha256": hashlib.sha256((output / "manifest.csv").read_bytes()).hexdigest(),
    }
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--resolutions", default=DEFAULT_RESOLUTIONS)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--policy", choices=("center-crop", "letterbox"), default="letterbox")
    args = parser.parse_args()
    resolutions = [tuple(map(int, item.lower().split("x")))
                   for item in args.resolutions.split(",")]
    print("Prepared", prepare(args.source, args.output, resolutions, args.limit, args.policy))


if __name__ == "__main__":
    main()
