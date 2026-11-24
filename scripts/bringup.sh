#!/usr/bin/env bash
# Usage: bringup.sh            (run on node0, after inventory.sh on both nodes)
# One small, fully recorded ib_write_bw validation with explicit -d / -i / -x
# on each side and the server's experiment-network address.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
source "$here/config.sh"
ssh_s() { ssh -o BatchMode=yes "$SERVER_HOST" "$@"; }

D="$HOME/rdma-bringup-$(date -u +%Y%m%dT%H%M%SZ)-ib_write_bw"
mkdir -p "$D"
exec > >(tee "$D/bringup.txt") 2>&1

echo "== bring-up $(date -u +%FT%TZ)  evidence dir: $D"
"$here/preflight.sh" || { echo "preflight failed: fix before testing"; exit 1; }

read -r CDEV CPORT CGID CGV CLL < <("$here/detect_rdma.sh" "$CLIENT_IP")
read -r SDEV SPORT SGID SGV SLL < <(ssh_s "$REPO_DIR/scripts/detect_rdma.sh $SERVER_IP")
xflag() { [ "$1" = "-" ] && echo "" || echo "-x $1"; }
ARGS="-s 65536 -n 1000 --report_gbits -F -p $RDMA_TCP_PORT"
SCMD="sudo ib_write_bw -d $SDEV -i $SPORT $(xflag "$SGID") $ARGS"
CCMD="sudo ib_write_bw -d $CDEV -i $CPORT $(xflag "$CGID") $ARGS $SERVER_IP"
CNET=$(ip -o route get "$SERVER_IP" | awk '{for (i=1;i<=NF;i++) if ($i=="dev") print $(i+1)}')
SNET=$(ssh_s "ip -o -4 addr show" | awk -v ip="$SERVER_IP" '{split($4,a,"/"); if (a[1]==ip) print $2}')

cat > "$D/config.txt" <<EOF
client_host=$(hostname -f)  client_ip=$CLIENT_IP  netdev=$CNET  rdma=$CDEV/$CPORT  gid_idx=$CGID  gid=$CGV  link=$CLL
server_host=$SERVER_HOST    server_ip=$SERVER_IP  netdev=$SNET  rdma=$SDEV/$SPORT  gid_idx=$SGID  gid=$SGV  link=$SLL
transport=$([ "$CLL" = Ethernet ] && echo "RoCE v2 (Ethernet link layer)" || echo "native $CLL")
gid_method=rdma link show + sysfs gid_attrs (RoCE v2, IPv4-mapped) cross-checked with ibv_devinfo -v
mtu=$(cat /sys/class/net/$CNET/mtu)
git_commit=$(git -C "$REPO_DIR" rev-parse HEAD 2>/dev/null || echo unknown)
EOF
printf 'server: %s\nclient: %s\n' "$SCMD" "$CCMD" > "$D/commands.txt"
cat "$D/config.txt" "$D/commands.txt"

counters() { ethtool -S "$1" 2>/dev/null | grep -Ei 'rdma|vport.*bytes|_bytes_phy|packets_phy'; }
counters "$CNET" > "$D/client_counters_before.txt"
ssh_s "ethtool -S $SNET 2>/dev/null | grep -Ei 'rdma|vport.*bytes|_bytes_phy|packets_phy'" > "$D/server_counters_before.txt"

ssh_s "sudo pkill -x ib_write_bw; sleep 0.5; $SCMD" > "$D/ib_write_bw-server.txt" 2>&1 &
spid=$!
sleep 2
$CCMD 2>&1 | tee "$D/ib_write_bw-client.txt"
rc=${PIPESTATUS[0]}
wait "$spid"

counters "$CNET" > "$D/client_counters_after.txt"
ssh_s "ethtool -S $SNET 2>/dev/null | grep -Ei 'rdma|vport.*bytes|_bytes_phy|packets_phy'" > "$D/server_counters_after.txt"

echo; echo "== experiment-interface counter change (client $CNET)"
paste "$D/client_counters_before.txt" "$D/client_counters_after.txt" | awk -F'[:\t]' '
    { gsub(/ /,"",$2); gsub(/ /,"",$4); d=$4-$2; if (d>0) printf "  %-40s +%d\n", $1, d }'

echo; echo "== result: $([ "$rc" = 0 ] && echo SUCCESS || echo "FAILURE (exit $rc)")"
grep -E '^\s*65536\s' "$D/ib_write_bw-client.txt" | tail -1 | sed 's/^/  summary line: /'
echo "Now: check Portstats on the CloudLab experiment page, then copy $D off-node."
