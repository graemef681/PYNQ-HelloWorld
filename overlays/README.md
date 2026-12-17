# Overlay deployment — ZCU104 and RFSoC4x2

Use a matching bitstream and hardware handoff from the same build. The ZCU104
pair is provided. RFSoC4x2 binaries are not hosted: build them using Vivado
2025.2, then copy the generated `resizer.bit` and `resizer.hwh` into the required
clone:

```text
overlays/ZCU104/resizer.bit
overlays/ZCU104/resizer.hwh
overlays/RFSoC4x2/resizer.bit
overlays/RFSoC4x2/resizer.hwh
```

For the default PYNQ.remote workflow, put the pair in the **workstation clone**.
PYNQ.remote uploads/programs the overlay when the notebook loads it. The board
must run a reachable PYNQ.remote server on TCP 7967.

For classic PYNQ local execution, put the pair in the **board clone**. From the
build workstation, after the repository has been cloned onto the board:

```sh
./scripts/deploy_overlay.sh <user>@<board-address> PYNQ-HelloWorld RFSoC4x2
```

Substitute the board address and `ZCU104` for that target. Classic PYNQ with
PYNQ.remote binaries installed follows either placement rule depending on
whether the notebook kernel runs locally or on the workstation.

The notebooks prefer the deployed pair under `overlays/<board>/` and fall back
to `boards/<board>/resizer/`. `PYNQ_HELLOWORLD_OVERLAY` selects an explicit `.bit`
path, with the matching `.hwh` alongside it. Use the same overlay identity when
comparing classic and remote execution on one board.
