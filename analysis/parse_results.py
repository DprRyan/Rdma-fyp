#!/usr/bin/env python3
"""Parse raw benchmark logs into tidy CSVs.

Usage: parse_results.py <results-dir>

Writes:
  <results-dir>/results.csv  one row per run (every repetition)
  <results-dir>/summary.csv  mean / std / median / 95% CI per data point

Raw filenames follow  <transport>__<test>__<param>__r<rep>.<ext>
where <param> is s<bytes> (message size), P<n> (TCP streams) or q<n> (RDMA QPs).

Units (normalised so TCP and RDMA are directly comparable):
  latency  -> microseconds, ONE-WAY (netperf RTT is halved; perftest already reports RTT/2)
  bandwidth -> Gbit/s
  cpu      -> percent as reported by the tool (see README for caveats)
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
    if test == "iperf3":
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


def main(resdir):
    resdir = Path(resdir)
    records, failures = [], []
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
        records.append({
            "transport": meta["transport"], "test": meta["test"],
            "param": param_name, "value": int(meta["value"]),
            "rep": int(meta["rep"]), **r})

    if not records:
        sys.exit(f"no parsable results in {resdir}/raw")
    df = pd.DataFrame(records)
    df.to_csv(resdir / "results.csv", index=False)

    metrics = [c for c in df.columns if c.endswith(("_us", "_gbps", "_pct", "_mpps", "_per_s"))]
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
