# Results

`scripts/run_characterization.py` writes one directory per run. Generated run
directories are ignored on the main branch. Curated datasets may be committed
on the future `testing` branch with a short note describing the hardware,
software images, network topology, applied `tc` rules and exact command.

Do not compare results unless resolution, frame count, warm-up, polling interval,
overlay hash and synthetic-data generator match.
