# Host setup

Complete this once before running PYNQ.remote tests, preparing datasets or
opening the analysis notebooks. The setup scripts create the repository-local
`.venv`, install the selected PYNQ.remote PYNQ checkout and requirements, and
register the **PYNQ-HelloWorld** Jupyter kernel.

## Linux

```bash
cd /path/to/PYNQ-HelloWorld
export PYNQ_REMOTE_SOURCE=/path/to/PYNQ.remote/applications/PYNQ
./scripts/setup_host.sh
source .venv/bin/activate
```

For later sessions, only the final activation command is required.

## Windows PowerShell

```powershell
cd C:\path\to\PYNQ-HelloWorld
$env:PYNQ_REMOTE_SOURCE = "C:\path\to\PYNQ.remote\applications\PYNQ"
.\scripts\setup_host.ps1
.\.venv\Scripts\Activate.ps1
```

For later sessions, only the final activation command is required. If local
PowerShell execution policy blocks repository scripts, allow scripts for the
current process according to your organisation's policy, then rerun the setup.

## Select a remote target

Set these variables after activating the environment and before importing
`pynq` or starting Jupyter:

Linux:

```bash
export PYNQ_REMOTE_DEVICES=<board-address>
export PYNQ_HELLOWORLD_BOARD=RFSoC4x2  # or ZCU104
```

Windows PowerShell:

```powershell
$env:PYNQ_REMOTE_DEVICES = "<board-address>"
$env:PYNQ_HELLOWORLD_BOARD = "RFSoC4x2" # or ZCU104
```

Start Jupyter with `jupyter lab`. Restart the kernel whenever the target or
environment changes. Classic PYNQ does not use these host scripts: run
`scripts/setup_classic_board.sh` once inside the repository clone on the board
and use `/usr/local/share/pynq-venv`.
