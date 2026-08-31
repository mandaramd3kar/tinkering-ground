# System Design

## 1. Purpose

The playground demonstrates a complete but bounded fraud-analysis loop:

```text
synthetic events
  -> typed temporal edges
  -> decision-time graph projections
  -> row and graph features
  -> rules plus supervised model
  -> policy decision
  -> evidence path
  -> investigator correction
  -> reproducible rescore
```

It must work as both an article companion for a general fintech audience and a technically credible reference for fraud, data, and machine-learning engineers.

## 2. Product goals

The system must:

- Generate a deterministic portfolio with realistic class imbalance, seasonality, delayed labels, organized fraud, and benign look-alikes.
- Process five million authorization attempts on a development computer without loading all events into memory.
- Preserve the difference between observed facts, inferred entity matches, generated ground truth, model predictions, and investigator decisions.
- Compare a transaction-only baseline against a graph-enhanced hybrid detector on the same future holdout.
- Explain each material result with reason codes and a short evidence path.
- Reconstruct what data and graph state were available at a historical decision time.
- Export safe, bounded artifacts for an interactive browser experience.

The system is successful when a reader can see why the graph adds signal and why graph connections still require governance.

## 3. Non-goals

Version 1 will not:

- Process real payment or identity data.
- Serve an online authorization endpoint.
- Implement sanctions, KYC, AML case management, or regulatory reporting.
- Train a graph neural network.
- Use a language model to create facts, edges, scores, or decisions.
- Claim production-grade latency, availability, adversarial resistance, or compliance.
- Render the full portfolio graph in the browser.

## 4. Users and primary journeys

### Article reader

The reader opens a single ordinary transaction, reveals its network in stages, compares the row-only and graph-enhanced outcomes, and understands the evidence path.

### Fraud investigator

The investigator selects a case, filters graph layers and time, checks source lineage, follows money movement, rejects a weak edge, and observes a counterfactual rescore.

### Model or risk engineer

The engineer reviews generation assumptions, feature availability, model metrics, review-capacity trade-offs, segment errors, and temporal leakage controls.

## 5. Architecture

```mermaid
flowchart LR
    P[Scenario profile] --> G[Synthetic generator]
    G --> E[(Partitioned Parquet events)]
    G --> T[(Restricted generator truth)]
    E --> D[DuckDB feature pipeline]
    E --> R[Temporal graph projector]
    R --> I[igraph algorithms]
    I --> D
    D --> B[Row-only XGBoost]
    D --> H[Graph-enhanced XGBoost]
    B --> M[Evaluation and calibration]
    H --> M
    H --> X[Evidence path builder]
    M --> O[Policy simulator]
    X --> O
    O --> A[Bounded demo exporter]
    A --> J[(Versioned JSON artifacts)]
    J --> W[Vite and Cytoscape.js application]
```

### 5.1 Synthetic generator

The generator reads one versioned YAML profile and one seed. It creates entities first, legitimate behavioral histories second, fraud campaigns third, authorization outcomes fourth, and delayed operational labels last.

Generator truth is written to a restricted namespace used only for validation. Feature and model code must not read it.

### 5.2 Event store

Parquet is the source of record for generated events. Files are partitioned by event date and, where useful, event type. DuckDB reads them directly. The canonical dataset does not require a persistent database server.

### 5.3 Graph projector

The projector creates three logical views from common typed edge tables:

- Identity graph: account, device, IP, card or token, address, phone, email, and identity-document relationships.
- Money-flow graph: account, merchant, transaction aggregate, refund destination, wallet, and payout-beneficiary relationships.
- Behavior graph: login, device enrollment, credential change, recovery, checkout attempt, dispute, refund, and payout-change relationships.

The views share stable entity identifiers but do not collapse edge meanings. Transaction events remain in Parquet; projected entity-to-entity edges contain bounded window statistics and source lineage.

### 5.4 Feature and model pipeline

DuckDB computes transaction features as-of each decision time. igraph computes graph structures from projections whose edges were discoverable at that time. Two XGBoost classifiers use the same train, validation, and test transactions:

1. Row-only baseline.
2. Row plus temporal graph features.

Rules run independently of both models. A policy simulator combines verified controls, rule matches, calibrated model probability, review capacity, and evidence quality.

