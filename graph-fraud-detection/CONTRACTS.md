# Interfaces and Data Contracts

## 1. Contract policy

All persisted files declare `schema_version`. Version 1 uses semantic strings such as `1.0.0`.

- Patch changes clarify documentation or add optional fields.
- Minor changes add backward-compatible fields or enum values.
- Major changes remove, rename, reinterpret, or change required fields.

Consumers must reject unsupported major versions and ignore unknown fields within a supported major version.

## 2. Command-line interface

The future Python package name is `fraud_graph`.

### 2.1 Generate

```text
python -m fraud_graph generate
  --profile <yaml path>                    required
  [--seed <uint64>]                        default from profile
  [--output <directory>]                   default data/generated
  [--transactions <positive integer>]      override for smoke or scale tests
  [--chunk-size <integer>]                 default 250000
  [--workers <integer>]                    default min(8, logical CPU count)
  [--overwrite]                            replace only the resolved output directory
```

Outputs entity, transaction, event, edge, label, and restricted-truth Parquet datasets plus `dataset-manifest.json`.

Generation fails if the output contains a manifest and `--overwrite` is absent. Overwrite must resolve and verify the target is inside the configured project output directory before removal.

### 2.2 Build graph and features

```text
python -m fraud_graph build-graph
  [--data <directory>]                     default data/generated
  [--output <directory>]                   default artifacts/full/features
  [--as-of <UTC timestamp>]                default all configured snapshots
  [--profile <yaml path>]                  default profile in dataset manifest
```

Outputs daily graph snapshots, transaction feature Parquet files, feature lineage, and graph statistics.

### 2.3 Train and evaluate

```text
python -m fraud_graph train
  [--data <directory>]                     default data/generated
  [--features <directory>]                 default artifacts/full/features
  [--output <directory>]                   default artifacts/full/models
  [--seed <uint64>]                        default dataset seed
```

Outputs both XGBoost models, calibration objects, evaluation tables, feature definitions, and `model-manifest.json`.

### 2.4 Export demo

```text
python -m fraud_graph export-demo
  [--data <directory>]                     default data/generated
  [--features <directory>]                 default artifacts/full/features
  [--models <directory>]                   default artifacts/full/models
  [--output <directory>]                   default artifacts/demo
  [--cases <integer>]                      default 12
  [--max-nodes <integer>]                  default 300, hard maximum 500
  [--max-edges <integer>]                  default 1000, hard maximum 2000
```

Outputs the browser manifest, portfolio summary, model metrics, case index, case JSON, and chart CSV files.

### 2.5 Validate

```text
python -m fraud_graph validate
  [--profile <yaml path>]
  [--data <directory>]
  [--artifacts <directory>]
  [--scope profile|data|model|demo|all]     default all
```

Validation is read-only. It checks schemas, counts, referential integrity, leakage assertions, metrics, checksums, and browser export limits.

### 2.6 Exit codes

| Code | Meaning |
|---:|---|
| 0 | Success |
| 2 | Invalid arguments or profile |
| 3 | Input missing or incompatible schema |
| 4 | Output already exists or unsafe overwrite target |
| 5 | Data invariant failed |
| 6 | Model or leakage acceptance failed |
| 7 | Demo artifact validation failed |
| 10 | Unexpected internal error |

Commands emit human-readable progress to stderr and one final JSON result to stdout.

## 3. Identifier contract

Identifiers contain a type prefix and a deterministic lowercase Crockford Base32 payload:

| Entity | Prefix | Example |
|---|---|---|
| Account | `acct_` | `acct_01j6m8r4...` |
| Token | `tok_` | `tok_01j6m8r4...` |
| Device | `dev_` | `dev_01j6m8r4...` |
| IP | `ip_` | `ip_01j6m8r4...` |
| Address | `addr_` | `addr_01j6m8r4...` |
| Merchant | `mrc_` | `mrc_01j6m8r4...` |
| Terminal | `term_` | `term_01j6m8r4...` |
| Beneficiary | `ben_` | `ben_01j6m8r4...` |
| Transaction | `txn_` | `txn_01j6m8r4...` |
| Event | `evt_` | `evt_01j6m8r4...` |
| Edge | `edge_` | `edge_01j6m8r4...` |
| Case | `case_` | `case_01j6m8r4...` |
| Decision | `dec_` | `dec_01j6m8r4...` |

