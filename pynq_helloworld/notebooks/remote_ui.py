"""Webcam-only, fixed-frame PYNQ.remote resizer demo.

The camera belongs to the machine running the notebook kernel. Frames are
normalised to one RGB shape, and each DMA transaction finishes before the next
frame starts. A failed/uncertain DMA transaction requires a fresh overlay and
kernel after stopping/resetting the remote board: its allocations are deliberately
retained rather than freed while PL might still access them.
"""

import asyncio
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from html import escape
import io
import time
import traceback

import ipywidgets as widgets
import numpy as np
from IPython.display import display
from PIL import Image

try:
    import cv2
except ImportError:
    cv2 = None

# Keep allocations alive after a timeout or cancellation of in-flight hardware.
# Releasing them before resetting the hardware could corrupt another allocation.
_QUARANTINED_ENGINES = []


class FixedFrameResizer:
    """One fixed pair of RGB DMA buffers and at most one transaction at a time.

    ``overlay`` must expose device, axi_dma_0 and resize_accel_0. ``allocator``
    follows pynq.allocate(shape=..., dtype=..., target=...). These injectable
    objects also allow the transaction lifecycle to be tested without a board.
    """

    def __init__(self, overlay, width=640, height=480, allocator=None,
                 timeout=10.0, poll_interval=0.01):
        if _QUARANTINED_ENGINES:
            raise RuntimeError("A previous DMA operation is uncertain; stop/reset the remote board, restart the kernel, then reload the overlay")
        if not isinstance(width, int) or not isinstance(height, int):
            raise ValueError("width and height must be integers")
        if not 2 <= width <= 3840 or not 2 <= height <= 2160:
            raise ValueError("Input must be between 2×2 and 3840×2160 pixels")
        if width % 2 or height % 2:
            raise ValueError("Use even width and height for the half-size output")
        # Stream width converters pack RGB into 32-bit DMA words. Keeping both
        # byte counts word-aligned avoids partial-word differences between IPs.
        if ((width // 2) * (height // 2) * 3) % 4:
            raise ValueError("Half-size RGB output byte count must be divisible by 4")
        if timeout <= 0 or poll_interval <= 0:
            raise ValueError("timeout and poll_interval must be positive")
        if allocator is None:
            from pynq import allocate
            allocator = allocate
        self.overlay = overlay
        self.dma = overlay.axi_dma_0
        self.resizer = overlay.resize_accel_0
        self.width, self.height = width, height
        self.output_width, self.output_height = width // 2, height // 2
        self.timeout, self.poll_interval = float(timeout), float(poll_interval)
        self._allocator = allocator
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pynq-resizer")
        self._input = self._output = None
        self._busy = False
        self._armed = False
        self._closed = False
        self.fault = None

    async def _call(self, function, *args):
        # Some remote operations include synchronous gRPC calls. A worker keeps
        # the notebook responsive even if a remote call itself stops replying.
        future = asyncio.get_running_loop().run_in_executor(self._executor, function, *args)
        return await asyncio.wait_for(asyncio.shield(future), self.timeout)

    def _allocate(self):
        if self._input is not None:
            return
        self._input = self._allocator(
            shape=(self.height, self.width, 3), dtype=np.uint8,
            target=self.overlay.device)
        try:
            self._output = self._allocator(
                shape=(self.output_height, self.output_width, 3), dtype=np.uint8,
                target=self.overlay.device)
        except BaseException:
            self._input.freebuffer()
            self._input = None
            raise
        for channel, buffer in ((self.dma.sendchannel, self._input),
                                (self.dma.recvchannel, self._output)):
            maximum = getattr(channel, "_max_size", None)
            if maximum is not None and buffer.nbytes > maximum:
                raise ValueError(f"Frame requires {buffer.nbytes} bytes; DMA limit is {maximum}")
            # These designs map the lower 2 GiB of PS DDR to the DMA.
            address = int(buffer.physical_address)
            if address < 0 or address + buffer.nbytes > 0x80000000:
                raise ValueError("DMA buffer must lie within the lower 2 GiB of PS DDR")

    def _copy_input(self, rgb):
        self._input[:] = rgb

    def _arm(self, timings=None):
        r = self.resizer
        started = time.perf_counter()
        # An existing auto-restarting accelerator cannot be safely adopted.
        control = int(r.read(0x00))
        if control & 0x80:
            raise RuntimeError("Accelerator auto-restart is enabled; reload the overlay first")
        if not control & 0x04:
            raise RuntimeError("Accelerator is not idle; reload the overlay first")
        checked = time.perf_counter()
        r.register_map.src_rows = self.height
        r.register_map.src_cols = self.width
        r.register_map.dst_rows = self.output_height
        r.register_map.dst_cols = self.output_width
        configured = time.perf_counter()
        # Mark uncertain before the first write that may arm a transfer.
        self._armed = True
        self.dma.recvchannel.transfer(self._output)
        recv_armed = time.perf_counter()
        self.dma.sendchannel.transfer(self._input)
        send_armed = time.perf_counter()
        r.write(0x00, 0x01)  # single frame; deliberately no auto-restart bit
        accelerator_started = time.perf_counter()
        if timings is not None:
            timings.update({
                "accelerator_check_ms": (checked - started) * 1000,
                "dimension_config_ms": (configured - checked) * 1000,
                "recv_transfer_ms": (recv_armed - configured) * 1000,
                "send_transfer_ms": (send_armed - recv_armed) * 1000,
                "accelerator_start_ms": (accelerator_started - send_armed) * 1000,
            })

    def _completed(self):
        channels = (self.dma.sendchannel, self.dma.recvchannel)
        for channel in channels:
            if channel.error:
                raise RuntimeError("DMA reported an error; reload the overlay before retrying")
            if not channel.running:
                raise RuntimeError("DMA channel halted; reload the overlay before retrying")
        return all(channel.idle for channel in channels) and bool(self.resizer.read(0x00) & 0x04)

    def _finish(self, timings=None):
        # wait() also invalidates the receive buffer, including copying the
        # remote allocation back to its host cache. Polling idle alone omits it.
        started = time.perf_counter()
        self.dma.sendchannel.wait()
        send_waited = time.perf_counter()
        self.dma.recvchannel.wait()
        recv_waited = time.perf_counter()
        transferred = getattr(self.dma.recvchannel, "transferred", self._output.nbytes)
        if transferred != self._output.nbytes:
            raise RuntimeError(f"Expected {self._output.nbytes} output bytes, received {transferred}")
        self._armed = False
        output = np.array(self._output, copy=True)
        copied = time.perf_counter()
        if timings is not None:
            timings.update({
                "send_wait_ms": (send_waited - started) * 1000,
                "recv_wait_ms": (recv_waited - send_waited) * 1000,
                "output_copy_ms": (copied - recv_waited) * 1000,
            })
        return output

    def _quarantine(self, error):
        self.fault = error
        if self not in _QUARANTINED_ENGINES:
            _QUARANTINED_ENGINES.append(self)

    async def resize(self, rgb, timings=None):
        """Resize exactly one fixed-shape RGB uint8 frame; return a host copy."""
        if _QUARANTINED_ENGINES:
            raise RuntimeError("A previous DMA operation is uncertain; stop/reset the remote board, restart the kernel, then reload the overlay")
        if self._closed or self.fault is not None:
            raise RuntimeError("Resizer is closed or faulted; stop/reset the remote board, restart the kernel, then reload the overlay")
        if self._busy:
            raise RuntimeError("A frame is already being processed")
        resize_started = time.perf_counter()
        prepared_started = resize_started
        rgb = np.asarray(rgb)
        if rgb.shape != (self.height, self.width, 3) or rgb.dtype != np.uint8:
            raise ValueError(f"Expected uint8 RGB shape {(self.height, self.width, 3)}")
        rgb = np.ascontiguousarray(rgb)
        prepared_ended = time.perf_counter()
        self._busy = True
        try:
            allocate_started = time.perf_counter()
            await self._call(self._allocate)
            allocate_ended = time.perf_counter()
            copy_started = allocate_ended
            await self._call(self._copy_input, rgb)
            copy_ended = time.perf_counter()
            arm_started = copy_ended
            await self._call(self._arm, timings)
            arm_ended = time.perf_counter()
            poll_started = arm_ended
            polls = 0
            check_elapsed = 0
            sleep_elapsed = 0
            deadline = time.monotonic() + self.timeout
            while True:
                check_started = time.perf_counter()
                completed = await self._call(self._completed)
                check_elapsed += time.perf_counter() - check_started
                if completed:
                    break
                polls += 1
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"DMA did not finish within {self.timeout:g} seconds")
                sleep_started = time.perf_counter()
                await asyncio.sleep(self.poll_interval)
                sleep_elapsed += time.perf_counter() - sleep_started
            poll_ended = time.perf_counter()
            finish_started = poll_ended
            output = await self._call(self._finish, timings)
            finish_ended = time.perf_counter()
            if timings is not None:
                top_level = {
                    "host_prepare_ms": (prepared_ended - prepared_started) * 1000,
                    "allocation_ms": (allocate_ended - allocate_started) * 1000,
                    "input_buffer_copy_ms": (copy_ended - copy_started) * 1000,
                    "control_dma_start_ms": (arm_ended - arm_started) * 1000,
                    "completion_poll_ms": (poll_ended - poll_started) * 1000,
                    "completion_check_ms": check_elapsed * 1000,
                    "poll_sleep_ms": sleep_elapsed * 1000,
                    "wait_output_sync_ms": (finish_ended - finish_started) * 1000,
                    "resize_total_ms": (finish_ended - resize_started) * 1000,
                    "completion_polls": polls + 1,
                }
                accounted = sum(top_level[name] for name in (
                    "host_prepare_ms", "allocation_ms", "input_buffer_copy_ms",
                    "control_dma_start_ms", "completion_poll_ms",
                    "wait_output_sync_ms",
                ))
                top_level["resize_unattributed_ms"] = max(
                    0, top_level["resize_total_ms"] - accounted)
                timings.update(top_level)
            return output
        except BaseException as error:
            # A timed-out RPC may still execute later, including allocating or
            # arming DMA. Retain the entire owner even if _armed is still false.
            self._quarantine(error)
            raise
        finally:
            self._busy = False

    def _free(self):
        for name in ("_input", "_output"):
            buffer = getattr(self, name)
            if buffer is not None:
                buffer.freebuffer()
                setattr(self, name, None)

    async def close(self):
        """Release idle allocations. Faulted transactions remain quarantined."""
        if self._busy:
            raise RuntimeError("Wait for the current frame before closing the resizer")
        if self._closed:
            return
        self._closed = True
        if self.fault is None:
            try:
                await self._call(self._free)
            finally:
                self._executor.shutdown(wait=False)
        else:
            self._executor.shutdown(wait=False)


class WebcamResizerUI:
    """Capture → remote FPGA resize → display, serially for every frame.

    Use Start for repeated frames, Stop to finish the current frame, Snapshot
    for one capture/resize, and ``await ui.close()`` before replacing the UI.
    The USB webcam must be attached to the notebook kernel host.
    """

    def __init__(self, width=640, height=480, bitstream=None, mode="webcam",
                 camera_index=0, fps=5.0, timeout=10.0, *, overlay=None,
                 allocator=None, camera_factory=None):
        # Check before Overlay() can reprogram hardware: a timed-out worker may
        # still be completing writes against the previous design.
        if _QUARANTINED_ENGINES:
            raise RuntimeError("A previous DMA operation is uncertain; stop/reset the remote board, restart the kernel, then reload the overlay")
        if mode != "webcam":
            raise ValueError("This demo supports mode='webcam' only")
        if fps <= 0:
            raise ValueError("fps must be positive")
        if overlay is None:
            if not bitstream:
                raise ValueError("Provide a bitstream or an overlay")
            from pynq import Overlay
            overlay = Overlay(bitstream)
        self.engine = FixedFrameResizer(overlay, width, height, allocator, timeout)
        self._camera_factory = camera_factory
        self._camera_index = camera_index
        self._cap = None
        self._camera_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="webcam")
        self._task = None
        self._close_task = None
        self._stop_requested = False
        self._closed = False
        self._fps = float(fps)
        self._timeout = float(timeout)
        self._camera_fault = False
        self.frames = 0
        self.metrics = {}
        self.metrics_history = deque(maxlen=2000)
        self._completion_times = deque(maxlen=31)
        self.current_pil = None
        self._out_pil = None
        self.status = widgets.HTML("Ready. Click Snapshot to test one frame, then Start.")
        self.start_button = widgets.Button(description="Start", button_style="success")
        self.stop_button = widgets.Button(description="Stop", disabled=True)
        self.snapshot_button = widgets.Button(description="Snapshot", button_style="primary")
        self.input_image = widgets.Image(format="jpeg")
        self.output_image = widgets.Image(format="jpeg")
        self.input_caption = widgets.HTML()
        self.output_caption = widgets.HTML()
        self.start_button.on_click(lambda _: self.start())
        self.stop_button.on_click(lambda _: self.stop())
        self.snapshot_button.on_click(lambda _: self._schedule(False))
        self.widget = widgets.VBox([
            widgets.HTML("<h3>PYNQ-HelloWorld</h3>"),
            widgets.HBox([self.start_button, self.stop_button, self.snapshot_button]),
            self.status,
            widgets.HBox([
                widgets.VBox([widgets.HTML("<b>Webcam input</b>"), self.input_image,
                              self.input_caption], layout=widgets.Layout(width="49%")),
                widgets.VBox([widgets.HTML("<b>FPGA output</b>"), self.output_image,
                              self.output_caption], layout=widgets.Layout(width="49%")),
            ]),
        ])

    def render(self):
        display(self.widget)
        return self

    def _buttons(self, busy):
        unavailable = self._closed or self.engine.fault is not None or self._camera_fault
        self.start_button.disabled = busy or unavailable
        self.snapshot_button.disabled = busy or unavailable
        self.stop_button.disabled = not busy

    def _capture(self):
        if cv2 is None:
            raise RuntimeError("Install opencv-python on the notebook kernel host")
        if self._cap is None:
            factory = self._camera_factory or cv2.VideoCapture
            self._cap = factory(self._camera_index)
            if not self._cap.isOpened():
                self._cap.release()
                self._cap = None
                raise RuntimeError(f"Cannot open USB camera {self._camera_index}")
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.engine.width)
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.engine.height)
            self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        ok, frame = self._cap.read()
        if not ok or frame is None:
            raise RuntimeError("USB camera capture failed")
        # Camera resolution requests are advisory. Always enforce the DMA shape.
        frame = cv2.resize(frame, (self.engine.width, self.engine.height),
                           interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    async def _camera_call(self, function):
        future = asyncio.get_running_loop().run_in_executor(self._camera_executor, function)
        try:
            return await asyncio.wait_for(asyncio.shield(future), self._timeout)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            self._camera_fault = True
            raise

    @staticmethod
    def _jpeg(image):
        data = io.BytesIO()
        image.save(data, format="JPEG", quality=85)
        return data.getvalue()

    async def _frame(self):
        started = time.monotonic()
        rgb = await self._camera_call(self._capture)
        output = await self.engine.resize(rgb)
        self.current_pil = Image.fromarray(rgb)
        self._out_pil = Image.fromarray(output)
        self.input_image.value = self._jpeg(self.current_pil)
        self.output_image.value = self._jpeg(self._out_pil)
        # Use one shared display scale to preserve the visible half-size ratio.
        scale = min(1.0, 560 / self.engine.width)
        self.input_image.layout.width = f"{int(self.engine.width * scale)}px"
        self.output_image.layout.width = f"{int(self.engine.output_width * scale)}px"
        self.input_caption.value = f"{self.engine.width} × {self.engine.height} RGB"
        self.output_caption.value = f"{self.engine.output_width} × {self.engine.output_height} RGB"
        self.frames += 1
        elapsed = time.monotonic() - started
        completed = time.monotonic()
        self._completion_times.append(completed)
        if len(self._completion_times) > 1:
            displayed_fps = ((len(self._completion_times) - 1) /
                             (self._completion_times[-1] - self._completion_times[0]))
        else:
            displayed_fps = 0.0
        payload_bytes = (self.engine.width * self.engine.height * 3 +
                         self.engine.output_width * self.engine.output_height * 3)
        payload_mbps = payload_bytes * 8 / max(elapsed, 1e-9) / 1_000_000
        self.metrics = {
            "frame": self.frames,
            "timestamp": time.time(),
            "displayed_fps": displayed_fps,
            "latency_ms": elapsed * 1000,
            "raw_payload_mbps": payload_mbps,
        }
        self.metrics_history.append(dict(self.metrics))
        self.status.value = (
            f"Frame {self.frames} · displayed {displayed_fps:.2f} FPS "
            f"· latency {elapsed * 1000:.0f} ms "
            f"· raw payload {payload_mbps:.1f} Mbit/s"
        )

    async def _run(self, repeat):
        try:
            while not self._stop_requested:
                started = time.monotonic()
                await self._frame()
                if not repeat:
                    break
                await asyncio.sleep(max(0.001, 1 / self._fps - (time.monotonic() - started)))
        except Exception:
            details = escape(traceback.format_exc())
            self.status.value = f"<b>Stopped after an error.</b><pre>{details}</pre>"
            if self.engine.fault is not None:
                self.status.value += "Stop/reset the remote board, restart the kernel, then reload the overlay before retrying."
            if self._camera_fault:
                self.status.value += "Camera operation timed out; restart the kernel and reconnect the webcam before retrying."
        finally:
            self._buttons(False)

    def _schedule(self, repeat):
        if self._closed or self.engine.fault is not None or self._camera_fault:
            raise RuntimeError("UI is closed or faulted; create a new UI after recovery")
        if self._task is not None and not self._task.done():
            return self._task
        loop = asyncio.get_running_loop()
        self._stop_requested = False
        self._buttons(True)
        self._task = loop.create_task(self._run(repeat))
        return self._task

    def start(self):
        """Schedule repeated capture/resize. Returns the notebook asyncio task."""
        return self._schedule(True)

    def stop(self):
        """Request stop after this frame; return the task to optionally await."""
        self._stop_requested = True
        self.stop_button.disabled = True
        return self._task

    async def snapshot(self):
        """Capture and resize one frame, waiting for it to finish."""
        if self._task is not None and not self._task.done():
            raise RuntimeError("Stop the live loop before taking a snapshot")
        await self._schedule(False)

    def _release_camera(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    async def _close_resources(self):
        try:
            if self._task is not None:
                try:
                    await asyncio.shield(self._task)
                except asyncio.CancelledError:
                    if not self._task.cancelled():
                        raise
            await self.engine.close()
        finally:
            try:
                if not self._camera_fault:
                    await self._camera_call(self._release_camera)
            finally:
                self._camera_executor.shutdown(wait=False)
                self._buttons(False)
        self.status.value = "Closed."

    async def close(self):
        """Finish the active frame, then release camera and idle DMA buffers."""
        if self._close_task is None:
            self._closed = True
            self.stop()
            self._buttons(True)
            self._close_task = asyncio.get_running_loop().create_task(self._close_resources())
        # Cleanup continues if the notebook cell awaiting it is interrupted.
        await asyncio.shield(self._close_task)


# Existing notebook imports continue to work, with webcam as the only mode.
SimpleCaptureUI = WebcamResizerUI
