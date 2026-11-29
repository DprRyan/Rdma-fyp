#!/usr/bin/env bash
# Usage: cpusnap.sh
# Prints one line from /proc/stat for this machine:
#   <ncpu> <user> <nice> <system> <idle> <iowait> <irq> <softirq> <steal>
# Two snapshots bracket a test; parse_results.py turns the difference into
# "cores busy" = (delta busy jiffies / delta total jiffies) * ncpu.
# This is the same measurement for every tool, so TCP and RDMA CPU figures
# are directly comparable (and it includes kernel softirq work, which
# per-process figures such as iperf3's miss).
n=$(grep -c '^cpu[0-9]' /proc/stat)
awk -v n="$n" '/^cpu /{print n, $2, $3, $4, $5, $6, $7, $8, $9; exit}' /proc/stat
