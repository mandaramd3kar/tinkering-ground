# Synthetic Data Specification

## 1. Scenario

The canonical profile represents a medium-sized online marketplace and payment platform. It accepts card-present and card-not-present payments, manages merchant settlements, and observes customer accounts, devices, login behavior, refunds, disputes, and payouts.

The data is designed for demonstration and controlled evaluation. It must look operationally plausible, but its percentages are scenario parameters rather than universal industry claims.

The machine-readable source of truth is [profiles/marketplace-5m.yaml](profiles/marketplace-5m.yaml).

## 2. Time range and scale

Use UTC for all persisted timestamps.

| Measure | Canonical value |
|---|---:|
| Transaction activity | 180 days |
| Label observation after last transaction | 120 days |
| Authorization attempts | 5,000,000 |
| Customer accounts | 800,000 |
| Cards or payment tokens | 1,000,000 |
| Customer devices | 350,000 |
| IP addresses | 180,000 |
| Addresses | 650,000 |
| Merchants | 600 |
| Merchant terminals | 900 |
| Payout beneficiaries | 40,000 |

Channel mix:

- Card-not-present: 4,250,000 attempts, or 85%.
- Card-present: 750,000 attempts, or 15%.

Initial authorization state:

| State | Count | Rate |
|---|---:|---:|
| Approved | 4,475,000 | 89.5% |
| Issuer or technical decline | 490,000 | 9.8% |
| Fraud or policy block | 25,000 | 0.5% |
| Review hold | 10,000 | 0.2% |

These are exact canonical targets. Chunked generation may use largest-remainder allocation so the final total and each target remain exact.

## 3. Population model

### 3.1 Customer accounts

Account age follows a mixture distribution:

- 15% created during the 180-day transaction window.
- 35% between 181 and 730 days old at window start.
- 50% more than 730 days old at window start.

Account activity follows a heavy-tailed negative-binomial distribution. Most accounts make few attempts; a small set of frequent buyers creates a substantial share of volume. The generator must cap one legitimate account at 2,000 attempts per day and mark load-test-like outliers as synthetic operations traffic rather than customers.

Customer segment defaults:

- Consumer retail: 72%.
- Small business buyer: 12%.
- Subscription customer: 10%.
- Marketplace power buyer: 6%.

### 3.2 Payment instruments

- 78% of accounts have one active token.
- 18% have two active tokens.
- 4% have three to six active tokens.
- A token may be shared by members of a planted household, but unrelated legitimate sharing must be rare.
- Expiration, replacement, and wallet tokenization produce temporal instrument relationships without exposing real PAN-like values.

### 3.3 Devices and IP addresses

- Devices are assigned with a household and account-aware model.
- A personal device normally serves one to three accounts.
- Shared household tablets serve two to six related accounts.
- Corporate, university, hotel, carrier NAT, and public Wi-Fi IP addresses can serve hundreds or thousands of accounts.
- IP reuse alone is weak evidence. Device reuse, token reuse, recovery behavior, or money movement must provide independent context.

Use documentation IP ranges only:

- IPv4: `192.0.2.0/24`, `198.51.100.0/24`, and `203.0.113.0/24`, extended through a synthetic logical suffix rather than emitted as routable addresses.
- IPv6: `2001:db8::/32`.

### 3.4 Merchants and terminals

Assign 600 merchants across these segments:

| Segment | Merchant share | Transaction share | Amount model |
|---|---:|---:|---|
| General retail | 25% | 26% | Log-normal, median USD 62 |
| Digital goods | 15% | 18% | Log-normal, median USD 24 |
| Subscription | 12% | 16% | Tiered recurring amounts |
| Travel | 8% | 10% | Log-normal, median USD 310 |
| Food and delivery | 15% | 12% | Log-normal, median USD 31 |
| Marketplace seller | 15% | 12% | Mixed catalog distribution |
| Luxury and electronics | 5% | 4% | Log-normal, median USD 640 |
| Services and other | 5% | 2% | Broad mixture |

Within each segment, merchant volume follows a Zipf-like distribution. No single merchant may exceed 8% of portfolio attempts. Merchant risk tiers affect decline, dispute, and campaign exposure rates, but risk tier is not a model feature.

