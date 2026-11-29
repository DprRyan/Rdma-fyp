#!/usr/bin/env python3
"""Figures and report tables from a parsed pipeline run.

Usage: make_figures.py <results-dir>

Reads  <results-dir>/results.csv (written by parse_results.py) and
       <results-dir>/env_client.txt (logical CPU count, for older runs only).
Writes <results-dir>/figures/*.png and <results-dir>/report_tables.md

Conventions
  * Point estimate = mean over repetitions; error bars / +- = 95% CI (Student t).
  * Latency is ONE-WAY for TCP_RR (netperf RTT halved by the parser) and for
    ib_send_lat / ib_write_lat (perftest reports RTT/2). ib_read_lat is a full
    round trip by nature (request out, data back) and is labelled as such.
  * CPU is in cores busy (1.0 = one logical CPU). Runs with cpusnap sidecars use
    the /proc/stat measurement on both ends (same method for every tool);
    older runs fall back to each tool's own report, converted to cores.
  * Figures and tables only include the tests present in the run, so this works
    for older runs (no event-mode or single-process iperf3 tests) too.
"""
import math
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from scipy.stats import t as tdist

# Categorical slots in fixed order; colour follows the entity in every figure.
C = {"write": "#257de0", "tcp": "#f47230", "send": "#00b894", "read": "#f2a600"}
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
LINE_RATE = 25.0

plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT,
    "xtick.color": TEXT2, "ytick.color": TEXT2, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.8, "axes.spines.top": False,
    "axes.spines.right": False, "legend.frameon": False, "lines.linewidth": 2,
    "lines.markersize": 6, "savefig.dpi": 200, "savefig.bbox": "tight",
})


def ncpu(resdir):
    try:
        m = re.search(r"^CPU\(s\):\s+(\d+)", (resdir / "env_client.txt").read_text(), re.M)
        return int(m.group(1))
    except Exception:
        return 32


def stats(df, col):
    d = df.dropna(subset=[col])
    g = d.groupby("value")[col]
    out = g.agg(["mean", "std", "count"])
    out["ci"] = [tdist.ppf(0.975, n - 1) * s / math.sqrt(n) if n > 1 else math.nan
                 for s, n in zip(out["std"], out["count"])]
    return out


def sel(df, test, param="size"):
    return df[(df.test == test) & (df.param == param)]


def has(df, test, param="size"):
    return len(sel(df, test, param)) > 0


def size_label(b):
    for unit, k in (("MB", 1 << 20), ("KB", 1 << 10)):
        if b >= k:
            return f"{b // k} {unit}"
    return f"{b} B"


def size_axis(ax, sizes):
    ax.set_xscale("log", base=2)
    ax.set_xticks(sizes)
    ax.set_xticklabels([size_label(s) for s in sizes])
    ax.minorticks_off()
    ax.set_xlabel("Message size")


