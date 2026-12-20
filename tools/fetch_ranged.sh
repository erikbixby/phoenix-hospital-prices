#!/usr/bin/env bash
# Resumable, parallel ranged download for big files whose server honors Range (Mayo's Azure blob does; 206).
# Usage: tools/fetch_ranged.sh URL OUT TOTAL_BYTES [PARTS]   -> writes OUT when every part is complete.
# Each part resumes from its own size after a drop; retries forever with a 15 s pause (Ctrl-C or kill the script to abort).
set -u
URL=$1 OUT=$2 TOTAL=$3 PARTS=${4:-4}
CH=$(( (TOTAL + PARTS - 1) / PARTS ))
part() {
  local i=$1 s=$(( $1 * CH )) e=$(( ($1 + 1) * CH - 1 )); [ $e -ge $TOTAL ] && e=$(( TOTAL - 1 ))
  local f="$OUT.p$i" want=$(( e - s + 1 ))
  while :; do
    local have=$(stat -c %s "$f" 2>/dev/null || echo 0)
    [ "$have" -eq "$want" ] && { echo "[$(date +%T)] part $i complete ($want bytes)"; return 0; }
    [ "$have" -gt "$want" ] && { echo "part $i oversize; restarting it"; rm -f "$f"; have=0; }
    curl -sS --fail -r "$(( s + have ))-$e" --speed-limit 20000 --speed-time 120 "$URL" >> "$f" \
      || { echo "[$(date +%T)] part $i dropped at $(stat -c %s "$f") of $want; retry in 15s"; sleep 15; }
  done
}
for i in $(seq 0 $(( PARTS - 1 ))); do part $i & done
( while sleep 300; do t=0; for i in $(seq 0 $(( PARTS - 1 ))); do t=$(( t + $(stat -c %s "$OUT.p$i" 2>/dev/null || echo 0) )); done
    echo "[$(date +%T)] $(( t / 1048576 )) MB of $(( TOTAL / 1048576 )) MB"; done ) & MON=$!
wait $(jobs -p | grep -v "^$MON$") 2>/dev/null
kill $MON 2>/dev/null
cat $(for i in $(seq 0 $(( PARTS - 1 ))); do echo "$OUT.p$i"; done) > "$OUT.tmp" && [ "$(stat -c %s "$OUT.tmp")" -eq "$TOTAL" ] \
  && mv "$OUT.tmp" "$OUT" && rm -f "$OUT".p* && echo "[$(date +%T)] DONE $OUT $(sha256sum "$OUT" | cut -c1-12)" || { echo "assemble failed"; exit 1; }