IDs are opaque. Consumers must not derive dates, sequence numbers, or relationships from them.

## 4. Common physical types

- IDs and enums: UTF-8 string.
- Money: `amount_minor` signed int64 plus uppercase three-character `currency`.
- Rates and confidence: float64 in `[0,1]` unless documented otherwise.
- Count: non-negative int64.
- Time: UTC microsecond timestamp in Parquet; RFC 3339 UTC string in JSON.
- Date partitions: `YYYY-MM-DD` in UTC.
- Boolean: non-null Boolean unless explicitly optional.

Missing values are null. Empty string and sentinel numbers are prohibited.

## 5. Parquet contracts

### 5.1 Entities

Required columns:

| Column | Type | Notes |
|---|---|---|
| `entity_id` | string | Stable prefixed identifier |
| `entity_type` | string | Account, token, device, IP, address, merchant, terminal, beneficiary, email, phone, or document |
| `created_at` | timestamp | Synthetic entity creation time |
| `closed_at` | timestamp nullable | End of entity validity |
| `synthetic_region` | string nullable | Reserved synthetic region code |
| `attributes_json` | string | Type-specific non-sensitive attributes |
| `schema_version` | string | Contract version |

`attributes_json` must follow a type-specific JSON Schema before writing. Generator-truth fields are prohibited in ordinary entity files.

### 5.2 Transactions

Required columns:

| Column | Type |
|---|---|
| `transaction_id` | string |
| `account_id` | string |
| `token_id` | string nullable |
| `device_id` | string nullable |
| `ip_id` | string nullable |
| `merchant_id` | string |
| `terminal_id` | string nullable |
| `billing_address_id` | string nullable |
| `shipping_address_id` | string nullable |
| `event_time` | timestamp |
| `ingested_at` | timestamp |
| `decision_time` | timestamp |
| `amount_minor` | int64 |
| `currency` | string |
| `channel` | string: `cnp` or `cp` |
| `entry_mode` | string |
| `is_recurring` | bool |
| `initial_state` | string: `approved`, `declined`, `blocked`, or `review_hold` |
| `decline_reason` | string nullable |
| `schema_version` | string |

### 5.3 Behavior and money events

Required common columns:

```text
event_id, event_type, actor_entity_id, subject_entity_id,
event_time, ingested_at, discovered_at, amount_minor, currency,
attributes_json, schema_version
```

`amount_minor` and `currency` are nullable for non-monetary events.

### 5.4 Typed edges

Required columns:

```text
edge_id, src_id, dst_id, edge_type, graph_layer, is_directed,
event_time, ingested_at, discovered_at, valid_from, valid_to,
provenance_event_id, provenance_type, confidence,
resolution_method, review_status, reviewer_id, reviewed_at,
schema_version
```

Enums:

- `graph_layer`: `identity`, `money_flow`, `behavior`.
- `review_status`: `unreviewed`, `confirmed`, `rejected`, `superseded`.
- `resolution_method`: `deterministic`, `verified_identifier`, `probabilistic`, `investigator`.

### 5.5 Labels

Required columns:

```text
label_id, transaction_id, label_type, label_value,
event_time, discovered_at, source, confidence, supersedes_label_id,
schema_version
```

Label rows are append-only. `label_type` includes `fraud`, `dispute`, `early_warning`, and `investigator_outcome`.

### 5.6 Restricted truth

Restricted truth uses separate files and includes:

```text
truth_id, transaction_id, is_malicious_truth, campaign_id_truth,
archetype_truth, confounder_truth, actor_id_truth, schema_version
```

Only generator validation and retrospective benchmark reporting may access this dataset. Feature-building SQL must run with a DuckDB view set that does not register restricted-truth files.

### 5.7 Features, scores, and decisions