### 5.5 Demo exporter

The exporter selects 12 deterministic cases that cover true positives, false positives, false negatives, legitimate confounders, and investigator corrections. It extracts the smallest useful subgraph around each focal transaction. The web application uses only these exports and portfolio-level aggregates.

## 6. Decision-time integrity

Every record must distinguish:

- `event_time`: when the behavior occurred.
- `ingested_at`: when the platform received the event.
- `discovered_at`: when an edge or label became available to detection.
- `decision_time`: when the simulated action was selected.
- `valid_from` and `valid_to`: when a relationship is considered active.

Features for a transaction at time `t` may use only records with `ingested_at <= t` and `discovered_at <= t`. Historical replay must use the policy, feature definitions, graph version, and model version recorded with the decision.

Late labels may be used for training only after their discovery time. They must never rewrite earlier features.

## 7. Trust and control boundaries

### Facts and inferences

- Raw generated events are observations.
- Deterministic joins are derived facts with lineage.
- Probabilistic entity matches are inferences with confidence and method.
- Generator truth is evaluation-only information.
- Model scores are predictions, not facts.
- Policy outcomes are simulated decisions.

The UI must label these categories visibly.

### Entity resolution

Version 1 does not silently merge records. It creates `possible_same_entity` edges with confidence and supporting signals. Only deterministic token reuse and high-confidence verified identifiers may enter the strict identity projection. Lower-confidence edges can appear in investigation views but cannot independently cause an automatic block.

### Corrections

An investigator correction appends a new edge assessment. It does not delete the source event. A rejected association receives `review_status=rejected`, a reviewer, a reason, and an effective timestamp. Replay after that timestamp excludes the edge from risk features while preserving it for audit.

### Policy actions

- Verified hard controls may block.
- Graph rules and models may allow, request step-up, or route to review.
- A model-driven block requires a configured policy, probability at least 0.98, and at least two independent evidence families.
- A language model, if added later, may summarize existing evidence only. Its output cannot create edges or actions.

## 8. Runtime modes

### Full pipeline

Generates and evaluates all five million attempts. Full data, feature matrices, and models are ignored by Git.

### Smoke profile

Uses 50,000 attempts while preserving schemas and approximate distributions. It supports continuous integration and developer feedback.

### Browser demo

Loads static, versioned JSON. It requires no Python service after export. A small Vite development server and a static production bundle are sufficient.

## 9. Performance design

- Generate data in deterministic chunks of at most 250,000 transactions.
- Write Parquet incrementally with dictionary encoding for categorical fields.
- Use DuckDB SQL over files rather than pandas materialization for event-scale joins.
- Project only entity edges needed by configured features.
- Compute expensive centrality and community features at daily snapshots, then join the latest available snapshot as-of each transaction.
- Export at most 300 nodes and 1,000 edges per browser case.
- Cache browser layouts by case and layer selection.

Reference target: full generation, feature construction, graph analysis, training, evaluation, and export complete within 15 minutes and below 8 GB peak resident memory on an 8-core computer with 16 GB RAM. The smoke profile must complete within 90 seconds in continuous integration.

## 10. Security and privacy

- All names, addresses, tokens, and credentials are synthetic and visibly marked as such.
- Card numbers are non-payment tokens such as `tok_...`; the generator must not produce valid PANs.
- IP addresses use documentation ranges or synthetic integer representations.
- No network lookup, geocoding request, or third-party enrichment is required.
- Generated files must contain no values imported from the host environment.
- Browser artifacts must omit generator-truth fields and internal unrestricted notes.

## 11. Implementation phases

1. Contracts and smoke generator: schemas, stable IDs, entities, legitimate events, and invariant tests.
2. Campaign generator and labels: planted rings, confounders, delayed outcomes, and leakage tests.
3. Feature and graph pipeline: decision-time SQL, graph snapshots, algorithms, and evidence paths.
4. Models and policy: row baseline, graph model, calibration, score fusion, and metric reports.
5. Demo exporter and web experience: story mode, workbench, comparison panels, and correction replay.
6. Full-scale qualification: performance, determinism, segment metrics, accessibility, and acceptance suite.

Each phase must preserve the contracts in [CONTRACTS.md](CONTRACTS.md). Contract changes require a schema-version change and compatibility note.

