# DMA and RPC measurement boundary

## Common application path

```text
changing RGB frame
  → reusable input buffer
  → program resize dimensions
  → arm receive DMA
  → arm send DMA
  → start resize accelerator
  → poll DMA and accelerator completion
  → send wait
  → receive wait / cache synchronization
  → copy resized RGB to a normal NumPy array
```

Classic PYNQ performs those operations in-process. PYNQ.remote presents the
same Python API but turns buffer, MMIO and synchronization operations into gRPC
requests. The logical payload per frame is:

```text
input width × input height × 3
  + output width × output height × 3 bytes
```

This is useful application throughput, not measured Ethernet traffic. Protocol
headers, protobuf framing, TCP acknowledgements and retransmissions are outside
that number.

The RPC table records protobuf `ByteSize()` request/response estimates. These
include remote-buffer stream messages, but are not serialization timings, packet
captures or Ethernet wire-byte measurements.

## Current remote calls

A warmed frame currently includes these RPC categories:

- MMIO reads for DMA and accelerator status;
- MMIO writes for dimensions, DMA addresses/lengths and accelerator start;
- remote-buffer physical-address queries;
- input buffer write and flush;
- output invalidate and streamed read.

The earlier 640×480 observation was 43 generated stub calls: 22 MMIO reads,
11 MMIO writes, six physical-address queries, input write plus flush, and output
invalidate plus read. Treat this as a measured implementation result, not a
fixed property of DMA. Polling and driver versions can change it.

The four-RPC DMA-driver proposal models these Python operations as one RPC each:

```text
recvchannel.transfer
sendchannel.transfer
sendchannel.wait
recvchannel.wait
```

Accelerator configuration/start and bulk buffer movement still have to be
accounted for. Therefore the notebook keeps the four-RPC result as a projection
until that driver is measured directly.

## Synthetic versus webcam

The synthetic path creates deterministic spatial RGB gradients outside the
transfer timer. It removes camera, colour conversion, JPEG and browser effects.
The webcam path adds capture, resize-to-requested-shape, BGR→RGB conversion,
the same FPGA transfer boundary, JPEG encoding and notebook widget updates.
Browser paint time is not acknowledged by the Python kernel, so the displayed
rate is best described as notebook update FPS.