def line(ax, s, color, label, ls="-", marker="o", end_label=False):
    ax.errorbar(s.index, s["mean"], yerr=s["ci"], color=color, ls=ls, marker=marker,
                capsize=3, label=label)
    if end_label:
        ax.annotate(label, (s.index[-1], s["mean"].iloc[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", color=TEXT, fontsize=9)


def fmt(st, key, d=2):
    if st is None or key not in st.index:
        return "–"
    m, ci = st.loc[key, "mean"], st.loc[key, "ci"]
    return f"{m:.{d}f}" if math.isnan(ci) else f"{m:.{d}f} ± {ci:.{d}f}"


def both(d):
    return "tcp" in d and "write" in d


def ratio(num, den, key):
    try:
        return f"{num.loc[key, 'mean'] / den.loc[key, 'mean']:.1f}×"
    except KeyError:
        return "–"


def cpu_cores(df, N):
    """Add sender/receiver cores columns, choosing the best measurement available."""
    df = df.copy()
    if "cpu_client_cores" in df and df["cpu_client_cores"].notna().any():
        df["snd"], df["rcv"] = df["cpu_client_cores"], df["cpu_server_cores"]
        return df, "/proc/stat on both ends (same method for every test)"
    if "cpu_tool_local_cores" in df:
        df["snd"], df["rcv"] = df["cpu_tool_local_cores"], df.get("cpu_tool_remote_cores")
        return df, "each tool's own report, converted to cores"
    k = df.test.str.startswith("iperf3").map({True: 1 / 100, False: N / 100})  # iperf3: per-process %
    df["snd"], df["rcv"] = df.cpu_local_pct * k, df.cpu_remote_pct * k
    return df, "each tool's own report, converted to cores (older run)"


def main(resdir):
    resdir = Path(resdir)
    raw = pd.read_csv(resdir / "results.csv")
    N = ncpu(resdir)
    df, cpu_method = cpu_cores(raw, N)
    figs = resdir / "figures"
    figs.mkdir(exist_ok=True)
    sizes = sorted(df[df.param == "size"].value.unique())
    reps = int(df.rep.max())
    md = [f"# Results: {resdir.name}\n",
          f"Mean over {reps} repetitions ± 95% CI (Student t). "
          f"CPU in cores busy, measured by {cpu_method}.\n"]

    # ---- 1. Latency vs size -------------------------------------------------
    L = [("tcp", "tcp_rr", "TCP (netperf TCP_RR)", C["tcp"], "-", "o"),
         ("send", "ib_send_lat", "RDMA send (busy-poll)", C["send"], "-", "s"),
         ("send_ev", "ib_send_ev_lat", "RDMA send (events)", C["send"], ":", "s"),
         ("write", "ib_write_lat", "RDMA write", C["write"], "-", "^"),
         ("read", "ib_read_lat", "RDMA read (round trip)", C["read"], "--", "D")]
    lat = {k: stats(sel(df, t), "lat_p50_us") for k, t, *_ in L if has(df, t)}
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    for k, t, label, col, ls, mk in L:
        if k in lat:
            line(ax, lat[k], col, label, ls=ls, marker=mk)
    ax.set_yscale("log")
    size_axis(ax, sizes)
    ax.set_ylabel("Median latency (µs, one-way)")
    ax.set_title("Latency vs message size, 25 GbE (lower is better)", loc="left", color=TEXT)
    ax.legend(loc="upper left", fontsize=9)
    fig.savefig(figs / "latency_vs_size.png"); plt.close(fig)

    cols = [k for k, *_ in L if k in lat]
    names = {k: label for k, _, label, *_ in L}
    md += ["\n## Latency (median, µs)\n",
           "One-way, except RDMA read, which is a full round trip.\n",
           "| Size | " + " | ".join(names[k] for k in cols) + (" | TCP ÷ RDMA write |" if both(lat) else " |"),
           "|---" * (len(cols) + 1 + both(lat)) + "|"]
    for s in sizes:
        md.append(f"| {size_label(s)} | " + " | ".join(fmt(lat[k], s) for k in cols)
                  + (f" | {ratio(lat['tcp'], lat['write'], s)} |" if both(lat) else " |"))

    # ---- 2. Bandwidth vs size ----------------------------------------------
    B = [("tcp", "tcp_stream", "TCP"), ("send", "ib_send_bw", "RDMA send"),
         ("send_ev", "ib_send_ev_bw", "RDMA send (events)"),
         ("write", "ib_write_bw", "RDMA write"), ("read", "ib_read_bw", "RDMA read")]
    bw = {k: stats(sel(df, t), "bw_gbps") for k, t, _ in B if has(df, t)}
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    ax.axhline(LINE_RATE, color=TEXT2, ls=":", lw=1.2)
    ax.text(sizes[0], LINE_RATE + 0.5, "25 GbE line rate", color=TEXT2, fontsize=9)
    if "tcp" in bw:
        line(ax, bw["tcp"], C["tcp"], "TCP (netperf TCP_STREAM)")
    if "write" in bw:
        line(ax, bw["write"], C["write"], "RDMA write", marker="^")
    ax.set_ylim(0, 27)
    size_axis(ax, sizes)
    ax.set_ylabel("Throughput (Gbit/s)")
    ax.set_title("Single-flow throughput vs message size (higher is better)", loc="left", color=TEXT)
    ax.legend(loc="lower right", fontsize=9)
    fig.savefig(figs / "bandwidth_vs_size.png"); plt.close(fig)

    cols = [k for k, *_ in B if k in bw]
    names = {k: label for k, _, label in B}
    md += ["\n## Throughput (Gbit/s, single flow / single QP)\n",
           "| Size | " + " | ".join(names[k] for k in cols) + (" | RDMA write ÷ TCP |" if both(bw) else " |"),
           "|---" * (len(cols) + 1 + both(bw)) + "|"]
    for s in sizes:
        md.append(f"| {size_label(s)} | " + " | ".join(fmt(bw[k], s) for k in cols)
                  + (f" | {ratio(bw['write'], bw['tcp'], s)} |" if both(bw) else " |"))

    # ---- 3. CPU during throughput tests (small multiples: sender | receiver) ----
    P = [("tcp", "tcp_stream", "TCP", C["tcp"], "-", "o"),
         ("write", "ib_write_bw", "RDMA write (busy-poll)", C["write"], "-", "^"),
         ("send_ev", "ib_send_ev_bw", "RDMA send (events)", C["send"], ":", "s")]
    cpu = {}
    for k, t, *_ in P:
        if has(df, t):
            d = sel(df, t)
            cpu[k] = {"snd": stats(d, "snd"),
                      "rcv": stats(d, "rcv") if d["rcv"].notna().any() else None}
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4), sharey=True)
    for ax, side, title in ((axes[0], "snd", "Sender (client)"), (axes[1], "rcv", "Receiver (server)")):
        for k, t, label, col, ls, mk in P:
            if k in cpu and cpu[k][side] is not None:
                line(ax, cpu[k][side], col, label, ls=ls, marker=mk)
        size_axis(ax, sizes)
        ax.set_title(title, loc="left", color=TEXT, fontsize=10)
    axes[0].set_ylabel("CPU cores busy")
    axes[0].set_ylim(bottom=0)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=3, fontsize=9, bbox_to_anchor=(0.5, -0.1))
    fig.suptitle("CPU cost during throughput tests (lower is better)", x=0.06, ha="left", color=TEXT)
    fig.savefig(figs / "cpu_vs_size.png"); plt.close(fig)

    md += ["\n## CPU during throughput tests (cores busy)\n",
           "Busy-poll RDMA spins one core by design; event mode sleeps until the NIC signals "
           "completions, so it shows the cost of the data path.\n",
           "| Size | " + " | ".join(f"{label} sender | {label} receiver"
                                    for k, t, label, *_ in P if k in cpu) + " |",
           "|---" * (1 + 2 * len(cpu)) + "|"]
    for s in sizes:
        cells = []
        for k, *_ in P:
            if k in cpu:
                cells += [fmt(cpu[k]["snd"], s), fmt(cpu[k]["rcv"], s)]
        md.append(f"| {size_label(s)} | " + " | ".join(cells) + " |")

    # ---- 4. Parallel flows ----------------------------------------------------
    F = [("tcp", "iperf3", "TCP, one iperf3 process per flow", C["tcp"], "-", "o"),
         ("tcp1", "iperf3_single", "TCP, single iperf3 process (-P)", C["tcp"], ":", "o"),
         ("write", "ib_write_bw", "RDMA write QPs (64 KB)", C["write"], "-", "^")]
    par = {}
    for k, t, *_ in F:
        param = "qps" if t == "ib_write_bw" else "streams"
        if has(df, t, param):
            d = sel(df, t, param)
            par[k] = {"bw": stats(d, "bw_gbps"), "snd": stats(d, "snd"),
                      "rcv": stats(d, "rcv") if d["rcv"].notna().any() else None}
    if par:
        ns = sorted(next(iter(par.values()))["bw"].index)
        fig, ax = plt.subplots(figsize=(7.5, 4.5))
        ax.axhline(LINE_RATE, color=TEXT2, ls=":", lw=1.2)
        for k, t, label, col, ls, mk in F:
            if k in par:
                line(ax, par[k]["bw"], col, label, ls=ls, marker=mk)
        ax.set_xscale("log", base=2); ax.set_xticks(ns); ax.set_xticklabels(ns); ax.minorticks_off()
        ax.set_xlabel("Parallel TCP flows / RDMA queue pairs")
        ax.set_ylim(0, 27); ax.set_ylabel("Aggregate throughput (Gbit/s)")
        ax.set_title("Throughput with parallel flows", loc="left", color=TEXT)
        ax.legend(loc="lower left", fontsize=9)
        fig.savefig(figs / "parallel_flows.png"); plt.close(fig)

        md += ["\n## Parallel flows\n",
               "| Flows | " + " | ".join(f"{label} Gbit/s | sender cores | receiver cores"
                                        for k, t, label, *_ in F if k in par) + " |",
               "|---" * (1 + 3 * len(par)) + "|"]
        for n in ns:
            cells = []
            for k, *_ in F:
                if k in par:
                    cells += [fmt(par[k]["bw"], n), fmt(par[k]["snd"], n), fmt(par[k]["rcv"], n)]
            md.append(f"| {n} | " + " | ".join(cells) + " |")

    (resdir / "report_tables.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"figures -> {figs}\ntables  -> {resdir / 'report_tables.md'}")


if __name__ == "__main__":
    main(sys.argv[1])