Terminals belong only to card-present merchants. Merchant IDs and terminal IDs remain separate.

### 3.5 Time and geography

Transaction timestamps combine:

- Customer-local daily cycles.
- Weekday and weekend patterns.
- Pay-day and month-end effects.
- Merchant-specific campaigns and subscriptions.
- A 20% portfolio-volume increase during the final 21 days.
- Short fraud bursts lasting minutes to days.

Use six synthetic regions and twelve synthetic countries. Country codes must use reserved values `XA` through `XZ`, not real-country risk claims. Distance and time-zone behavior can be modeled, but no real demographic attribute may affect fraud truth.

## 4. Outcome and label model

### 4.1 Hidden truth versus observable labels

The generator produces three separate concepts:

- `campaign_truth`: the planted mechanism and malicious actor membership. Restricted to generator validation.
- `operational_outcome`: approval, decline, block, review, refund, dispute, or recovery outcome.
- `fraud_label`: a label available to training only after `discovered_at`.

The detector must never read `campaign_truth`, `is_malicious_truth`, or `campaign_id_truth`.

### 4.2 Canonical rates

| Measure | Count | Rate of all attempts |
|---|---:|---:|
| Malicious attempts in generator truth | 30,000 | 0.60% |
| Eventually confirmed fraud | 6,000 | 0.12% |
| Total disputes | 17,500 | 0.35% |
| Fraud-coded disputes | 5,000 | 0.10% |
| Non-fraud disputes | 12,500 | 0.25% |

The 6,000 confirmed-fraud labels consist of 5,000 fraud-coded disputes and 1,000 confirmed blocks, reports, or investigator findings. The remaining malicious attempts include prevented, failed, unresolved, and unlabeled attacks. This creates realistic positive-unlabeled behavior.

### 4.3 Label delays

Delay distributions are measured from transaction time:

- Fraud block confirmation: 0 to 14 days, median 2 days.
- Early fraud warning or partner report: 2 to 45 days, median 12 days.
- Fraud dispute: 7 to 120 days, median 42 days.
- Non-fraud dispute: 7 to 120 days, median 35 days.
- Investigator confirmation: 1 to 30 days after case creation.

Transaction activity ends on day 180. Outcome observation continues through day 300. Model features use only information available at decision time. Final evaluation may use labels that mature by day 300.

## 5. Fraud campaigns

The archetype allocation applies to the 30,000 planted malicious attempts:

| Archetype | Share | Attempts | Required topology and behavior |
|---|---:|---:|---|
| Card testing and enumeration | 24% | 7,200 | Many tokens, few devices or IPs, low amounts, rapid failures, later successful charges |
| Account takeover | 20% | 6,000 | Established account, new device, recovery or credential change, unusual geography, rapid spend or payout |
| Mule and payout convergence | 18% | 5,400 | Several accounts or merchants route value to a small beneficiary set |
| Synthetic identity and bust-out | 14% | 4,200 | Weakly overlapping identities build normal history, then increase spend and default or dispute |
| Merchant or refund collusion | 10% | 3,000 | Coordinated purchases, partial refunds, shared destinations, circular or concentrated settlement patterns |
| Promotion and trial abuse | 9% | 2,700 | Many accounts reuse devices, tokens, addresses, or contact points for incentives |
| Friendly fraud | 5% | 1,500 | Legitimate-looking purchase later disputed, normally without a dense criminal ring |

### 5.1 Campaign construction rules

- Create at least 60 distinct campaigns and at least five instances of every archetype.
- Campaign sizes must follow a heavy tail from 5 to 1,500 attempts.
- No truth campaign may depend on one signal alone.
- At least 30% of campaigns must cross merchant boundaries.
- At least 20% must remain disconnected in the strict identity graph but connect through money flow or behavior.
- At least 20% must evolve across three or more time windows so the time slider reveals component growth.
- Selected merchants must experience short monthly fraud-plus-dispute spikes between 1.5% and 2.2%, while the portfolio remains near its configured baseline.

## 6. Legitimate confounders

Generate explicit benign structures that challenge graph assumptions:

