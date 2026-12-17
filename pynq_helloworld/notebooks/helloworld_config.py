"""Select local or PYNQ.remote execution and find the matching overlay."""

from dataclasses import dataclass
import os
from pathlib import Path
import sys


BOARD_ALIASES = {
    "zcu104": "ZCU104",
    "rfsoc4x2": "RFSoC4x2",
    "rfsoc-4x2": "RFSoC4x2",
}


@dataclass(frozen=True)
class HelloWorldConfig:
    repo: Path
    mode: str
    board: str
    remote_device: str | None
    overlay: Path

    def __str__(self):
        target = self.remote_device if self.remote_device else "local PYNQ device"
        return f"PYNQ-HelloWorld: mode={self.mode}, board={self.board}, target={target}, overlay={self.overlay}"


def find_repo(start=None):
    start = Path(start or Path.cwd()).resolve()
    for path in (start, *start.parents):
        if (path / "boards").is_dir() and (path / "pynq_helloworld").is_dir():
            return path
    raise RuntimeError("Run Jupyter from a clone of PYNQ-HelloWorld")


def _local_board_name():
    path = Path("/proc/device-tree/chosen/pynq_board")
    if not path.exists():
        return None
    return path.read_bytes().rstrip(b"\0").decode(errors="replace")


def _normalise_board(name):
    if not name:
        return None
    return BOARD_ALIASES.get(name.strip().lower(), name.strip())


def configure():
    """Configure PYNQ before it is imported and resolve a bit/HWH pair.

    Environment overrides:
      PYNQ_HELLOWORLD_MODE=auto|local|remote
      PYNQ_HELLOWORLD_BOARD=ZCU104|RFSoC4x2
      PYNQ_HELLOWORLD_OVERLAY=/absolute/path/to/resizer.bit
    """
    if "pynq" in sys.modules:
        raise RuntimeError("Call helloworld_config.configure() before importing pynq")
    repo = find_repo()
    requested_mode = os.getenv("PYNQ_HELLOWORLD_MODE", "auto").strip().lower()
    if requested_mode not in ("auto", "local", "remote"):
        raise ValueError("PYNQ_HELLOWORLD_MODE must be auto, local or remote")

    detected_board = _normalise_board(_local_board_name())
    configured_remote = os.getenv("PYNQ_REMOTE_DEVICES", "").strip()
    if requested_mode == "auto" and detected_board is None and not configured_remote:
        raise RuntimeError(
            "No local PYNQ board was detected. Set PYNQ_REMOTE_DEVICES and "
            "PYNQ_HELLOWORLD_BOARD before starting Jupyter for remote mode."
        )
    local = requested_mode == "local" or (
        requested_mode == "auto" and detected_board is not None and not configured_remote
    )
    if local:
        os.environ.pop("PYNQ_REMOTE_DEVICES", None)
        remote_device = None
        board = _normalise_board(os.getenv("PYNQ_HELLOWORLD_BOARD")) or detected_board
        mode = "local"
    else:
        remote_device = configured_remote
        if not remote_device:
            raise ValueError("Set PYNQ_REMOTE_DEVICES for remote mode")
        board = _normalise_board(os.getenv("PYNQ_HELLOWORLD_BOARD"))
        if not board:
            raise ValueError("Set PYNQ_HELLOWORLD_BOARD for remote mode")
        mode = "remote"

    if not board:
        raise RuntimeError("Could not determine the board; set PYNQ_HELLOWORLD_BOARD")
    if board not in ("ZCU104", "RFSoC4x2"):
        raise ValueError(f"Unsupported board {board}; use ZCU104 or RFSoC4x2")
    explicit_overlay = os.getenv("PYNQ_HELLOWORLD_OVERLAY")
    directories = [
        repo / "overlays" / board,
        repo / "boards" / board,
        repo / "boards" / board / "resizer",
    ]
    candidates = ([Path(explicit_overlay).expanduser()] if explicit_overlay else
                  [directory / "resizer.bit" for directory in directories])
    overlay = next((path.resolve() for path in candidates if path.is_file()), None)
    if overlay is None:
        searched = "\n".join(f"  - {path}" for path in candidates)
        raise FileNotFoundError(
            f"No resizer bitstream for {board}. Set "
            f"PYNQ_HELLOWORLD_OVERLAY or copy the pair to:\n{searched}"
        )
    hwh = overlay.with_suffix(".hwh")
    if not hwh.is_file():
        raise FileNotFoundError(f"Matching hardware handoff is missing: {hwh}")
    return HelloWorldConfig(repo, mode, board, remote_device, overlay)
