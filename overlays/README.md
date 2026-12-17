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

For a manually copied board pair, this layout is also accepted:

```text
boards/ZCU104/resizer.bit
boards/ZCU104/resizer.hwh
boards/RFSoC4x2/resizer.bit
boards/RFSoC4x2/resizer.hwh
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

The notebooks search `overlays/<board>/`, then `boards/<board>/`, then the Vivado
build directory `boards/<board>/resizer/`. The files must be named
`resizer.bit` and `resizer.hwh`. Directory names are case-sensitive on Linux:
use `RFSoC4x2`, not `RFSoCrx2`. `PYNQ_HELLOWORLD_OVERLAY` can select an explicit
`.bit` path, with the matching `.hwh` basename alongside it. Use the same overlay
identity when comparing Classic and remote execution on one board.

For the RFSoC4x2 build-directory layout, verify the exact case and names:

```bash
ls -l boards/RFSoC4x2/resizer/resizer.bit \
      boards/RFSoC4x2/resizer/resizer.hwh
```

If an error lists only one older search location, update that clone before
retrying. Overlay-search changes are Python source changes and are not added to
an existing clone merely by copying the bitstream files.
