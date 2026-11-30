# Results

All runs so far used 2 × **c6525-25g** nodes (Utah cluster): ConnectX-5 25 GbE (`mlx5`, firmware 16.28.4512), Ubuntu 22.04, kernel 5.15.

| Folder | What it is |
|---|---|
| `pipeline_node0/20261129T115644Z/` | **Current baseline.** Full `run_all.sh` sweep (5 reps, 64 B–1 MB), commit `504bac8`, no uncommitted changes. Includes per-test CPU measurement, event-mode RDMA and one-process-per-flow iperf3. Start with `report_tables.md` and `figures/`. |
| `pipeline_node0/20261129T005124Z/` | Earlier full sweep (commit `f1c692f`), before CPU measurement and event-mode tests were added. Superseded. |
| `pipeline_node0/20261129T003843Z/`, `20261129T004143Z/` | `--quick` smoke tests (1 rep, 3 sizes). Pipeline checks only, not results. |
| `runs/20261128_170305/`, `2026-11-28/` | Early runs from the 28 Nov bring-up, made before the current pipeline format. Kept for the project log. |

Each pipeline run folder contains:

- `run_info.txt`: the configuration and git commit.
- `env_client.txt` and `env_server.txt`: the hardware and driver state.
- `preflight.txt`: the network-path checks.
- `raw/`: every tool's raw output (plus `.cpu` snapshots).
- `results.csv`: every repetition.
- `summary.csv`: means, standard deviations and 95% CIs.
- `report_tables.md` and `figures/`: the generated tables and plots.
