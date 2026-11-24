#!/usr/bin/env bash
# Usage: bash inventory.sh [<peer-experiment-ip>]
# Run on EACH node. Read-only: records the node's hardware, OS, NICs and RDMA
# state using stock tools only. Output: ~/rdma-bringup-<UTC timestamp>/
set -u

D="$HOME/rdma-bringup-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$D"
LOG="$D/inventory.txt"
exec > >(tee "$LOG") 2>&1      # scoped to this script, not your SSH session

PEER="${1:-}"
here="$(cd "$(dirname "$0")" && pwd)"
s() { printf '\n=== %s ===\n' "$*"; }
run() { echo "\$ $*"; "$@" 2>&1 || echo "(exit $?)"; }

echo "Inventory directory: $D"
s timestamp;     date -u +%FT%TZ
s identity;      run hostname -f; run id
s cloudlab;      run geni-get client_id; run geni-get slice_urn
                 geni-get manifest > "$D/manifest.xml" 2>/dev/null && echo "manifest saved to $D/manifest.xml"
s OS;            run cat /etc/os-release
s kernel;        run uname -a
s CPU;           lscpu | sed -n '1,25p'
s NUMA;          run numactl --hardware
s "PCI NICs";    lspci -nn | grep -Ei 'mellanox|connectx|infiniband|ethernet|network'
s "links";       run ip -br link
s "addresses";   run ip -br addr
s "routes";      run ip route
[ -n "$PEER" ] && { s "route to peer $PEER"; run ip route get "$PEER"; }
s "rdma dev";    run rdma dev show
s "rdma link";   run rdma link show
s "ibv_devices"; run ibv_devices
s "ibv_devinfo -v"; run ibv_devinfo -v

s "GID table (sysfs, non-zero entries)"
printf '%-10s %-4s %-4s %-40s %-10s %s\n' DEV PORT IDX GID TYPE NETDEV
for p in /sys/class/infiniband/*/ports/*; do
    dev=$(basename "$(dirname "$(dirname "$p")")"); port=$(basename "$p")
    for g in "$p"/gids/*; do
        i=$(basename "$g"); v=$(cat "$g" 2>/dev/null)
        [[ -z "$v" || "$v" =~ ^[0:]+$ ]] && continue
        printf '%-10s %-4s %-4s %-40s %-10s %s\n' "$dev" "$port" "$i" "$v" \
            "$(cat "$p/gid_attrs/types/$i" 2>/dev/null)" "$(cat "$p/gid_attrs/ndevs/$i" 2>/dev/null)"
    done
done

if [ -n "$PEER" ]; then
    LOCAL=$(ip -o route get "$PEER" | awk '{for (i=1;i<=NF;i++) if ($i=="src") print $(i+1)}')
    NETDEV=$(ip -o route get "$PEER" | awk '{for (i=1;i<=NF;i++) if ($i=="dev") print $(i+1)}')
    s "experiment interface (derived from route to $PEER)"
    echo "local experiment IP: $LOCAL   netdev: $NETDEV   mtu: $(cat /sys/class/net/$NETDEV/mtu)"
    run ethtool -i "$NETDEV"
    ethtool "$NETDEV" 2>/dev/null | grep -E 'Speed|Duplex|Link detected'
    s "detect_rdma.sh $LOCAL"
    run "$here/detect_rdma.sh" "$LOCAL" --verbose
fi

s done
echo "Saved: $LOG"
