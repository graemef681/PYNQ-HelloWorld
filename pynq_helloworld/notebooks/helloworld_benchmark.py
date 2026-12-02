"""Reusable hardware benchmarks for the PYNQ-HelloWorld notebooks."""

import asyncio
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import io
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
    frames=25,
    warmup=5,
    timeout=20,
    progress=print,
):
    """Measure fixed-buffer remote DMA/accelerator time at each resolution."""
    if frames <= warmup:
        raise ValueError("frames must be greater than warmup")
    results = []
    for width, height in resolutions:
        engine = FixedFrameResizer(overlay, width, height, timeout=timeout)
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        samples = []
        try:
            for index in range(frames):
                frame[:] = index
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
    if frames <= warmup:
        raise ValueError("frames must be greater than warmup")
    camera = cv2.VideoCapture(camera_index, cv2.CAP_V4L2)
    if not camera.isOpened():
        raise RuntimeError(f"Cannot open /dev/video{camera_index}")
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    engine = FixedFrameResizer(overlay, width, height, timeout=timeout)
    samples = {name: [] for name in ("capture", "convert", "dma_rpc", "jpeg", "total")}
    try:
        for _ in range(frames):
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
        "samples": samples,
        "mean_ms": mean * 1000,
        "median_ms": median * 1000,
        "p95_ms": p95 * 1000,
    }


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
    if frames <= warmup:
        raise ValueError("frames must be greater than warmup")
    engine = FixedFrameResizer(overlay, width, height, timeout=timeout)
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    payload_bytes = frame.nbytes + (height // 2) * (width // 2) * 3
    frame_rows = []
    experiment_started = time.perf_counter()
    measurement_started = None
    failures = 0
    try:
        for index in range(frames):
            frame[:] = index % 256
            started = time.perf_counter()
            error = ""
            success = True
            try:
                await engine.resize(frame)
            except Exception as exc:
                success = False
                failures += 1
                error = f"{type(exc).__name__}: {exc}"
            completed = time.perf_counter()
            if index == warmup:
                measurement_started = started
            if index >= warmup:
                frame_rows.append({
                    "condition": label,
                    "frame": index - warmup,
                    "latency_ms": (completed - started) * 1000,
                    "success": success,
                    "error": error,
                    "payload_kib": payload_bytes / 1024,
                    "instant_payload_mbps": (
                        payload_bytes * 8 / max(completed - started, 1e-9) / 1_000_000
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
        measurement_ended = time.perf_counter()
        await engine.close()
    successful = [row for row in frame_rows if row["success"]]
    latencies = [row["latency_ms"] for row in successful]
    duration = max(measurement_ended - (measurement_started or experiment_started), 1e-9)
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
        "mean_latency_ms": statistics.mean(latencies) if latencies else float("nan"),
        "p50_latency_ms": statistics.median(latencies) if latencies else float("nan"),
        "p95_latency_ms": percentile(0.95),
        "p99_latency_ms": percentile(0.99),
        "latency_jitter_std_ms": statistics.pstdev(latencies) if len(latencies) > 1 else 0,
        "tail_jitter_p95_p50_ms": percentile(0.95) - percentile(0.50),
        "payload_throughput_mbps": len(successful) * payload_bytes * 8 / duration / 1_000_000,
    }
    return summary, frame_rows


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
