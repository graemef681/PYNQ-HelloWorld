"""Reusable hardware benchmarks for the PYNQ-HelloWorld notebooks."""

import asyncio
import csv
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import statistics
import time

import cv2
import numpy as np
from IPython.display import HTML
from PIL import Image

from remote_ui import FixedFrameResizer


DEFAULT_RESOLUTIONS = (
    (160, 120),
    (320, 240),
    (640, 360),
    (640, 480),
    (800, 600),
    (1280, 720),
    (1920, 1080),
)


@dataclass
class ResolutionResult:
    resolution: str
    input_kib: float
    output_kib: float
    total_kib: float
    mean_ms: float
    median_ms: float
    p95_ms: float
    dma_fps: float


def changing_rgb_frame(width, height, index):
    """Return deterministic, non-constant RGB data for either execution mode."""
    x = np.arange(width, dtype=np.uint16)[None, :]
    y = np.arange(height, dtype=np.uint16)[:, None]
    return np.stack((
        np.broadcast_to((x + index) % 256, (height, width)),
        np.broadcast_to((y + 3 * index) % 256, (height, width)),
        (x + y + 7 * index) % 256,
    ), axis=2).astype(np.uint8)


def _summary(samples):
    ordered = sorted(samples)
    return (
        statistics.mean(samples),
        statistics.median(samples),
        ordered[max(0, int(0.95 * len(ordered)) - 1)],
    )


