# COM3001 netbench: TCP/IP vs RDMA on CloudLab

A repeatable pipeline: CloudLab profile → node setup → scripted benchmarks → tidy CSVs.

```
profile.py              CloudLab profile (2+ bare-metal nodes, private LAN 10.10.1.0/24)
setup.sh                runs on boot: installs perftest, netperf, iperf3, rdma-core; tunes nodes
scripts/config.sh       every knob (sizes, reps, duration, core pinning) in one place
scripts/run_all.sh      entry point: env snapshot → TCP → RDMA → parse
scripts/run_tcp.sh      netperf TCP_RR (latency), TCP_STREAM (throughput), iperf3 -P (scaling)
scripts/run_rdma.sh     perftest ib_{send,write,read}_{lat,bw}, ib_write_bw -q (QP scaling)
scripts/detect_rdma.sh  experiment IP -> RDMA dev/port/RoCE v2 GID (stock tools, cross-checked)
scripts/preflight.sh    verifies route, addresses, RDMA ports, link layer, MTU before any run
scripts/inventory.sh    read-only per-node inventory for the project log
scripts/bringup.sh      one recorded ib_write_bw validation with explicit -d/-i/-x
scripts/env_snapshot.sh records hardware/driver/sysctl state alongside every run
analysis/parse_results.py  raw logs → results.csv (every rep) + summary.csv (mean/std/CI)
```

## Getting started (bring-up first, then the pipeline)

The same profile and the same device-detection code are used for the hand bring-up and for
`run_all.sh`, so what you validate by hand is what the pipeline uses.

1. **Push this folder to GitHub** and create a CloudLab profile from the repo
   (*Experiments → Create Experiment Profile → Git Repo*). CloudLab clones it to `/local/repository`.
2. **Allocate the RoCE profile.** The default is `c6525-100g`. Confirm the NIC on the CloudLab
   hardware page; the methodology follows the node actually allocated.
   Record: site, experiment name/URL, node type, node names, expiry.
3. **Wait for setup:** `ls /local/setup-done` on both nodes (log: `/tmp/setup.log`).
   Then log out and back in once (memlock limit).
4. **SSH in with agent forwarding:** `ssh -A <user>@<node0 host>`; check `ssh node1 hostname`.
5. **Inventory on both nodes** (read-only, stock tools only):
   ```
   bash /local/repository/scripts/inventory.sh 10.10.1.2          # on node0 (arg = peer)
   ssh node1 bash /local/repository/scripts/inventory.sh 10.10.1.1
   ```
   From it, identify the RDMA device, port, experiment interface, IP, link layer and RoCE v2 GID.
   Check the GID line from `detect_rdma.sh` against `ibv_devinfo -v` and the sysfs GID table.
6. **One small validation run:** `/local/repository/scripts/bringup.sh`
   This runs preflight, then `ib_write_bw -s 65536 -n 1000` with explicit `-d`, `-i` and `-x`
   on each side, saving the commands, config, both outputs and the NIC counters before and after.
7. **Portstats:** on the CloudLab experiment page, confirm the experiment ports show the
   traffic and control-network traffic is normal. Take a screenshot.
8. **Copy evidence off-node** (from your laptop):
   `scp -r <user>@<node0 host>:'rdma-bringup-*' ./evidence/node0/` (and the same for node1).
9. **Fill in `docs/bringup-log.md`.**
10. **Pipeline smoke test:** `/local/repository/scripts/run_all.sh --quick`, then the full run.
    Copy `~/results/` off-node before the experiment expires.

Addresses: `profile.py` assigns 10.10.1.N. Scripts don't trust that: the local IP is derived from
`ip route get <server>`, and `preflight.sh` fails if the route uses the control-network interface
or a gateway, if `SERVER_IP` isn't on the server, or if the link layers differ.

GID index: `-x` is the *local* GID index, so each side uses its own detected value. On matched
nodes they normally coincide; preflight warns if not, and both are recorded.

## Methodology notes (put these in the report)

- **Latency is normalised to one-way.** perftest reports `t_typical` as RTT/2, while netperf TCP_RR reports full RTT. The parser halves netperf latencies so the columns are comparable. Say so explicitly in your methodology chapter.
- **perftest's `t_typical` is the median.** The parser maps it to `lat_p50_us`.
- **CPU figures are not like-for-like yet.** netperf `-c/-C` measures whole-system utilisation. perftest `--cpu_util` reports client-side CPU over the test duration. RDMA latency tests busy-poll, so they show about 100% of one core by design. That is a real finding worth discussing, not an error. For a cleaner comparison, run `mpstat -P ALL 1` alongside both transports. That's a good next improvement.
- **Noise control:** both ends are pinned to the core set by `CORE`, the CPU governor is set to `performance`, and irqbalance is stopped. Pick a core on the NIC's NUMA node (see `env_*.txt`, `numactl --hardware`, and `/sys/class/net/<if>/device/numa_node`).
- **Repetitions:** the default is 5 reps per point, and `summary.csv` gives a 95% CI. Report the median and p99 for latency, not just the mean.
- **Provenance:** every run saves `run_info.txt` (config + git commit) and `env_client.txt`/`env_server.txt`. Commit your code before each real run so results map to a version.

## Known things to check on first run

- `show_gids`/`ibdev2netdev` are Mellanox OFED scripts and are not assumed; everything uses `rdma`, `ip`, sysfs and `ibv_devinfo`.
- If `detect_rdma.sh` finds no RoCE v2 GID, run `ls /sys/class/infiniband/*/ports/1/gids/` and look at `gid_attrs/types/*`. The GID table sometimes takes a few seconds to fill after the interface comes up.
- If perftest fails with `Couldn't allocate MR`, the memlock limit hasn't applied, so log out and back in.
- If `ssh node1` asks for a password, you didn't connect with `ssh -A`, or your key isn't loaded in your local agent (`ssh-add`).
- The experiment LAN MTU defaults to 1500, and RoCE's active MTU follows it. Record it (it's in `env_*.txt`) and consider MTU as an experimental variable.

## Suggested next steps

1. Get `--quick` passing end to end, then commit a baseline full run.
2. Add a plotting script, e.g. latency vs message size (log-x) and bandwidth vs size per transport, with CI error bars.
3. Add `mpstat`-based CPU measurement so the CPU overhead comparison is fair.
4. Scalability: you could add multi-client tests (more nodes, `nodes` parameter) beyond streams/QPs.
