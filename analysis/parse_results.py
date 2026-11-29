#!/usr/bin/env python3
"""Parse raw benchmark logs into tidy CSVs.

Usage: parse_results.py <results-dir>

Writes:
  <results-dir>/results.csv  one row per run (every repetition)
  <results-dir>/summary.csv  mean / std / median / 95% CI per data point

Raw filenames follow  <transport>__<test>__<param>__r<rep>.<ext>
where <param> is s<bytes> (message size), P<n> (TCP streams) or q<n> (RDMA QPs).

Units (normalised so TCP and RDMA are directly comparable):
  latency   -> microseconds, ONE-WAY for netperf TCP_RR (RTT halved) and for
               ib_send_lat / ib_write_lat (perftest reports RTT/2).
               ib_read_lat is a full round trip by nature (request out, data back)
               and perftest reports it unhalved; label it as such.
  bandwidth -> Gbit/s
  cpu       -> two measurements, both in CORES BUSY (1.0 = one logical CPU):
     cpu_client_cores / cpu_server_cores
               the primary, like-for-like figure: /proc/stat sampled on both ends
               immediately before and after each test (<log>.cpu sidecar, written by
               cpusnap.sh). Same method for every tool; includes kernel/softirq time.
     cpu_tool_local_cores / cpu_tool_remote_cores
               what each tool reports, converted to cores. netperf -c/-C and perftest
               --cpu_util are system-wide percentages (x ncpu / 100); iperf3 reports
               per-process percentages (/ 100), which miss softirq work done outside
               the process. Kept for cross-checking only.
  The raw tool percentages are kept as cpu_local_pct / cpu_remote_pct.
"""
import json
import math
import re
import sys
from pathlib import Path

import pandas as pd

NAME_RE = re.compile(r"^(?P<transport>[a-z]+)__(?P<test>[a-z0-9_]+)__(?P<param>[sPq])(?P<value>\d+)__r(?P<rep>\d+)\.(log|json)$")
NUM_LINE = re.compile(r"^\s*\d+\s+\d+\s+[\d.]+")


def parse_netperf(text):
    kv = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    return kv


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return math.nan


def parse_tcp(test, text):
    if test.startswith("iperf3"):  # iperf3 (one process per flow, merged) or iperf3_single
        j = json.loads(text)
        end = j["end"]
        return {
            "kind": "bw",
            "bw_gbps": end["sum_received"]["bits_per_second"] / 1e9,
            "cpu_local_pct": end["cpu_utilization_percent"]["host_total"],
            "cpu_remote_pct": end["cpu_utilization_percent"]["remote_total"],
            "retransmits": end["sum_sent"].get("retransmits"),
        }
    kv = parse_netperf(text)
    if test == "tcp_rr":
        # netperf RR latencies are round-trip; halve them to match perftest
        r = {"kind": "lat", "trans_per_s": fnum(kv.get("THROUGHPUT"))}
        for k in ["MIN", "MEAN", "P50", "P90", "P99", "MAX", "STDDEV"]:
            r[f"lat_{k.lower()}_us"] = fnum(kv.get(f"{k}_LATENCY")) / 2
    else:  # tcp_stream, THROUGHPUT is 10^6 bits/s by default
        r = {"kind": "bw", "bw_gbps": fnum(kv.get("THROUGHPUT")) / 1000}
    r["cpu_local_pct"] = fnum(kv.get("LOCAL_CPU_UTIL"))
    r["cpu_remote_pct"] = fnum(kv.get("REMOTE_CPU_UTIL"))
    return r


def parse_perftest(test, text):
    rows = [l.split() for l in text.splitlines() if NUM_LINE.match(l)]
    if not rows:
        return None
    v = [fnum(x) for x in rows[-1]]
    if test.endswith("_lat"):
        # #bytes #iters t_min t_max t_typical t_avg t_stdev p99 p99.9
        cols = ["bytes", "iters", "lat_min_us", "lat_max_us", "lat_p50_us",
                "lat_mean_us", "lat_stddev_us", "lat_p99_us", "lat_p999_us"]
        r = {"kind": "lat"}
    else:
        # #bytes #iters bw_peak bw_avg msg_rate [cpu_util]
        cols = ["bytes", "iters", "bw_peak_gbps", "bw_gbps", "msg_rate_mpps", "cpu_local_pct"]
        r = {"kind": "bw"}
    r.update({c: x for c, x in zip(cols, v) if c not in ("bytes", "iters")})
    return r


