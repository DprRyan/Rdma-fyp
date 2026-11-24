#!/usr/bin/env bash
# Usage: env_snapshot.sh <experiment-ip>
# Records hardware/software state so every result can be traced to its setup.
ip="$1"
netdev=$(ip -o -4 addr show | awk -v ip="$ip" '{split($4,a,"/"); if (a[1]==ip) print $2}')

section() { echo; echo "===== $1 ====="; }
section date;        date -u
section host;        hostname -f; uname -a
section cpu;         lscpu
section numa;        numactl --hardware 2>/dev/null
section memory;      free -h
section governor;    cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null
section netdev;      ip -d link show "$netdev"
section driver;      ethtool -i "$netdev"
section link_speed;  ethtool "$netdev" | grep -E 'Speed|Duplex'
section offloads;    ethtool -k "$netdev"
section rdma_links;  rdma link show
section ibv_devinfo; ibv_devinfo -v 2>/dev/null | head -80
section tcp_sysctl;  sysctl net.ipv4.tcp_congestion_control net.ipv4.tcp_rmem net.ipv4.tcp_wmem net.core.rmem_max net.core.wmem_max
section packages;    dpkg -l perftest netperf iperf3 rdma-core 2>/dev/null | awk '/^ii/{print $2, $3}'
