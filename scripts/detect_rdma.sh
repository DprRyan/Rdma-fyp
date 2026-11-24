#!/usr/bin/env bash
# Usage: detect_rdma.sh <local-experiment-ip> [--verbose]
# Prints one line:  <rdma_dev> <port> <gid_index|-> <gid_value|-> <link_layer>
#
# Method (stock rdma-core/iproute2 only; no Mellanox OFED show_gids/ibdev2netdev):
#   1. ip addr      -> which netdev holds <local-experiment-ip>
#   2. rdma link    -> which RDMA device/port is bound to that netdev
#   3. sysfs GIDs   -> the RoCE v2 GID whose value is the IPv4-mapped address
#   4. ibv_devinfo  -> independent cross-check of that GID index/type
set -euo pipefail

ip="${1:?usage: detect_rdma.sh <local-experiment-ip> [--verbose]}"
verbose="${2:-}"
log() { if [ "$verbose" = "--verbose" ]; then echo "[detect] $*" >&2; fi; }

netdev=$(ip -o -4 addr show | awk -v ip="$ip" '{split($4,a,"/"); if (a[1]==ip) print $2}')
[ -n "$netdev" ] || { echo "ERROR: no local interface has $ip" >&2; exit 1; }
log "step 1: $ip is on netdev $netdev"

read -r dev port state < <(rdma link show | awk -v nd="$netdev" '
    { for (i=1;i<=NF;i++) if ($i=="netdev" && $(i+1)==nd) {
        split($2,a,"/"); st="?"
        for (j=1;j<=NF;j++) if ($j=="state") st=$(j+1)
        print a[1], a[2], st } }')
[ -n "${dev:-}" ] || { echo "ERROR: no RDMA device bound to $netdev" >&2; exit 1; }
log "step 2: rdma link $dev/$port -> $netdev (state $state)"
[ "$state" = "ACTIVE" ] || echo "WARNING: $dev/$port state is $state, not ACTIVE" >&2

pdir=/sys/class/infiniband/$dev/ports/$port
ll=$(cat "$pdir/link_layer")
if [ "$ll" != "Ethernet" ]; then
    log "link layer $ll: no RoCE GID needed"
    echo "$dev $port - - $ll"; exit 0
fi

# IPv4-mapped GID suffix, e.g. 10.10.1.2 -> ffff:0a0a:0102
suffix=$(printf 'ffff:%02x%02x:%02x%02x' $(echo "$ip" | tr . ' '))
idx=""; gid=""
for g in "$pdir"/gids/*; do
    i=$(basename "$g")
    t=$(cat "$pdir/gid_attrs/types/$i" 2>/dev/null || true)
    v=$(cat "$g")
    if [[ "$v" == *"$suffix" && "$t" == "RoCE v2" ]]; then idx=$i; gid=$v; break; fi
done
[ -n "$idx" ] || { echo "ERROR: no RoCE v2 GID for $ip on $dev/$port" >&2; exit 1; }
log "step 3: sysfs GID[$idx] = $gid (RoCE v2)"

if ibv_devinfo -v -d "$dev" -i "$port" 2>/dev/null \
        | grep -Eq "GID\[ *${idx}\]:.*${ip//./\\.}.*RoCE v2"; then
    log "step 4: ibv_devinfo confirms GID[$idx] -> $ip, RoCE v2"
else
    echo "WARNING: ibv_devinfo did not confirm GID[$idx] for $ip (check manually)" >&2
fi

echo "$dev $port $idx $gid $ll"