def parse_cpu_sidecar(path):
    """Cores busy on each end between the 'begin' and 'end' /proc/stat snapshots."""
    snaps = {}
    for line in path.read_text().split("\n"):
        f = line.split()
        if len(f) == 11:  # role phase ncpu user nice system idle iowait irq softirq steal
            snaps[(f[0], f[1])] = [int(x) for x in f[2:]]
    out = {}
    for role in ("client", "server"):
        b, e = snaps.get((role, "begin")), snaps.get((role, "end"))
        if not b or not e:
            continue
        d = [y - x for x, y in zip(b[1:], e[1:])]
        total, idle = sum(d), d[3] + d[4]  # idle + iowait
        if total > 0:
            out[f"cpu_{role}_cores"] = (total - idle) / total * e[0]
            out[f"ncpu_{role}"] = e[0]
    return out


def ncpu_from_env(path):
    try:
        m = re.search(r"^CPU\(s\):\s+(\d+)", path.read_text(), re.M)
        return int(m.group(1))
    except (OSError, AttributeError):
        return math.nan


def tool_cores(rec, n_client, n_server):
    """Convert the tool's own CPU percentages to cores busy."""
    if rec["test"].startswith("iperf3"):  # per-process percent: 100 = one core
        sc, rc = 1 / 100, 1 / 100
    else:                                 # netperf / perftest: percent of the whole machine
        sc, rc = n_client / 100, n_server / 100
    for src, dst, k in (("cpu_local_pct", "cpu_tool_local_cores", sc),
                        ("cpu_remote_pct", "cpu_tool_remote_cores", rc)):
        v = rec.get(src)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            rec[dst] = v * k


def main(resdir):
    resdir = Path(resdir)
    records, failures = [], []
    env_nc = ncpu_from_env(resdir / "env_client.txt")
    env_ns = ncpu_from_env(resdir / "env_server.txt")
    for f in sorted((resdir / "raw").glob("*")):
        m = NAME_RE.match(f.name)
        if not m:
            continue
        meta = m.groupdict()
        try:
            text = f.read_text()
            r = parse_tcp(meta["test"], text) if meta["transport"] == "tcp" \
                else parse_perftest(meta["test"], text)
        except Exception as e:  # keep going; report at the end
            r, err = None, e
        if not r:
            failures.append(f.name)
            continue
        param_name = {"s": "size", "P": "streams", "q": "qps"}[meta["param"]]
        rec = {"transport": meta["transport"], "test": meta["test"],
               "param": param_name, "value": int(meta["value"]),
               "rep": int(meta["rep"]), **r}
        side = f.with_name(f.name + ".cpu")
        if side.exists():
            rec.update(parse_cpu_sidecar(side))
        tool_cores(rec, rec.get("ncpu_client", env_nc), rec.get("ncpu_server", env_ns))
        rec.pop("ncpu_client", None); rec.pop("ncpu_server", None)
        records.append(rec)

    if not records:
        sys.exit(f"no parsable results in {resdir}/raw")
    df = pd.DataFrame(records)
    df.to_csv(resdir / "results.csv", index=False)

    metrics = [c for c in df.columns if c.endswith(("_us", "_gbps", "_pct", "_mpps", "_per_s", "_cores"))]
    g = df.groupby(["transport", "test", "param", "value"])[metrics]
    summ = g.agg(["mean", "std", "median", "count"])
    # 95% CI half-width using Student's t
    try:
        from scipy.stats import t as tdist
        for mcol in metrics:
            n = summ[(mcol, "count")]
            tcrit = n.apply(lambda k: tdist.ppf(0.975, k - 1) if k > 1 else math.nan)
            summ[(mcol, "ci95")] = tcrit * summ[(mcol, "std")] / n.pow(0.5)
    except ImportError:
        pass
    summ = summ.dropna(axis=1, how="all").sort_index(axis=1)
    summ.columns = ["_".join(c) for c in summ.columns]
    summ.reset_index().to_csv(resdir / "summary.csv", index=False)

    print(f"parsed {len(df)} runs -> results.csv, summary.csv")
    if failures:
        print(f"WARNING: {len(failures)} files failed to parse (check them):")
        for name in failures:
            print("  ", name)


if __name__ == "__main__":
    main(sys.argv[1])
