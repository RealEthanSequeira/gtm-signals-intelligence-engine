#!/usr/bin/env bash
# Prints token usage and estimated cost (markdown) for the latest Codex session.
set -uo pipefail
PIN=2.00; PCACHE=0.10; POUT=10.00 # gpt-6.1-sol list prices, USD per 1M tokens
f=$(find "$HOME/.codex/sessions" -type f -name '*.jsonl' 2>/dev/null | xargs -r ls -t 2>/dev/null | head -1 || true)
u=""
[ -n "${f:-}" ] && u=$(grep -h token_count "$f" | tail -1 | jq -c '..|objects|select(has("total_token_usage"))|.total_token_usage' 2>/dev/null | head -1 || true)
if [ -z "$u" ]; then
  echo "Token usage unavailable; see the run log: $RUN_URL"
  exit 0
fi
echo "$u" | jq -r --argjson pin "$PIN" --argjson pc "$PCACHE" --argjson po "$POUT" '
  (.input_tokens//0) as $i | (.cached_input_tokens//0) as $c |
  (.output_tokens//0) as $o | (.total_tokens//0) as $t |
  (($i-$c)/1000000*$pin + $c/1000000*$pc + $o/1000000*$po) as $cost |
  "- Model: gpt-6.1-sol\n- Input tokens: \($i) (cached: \($c))\n- Output tokens: \($o)\n- Total tokens: \($t)\n- **Estimated cost: $\($cost*100|round/100)**"'
