#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ALPHA_ID="${1:-alpha-crypto-liquidity-vacuum-001}"
MODEL="${RESPONSES_MODEL:-gpt-5}"
ENV_FILE="${OPENAI_ENV_FILE:-$ROOT/.env.local}"

if [[ -f "$ENV_FILE" ]]; then
  # Load a local-only OpenAI key without requiring manual export every run.
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

if [[ -z "${OPENAI_API_KEY:-}" ]]; then
  echo "OPENAI_API_KEY is missing." >&2
  echo "Set it in $ENV_FILE or export it, then rerun this script." >&2
  exit 1
fi

REQUEST_PATH="$(python3 "$ROOT/scripts/emit_council_reasoning_request.py" \
  --alpha-id "$ALPHA_ID" \
  --model "$MODEL" \
  --input "$ROOT/market/contracts/market_ecology_packet.example.json" \
  --input "$ROOT/market/contracts/market_structure_packet.example.json" \
  --input "$ROOT/market/contracts/macro_event_packet.example.json" \
  --input "$ROOT/market/contracts/technology_review_packet.example.json" \
  --input "$ROOT/market/contracts/internal_failure_packet.example.json")"

REQUEST_ID="$(basename "$REQUEST_PATH" .json)"

python3 "$ROOT/scripts/send_council_reasoning_request.py" \
  --request-id "$REQUEST_ID"
