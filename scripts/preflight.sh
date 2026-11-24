#!/usr/bin/env bash
# Usage: preflight.sh
# Verifies (rather than assumes) the experiment path before any benchmark.
# Exits non-zero if something would make the results invalid.
set -uo pipefail
source "$(dirname "$0")/config.sh"
ssh_s() { ssh -o BatchMode=yes "$SERVER_HOST" "$@"; }

fail=0
ok()   { echo "  OK    $*"; }
warn() { echo "  WARN  $*"; }
bad()  { echo "  FAIL  $*"; fail=1; }

echo "== preflight: $(hostname) -> $SERVER_HOST ($SERVER_IP)"

# 1. Local experiment address derived from the route, not hard-coded
[ -n "$CLIENT_IP" ] && ok "local experiment IP derived from route: $CLIENT_IP" \
                    || bad "could not derive local IP for route to $SERVER_IP"

# 2. Route to the server must use the experiment interface, directly (no gateway)
route=$(ip -o route get "$SERVER_IP" 2>/dev/null)
rdev=$(awk '{for (i=1;i<=NF;i++) if ($i=="dev") print $(i+1)}' <<<"$route")
defdev=$(ip route show default | awk '{for (i=1;i<=NF;i++) if ($i=="dev") print $(i+1)}' | head -1)
echo "  route: $route"
if [[ "$route" == *" via "* ]]; then bad "route to $SERVER_IP goes via a gateway"
elif [ "$rdev" = "$defdev" ]; then bad "route uses $rdev, the default (control-network) interface"
else ok "route uses experiment interface $rdev (control net is $defdev)"; fi

# 3. SERVER_IP really belongs to SERVER_HOST
if ssh_s "ip -o -4 addr show" | awk '{split($4,a,"/"); print a[1]}' | grep -qx "$SERVER_IP"; then
    ok "$SERVER_IP is configured on $SERVER_HOST"
else bad "$SERVER_IP is not an address on $SERVER_HOST"; fi

# 4. Reachability
ping -c 3 -q "$SERVER_IP" >/dev/null 2>&1 && ok "ping $SERVER_IP" || bad "ping $SERVER_IP failed"

# 5. RDMA device/port/GID on both sides, with each side's own GID index
c=$("$REPO_DIR/scripts/detect_rdma.sh" "$CLIENT_IP" --verbose 2>&1 | tee /dev/stderr | tail -1)
s=$(ssh_s "$REPO_DIR/scripts/detect_rdma.sh $SERVER_IP --verbose" 2>&1 | tee /dev/stderr | tail -1)
read -r cdev cport cgid cgv cll <<<"$c"
read -r sdev sport sgid sgv sll <<<"$s"
echo "  client: dev=$cdev port=$cport gid_idx=$cgid gid=$cgv link=$cll"
echo "  server: dev=$sdev port=$sport gid_idx=$sgid gid=$sgv link=$sll"
[[ "$c" == ERROR* || -z "$cll" ]] && bad "client RDMA detection failed"
[[ "$s" == ERROR* || -z "$sll" ]] && bad "server RDMA detection failed"
[ "$cll" = "$sll" ] && ok "same link layer on both ends ($cll)" || bad "link layers differ ($cll vs $sll)"
if [ "$cll" = "Ethernet" ]; then
    [ "$cgid" = "$sgid" ] && ok "RoCE v2 GID index matches on both ends ($cgid)" \
        || warn "GID indices differ (client $cgid, server $sgid): fine, each side uses its own; record both"
fi

# 6. MTU consistency
cmtu=$(cat "/sys/class/net/$rdev/mtu" 2>/dev/null)
snetdev=$(ssh_s "ip -o -4 addr show" | awk -v ip="$SERVER_IP" '{split($4,a,"/"); if (a[1]==ip) print $2}')
smtu=$(ssh_s "cat /sys/class/net/$snetdev/mtu" 2>/dev/null)
[ "$cmtu" = "$smtu" ] && ok "MTU $cmtu on both ends" || warn "MTU differs: client $cmtu, server $smtu"

echo "== preflight $([ $fail = 0 ] && echo PASSED || echo FAILED)"
exit $fail
