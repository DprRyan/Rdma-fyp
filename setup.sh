#!/usr/bin/env bash
# Runs once on every node at boot (via the CloudLab profile). Safe to re-run.
set -euxo pipefail

export DEBIAN_FRONTEND=noninteractive

# netperf lives in multiverse on Ubuntu 22.04
add-apt-repository -y multiverse || true
apt-get update
apt-get install -y \
    rdma-core ibverbs-utils perftest infiniband-diags \
    netperf iperf3 sysstat ethtool numactl jq \
    python3-pandas python3-matplotlib python3-scipy

# Let non-root users pin memory for RDMA (takes effect on next login)
cat > /etc/security/limits.d/90-rdma.conf <<'EOF'
* soft memlock unlimited
* hard memlock unlimited
EOF

# Reduce run-to-run noise: performance CPU governor where available
for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
    [ -w "$g" ] && echo performance > "$g" || true
done

# Stop irqbalance so NIC interrupts don't wander between cores mid-run
systemctl stop irqbalance || true

touch /local/setup-done
echo "setup complete"
