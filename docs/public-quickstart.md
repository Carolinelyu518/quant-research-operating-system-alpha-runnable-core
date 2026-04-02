# Public Quickstart

This quickstart is for the public release package only.

## 1. Clone and enter the project

```bash
git clone <your-fork-or-local-copy>
cd quant-research-operating-system-alpha-runnable-core
```

## 2. Check Python and install dependencies

Python `3.10+` is recommended.

```bash
python3 --version
python3 -m pip install -r requirements.txt
```

The core local runtime and the bundled external reasoning integration currently
use the Python standard library only, but the requirements file is still
shipped so the install step stays conventional and future backend dependencies
have a clear place to land.

## 3. Create a local env file

```bash
cp .env.example .env.local
```

Then set:

- `OPENAI_API_KEY`
- optionally `RESPONSES_MODEL`
- optionally `COUNCIL_STYLE`

The public release explicitly supports `.env.local`; it does not rely on a
third-party dotenv package guessing the filename.

## 4. Seed a guaranteed local demo line

```bash
python3 "./scripts/run_first_chain_demo.py"
```

This writes a minimal local runtime chain for:

- `alpha-crypto-liquidity-vacuum-001`

The seed demo is safe to rerun. Repeating the command rewrites the same local
demo chain instead of crashing on existing files.

## 5. Inspect the current catalog

```bash
python3 "./scripts/emit_alpha_catalog_summary.py"
```

## 6. Run one bounded research cycle

```bash
python3 "./scripts/run_market_v1.py" \
  --alpha-id alpha-crypto-liquidity-vacuum-001 \
  --mode auto \
  --reasoning-backend local
```

If you want external reasoning later, switch the backend to
`openai_responses` after filling in `.env.local`.

## 7. Summarize one line

```bash
python3 "./scripts/emit_alpha_case_summary.py" \
  --alpha-id alpha-crypto-liquidity-vacuum-001
```

## 8. Review a checkpoint if one appears

```bash
python3 "./scripts/review_human_checkpoint.py" \
  --checkpoint-id <checkpoint_id> \
  --decision approve \
  --reviewer <name> \
  --note "Continue one bounded cycle."
```

## Notes

- This release is local-first.
- Runtime objects are expected to be created locally as you operate the system.
- Do not commit `.env.local`.
- The quickest first success path is `run_first_chain_demo.py`, not
  `run_market_v1.py` against an empty runtime tree.
