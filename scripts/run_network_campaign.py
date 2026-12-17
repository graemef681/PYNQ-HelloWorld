#!/usr/bin/env python3
"""Repeat the resizer experiment under recorded host-egress netem conditions."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone


REPO = Path(__file__).resolve().parents[1]


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--conditions", type=Path,
                        default=REPO / "experiments/network_conditions.json")
    parser.add_argument("--interface", help="dedicated board-facing interface")
    parser.add_argument("--apply-netem", action="store_true")
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--frames", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--resolutions", default="160x120,320x240,640x480")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def netem_command(interface, condition):
    command = ["sudo", "tc", "qdisc", "replace", "dev", interface, "root", "netem"]
    if condition.get("delay_ms", 0) or condition.get("jitter_ms", 0):
        command += ["delay", f"{condition.get('delay_ms', 0)}ms"]
        if condition.get("jitter_ms", 0):
            command += [f"{condition['jitter_ms']}ms"]
    if condition.get("loss_pct", 0):
        command += ["loss", f"{condition['loss_pct']}%"]
    if condition.get("bandwidth_mbit"):
        command += ["rate", f"{condition['bandwidth_mbit']}mbit"]
    return command


def main():
    args = arguments()
    if args.frames < 30:
        raise ValueError("--frames must contain at least 30 measured frames")
    if args.repetitions < 3:
        raise ValueError("use at least three independent repetitions")
    if args.apply_netem and not args.interface:
        raise ValueError("--interface is required with --apply-netem")

    conditions = json.loads(args.conditions.read_text())
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    campaign = REPO / "results" / f"{stamp}_network_campaign"
    campaign.mkdir(parents=True)
    manifest = campaign / "manifest.jsonl"

    try:
        for condition in conditions:
            for repetition in range(args.repetitions):
                if args.apply_netem:
                    subprocess.run(netem_command(args.interface, condition), check=True)
                qdisc = "not applied"
                if args.interface:
                    qdisc = subprocess.run(
                        ["tc", "-s", "qdisc", "show", "dev", args.interface],
                        text=True, capture_output=True, check=False).stdout.strip()
                command = [
                    sys.executable, str(REPO / "scripts/run_characterization.py"),
                    "--frames", str(args.frames), "--warmup", str(args.warmup),
                    "--resolutions", args.resolutions,
                    "--condition", condition["label"],
                    "--delay-ms", str(condition.get("delay_ms", 0)),
                    "--jitter-ms", str(condition.get("jitter_ms", 0)),
                    "--loss-pct", str(condition.get("loss_pct", 0)),
                ]
                if condition.get("bandwidth_mbit"):
                    command += ["--bandwidth-mbit", str(condition["bandwidth_mbit"])]
                record = {
                    "condition": condition,
                    "repetition": repetition,
                    "direction": "host egress only" if args.apply_netem else "externally configured",
                    "interface": args.interface or "",
                    "qdisc": qdisc,
                    "command": command,
                }
                with manifest.open("a") as stream:
                    stream.write(json.dumps(record) + "\n")
                print(condition["label"], "repetition", repetition + 1)
                if not args.dry_run:
                    subprocess.run(command, cwd=REPO, check=True)
    finally:
        if args.apply_netem:
            subprocess.run(
                ["sudo", "tc", "qdisc", "del", "dev", args.interface, "root"],
                check=False)

    print("Saved campaign manifest", manifest)


if __name__ == "__main__":
    main()
