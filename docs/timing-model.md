# Timing model

Every synthetic test uses a warmup followed by at least 30 measured frames.
`frames` always means measured frames; warmup frames are additional. The
sequential top-level budget is:

```text
pipeline
  generation
  resize
    host preparation
    allocation (zero after the first frame)
    input-buffer copy
    control and DMA start
    completion polling
    waits and output synchronization
    unattributed resize glue
  unattributed pipeline glue
```

The leaf columns further divide control/DMA start, polling and finish. They are
children of those top-level stages and must not be added to the stacked budget
again. `client_process_cpu_ms` is an orthogonal process CPU measurement, not a
wall-time slice.

In remote mode, input-buffer assignment copies into the host-side remote buffer
cache. `sendchannel.transfer()` causes its upload/flush. Receive wait includes
invalidate, response-stream consumption and the remote output download. A 10 ms
poll interval can therefore dominate a fast FPGA operation; use poll count,
completion-check time and sleep time when interpreting this stage.

## What the client can observe

| Quantity | Status |
|---|---|
| Generation, host preparation and NumPy copies | Direct client wall time |
| Classic DMA/control/wait calls | Direct client wall time |
| Remote RPC method count and client-observed elapsed time | Direct, traced run |
| Protobuf message size | `ByteSize()` estimate, not Ethernet wire bytes |
| Client process CPU | Direct, but includes Python and native library CPU |
| Python interpreter overhead alone | Not separable from NumPy, GIL, executor and OS scheduling |
| gRPC serialization/deserialization alone | Requires gRPC codec instrumentation |
| Network transit/queue time alone | Requires correlated client/server timestamps or packet capture |
| Server queue and handler time | Requires server-side request-ID tracing |
| Server C/backend time | Requires spans around the server backend calls |
| FPGA compute time alone | Requires hardware counters or logic-analyser instrumentation |

RPC elapsed times are nested inside resize stages. Their sum is useful for RPC
method analysis but is not an additional component of pipeline latency. The RPC
tracer also perturbs execution, so compare its one-frame trace with the separate
untraced 30-frame measurement rather than mixing them.

To split server handling, C/backend work and transport correctly, add a request
ID and monotonic timestamps at client send/receive, server handler entry/exit,
and immediately around each backend call. Do not estimate network time by simply
subtracting clocks from different machines unless those clocks are synchronized
and the uncertainty is recorded.
