#!/usr/bin/env bash
# Usage: run_all.sh [--quick] [--tcp-only|--rdma-only]
# Runs the whole pipeline from node0 and writes results/<timestamp>/.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

DO_TCP=1; DO_RDMA=1
for arg in "$@"; do
  case "$arg" in
    --quick)     export SIZES="64 4096 65536" REPS=1 DURATION=3 LAT_ITERS=1000 PARALLEL="1 4" EV_BYTES=5000000000 ;;
    --tcp-only)  DO_RDMA=0 ;;
    --rdma-only) DO_TCP=0 ;;
    *) echo "unknown option $arg"; exit 1 ;;
  esac
done
source "$here/config.sh"

ts=$(date -u +%Y%m%dT%H%M%SZ)
res="${RESULTS_ROOT:-$HOME/results}/$ts"
mkdir -p "$res"
echo "results -> $res"

# Record exactly what was run, on which code version, on which machines
{
  echo "timestamp=$ts"; echo "args=$*"
  echo "git_commit=$(git -C "$REPO_DIR" rev-parse HEAD 2>/dev/null || echo unknown)"
  # Files that differ from that commit (a copied, edited or hand-patched tree is visible here)
  echo "git_uncommitted_files=$(git -C "$REPO_DIR" status --porcelain -- scripts analysis setup.sh 2>/dev/null | wc -l)"
  git -C "$REPO_DIR" status --porcelain -- scripts analysis setup.sh 2>/dev/null | sed 's/^/git_status: /' || true
  set | grep -E '^(SIZES|REPS|DURATION|LAT_ITERS|CORE|PARALLEL|RDMA_.*|EV_.*|IPERF_.*|SERVER_.*|CLIENT_IP)='
} > "$res/run_info.txt"
"$here/preflight.sh" 2>&1 | tee "$res/preflight.txt"
[ "${PIPESTATUS[0]}" = 0 ] || { echo "preflight failed; not running benchmarks"; exit 1; }
"$here/env_snapshot.sh" "$CLIENT_IP" > "$res/env_client.txt" 2>&1
ssh -o BatchMode=yes "$SERVER_HOST" "$REPO_DIR/scripts/env_snapshot.sh $SERVER_IP" > "$res/env_server.txt" 2>&1

[ "$DO_TCP"  = 1 ] && "$here/run_tcp.sh"  "$res"
[ "$DO_RDMA" = 1 ] && "$here/run_rdma.sh" "$res"

python3 "$REPO_DIR/analysis/parse_results.py" "$res"
python3 "$REPO_DIR/analysis/make_figures.py" "$res" || echo "figures failed (results are still in results.csv)"
echo "done: $res"
