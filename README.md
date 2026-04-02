# Quant Research Operating System

A local-first, human-in-the-loop research operating system for bounded,
truth-aware research programs.

**A bounded, human-in-the-loop quant research operating system.**

This directory is a **minimal runnable public release snapshot** prepared from a
larger private workspace.

This project is not a "multi-agent chat demo" and not a live trading system.

It is a bounded research spine that turns:

- structured discussion
- thesis selection
- search and refinement
- truth-driven qualification
- human review
- branch replacement

into one explicit operating loop.

## What This Is (And Is Not)

This project **is**:

- a research operating system
- a bounded council-to-search-to-truth loop
- a human-in-the-loop quant autoresearch prototype

This project is **not**:

- a live trading engine
- an autonomous hedge fund
- a guaranteed-alpha generator
- financial advice

## Quickstart

```bash
git clone <your-fork-or-local-copy>
cd quant-research-operating-system-alpha-runnable-core
python3 --version
python3 -m pip install -r requirements.txt
cp .env.example .env.local
python3 "./scripts/run_first_chain_demo.py"
python3 "./scripts/emit_alpha_catalog_summary.py"
```

The bundled seed demo creates a local runtime line around:

- `alpha-crypto-liquidity-vacuum-001`

After the seed demo succeeds, you can inspect the generated catalog or run a
bounded orchestrator cycle against that line.

The seed demo is safe to rerun. It rewrites the same local demo objects rather
than failing on existing files.

## What This Project Is

This repository is building an **autonomous quant research OS** with four main
layers:

1. `Council Kernel`
   Multi-role deliberation about what is worth researching.
2. `Search Kernel`
   Bounded descendant search, next-generation batch compilation, selection, and
   operator reweighting.
3. `Qualification Truth Loop`
   Falsification-first evidence and verdict flow that pushes pressure back into
   both council and search.
4. `Controlled Outer Loop`
   Assetization, allocation, and governance with explicit boundaries.

The current system is designed to answer:

- What should we research next?
- Which thesis lines are worth another bounded generation?
- Which lines should be tightened, replaced, or de-prioritized?
- How do we stop agent discussion from drifting away from empirical truth?

## What Makes It Different

Many open-source "agent trading" projects stop at:

- agent discussion
- strategy brainstorming
- factor ideation
- single-pass backtest orchestration

This project goes further in a few specific ways:

### 1. Truth-aware, not discussion-only

Discussion does not end the workflow.

Council output is pushed into search, then qualification, then scorecards,
retro, and patch learning.

### 2. Dual-kernel architecture

The system separates:

- `Council Kernel`: decide **what** deserves research
- `Search Kernel`: decide **how** to evolve candidates

Both are pressured by the same truth loop.

### 3. Pluggable research framing

The public architecture should not be read as locked to one discussion style.

This release supports the idea that different teams can plug in different
deliberation framings, for example:

- structural state analysis
- flow concentration analysis
- sector / regime research
- discretionary PM review
- factor-library-first workflows

The public release is intentionally framing-agnostic by default.

### 4. Human-in-the-loop by design

This project does not pretend full autonomy is always wise.

Later descendant generations can be forced through:

- human checkpoints
- bounded approval
- bounded rejection
- bounded branch replacement

### 5. Canonical object chain

The project already has a real local object chain, not only prompt templates:

`rulebook -> alpha_ir -> experiment_batch -> qualification_packet -> qualification_verdict -> alpha_asset -> capital_decision`

## Current Status

The current V1 is **usable as a research operating system**, not as a live
trading product.

What is already real in the full system design:

- `market_v1_orchestrator`
- `Council Memory Stack`
- OpenAI `Responses` reasoning sidecar
- bounded autoloop
- human review checkpoints
- replacement branches
- thesis priority state
- case summaries
- alpha catalog
- local seed demo
- bounded orchestrator entrypoint
- catalog and case-summary views

What it is good for today:

- running and triaging market research lines
- testing whether a thesis deserves more research budget
- studying how one thesis evolves under truth pressure

What it is **not** yet:

- a live execution stack
- a production trading engine
- a guaranteed-alpha generator

## Glossary

- `alpha_ir`
  Structured internal representation of one research line.
- `Council Kernel`
  The deliberation layer that decides what deserves further research.
- `Search Kernel`
  The bounded search layer that compiles, mutates, and advances candidates.
