# Market V1 Runbook

This public runbook describes the smallest credible way to operate the release
package.

It intentionally avoids assuming one required thesis style or one required
market narrative.

## Primary Entrypoint

For a brand-new clone, seed the runtime first:

```bash
python3 "./scripts/run_first_chain_demo.py"
```

That creates a minimal local line around `alpha-crypto-liquidity-vacuum-001`.
The seed script is idempotent: rerunning it safely rewrites the same demo line.

Then use:

```bash
python3 "./scripts/run_market_v1.py" \
  --alpha-id alpha-crypto-liquidity-vacuum-001 \
  --mode auto \
  --reasoning-backend local
```

After that first success, you can switch to your own alpha ids and, if needed,
an external reasoning backend.

## Main Orchestrator

Use:

```bash
python3 "./scripts/run_market_v1.py" \
  --alpha-id alpha-crypto-liquidity-vacuum-001 \
  --mode auto
```

That top-level command is the normal operating entrypoint for this release.

## Minimal Daily Workflow

### 1. Inspect the current alpha map

```bash
python3 "./scripts/emit_alpha_catalog_summary.py"
```

This refreshes:

- `docs/alpha-catalog-summary.md`

### 2. Run one bounded cycle for a target line

```bash
python3 "./scripts/run_market_v1.py" \
  --alpha-id alpha-crypto-liquidity-vacuum-001 \
  --mode auto \
  --reasoning-backend local \
  --autoloop-cycles 1
```

Expected behavior:

- bootstrap if the line is new
- autoloop if the line is already active
- stop at a human checkpoint when needed
- refresh triage and priority views after the inner loop

### 3. Review one line in plain language

```bash
python3 "./scripts/emit_alpha_case_summary.py" \
  --alpha-id alpha-crypto-liquidity-vacuum-001
```

This writes:

- `docs/alpha-case-summary-<alpha_slug>.md`

### 4. Handle a human checkpoint

Approve:

```bash
python3 "./scripts/review_human_checkpoint.py" \
  --checkpoint-id <checkpoint_id> \
  --decision approve \
  --reviewer <name> \
  --note "Continue one bounded cycle."
```

Reject:

```bash
python3 "./scripts/review_human_checkpoint.py" \
  --checkpoint-id <checkpoint_id> \
  --decision reject \
  --reviewer <name> \
  --note "Tighten this branch before more evidence spend."
```

Then rerun the main entrypoint.

## Suggested Public Setup

1. Run `python3 "./scripts/run_first_chain_demo.py"`
2. Copy `.env.example` to `.env.local` only if you want external reasoning
3. Set your own `OPENAI_API_KEY`
4. Optionally set `COUNCIL_STYLE`
5. Run the top-level orchestrator

The public release explicitly loads `.env.local`; no third-party dotenv package
is required for that filename to work.

Example:

```bash
cp .env.example .env.local
```

## Serial Rule

Do not manually parallelize multiple hot-path commands for the same
`alpha_id`.

Let the orchestrator own the ordering for:

- autoloop
- lineage refresh
- population refresh
- attention refresh
- dispatch refresh

## What This Runbook Assumes

This release is:

- local-first
- bounded
- human-in-the-loop
- suitable for research operations

It is not a live trading operations guide.
