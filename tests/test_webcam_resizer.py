"""Lifecycle tests with fake DMA; these do not validate FPGA pixel arithmetic."""
import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest

import numpy as np

MODULE = Path(__file__).parents[1] / 'pynq_helloworld/notebooks/remote_ui.py'
spec = importlib.util.spec_from_file_location('webcam_ui', MODULE)
ui_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui_module)


class Buffer(np.ndarray):
    def __new__(cls, shape):
        obj = np.zeros(shape, dtype=np.uint8).view(cls)
        obj.physical_address = 0x10000000
        obj.freed = False
        return obj

    def freebuffer(self):
        self.freed = True


class Hardware:
    def __init__(self):
        self.events, self.allocations = [], []
        self.stuck = False
        self.fail_send = False
        self.fail_status = False
        self.control = 4
        self.registers = SimpleNamespace()
        self.device = object()
        self.send = Channel(self, 'send')
        self.recv = Channel(self, 'recv')
        self.overlay = SimpleNamespace(
            device=self.device,
            axi_dma_0=SimpleNamespace(sendchannel=self.send, recvchannel=self.recv),
            resize_accel_0=SimpleNamespace(read=lambda _: self.control,
                                          write=self.start, register_map=self.registers))

    def allocate(self, shape, dtype, target):
        assert target is self.device
        assert dtype == np.uint8
        result = Buffer(shape)
        self.allocations.append(result)
        return result

    def start(self, offset, value):
        self.events.append(('start', offset, value))

    def engine(self, **kwargs):
        return ui_module.FixedFrameResizer(self.overlay, width=8, height=8,
                                          allocator=self.allocate, **kwargs)


class Channel:
    _max_size = 1 << 26
    running = True

    def __init__(self, hw, name):
        self.hw, self.name = hw, name
        self.buffer = None
        self.transferred = 0

    @property
    def error(self):
        return self.hw.fail_status

    @property
    def idle(self):
        return not self.hw.stuck

    def transfer(self, buffer):
        self.hw.events.append((self.name, 'transfer', id(buffer), buffer.nbytes))
        if self.name == 'send' and self.hw.fail_send:
            raise RuntimeError('injected send failure')
        self.buffer = buffer

    def wait(self):
        assert self.idle
        self.hw.events.append((self.name, 'wait'))
        if self.name == 'recv':
            # Simulate remote invalidate: host output changes ONLY on wait().
            self.buffer[:] = self.hw.send.buffer[::2, ::2]
        self.transferred = self.buffer.nbytes


class Camera:
    def __init__(self, _index):
        self.released = False

    def isOpened(self):
        return True

    def set(self, *_):
        return False  # Camera deliberately ignores requested resolution.

    def read(self):
        frame = np.zeros((13, 19, 3), dtype=np.uint8)
        frame[:] = [10, 20, 30]  # BGR
        return True, frame

    def release(self):
        self.released = True


class ResizerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engines = []
        self.uis = []

    async def asyncTearDown(self):
        for ui in self.uis:
            await ui.close()
        for engine in self.engines:
            await engine.close()
        # All hardware here is fake. Production must never clear this latch.
        ui_module._QUARANTINED_ENGINES.clear()

    def engine(self, hw, **kwargs):
        engine = hw.engine(**kwargs)
        self.engines.append(engine)
        return engine

    async def test_100_frames_reuse_buffers_and_refresh_remote_output(self):
        hw = Hardware()
        engine = self.engine(hw)
        for value in range(100):
            output = await engine.resize(np.full((8, 8, 3), value, np.uint8))
            np.testing.assert_array_equal(output, np.full((4, 4, 3), value, np.uint8))
        self.assertEqual(len(hw.allocations), 2)
        for i in range(0, len(hw.events), 5):
            events = hw.events[i:i + 5]
            self.assertEqual(events[0][:2], ('recv', 'transfer'))
            self.assertEqual(events[1][:2], ('send', 'transfer'))
            self.assertEqual(events[2], ('start', 0, 1))
            self.assertEqual(events[3:], [('send', 'wait'), ('recv', 'wait')])
        self.assertEqual(vars(hw.registers), dict(src_rows=8, src_cols=8, dst_rows=4, dst_cols=4))
        await engine.close()
        self.assertTrue(all(b.freed for b in hw.allocations))

    async def test_wrong_shape_rejected_before_any_dma(self):
        hw = Hardware()
        engine = self.engine(hw)
        with self.assertRaises(ValueError):
            await engine.resize(np.zeros((10, 8, 3), np.uint8))
        self.assertEqual(hw.events, [])
        self.assertIsNone(engine.fault)

    async def test_partial_arm_failure_retains_buffers_and_blocks_retry(self):
        hw = Hardware()
        hw.fail_send = True
        engine = self.engine(hw)
        with self.assertRaisesRegex(RuntimeError, 'injected'):
            await engine.resize(np.zeros((8, 8, 3), np.uint8))
        await engine.close()
        self.assertTrue(all(not b.freed for b in hw.allocations))
        with self.assertRaises(RuntimeError):
            await engine.resize(np.zeros((8, 8, 3), np.uint8))
        with self.assertRaises(RuntimeError):
            hw.engine()

    async def test_stalled_dma_times_out_without_freeing(self):
        hw = Hardware()
        hw.stuck = True
        engine = self.engine(hw, timeout=.05, poll_interval=.001)
        with self.assertRaises(TimeoutError):
            await engine.resize(np.zeros((8, 8, 3), np.uint8))
        self.assertTrue(all(not b.freed for b in hw.allocations))

    async def test_error_status_stops_without_wait(self):
        hw = Hardware()
        hw.fail_status = True
        engine = self.engine(hw)
        with self.assertRaises(RuntimeError):
            await engine.resize(np.zeros((8, 8, 3), np.uint8))
        self.assertNotIn(('recv', 'wait'), hw.events)

    async def test_auto_restart_rejected_before_register_changes(self):
        hw = Hardware()
        hw.control = 0x84
        engine = self.engine(hw)
        with self.assertRaises(RuntimeError):
            await engine.resize(np.zeros((8, 8, 3), np.uint8))
        self.assertEqual(vars(hw.registers), {})
        self.assertEqual(hw.events, [])

    async def test_overlap_rejected_and_cancel_quarantines(self):
        hw = Hardware()
        hw.stuck = True
        engine = self.engine(hw)
        task = asyncio.create_task(engine.resize(np.zeros((8, 8, 3), np.uint8)))
        while not engine._armed:
            await asyncio.sleep(.001)
        with self.assertRaises(RuntimeError):
            await engine.resize(np.zeros((8, 8, 3), np.uint8))
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await engine.close()
        self.assertTrue(all(not b.freed for b in hw.allocations))

    async def test_webcam_normalizes_resolution_and_stop_restart(self):
        hw = Hardware()
        ui = ui_module.WebcamResizerUI(width=8, height=8, overlay=hw.overlay,
            allocator=hw.allocate, camera_factory=Camera, fps=100)
        self.uis.append(ui)
        await ui.snapshot()
        self.assertEqual(ui.frames, 1)
        self.assertEqual(len(ui.metrics_history), 1)
        self.assertEqual(ui.metrics["frame"], 1)
        self.assertGreater(ui.metrics["latency_ms"], 0)
        self.assertGreater(ui.metrics["raw_payload_mbps"], 0)
        np.testing.assert_array_equal(np.asarray(ui.current_pil)[0, 0], [30, 20, 10])
        self.assertEqual(ui.current_pil.size, (8, 8))
        task = ui.start()
        self.assertIs(task, ui.start())
        while ui.frames < 4:
            await asyncio.sleep(.005)
        self.assertGreater(ui.metrics["displayed_fps"], 0)
        ui.stop()
        await task
        count = ui.frames
        await ui.snapshot()
        self.assertEqual(ui.frames, count + 1)
        self.assertEqual(len(hw.allocations), 2)
        camera = ui._cap
        await ui.close()
        self.assertTrue(camera.released)
        self.assertTrue(all(b.freed for b in hw.allocations))
        with self.assertRaises(RuntimeError):
            ui.start()

    async def test_invalid_dimensions(self):
        hw = Hardware()
        for w, h in [(0, 8), (3842, 8), (8, 2162), (7, 8), (6, 6)]:
            with self.assertRaises(ValueError):
                ui_module.FixedFrameResizer(hw.overlay, w, h, hw.allocate)


if __name__ == '__main__':
    unittest.main()
