# shellcheck shell=bash
# Helpers shared by run_tcp.sh and run_rdma.sh (source after config.sh).

ssh_s() { ssh -o BatchMode=yes "$SERVER_HOST" "$@"; }

# cpu_mark <sidecar-file> <begin|end>
# Appends a /proc/stat snapshot from both ends. Call "begin" immediately before
# the measured command and "end" immediately after it. The server snapshot goes
# over ssh (control network), so it adds no traffic to the experiment link.
cpu_mark() {
  echo "client $2 $(bash "$REPO_DIR/scripts/cpusnap.sh")" >> "$1"
  echo "server $2 $(ssh_s "bash $REPO_DIR/scripts/cpusnap.sh")" >> "$1"
}