async def benchmark_resolutions(
    overlay,
    resolutions=DEFAULT_RESOLUTIONS,
    frames=30,
    warmup=5,
    timeout=20,
    poll_interval=0.01,
    progress=print,
):
    """Measure fixed-buffer remote DMA/accelerator time at each resolution."""
    if frames < 30:
        raise ValueError("frames is the measured-frame count and must be at least 30")
    results = []
    for width, height in resolutions:
        engine = FixedFrameResizer(
            overlay, width, height, timeout=timeout, poll_interval=poll_interval)
        frame = changing_rgb_frame(width, height, 0)
        samples = []
        try:
            for index in range(frames + warmup):
                frame[:] = changing_rgb_frame(width, height, index)
                started = time.perf_counter()
                output = await engine.resize(frame)
                samples.append(time.perf_counter() - started)
                if output.shape != (height // 2, width // 2, 3):
                    raise AssertionError(f"Unexpected output shape {output.shape}")
            mean, median, p95 = _summary(samples[warmup:])
            result = ResolutionResult(
                resolution=f"{width}×{height}",
                input_kib=frame.nbytes / 1024,
                output_kib=output.nbytes / 1024,
                total_kib=(frame.nbytes + output.nbytes) / 1024,
                mean_ms=mean * 1000,
                median_ms=median * 1000,
                p95_ms=p95 * 1000,
                dma_fps=1 / mean,
            )
            results.append(result)
            if progress:
                progress(f"{result.resolution}: {result.mean_ms:.2f} ms, {result.dma_fps:.2f} FPS")
        finally:
            await engine.close()
    return results


async def benchmark_webcam_stages(
    overlay,
    width=640,
    height=480,
    camera_index=0,
    frames=45,
    warmup=5,
    timeout=20,
):
    """Time capture, colour conversion, FPGA/RPC and two display JPEGs."""
    if frames < 30:
        raise ValueError("frames is the measured-frame count and must be at least 30")
    camera = cv2.VideoCapture(camera_index, cv2.CAP_V4L2)
    if not camera.isOpened():
        raise RuntimeError(f"Cannot open /dev/video{camera_index}")
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    engine = FixedFrameResizer(overlay, width, height, timeout=timeout)
    samples = {name: [] for name in ("capture", "convert", "dma_rpc", "jpeg", "total")}
    try:
        for _ in range(frames + warmup):
            t0 = time.perf_counter()
            ok, bgr = camera.read()
            t1 = time.perf_counter()
            if not ok or bgr is None:
                raise RuntimeError("USB camera capture failed")
            bgr = cv2.resize(bgr, (width, height), interpolation=cv2.INTER_AREA)
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            t2 = time.perf_counter()
            output = await engine.resize(rgb)
            t3 = time.perf_counter()
            for array in (rgb, output):
                stream = io.BytesIO()
                Image.fromarray(array).save(stream, format="JPEG", quality=85)
            t4 = time.perf_counter()
            for name, value in (
                ("capture", t1 - t0),
                ("convert", t2 - t1),
                ("dma_rpc", t3 - t2),
                ("jpeg", t4 - t3),
                ("total", t4 - t0),
            ):
                samples[name].append(value)
    finally:
        camera.release()
        await engine.close()
    rows = []
    for name, values in samples.items():
        mean, median, p95 = _summary(values[warmup:])
        rows.append({
            "stage": name,
            "mean_ms": mean * 1000,
            "median_ms": median * 1000,
            "p95_ms": p95 * 1000,
        })
    rows[-1]["unpaced_fps"] = 1 / statistics.mean(samples["total"][warmup:])
    return rows


@contextmanager
def _count_stub_calls(engine):
    """Count generated gRPC stub invocations without changing their behavior."""
    stubs = (
        ("dma_mmio", engine.dma.sendchannel._mmio._remote_map._stub),
        ("resizer_mmio", engine.resizer.mmio._remote_map._stub),
        ("buffer", engine._input.stub),
    )
    counts = Counter()
    originals = []
    seen = set()
    for label, stub in stubs:
        for name in ("read", "write", "flush", "invalidate", "physical_address"):
            key = (id(stub), name)
            if key in seen or not hasattr(stub, name):
                continue
            seen.add(key)
            original = getattr(stub, name)

            def counted(*args, _call=original, _key=f"{label}.{name}", **kwargs):
                counts[_key] += 1
                return _call(*args, **kwargs)

            setattr(stub, name, counted)
            originals.append((stub, name, original))
    try:
        yield counts
    finally:
        for stub, name, original in originals:
            setattr(stub, name, original)


@contextmanager
def _profile_stub_calls(engine):
    """Record steady-state generated gRPC calls and their host-side duration."""
    stubs = (
        ("mmio", engine.dma.sendchannel._mmio._remote_map._stub),
        ("buffer", engine._input.stub),
    )
    rows, originals, seen = [], [], set()

    def message_size(value):
        return value.ByteSize() if hasattr(value, "ByteSize") else 0

    for label, stub in stubs:
        for name in ("read", "write", "flush", "invalidate", "physical_address"):
            key = (id(stub), name)
            if key in seen or not hasattr(stub, name):
                continue
            seen.add(key)
            original = getattr(stub, name)

            def profiled(*args, _call=original, _name=f"{label}.{name}", **kwargs):
                started = time.perf_counter()
                request_bytes = [0]

                def requests(source):
                    for item in source:
                        request_bytes[0] += message_size(item)
                        yield item

                call_args = []
                for arg in args:
                    if hasattr(arg, "__next__"):
                        call_args.append(requests(arg))
                    else:
                        request_bytes[0] += message_size(arg)
                        call_args.append(arg)
                result = _call(*call_args, **kwargs)
                if hasattr(result, "__next__"):
                    def responses():
                        response_bytes = 0
                        try:
                            for item in result:
                                response_bytes += message_size(item)
                                yield item
                        finally:
                            rows.append({
                                "rpc": _name,
                                "duration_ms": (time.perf_counter() - started) * 1000,
                                "request_bytes": request_bytes[0],
                                "response_bytes": response_bytes,
                            })
                    return responses()
                rows.append({
                    "rpc": _name,
                    "duration_ms": (time.perf_counter() - started) * 1000,
                    "request_bytes": request_bytes[0],
                    "response_bytes": message_size(result),
                })
                return result

            setattr(stub, name, profiled)
            originals.append((stub, name, original))
    try:
        yield rows
    finally:
        for stub, name, original in originals:
            setattr(stub, name, original)


async def count_frame_rpcs(overlay, width=640, height=480, timeout=20):
    """Warm the engine, then count gRPC calls for one steady-state frame."""
    engine = FixedFrameResizer(overlay, width, height, timeout=timeout)
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    try:
        await engine.resize(frame)
        with _count_stub_calls(engine) as counts:
            await engine.resize(frame)
        return dict(counts), sum(counts.values())
    finally:
        await engine.close()


async def profile_frame_rpcs(overlay, width=640, height=480, timeout=20):
    """Profile one warmed remote frame and summarize calls by RPC method."""
    engine = FixedFrameResizer(overlay, width, height, timeout=timeout)
    frame = changing_rgb_frame(width, height, 0)
    try:
        await engine.resize(frame)
        with _profile_stub_calls(engine) as calls:
            await engine.resize(changing_rgb_frame(width, height, 1))
        grouped = {}
        for call in calls:
            item = grouped.setdefault(call["rpc"], {
                "rpc": call["rpc"], "calls": 0, "total_ms": 0,
                "request_bytes": 0, "response_bytes": 0,
                "grpc_codec_ms": None, "network_ms": None,
                "server_queue_ms": None, "server_handler_ms": None,
                "server_c_backend_ms": None,
            })
            item["calls"] += 1
            item["total_ms"] += call["duration_ms"]
            item["request_bytes"] += call["request_bytes"]
            item["response_bytes"] += call["response_bytes"]
        for item in grouped.values():
            item["mean_ms"] = item["total_ms"] / item["calls"]
        return list(grouped.values()), calls
    finally:
        await engine.close()


def benchmark_mmio_rpc_latency(overlay, samples=100, warmup=10):
    """Measure a minimal remote register-read round trip in milliseconds."""
    control = overlay.resize_accel_0
    for _ in range(warmup):
        control.read(0)
    timings = []
    for _ in range(samples):
        started = time.perf_counter()
        control.read(0)
        timings.append(time.perf_counter() - started)
    mean, median, p95 = _summary(timings)
    return {
        "operation": "control_read",
        "samples": samples,
        "mean_ms": mean * 1000,
        "median_ms": median * 1000,
        "p95_ms": p95 * 1000,
    }


def benchmark_mmio_write_latency(overlay, samples=100, warmup=10):
    """Measure repeated, harmless writes of the current row register value."""
    control = overlay.resize_accel_0
    value = control.read(0x10)
    for _ in range(warmup):
        control.write(0x10, value)
    timings = []
    for _ in range(samples):
        started = time.perf_counter()
        control.write(0x10, value)
        timings.append(time.perf_counter() - started)
    mean, median, p95 = _summary(timings)
    return {
        "operation": "src_rows_write",
        "samples": samples,
        "mean_ms": mean * 1000,
        "median_ms": median * 1000,
        "p95_ms": p95 * 1000,
    }


def save_run(results_dir, metadata, summaries, frames=(), rpcs=(), mmio=(), dataset=()):
    """Save one readable benchmark run as JSON metadata and small CSV tables."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = metadata.get("run_id") or f"{stamp}_{metadata['board']}_{metadata['mode']}"
    path = Path(results_dir) / run_id
    path.mkdir(parents=True, exist_ok=False)
    metadata = {**metadata, "run_id": run_id, "created_utc": stamp}
    (path / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")

    def write_csv(name, rows):
        rows = records(rows)
        if not rows:
            return
        with (path / name).open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)

    write_csv("summary.csv", summaries)
    write_csv("frames.csv", frames)
    write_csv("rpcs.csv", rpcs)
    write_csv("mmio.csv", mmio)
    write_csv("dataset.csv", dataset)
    return path


def estimate_four_rpc(results, current_calls, rpc_latency_ms, proposed_calls=4):
    """Keep measured payload time and subtract eliminated RPC round trips.

    This is a projection, not a measurement of the proposed driver. It assumes
    each high-level transfer/wait is one RPC and retains the existing raw RGB
    input/output payload cost.
    """
    saved_ms = max(0, current_calls - proposed_calls) * rpc_latency_ms
    rows = []
    for item in results:
        measured_ms = item.mean_ms if hasattr(item, "mean_ms") else item["mean_ms"]
        resolution = item.resolution if hasattr(item, "resolution") else item["resolution"]
        projected_ms = max(proposed_calls * rpc_latency_ms, measured_ms - saved_ms)
        rows.append({
            "resolution": resolution,
            "measured_ms": measured_ms,
            "measured_fps": 1000 / measured_ms,
            "projected_4rpc_ms": projected_ms,
            "projected_4rpc_fps": 1000 / projected_ms,
            "projected_speedup": measured_ms / projected_ms,
        })
    return rows


def records(results):
    return [asdict(item) if hasattr(item, "__dataclass_fields__") else dict(item) for item in results]


async def benchmark_network_condition(
    overlay,
    label,
    width=640,
    height=480,
    frames=200,
    warmup=10,
    timeout=20,
    poll_interval=0.01,
    delay_ms=0,
    delay_jitter_ms=0,
    configured_loss_pct=0,
    rate_mbit=None,
    progress=print,
):
    """Measure application FPS and latency distribution for one network setup.

    ``configured_loss_pct`` describes the externally applied condition; gRPC
    uses TCP, so packet retransmissions generally appear here as latency/jitter.
    ``failures`` counts application-visible exceptions rather than IP packets.
    """
    if frames < 30:
        raise ValueError("frames is the measured-frame count and must be at least 30")
    engine = FixedFrameResizer(
        overlay, width, height, timeout=timeout, poll_interval=poll_interval)
    frame = changing_rgb_frame(width, height, 0)
    payload_bytes = frame.nbytes + (height // 2) * (width // 2) * 3
    frame_rows = []
    failures = 0
    try:
        for index in range(frames + warmup):
            pipeline_started = time.perf_counter()
            cpu_started = time.process_time()
            generation_started = pipeline_started
            frame[:] = changing_rgb_frame(width, height, index)
            generation_ended = time.perf_counter()
            resize_started = generation_ended
            error = ""
            success = True
            stages = {}
            try:
                await engine.resize(frame, timings=stages)
            except Exception as exc:
                success = False
                failures += 1
                error = f"{type(exc).__name__}: {exc}"
            completed = time.perf_counter()
            cpu_ended = time.process_time()
            if index >= warmup:
                pipeline_ms = (completed - pipeline_started) * 1000
                generation_ms = (generation_ended - generation_started) * 1000
                resize_ms = (completed - resize_started) * 1000
                frame_rows.append({
                    "condition": label,
                    "width": width,
                    "height": height,
                    "frame": index - warmup,
                    "generation_ms": generation_ms,
                    **stages,
                    "latency_ms": resize_ms,
                    "pipeline_latency_ms": pipeline_ms,
                    "pipeline_unattributed_ms": max(0, pipeline_ms - generation_ms - resize_ms),
                    "client_process_cpu_ms": (cpu_ended - cpu_started) * 1000,
                    "success": success,
                    "error": error,
                    "payload_kib": payload_bytes / 1024,
                    "instant_payload_mbps": (
                        payload_bytes * 8 / max(completed - resize_started, 1e-9) / 1_000_000
                        if success else 0
                    ),
                })
            if not success:
                # FixedFrameResizer quarantines an uncertain transaction. The
                # remote board must be reset before another engine is created.
                break
            if progress and (index + 1) % 50 == 0:
                progress(f"{label}: {index + 1}/{frames} frames")
    finally:
        await engine.close()
    successful = [row for row in frame_rows if row["success"]]
    latencies = [row["latency_ms"] for row in successful]
    pipeline_latencies = [row["pipeline_latency_ms"] for row in successful]
    duration = max(sum(pipeline_latencies) / 1000, 1e-9)
    ordered = sorted(latencies)

    def percentile(fraction):
        if not ordered:
            return float("nan")
        return ordered[min(len(ordered) - 1, max(0, int(fraction * len(ordered)) - 1))]

    summary = {
        "condition": label,
        "width": width,
        "height": height,
        "delay_ms": delay_ms,
        "delay_jitter_ms": delay_jitter_ms,
        "configured_loss_pct": configured_loss_pct,
        "rate_mbit": rate_mbit if rate_mbit is not None else "unlimited",
        "attempted_frames": len(frame_rows),
        "successful_frames": len(successful),
        "failures": failures,
        "application_fps": len(successful) / duration,
        "mean_pipeline_ms": statistics.mean(pipeline_latencies) if pipeline_latencies else float("nan"),
        "mean_latency_ms": statistics.mean(latencies) if latencies else float("nan"),
        "p50_latency_ms": statistics.median(latencies) if latencies else float("nan"),
        "p95_latency_ms": percentile(0.95),
        "p99_latency_ms": percentile(0.99),
        "latency_jitter_std_ms": statistics.pstdev(latencies) if len(latencies) > 1 else 0,
        "tail_jitter_p95_p50_ms": percentile(0.95) - percentile(0.50),
        "payload_throughput_mbps": len(successful) * payload_bytes * 8 / duration / 1_000_000,
        "grpc_codec_ms": None,
        "network_ms": None,
        "server_queue_ms": None,
        "server_handler_ms": None,
        "server_c_backend_ms": None,
        "fpga_compute_ms": None,
    }
    for name in (
        "generation_ms", "host_prepare_ms", "allocation_ms",
        "input_buffer_copy_ms", "control_dma_start_ms",
        "completion_poll_ms", "wait_output_sync_ms",
        "resize_unattributed_ms", "pipeline_unattributed_ms",
        "client_process_cpu_ms", "accelerator_check_ms",
        "dimension_config_ms", "recv_transfer_ms", "send_transfer_ms",
        "accelerator_start_ms", "completion_check_ms", "poll_sleep_ms",
        "send_wait_ms", "recv_wait_ms", "output_copy_ms",
    ):
        values = [row.get(name, 0) for row in successful]
        summary[f"mean_{name}"] = statistics.mean(values) if values else float("nan")
    return summary, frame_rows


async def benchmark_image_frames(
    overlay, images, width, height, frames=30, warmup=5,
    timeout=20, poll_interval=0.01, progress=print,
):
    """Benchmark preloaded RGB images while retaining normal stage timings."""
    if frames < 30:
        raise ValueError("frames is the measured-frame count and must be at least 30")
    if not images:
        raise ValueError("No images were supplied")
    expected = (height, width, 3)
    for name, image in images:
        if image.shape != expected or image.dtype != np.uint8:
            raise ValueError(f"{name} is not uint8 RGB shape {expected}")

    engine = FixedFrameResizer(
        overlay, width, height, timeout=timeout, poll_interval=poll_interval)
    payload_bytes = width * height * 3 + (width // 2) * (height // 2) * 3
    rows = []
    try:
        for index in range(frames + warmup):
            started = time.perf_counter()
            cpu_started = time.process_time()
            name, image = images[index % len(images)]
            selected = time.perf_counter()
            stages = {}
            await engine.resize(image, timings=stages)
            completed = time.perf_counter()
            if index >= warmup:
                pipeline_ms = (completed - started) * 1000
                resize_ms = (completed - selected) * 1000
                rows.append({
                    "width": width, "height": height,
                    "frame": index - warmup, "image": name,
                    "image_index": index % len(images),
                    "source_select_ms": (selected - started) * 1000,
                    **stages,
                    "latency_ms": resize_ms,
                    "pipeline_latency_ms": pipeline_ms,
                    "pipeline_unattributed_ms": max(0, pipeline_ms - resize_ms),
                    "client_process_cpu_ms": (time.process_time() - cpu_started) * 1000,
                    "success": True, "error": "",
                    "payload_kib": payload_bytes / 1024,
                    "instant_payload_mbps": payload_bytes * 8 / max(completed - selected, 1e-9) / 1_000_000,
                })
            if progress and index >= warmup and len(rows) % 50 == 0:
                progress(f"{width}x{height}: {len(rows)}/{frames} frames")
    finally:
        await engine.close()

    pipeline = [row["pipeline_latency_ms"] for row in rows]
    latency = [row["latency_ms"] for row in rows]
    summary = {
        "width": width, "height": height, "images": len(images),
        "frames": len(rows),
        "input_kib": width * height * 3 / 1024,
        "output_kib": (width // 2) * (height // 2) * 3 / 1024,
        "payload_kib": payload_bytes / 1024,
        "application_fps": 1000 / statistics.mean(pipeline),
        "mean_pipeline_ms": statistics.mean(pipeline),
        "mean_latency_ms": statistics.mean(latency),
        "median_latency_ms": statistics.median(latency),
        "p95_latency_ms": _summary(latency)[2],
        "payload_throughput_mbps": payload_bytes * 8 / (statistics.mean(latency) / 1000) / 1_000_000,
    }
    for name in (
        "source_select_ms", "host_prepare_ms", "allocation_ms",
        "input_buffer_copy_ms", "control_dma_start_ms", "completion_poll_ms",
        "completion_check_ms", "poll_sleep_ms", "wait_output_sync_ms",
        "accelerator_check_ms", "dimension_config_ms", "recv_transfer_ms",
        "send_transfer_ms", "accelerator_start_ms", "send_wait_ms",
        "recv_wait_ms", "output_copy_ms", "resize_unattributed_ms",
        "pipeline_unattributed_ms", "client_process_cpu_ms",
    ):
        summary[f"mean_{name}"] = statistics.mean(row.get(name, 0) for row in rows)
    return summary, rows


def html_table(rows, digits=2):
    """Render dictionaries/dataclasses without requiring pandas."""
    rows = records(rows)
    if not rows:
        return HTML("<i>No results</i>")
    headers = list(rows[0])
    body = []
    for row in rows:
        cells = []
        for name in headers:
            value = row.get(name, "")
            if isinstance(value, float):
                value = f"{value:.{digits}f}"
            cells.append(f"<td>{value}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    head = "".join(f"<th>{name}</th>" for name in headers)
    return HTML("<table><thead><tr>" + head + "</tr></thead><tbody>" + "".join(body) + "</tbody></table>")
