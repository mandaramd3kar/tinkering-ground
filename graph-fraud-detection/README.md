# Graph Fraud Detection Playground

A transaction can look normal in a row and obvious in a network.

This project implements a synthetic, explainable graph-fraud detection system and an interactive investigation application. It is a visual companion to the article "Fraud Rings Are Graphs. AI Defenses Must Reason Over Relationships."

The system:

- Generates a deterministic payment portfolio with delayed labels and planted fraud campaigns.
- Stores the event corpus as partitioned Parquet and processes it with DuckDB.
- Projects typed identity, money-flow, and behavior relationships.
- Uses igraph for high-signal graph structure and community statistics.
- Compares a transaction-only XGBoost model with a graph-enhanced model.
- Applies deterministic rules and a controlled allow, step-up, review, or block policy.
- Exports bounded evidence paths and counterfactual edge corrections.
- Presents the results through a Vite, TypeScript, and Cytoscape.js application.

All entities, events, and outcomes are synthetic.

## Working demo

The checked-in browser data is generated from the deterministic 50,000-transaction smoke run. The canonical profile remains five million transactions.

For seed `20260910`, the smoke run achieved:

- Graph average precision: 2.07 times the row-only baseline.
- Recall lift at 0.5% review capacity: 23.1 percentage points.
- 12 schema-validated investigation cases.

These results test the benchmark design. They are not production performance claims.

## Quick start

Requirements:

- Python 3.11 or newer.
- Node.js 20 or newer.

Create the Python environment from the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Install and start the browser application:

```powershell
Set-Location web
npm install
npm run dev
```

Open the local URL printed by Vite. Story mode explains the row-to-network transition. Investigate mode exposes the case queue, graph layers, time snapshots, evidence paths, model contributors, policy trace, and edge correction.

## Rebuild the deterministic smoke demo

Run from the project root:

```powershell
.\.venv\Scripts\python.exe -m fraud_graph generate `
  --profile profiles\marketplace-5m.yaml `
  --transactions 50000 `
  --output data\generated `
  --overwrite

.\.venv\Scripts\python.exe -m fraud_graph build-graph
.\.venv\Scripts\python.exe -m fraud_graph train
.\.venv\Scripts\python.exe -m fraud_graph export-demo
.\.venv\Scripts\python.exe -m fraud_graph validate --scope all
```

The exporter writes browser artifacts to `web/public/data` by default.

## Run the five-million-transaction profile

Omit the transaction override:

```powershell
.\.venv\Scripts\python.exe -m fraud_graph generate `
  --profile profiles\marketplace-5m.yaml `
  --output data\generated `
  --workers 8 `
  --overwrite
```

Then run `build-graph`, `train`, `export-demo`, and `validate` as shown above. Full generated data, features, and model binaries remain ignored by Git.

## Tests and build

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check pipeline tests

Set-Location web
npm test
npm run build
```

## Project map

```text
pipeline/fraud_graph/        Python CLI, generator, graph features, models, exporter
profiles/                    Canonical synthetic scenario
schemas/                     Browser manifest and investigation-case JSON Schemas
tests/                       Profile and schema tests
web/src/                     TypeScript application, graph renderer, chart, and styles
web/public/data/             Bounded deterministic demo artifacts
data/generated/              Ignored full synthetic event corpus
artifacts/full/              Ignored features, graph output, and models
```

Design documents:

| Document | Purpose |
|---|---|
| [DESIGN.md](DESIGN.md) | Product boundary, architecture, data flow, and control model |
| [DATA_SPEC.md](DATA_SPEC.md) | Population, distributions, campaigns, confounders, and labels |
| [DETECTION_SPEC.md](DETECTION_SPEC.md) | Rules, graph algorithms, model, score fusion, and evaluation |
| [UX_SPEC.md](UX_SPEC.md) | Story mode, investigator workspace, interactions, and accessibility |
| [CONTRACTS.md](CONTRACTS.md) | CLI, Parquet tables, JSON exports, and compatibility rules |
| [TEST_PLAN.md](TEST_PLAN.md) | Data, leakage, graph, model, UI, and performance tests |
| [RESEARCH.md](RESEARCH.md) | External calibration sources and interpretation limits |

## Control boundaries

- Generator truth is physically separated from detector inputs.
- Features use event, ingestion, and discovery time as decision-time boundaries.
- A shared IP cannot independently support a simulated block.
- Model-driven blocks require a 0.98 probability and two independent evidence families.
- The interface can convert model-driven blocks to review.
- Rejecting an inferred edge changes future risk features without deleting source history.
- Feature contributions are labeled associative, not causal.

## Limits

- No real payment, identity, or customer data.
- No online authorization service or production latency claim.
- No sanctions, KYC, AML, or regulatory-reporting workflow.
- No GNN in version 1.
- No claim that one scenario rate or policy threshold fits every portfolio.

