#!/usr/bin/env python3
"""Figures and report tables from a parsed pipeline run.

Usage: make_figures.py <results-dir>

Reads  <results-dir>/results.csv (written by parse_results.py) and
       <results-dir>/env_client.txt (for the logical CPU count).
Writes <results-dir>/figures/*.png and <results-dir>/report_tables.md

Conventions
  * Point estimate = mean over repetitions; error bars / +- = 95% CI (Student t).
  * Latency is ONE-WAY for TCP_RR (netperf RTT halved by the parser) and for
    ib_send_lat / ib_write_lat (perftest reports RTT/2). ib_read_lat is a full
    round trip by nature (request out, data back) and is labelled as such.
  * CPU is normalised to "cores busy". netperf LOCAL/REMOTE_CPU_UTIL and
    perftest --cpu_util are system-wide percentages, so cores = pct/100 * NCPU.
    iperf3's host/remote_total are per-process percentages (100 = one core).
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

# Categorical slots, fixed order; colour follows the entity in every figure.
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
    g = df.groupby("value")[col]
    out = g.agg(["mean", "std", "count"])
    out["ci"] = [tdist.ppf(0.975, n - 1) * s / math.sqrt(n) if n > 1 else math.nan
                 for s, n in zip(out["std"], out["count"])]
    return out


def sel(df, test, param="size"):
    return df[(df.test == test) & (df.param == param)]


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


def line(ax, s, color, label, ls="-", marker="o", end_label=True):
    ax.errorbar(s.index, s["mean"], yerr=s["ci"], color=color, ls=ls, marker=marker,
                capsize=3, label=label)
    if not end_label:
        return
    x, y = s.index[-1], s["mean"].iloc[-1]
    ax.annotate(label, (x, y), xytext=(6, 0), textcoords="offset points",
                va="center", color=TEXT, fontsize=9)


def fmt(m, ci, d=2):
    return f"{m:.{d}f}" if math.isnan(ci) else f"{m:.{d}f} ± {ci:.{d}f}"


def main(resdir):
    resdir = Path(resdir)
    df = pd.read_csv(resdir / "results.csv")
    figs = resdir / "figures"
    figs.mkdir(exist_ok=True)
    N = ncpu(resdir)
    sizes = sorted(sel(df, "tcp_rr").value.unique())
    reps = int(df.rep.max())
    md = [f"# Results: {resdir.name}\n",
          f"Mean over {reps} repetitions ± 95% CI (Student t). "
          f"CPU normalised to cores busy ({N} logical CPUs).\n"]

    # ---- 1. Latency vs size -------------------------------------------------
    lat = {"tcp": stats(sel(df, "tcp_rr"), "lat_p50_us"),
           "send": stats(sel(df, "ib_send_lat"), "lat_p50_us"),
           "write": stats(sel(df, "ib_write_lat"), "lat_p50_us"),
           "read": stats(sel(df, "ib_read_lat"), "lat_p50_us")}
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    line(ax, lat["tcp"], C["tcp"], "TCP (netperf TCP_RR)", end_label=False)
    line(ax, lat["send"], C["send"], "RDMA send", marker="s", end_label=False)
    line(ax, lat["write"], C["write"], "RDMA write", marker="^", end_label=False)
    line(ax, lat["read"], C["read"], "RDMA read (round trip)", ls="--", marker="D", end_label=False)
    ax.set_yscale("log")
    size_axis(ax, sizes)
    ax.set_ylabel("Median latency (µs, one-way)")
    ax.set_title("Latency vs message size, 25 GbE (lower is better)", loc="left", color=TEXT)
    ax.legend(loc="upper left", fontsize=9)
    fig.savefig(figs / "latency_vs_size.png"); plt.close(fig)

    md += ["\n## Latency (median, µs)\n",
           "TCP, RDMA send and RDMA write are one-way; RDMA read is a full round trip.\n",
           "| Size | TCP | RDMA send | RDMA write | RDMA read (RT) | TCP ÷ RDMA write |",
           "|---|---|---|---|---|---|"]
    for s in sizes:
        r = [fmt(lat[k].loc[s, "mean"], lat[k].loc[s, "ci"]) for k in ("tcp", "send", "write", "read")]
        ratio = lat["tcp"].loc[s, "mean"] / lat["write"].loc[s, "mean"]
        md.append(f"| {size_label(s)} | " + " | ".join(r) + f" | {ratio:.1f}× |")

    # ---- 2. Bandwidth vs size ----------------------------------------------
    bw = {"tcp": stats(sel(df, "tcp_stream"), "bw_gbps"),
          "send": stats(sel(df, "ib_send_bw"), "bw_gbps"),
          "write": stats(sel(df, "ib_write_bw"), "bw_gbps"),
          "read": stats(sel(df, "ib_read_bw"), "bw_gbps")}
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    ax.axhline(LINE_RATE, color=TEXT2, ls=":", lw=1.2)
    ax.text(sizes[0], LINE_RATE + 0.5, "25 GbE line rate", color=TEXT2, fontsize=9)
    line(ax, bw["tcp"], C["tcp"], "TCP (netperf TCP_STREAM)", end_label=False)
    line(ax, bw["write"], C["write"], "RDMA write", marker="^", end_label=False)
    ax.set_ylim(0, 27)
    size_axis(ax, sizes)
    ax.set_ylabel("Throughput (Gbit/s)")
    ax.set_title("Single-flow throughput vs message size (higher is better)", loc="left", color=TEXT)
    ax.legend(loc="lower right", fontsize=9)
    fig.savefig(figs / "bandwidth_vs_size.png"); plt.close(fig)

    md += ["\n## Throughput (Gbit/s, single flow / single QP)\n",
           "| Size | TCP | RDMA send | RDMA write | RDMA read | RDMA write ÷ TCP |",
           "|---|---|---|---|---|---|"]
    for s in sizes:
        r = [fmt(bw[k].loc[s, "mean"], bw[k].loc[s, "ci"]) for k in ("tcp", "send", "write", "read")]
        ratio = bw["write"].loc[s, "mean"] / bw["tcp"].loc[s, "mean"]
        md.append(f"| {size_label(s)} | " + " | ".join(r) + f" | {ratio:.1f}× |")

    # ---- 3. CPU during bandwidth tests ---------------------------------------
    t = sel(df, "tcp_stream").assign(snd=lambda d: d.cpu_local_pct * N / 100,
                                     rcv=lambda d: d.cpu_remote_pct * N / 100)
    w = sel(df, "ib_write_bw").assign(snd=lambda d: d.cpu_local_pct * N / 100)
    cpu = {"tcp_snd": stats(t, "snd"), "tcp_rcv": stats(t, "rcv"), "rdma_snd": stats(w, "snd")}
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    line(ax, cpu["tcp_rcv"], C["tcp"], "TCP receiver", ls="--", marker="v")
    line(ax, cpu["tcp_snd"], C["tcp"], "TCP sender")
    line(ax, cpu["rdma_snd"], C["write"], "RDMA write sender (busy-poll)", marker="^")
    ax.set_ylim(bottom=0)
    size_axis(ax, sizes)
    ax.set_ylabel("CPU cores busy")
    ax.set_title("CPU cost during throughput tests", loc="left", color=TEXT)
    ax.legend(loc="upper left", fontsize=9)
    fig.savefig(figs / "cpu_vs_size.png"); plt.close(fig)

    md += ["\n## CPU during throughput tests (cores busy, system-wide)\n",
           "RDMA sender figure is perftest's default busy-polling loop (≈ one core spinning), "
           "not the cost of moving data; perftest does not report the passive RDMA receiver.\n",
           "| Size | TCP sender | TCP receiver | RDMA write sender (poll) |",
           "|---|---|---|---|"]
    for s in sizes:
        md.append(f"| {size_label(s)} | {fmt(cpu['tcp_snd'].loc[s,'mean'], cpu['tcp_snd'].loc[s,'ci'])}"
                  f" | {fmt(cpu['tcp_rcv'].loc[s,'mean'], cpu['tcp_rcv'].loc[s,'ci'])}"
                  f" | {fmt(cpu['rdma_snd'].loc[s,'mean'], cpu['rdma_snd'].loc[s,'ci'])} |")

    # ---- 4. Parallel flows -----------------------------------------------------
    ip = sel(df, "iperf3", "streams")
    qp = sel(df, "ib_write_bw", "qps")
    if len(ip) and len(qp):
        par = {"tcp": stats(ip, "bw_gbps"), "write": stats(qp, "bw_gbps")}
        ipc = {"snd": stats(ip, "cpu_local_pct"), "rcv": stats(ip, "cpu_remote_pct")}
        ns = sorted(ip.value.unique())
        fig, ax = plt.subplots(figsize=(7.5, 4.5))
        ax.axhline(LINE_RATE, color=TEXT2, ls=":", lw=1.2)
        line(ax, par["tcp"], C["tcp"], "TCP (iperf3 streams)")
        line(ax, par["write"], C["write"], "RDMA write (QPs, 64 KB)", marker="^")
        ax.set_xscale("log", base=2); ax.set_xticks(ns); ax.set_xticklabels(ns); ax.minorticks_off()
        ax.set_xlabel("Parallel TCP streams / RDMA queue pairs")
        ax.set_ylim(0, 27); ax.set_ylabel("Aggregate throughput (Gbit/s)")
        ax.set_title("Throughput with parallel flows", loc="left", color=TEXT)
        ax.legend(loc="lower left", fontsize=9)
        fig.savefig(figs / "parallel_flows.png"); plt.close(fig)

        md += ["\n## Parallel flows (Gbit/s)\n",
               "iperf3 CPU is per-process (100% = one core).\n",
               "| Flows | TCP (iperf3) | RDMA write (64 KB) | iperf3 sender CPU % | iperf3 receiver CPU % |",
               "|---|---|---|---|---|"]
        for n in ns:
            md.append(f"| {n} | {fmt(par['tcp'].loc[n,'mean'], par['tcp'].loc[n,'ci'])}"
                      f" | {fmt(par['write'].loc[n,'mean'], par['write'].loc[n,'ci'])}"
                      f" | {fmt(ipc['snd'].loc[n,'mean'], ipc['snd'].loc[n,'ci'], 1)}"
                      f" | {fmt(ipc['rcv'].loc[n,'mean'], ipc['rcv'].loc[n,'ci'], 1)} |")

    (resdir / "report_tables.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"figures -> {figs}\ntables  -> {resdir / 'report_tables.md'}")


if __name__ == "__main__":
    main(sys.argv[1])