- `Qualification Truth Loop`
  The verdict layer that applies empirical pressure back into discussion and
  search.
- `human checkpoint`
  A bounded manual decision point before more research budget is spent.

## Current Runtime Shape

```mermaid
flowchart LR
    CK["Council Kernel"]
    SK["Search Kernel"]
    Q["Qualification Truth Loop"]
    OL["Controlled Outer Loop"]

    CK --> SK
    SK --> Q
    Q --> CK
    Q --> SK
    Q --> OL
```

And inside the main research spine:

```mermaid
flowchart LR
    RB["rulebook"] --> AIR["alpha_ir"]
    AIR --> EB["experiment_batch"]
    EB --> QP["qualification_packet"]
    QP --> QV["qualification_verdict"]
    QV --> AA["alpha_asset"]
    AA --> CD["capital_decision"]
```

```mermaid
flowchart LR
    NG["next_generation_batch"] --> HC["human_review_checkpoint"]
    HC -->|approve| EV["evidence loop"]
    HC -->|reject| BR["branch replacement"]
    BR --> HC
    EV --> SR["selection_round"]
    SR --> SC["scorecards"]
    SC --> NG
```

```mermaid
flowchart LR
    AL["alpha_lineage"] --> TP["thesis_population"]
    TP --> TA["thesis_attention"]
    TA --> TD["thesis_attention_dispatch"]
    TD --> PS["thesis_priority_state"]
    PS --> AU["alpha_autoloop"]
    PS --> NG["next_generation_batch"]
```

## Daily Usage

### 1. See the global alpha map

```bash
python3 "./scripts/emit_alpha_catalog_summary.py"
```

Output:

- `docs/alpha-catalog-summary.md`

### 2. Run the current primary research line

Seed a guaranteed local demo line first:

```bash
python3 "./scripts/run_first_chain_demo.py"
```

```bash
python3 "./scripts/run_market_v1.py" \
  --alpha-id alpha-crypto-liquidity-vacuum-001 \
  --mode auto \
  --reasoning-backend local
```

### 3. Read a one-page case summary for any line

```bash
python3 "./scripts/emit_alpha_case_summary.py" \
  --alpha-id alpha-crypto-liquidity-vacuum-001
```

### 4. Approve or reject a human checkpoint

```bash
python3 "./scripts/review_human_checkpoint.py" \
  --checkpoint-id <checkpoint_id> \
  --decision approve \
  --reviewer <name> \
  --note "Continue one bounded cycle."
```

Full operator guide:

- [`docs/market-v1-runbook.md`](docs/market-v1-runbook.md)
- [`docs/public-quickstart.md`](docs/public-quickstart.md)
- [`docs/public-architecture-diagrams.md`](docs/public-architecture-diagrams.md)
- [`docs/publishing-this-snapshot.md`](docs/publishing-this-snapshot.md)

## Repository Structure

The most important parts of this release package are:

- `market/`
  Main market research runtime objects and kernels.
- `market/runtime/`
  Slim public runtime placeholder. Fresh runtime objects are expected to be
  created locally.
- `scripts/`
  Main CLI entrypoints.
- `docs/`
  Minimal quickstart, architecture, and operating runbook.

This public snapshot intentionally excludes:

- imported upstream repos
- private backups
- most non-essential workspace folders

## Why Open Source This

This repo is worth sharing because it demonstrates a concrete answer to:

> How do you build a truth-aware, human-bounded autonomous research system
> instead of a pure agent discussion demo?

It shows:

- how to connect council and search
- how to objectize research state
- how to introduce scorecards and replacement branches
- how to keep humans at critical control points without doing everything
  manually

## Honest Boundaries

Please do not treat this repository as:

- financial advice
- an automated hedge fund
- a plug-and-play live trading engine

The current implementation is best understood as:

- a research operating system
- a thesis evolution engine
- a governed autoresearch prototype

## Secret Safety

This public release must never ship:

- API keys
- `.env` files with real credentials
- provider secrets in docs or runtime artifacts

Release policy:

- ship examples, never live credentials
- use ignored local env files for private use
- use [`.env.example`](.env.example) as the public template, then create your
  own local `.env.local`
- rotate any key that was ever pasted into chat, shell history, or logs

## License

This public release is licensed under [Apache-2.0](LICENSE).