| Confounder | Minimum instances | Why it resembles fraud |
|---|---:|---|
| Household device and address sharing | 20,000 households | Several accounts share strong identity attributes |
| Corporate NAT and office purchases | 200 networks | Many accounts use one IP in tight windows |
| University or residence network | 50 networks | High account fan-out and common addresses |
| Hotel, airport, and public Wi-Fi | 100 networks | Short-lived geographic and IP convergence |
| Family card sharing | 8,000 groups | One token supports several related accounts |
| Marketplace batch payout | 120 merchants | Many transactions converge on one beneficiary |
| Subscription retries and dunning | 60 merchants | Repeated low-success attempts resemble card testing |
| Flash sale or product launch | 40 events | Burst velocity and shared item behavior |
| Customer support center | 20 centers | Device or IP reuse during assisted recovery |
| Address reassignment | 5,000 addresses | Historical risk persists after a legitimate occupant change |

Confounder membership is generator truth and must not be a model feature. Evaluation reports false-positive rates for every confounder type.

## 7. Entity resolution and edges

### 7.1 Stable entities

Use separate entity tables for account, payment token, device, IP, address, merchant, terminal, beneficiary, email, phone, and identity document. Do not place names or addresses directly into graph IDs.

### 7.2 Edge contract

Every edge contains:

```text
edge_id, src_id, dst_id, edge_type, graph_layer,
event_time, ingested_at, discovered_at, valid_from, valid_to,
provenance_event_id, provenance_type, confidence,
resolution_method, review_status, reviewer_id, reviewed_at,
schema_version
```

Edges are directed where direction has meaning. Symmetric relationships use a canonical lexicographic endpoint order and `is_directed=false`.

### 7.3 Confidence classes

- `1.00`: deterministic platform fact, such as an account presenting a token.
- `0.95`: verified exact identifier with unambiguous ownership.
- `0.80-0.94`: strong probabilistic resolution supported by multiple independent attributes.
- `0.50-0.79`: investigative association only.
- Below `0.50`: do not persist as an entity-resolution edge; retain supporting observations instead.

Only edges at or above 0.80 enter the strict identity projection. Lower-confidence edges can appear in the exploratory graph with a visible confidence treatment.

## 8. Physical storage

Canonical tables and partitions:

```text
data/generated/
  entities/entity_type=<type>/part-*.parquet
  transactions/event_date=YYYY-MM-DD/part-*.parquet
  behavior_events/event_date=YYYY-MM-DD/event_type=<type>/part-*.parquet
  money_events/event_date=YYYY-MM-DD/event_type=<type>/part-*.parquet
  edges/event_date=YYYY-MM-DD/graph_layer=<layer>/part-*.parquet
  labels/discovered_date=YYYY-MM-DD/part-*.parquet
  restricted_truth/campaign_type=<type>/part-*.parquet
```

- Use Zstandard compression.
- Use row groups between 64 and 128 MB.
- Dictionary-encode low-cardinality strings.
- Store money as signed 64-bit integer minor units plus ISO 4217 currency code.
- Store all timestamps as Parquet `TIMESTAMP_MICROS` in UTC.
- Sort transaction parts by `event_time, transaction_id`.

## 9. Reproducibility

- A profile version and seed must reproduce the same logical rows and IDs, independent of chunk size or worker count.
- Derive independent random streams from `(root_seed, subsystem_name, stable_partition_id)`.
- Generate IDs from namespace, seed, and logical ordinal. Do not use random UUID generation.
- Write a dataset manifest containing profile hash, code version, seed, row counts, min/max timestamps, and SHA-256 checksums.
- Any generator change that changes logical output requires a generator-version increment.

## 10. Training and demonstration sampling

Evaluation always uses the natural holdout distribution.

Training may retain all positives and sample negatives until positives are 20% of the training matrix. Each row then receives an inverse-probability sample weight so model calibration can be restored to the natural prior. Calibration is fit on the untouched validation period.

Browser cases are selected after evaluation and must include:

- Three clear graph true positives from different archetypes.
- Two transaction-only misses recovered by graph features.
- Two graph false positives caused by legitimate confounders.
- One row-only true positive with little graph value.
- One delayed-label case.
- One weak entity-resolution case.
- One analyst-correction case.
- One unresolved or ambiguous case.

