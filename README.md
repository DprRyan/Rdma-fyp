# TCP/IP vs RDMA (RoCE v2) on CloudLab

A reproducible experimental comparison of the Linux TCP/IP stack and hardware RDMA over Converged Ethernet (RoCE v2), run on bare-metal [CloudLab](https://www.cloudlab.us/) nodes.

This is the experiment pipeline for my final-year project (COM3001, BSc Computer Science, University of Surrey, 2026–27). It is **work in progress**: the methodology and scripts may still change before the final report.

## What it measures

Two identical nodes, connected back-to-back over the same Ethernet experiment network and the same Mellanox/NVIDIA ConnectX NIC, so the transport is the only thing that changes:

| | TCP/IP | RDMA (RoCE v2) |
|---|---|---|
| Latency | netperf `TCP_RR` | perftest `ib_send_lat`, `ib_write_lat`, `ib_read_lat` |
| Throughput | netperf `TCP_STREAM` | perftest `ib_send_bw`, `ib_write_bw`, `ib_read_bw` |
| Scaling | iperf3, 1–16 flows (one process per flow) | `ib_write_bw`, 1–16 queue pairs |
| CPU cost | `/proc/stat` on both ends, around every test | same, plus event-driven (`-e`) RDMA for a fair comparison with interrupt-driven TCP |

Message sizes run from 64 B to 1 MB, with 5 repetitions per point. The results report means with 95% confidence intervals.

## Preliminary results (2 × c6525-25g, 25 GbE ConnectX-5)

From run [`results/pipeline_node0/20261129T115644Z`](results/pipeline_node0/20261129T115644Z/report_tables.md):

- **Latency:** at 64 B, one-way latency is 20.8 µs for TCP and 2.2 µs for an RDMA write, about 9× lower. The gap narrows to about 1.6× at 1 MB, where wire time dominates.
- **Throughput:** RDMA reaches line rate (24.5 Gbit/s) from 4 KB messages. Single-flow TCP peaks at about 23.9 Gbit/s and needs 2 or more flows to match.
- **CPU:** at 1 MB, event-mode RDMA send uses about 0.03 / 0.05 cores (sender / receiver), against 0.73 / 1.76 for TCP. Busy-poll RDMA always spins one core on the polling side by design.

These are single-cluster, single-node-type numbers and not yet final. A 100 GbE run (c6525-100g) is planned next.

## Repository layout

```
profile.py              CloudLab profile: 2+ bare-metal nodes on a private LAN (10.10.1.0/24)
setup.sh                runs on boot: installs rdma-core, perftest, netperf, iperf3; reduces noise
scripts/
  config.sh             every parameter (sizes, reps, durations, core pinning) in one place
  run_all.sh            entry point: preflight → environment snapshot → TCP → RDMA → parse → plots
  run_tcp.sh            netperf and iperf3 tests
  run_rdma.sh           perftest tests (busy-poll and event mode, QP scaling)
  preflight.sh          refuses to run if traffic would use the control network or a gateway
  detect_rdma.sh        finds the RDMA device, port and RoCE v2 GID with stock tools
  inventory.sh          read-only hardware/driver inventory for each node
  bringup.sh            a single recorded ib_write_bw validation run
  cpusnap.sh, lib.sh, env_snapshot.sh   helpers
analysis/
  parse_results.py      raw logs → results.csv (every rep) + summary.csv (mean, std, 95% CI)
  make_figures.py       figures/*.png + report_tables.md
docs/
  netbench-guide.md     full step-by-step guide and methodology notes
  bringup-log.md        bring-up record template
results/                raw and processed results from real runs (see results/README.md)
```

## Reproducing

You need a CloudLab account and a project with access to the Utah cluster.

1. In CloudLab, go to **Experiments → Create Experiment Profile → Git Repo** and paste this repo's URL. CloudLab clones it to `/local/repository` on every node.
2. Instantiate the profile and pick the node type (default `c6525-100g`; both nodes get the same type).
3. Wait until `/local/setup-done` exists on both nodes, then log out and back in once so the memlock limit applies.
4. SSH to node0 with agent forwarding (`ssh -A <user>@<node0-host>`) and check that `ssh node1 hostname` works.
5. Run a smoke test, then the full sweep (a full sweep takes a few hours, so use `tmux`):
   ```bash
   /local/repository/scripts/run_all.sh --quick
   /local/repository/scripts/run_all.sh
   ```
6. Copy `~/results/` off the node before the experiment expires.

Every run records the git commit, any uncommitted changes, the full configuration and both nodes' hardware/driver state (`run_info.txt`, `env_client.txt`, `env_server.txt`), so each result can be traced to the exact code and machines that produced it.

The full guide, including bring-up checks and troubleshooting, is in [`docs/netbench-guide.md`](docs/netbench-guide.md).

## Methodology notes

- **Same network for both transports.** RoCE v2 runs over the same Ethernet link and NIC as TCP. Native InfiniBand is out of scope for the main comparison because it would change the TCP baseline to TCP over IPoIB.
- **Latency is reported one-way.** netperf `TCP_RR` round-trip times are halved to match perftest. `ib_read_lat` is a round trip by nature and is labelled as one.
- **CPU is measured identically for every test**, from `/proc/stat` snapshots on both nodes. The tools' own CPU figures are not comparable with each other and are kept only for cross-checking.
- **Noise control:** benchmark processes are pinned to a fixed core, irqbalance is stopped, and the `performance` governor is set where the node exposes it.

More detail, including the known limitations, is in the guide.

## Acknowledgements

Experiments run on [CloudLab](https://www.cloudlab.us/), which is funded by the US National Science Foundation. Supervised by Dr Brijesh Dongol, University of Surrey.
