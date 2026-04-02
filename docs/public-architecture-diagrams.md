# Public Architecture Diagrams

These diagrams explain the public release at a high level without assuming any
specific thesis framing.

## 1. Top-Level Research Loop

```mermaid
flowchart LR
    C["Council Kernel"] --> S["Search Kernel"]
    S --> Q["Qualification Truth Loop"]
    Q --> C
    Q --> S
    Q --> O["Controlled Outer Loop"]
```

## 2. Canonical Object Chain

```mermaid
flowchart LR
    RB["rulebook"] --> AIR["alpha_ir"]
    AIR --> EB["experiment_batch"]
    EB --> QP["qualification_packet"]
    QP --> QV["qualification_verdict"]
    QV --> AA["alpha_asset"]
    AA --> CD["capital_decision"]
```

## 3. Bounded Human-In-The-Loop Autoloop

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

## 4. Thesis-Level Triage And Priority

```mermaid
flowchart LR
    AL["alpha_lineage"] --> TP["thesis_population"]
    TP --> TA["thesis_attention"]
    TA --> TD["thesis_attention_dispatch"]
    TD --> PS["thesis_priority_state"]
    PS --> AU["alpha_autoloop"]
    PS --> NG["next_generation_batch"]
```
