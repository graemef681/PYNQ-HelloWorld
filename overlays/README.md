# Local overlay deployment

Overlay binaries are intentionally not stored in Git. After cloning onto a
board, place the matching files at:

```text
overlays/<board>/resizer.bit
overlays/<board>/resizer.hwh
```

For the classic RFSoC4x2 at `192.168.2.197`, run this on the build host after
the repository has been cloned on the board:

```sh
./scripts/deploy_overlay.sh petalinux@192.168.2.197 PYNQ-HelloWorld RFSoC4x2
```

The notebooks automatically prefer this deployed overlay and fall back to a
locally built overlay under `boards/<board>/resizer/`.