Features are stored in wide Parquet tables keyed by `transaction_id` and `decision_time`. Every output includes:

```text
feature_set_version, feature_snapshot_at, lineage_manifest_hash
```

Scores contain:

```text
transaction_id, model_id, model_version, feature_set_version,
raw_probability, calibrated_probability, scored_at,
top_contributions_json, schema_version
```

Decisions contain:

```text
decision_id, transaction_id, decision_time, action,
row_probability, graph_probability, matched_rule_ids,
suppressed_rule_ids, reason_codes, evidence_path_ids,
policy_version, model_version, feature_set_version,
decision_manifest_hash, schema_version
```

## 6. Dataset manifest

`dataset-manifest.json` contains:

```json
{
  "schema_version": "1.0.0",
  "dataset_id": "marketplace-5m-seed-20260910",
  "profile_name": "marketplace-5m",
  "profile_sha256": "<hex>",
  "generator_version": "1.0.0",
  "seed": 20260910,
  "activity_start": "2026-01-01T00:00:00Z",
  "activity_end": "2026-06-29T23:59:59Z",
  "observation_end": "2026-10-27T23:59:59Z",
  "row_counts": {},
  "files": [
    {"path": "transactions/event_date=2026-01-01/part-000.parquet", "bytes": 0, "sha256": "<hex>"}
  ]
}
```

The complete manifest also records min/max timestamps and schema version for each dataset family.

## 7. Browser artifact contract

The demo output structure is:

```text
artifacts/demo/
  manifest.json
  portfolio-summary.json
  model-metrics.json
  case-index.json
  cases/<case_id>.json
  charts/*.csv
```

### 7.1 Manifest

The normative schema is [schemas/manifest.schema.json](schemas/manifest.schema.json).

It identifies dataset, model, policy, artifact versions, generation time, summary files, and available cases. All paths are relative to the manifest and may not contain `..`, drive letters, or URL schemes.

### 7.2 Case document

The normative schema is [schemas/case.schema.json](schemas/case.schema.json).

A case contains:

- Metadata and focal transaction.
- Row-only and graph-enhanced scores.
- Final action, rules, suppressions, and reason codes.
- Nodes and edges for the bounded graph.
- Evidence paths referencing included edges.
- Event-time and discovery-time snapshots.
- Top signed feature contributions.
- Optional precomputed edge-correction counterfactual.

Node and edge IDs must be unique inside the document. Every referenced ID must exist in the same document.

### 7.3 Portfolio summary and metrics

`portfolio-summary.json` contains configured and observed counts, rates, segment breakdowns, review-capacity values, and cost assumptions.

`model-metrics.json` contains one record per model, split, label view, segment, and metric. Curves use arrays of finite numeric points. All rates include numerator and denominator counts.

`case-index.json` contains a subset of case metadata sufficient to render the queue. It must not repeat graph nodes or edges.

## 8. Decision manifest

To reproduce a decision, persist:

```text
transaction_id
decision_time
dataset_manifest_hash
feature_lineage_manifest_hash
graph_snapshot_id
row_model_hash
graph_model_hash
calibrator_hash
policy_version
rule_set_hash
correction_snapshot_id
```

The SHA-256 hash of the canonical serialized record becomes `decision_manifest_hash`. Replay is successful only when probabilities agree within `1e-9` and the action, rules, suppressions, reason codes, and evidence paths agree exactly.

## 9. Configuration precedence

For every CLI value:

1. Explicit command argument.
2. Profile value.
3. Documented built-in default.

Environment variables may select input and output roots in a future implementation, but they may not change scenario rates, model parameters, or policy thresholds silently. Effective configuration is written to every manifest.

## 10. Error and logging contract

- Logs contain ISO UTC time, level, command, stage, and message.
- Progress logs go to stderr.
- Final stdout is one JSON object with `status`, `command`, `duration_seconds`, `outputs`, and `warnings`.
- Exceptions must not expose host environment variables or absolute user paths in browser artifacts.
- A warning cannot replace a failed invariant. Schema, leakage, checksum, and unsafe-overwrite failures are errors.

