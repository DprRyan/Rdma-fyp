# COM3001 netbench: TCP/IP vs RDMA on CloudLab

A repeatable pipeline: CloudLab profile → node setup → scripted benchmarks → tidy CSVs.

```
profile.py              CloudLab profile (2+ bare-metal nodes, private LAN 10.10.1.0/24)
setup.sh                runs on boot: installs perftest, netperf, iperf3, rdma-core; tunes nodes
scripts/config.sh       every knob (sizes, reps, duration, core pinning) in one place
scripts/run_all.sh      entry point: env snapshot → TCP → RDMA → parse
scripts/run_tcp.sh      netperf TCP_RR (latency), TCP_STREAM (throughput), iperf3 one process per flow (scaling)
scripts/run_rdma.sh     perftest ib_{send,write,read}_{lat,bw}, event-mode ib_send_{lat,bw} -e, ib_write_bw -q (QP scaling)
scripts/cpusnap.sh      /proc/stat snapshot; bracketed around every test on both ends (lib.sh: cpu_mark)
scripts/detect_rdma.sh  experiment IP -> RDMA dev/port/RoCE v2 GID (stock tools, cross-checked)
scripts/preflight.sh    verifies route, addresses, RDMA ports, link layer, MTU before any run
scripts/inventory.sh    read-only per-node inventory for the project log
scripts/bringup.sh      one recorded ib_write_bw validation with explicit -d/-i/-x
scripts/env_snapshot.sh records hardware/driver/sysctl state alongside every run
analysis/parse_results.py  raw logs → results.csv (every rep) + summary.csv (mean/std/CI)
analysis/make_figures.py   results.csv → figures/*.png + report_tables.md (run automatically)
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

- **Latency is normalised to one-way.** perftest reports `t_typical` as RTT/2 for `ib_send_lat` and `ib_write_lat`, while netperf TCP_RR reports full RTT; the parser halves netperf latencies so the columns are comparable. `ib_read_lat` is different: an RDMA read is a round trip by nature (request out, data back), and perftest reports it unhalved. Label it as a round trip, and say all this explicitly in your methodology chapter.
- **perftest's `t_typical` is the median.** The parser maps it to `lat_p50_us`.
- **CPU is measured the same way for every test.** `cpusnap.sh` snapshots `/proc/stat` on both ends immediately before and after each measured command; the parser turns the difference into *cores busy* (`cpu_client_cores`, `cpu_server_cores`). This includes kernel and softirq time, where most TCP receive work happens.
- **The tools' own CPU figures are not comparable with each other**, and are kept only for cross-checking (`cpu_tool_*_cores`). netperf `-c/-C` and perftest `--cpu_util` are percentages of the whole machine (3.13% on 32 CPUs = one core); iperf3's `host_total`/`remote_total` are per-process percentages (100% = one core) and miss softirq work done outside the process. In the 29 Nov run, the iperf3 receiver reported 5.9% with one stream but 99% with two, so it is not a reliable measure of TCP stack cost.
- **Busy-poll vs events.** perftest busy-polls by default, so every RDMA test charges one core spinning regardless of load. That is the latency-optimised mode, not the cost of moving data. The event-mode tests (`ib_send_ev_lat`, `ib_send_ev_bw`: perftest `-e`) sleep until the NIC signals completions; compare their CPU with TCP for the overhead argument, and their latency with busy-poll for the cost of interrupts. perftest cannot combine `-e` with `-D`, so event-mode bandwidth uses an iteration count (`EV_BYTES`, `EV_MAX_ITERS` in `config.sh`).
- **Noise control:** both ends are pinned to the core set by `CORE` and irqbalance is stopped. `setup.sh` also sets the `performance` CPU governor *where the node exposes cpufreq*; c6525-25g nodes do not (the governor section of `env_*.txt` is empty), so frequency scaling is under firmware control there. Record that in the methodology. Pick a core on the NIC's NUMA node (see `env_*.txt`, `numactl --hardware`, and `/sys/class/net/<if>/device/numa_node`).
- **iperf3 is pinned like netperf.** Unpinned single-flow iperf3 was bimodal on c6525-25g (runs landed at ~21.7 or ~24.2 Gb/s, with irqbalance either stopped or running), consistent with process/IRQ placement across the EPYC's core complexes. Flow *i* is pinned to core `CORE+i` on both ends with `-A`. NIC interrupt placement is not pinned; record that as a remaining source of variance.
- **Multi-flow TCP uses one iperf3 process per flow.** iperf3 before 3.16 (Ubuntu 22.04 ships 3.9) is single-threaded, so one process with `-P` saturates a core: in the 29 Nov run its receiver sat at 99% of a core with ≥2 streams and aggregate throughput fell from 22.6 to 20.9 Gb/s as streams were added. `run_tcp.sh` now starts one server per port (`IPERF_PORT`..) and one client per flow, and merges them. The old single-process test is kept as `iperf3_single` (`IPERF_SINGLE=1`) to show the tool bottleneck; on 100 GbE the difference will be much larger.
- **Latency sample size.** RDMA latency tests run `LAT_ITERS=100000` iterations (was 10k). At 1k iterations perftest's p99.9 equals `t_max`, because only one sample falls in the top 0.1% (seen in the 30 Nov 100G bring-up: p99.9 3.93 µs = max). With 100k, p99.9 was 3.04 µs against a 7.42 µs max.
- **Repetitions:** the default is 5 reps per point, and `summary.csv` gives a 95% CI. Report the median and p99 for latency, not just the mean.
- **Provenance:** every run saves `run_info.txt` (config, git commit, and any files that differ from that commit) and `env_client.txt`/`env_server.txt`. Commit your code before each real run so results map to a version; `git_uncommitted_files=0` in `run_info.txt` confirms it.

## Known things to check on first run

- `show_gids`/`ibdev2netdev` are Mellanox OFED scripts and are not assumed; everything uses `rdma`, `ip`, sysfs and `ibv_devinfo`.
- If `detect_rdma.sh` finds no RoCE v2 GID, run `ls /sys/class/infiniband/*/ports/1/gids/` and look at `gid_attrs/types/*`. The GID table sometimes takes a few seconds to fill after the interface comes up.
- If perftest fails with `Couldn't allocate MR`, the memlock limit hasn't applied, so log out and back in.
- If `ssh node1` asks for a password, you didn't connect with `ssh -A`, or your key isn't loaded in your local agent (`ssh-add`).
- The experiment LAN MTU defaults to 1500, and RoCE's active MTU follows it. Record it (it's in `env_*.txt`) and consider MTU as an experimental variable.

## Suggested next steps

1. Get `--quick` passing end to end, then commit a baseline full run.
2. ~~Plotting script~~ (done: `make_figures.py`).
3. ~~Like-for-like CPU measurement~~ (done: `cpusnap.sh`).
4. Scalability: you could add multi-client tests (more nodes, `nodes` parameter) beyond streams/QPs.
