# Detection Specification

## 1. Detection objective

Score each authorization attempt at its decision time and select one simulated action:

- `allow`
- `step_up`
- `review`
- `block`

The system must separate four outputs:

1. Deterministic rule matches.
2. Row-only model probability.
3. Graph-enhanced model probability.
4. Final policy action.

No score is itself a verdict. Every review or block must include evidence quality and reason codes.

## 2. Temporal datasets

Split by transaction event time:

- Train: days 1-120.
- Validation and probability calibration: days 121-150.
- Test: days 151-180.
- Label observation: through day 300.

For each split, include only labels that satisfy the declared evaluation maturity policy. Report two test views:

- Mature retrospective: all test labels discovered by day 300.
- Operational as-of: labels that would have been available 30 days after each transaction.

All model selection uses validation data only. Test data may be scored once for the final report.

## 3. Feature availability contract

Every feature definition must declare:

```text
feature_name
feature_version
source_tables
event_time_column
discovery_time_column
lookback_window
refresh_cadence
null_semantics
lineage_query_hash
```

At transaction decision time `t`, a feature may use only source rows whose event, ingestion, and discovery constraints are valid at `t`. Labels, dispute outcomes, generator truth, future graph snapshots, future corrections, and final campaign membership are prohibited.

## 4. Row-only baseline

The baseline includes no shared-entity or neighbor information. Its features are:

- Amount, currency, merchant segment, channel, entry mode, and recurring-payment flag.
- Account age and token age.
- Billing-shipping match category.
- IP-token country match and synthetic distance band.
- Transaction velocity for the focal account and token over 10 minutes, 1 hour, 24 hours, 7 days, and 30 days.
- Prior approvals, declines, refunds, and known disputes available for the focal account, token, and merchant.
- Device-new-to-account and token-new-to-account booleans, without counts across other accounts.
- Hour of day, day of week, and deviation from the account's prior amount and time distributions.
- Recent recovery, password reset, or payout-change flags for the focal account.

This establishes the value of graph context without comparing against a deliberately weak transaction model.

## 5. Graph construction

### 5.1 Logical layers

- Identity: account-device, account-token, account-address, account-email, account-phone, and possible-same-entity edges.
- Money flow: account-merchant, account-beneficiary, merchant-beneficiary, refund-destination, and payout relationships.
- Behavior: account-IP, account-login-location, recovery contact, device enrollment, credential change, checkout retry, and dispute behavior.

Create snapshots at the end of each UTC day. Streaming velocity features use event tables directly and therefore remain current inside the day.

### 5.2 Edge weighting

For edge `e` at decision time `t`:

```text
weight(e,t) = type_weight(e) * confidence(e) * 2^(-age_days(e,t) / half_life_days(e))
```

Default half-lives:

| Edge type | Half-life |
|---|---:|
| Same IP observation | 1 day |
| Device use | 30 days |
| Recovery contact | 7 days |
| Address association | 180 days |
| Token use | 90 days |
| Transfer or payout | 30 days |
| Refund destination | 60 days |
| Confirmed dispute relationship | 180 days |

Deterministic ownership edges do not decay while valid. Expired or reviewer-rejected edges have zero risk-feature weight after their effective end time.

### 5.3 Graph algorithms

Use python-igraph with deterministic vertex ordering:

- Connected components on strict identity edges with confidence at least 0.80.
- Weighted PageRank on the directed money-flow graph.
- Weighted in-degree, out-degree, and unique counterpart counts.
- Leiden communities on daily identity and money-flow projections, with a fixed seed and resolution parameter 1.0.
- Articulation points and bridge edges on bounded suspect components.
- Shortest weighted paths to known-risk entities, using only labels discovered before the decision.
- Component and community growth between daily snapshots.

Do not compute exact all-pairs betweenness on the full graph. Approximate broker behavior with sampled betweenness on candidate components containing at most 50,000 vertices.

## 6. Graph features

Use windows of 10 minutes, 1 hour, 24 hours, 7 days, 30 days, and 90 days where the relationship supports that horizon.

### Identity features

- Accounts per device, token, address, phone, and email.
- Devices, tokens, and addresses per account.
- New shared-entity count and component size.
- Strict and exploratory component sizes.
- Maximum, mean, and minimum edge confidence on the shortest suspicious path.
- Count of independent identity evidence families.
- Ratio of reviewed or rejected edges in the local neighborhood.

### Money-flow features

- Unique accounts and merchants per beneficiary.
- Value and count converging on each beneficiary.
- Refund destination fan-in and fan-out.
- Reciprocal and circular-flow indicators over two to four hops.
- Beneficiary PageRank percentile and community risk rate.
- Time from approval to transfer, refund, or payout change.
- Concentration using normalized Herfindahl-Hirschman index.

### Behavior features

- Accounts and tokens observed per device or IP in each window.
- Device, IP, and token churn.
- Failure-to-success sequence counts.
- Credential-change-to-payment and recovery-to-payout intervals.
- Concurrent geographic-use count.
- Component growth rate and new-edge burst rate.
- Neighbor dispute and confirmed-fraud rates using only mature, previously discovered labels.

### Negative and contextual evidence

- Stable historical use of the same device by one household.
- Verified household or corporate-network context.
- Long account tenure with consistent merchant and amount behavior.
- Absence of money-flow convergence after identity overlap.
- Successful step-up authentication.
- Previously rejected entity-resolution edge.

Negative evidence is exposed as explicit features and reason codes. It may reduce risk but cannot erase source events.

## 7. Deterministic rules

Rules produce `rule_id`, severity, matched facts, expiry, and recommended action.

| Rule | Default condition | Action |
|---|---|---|
| `R_CARD_TEST_10M` | At least 20 distinct tokens from one device or IP in 10 minutes, at least 70% failures, and at least three low-amount successes | Review or block under configured policy |
| `R_BENEFICIARY_CONVERGENCE_24H` | At least eight recently created accounts send value to one beneficiary within 24 hours and total exceeds USD 5,000 equivalent | Review |
| `R_ATO_RECOVERY_SPEND_1H` | Recovery or credential change followed by new device and spend above five times the account's prior median within one hour | Step-up and review |
| `R_REFUND_DESTINATION_7D` | At least six unrelated accounts or merchants refund to one new destination in seven days | Review |
| `R_PROMO_REUSE_24H` | At least ten new accounts share a device, token, or address and redeem the same incentive within 24 hours | Review |
| `R_IMPOSSIBLE_SEQUENCE` | Mutually exclusive verified locations or terminal states occur inside the minimum feasible interval | Block only when source confidence is 1.00 |

Corporate NAT, known subscription retry traffic, verified households, and approved batch-payout structures suppress the corresponding single-signal rule. Suppression must appear in the decision trace.

## 8. Supervised models

Train two `binary:logistic` XGBoost models with identical labels and split boundaries.

Default parameters:

```yaml
n_estimators: 600
max_depth: 6
learning_rate: 0.05
min_child_weight: 10
subsample: 0.8
colsample_bytree: 0.8
reg_lambda: 2.0
reg_alpha: 0.1
eval_metric: aucpr
tree_method: hist
random_state: 20260910
early_stopping_rounds: 40
```

- Retain all training positives.
- Sample training negatives until positives are 20% of the sampled matrix.
- Restore the natural prior through inverse-probability row weights.
- Fit isotonic calibration on the untouched validation period.
- Store raw probability, calibrated probability, model version, feature-set version, and top signed contribution values.

Use XGBoost contribution output for case-level feature explanations. Do not describe contributions as causal explanations.

## 9. Policy simulator

Apply policy in this order:

1. Verified mandatory control or `R_IMPOSSIBLE_SEQUENCE`: `block`.
2. Successful strong step-up with no verified hard control: retain score but apply configured negative evidence.
3. Any critical graph rule: at least `review`.
4. Graph probability at least 0.98, two independent evidence families, and no active suppression: `block` when the profile enables model blocking; otherwise `review`.
5. Probability at least 0.65 or a high-severity rule: `review`.
6. Probability from 0.35 to less than 0.65: `step_up`.
7. Otherwise: `allow`.

The default demo profile enables model blocking only to illustrate the control. The UI must identify it as a simulated policy and provide a switch that converts all model-driven blocks to review.

Review-capacity evaluation ignores these fixed thresholds and ranks by calibrated probability to measure recall and precision at 0.1%, 0.25%, 0.5%, 1%, and 2% review rates.

## 10. Evidence paths

For every review or block, find up to three paths from the focal account, token, device, merchant, or beneficiary to a previously known-risk entity or concentrated suspicious structure.

Path cost is:

```text
cost(e,t) = -log(max(weight(e,t), 0.000001)) + ambiguity_penalty(e)
```

Constraints:

- Maximum four edges.
- At least one path must use two evidence families for model-driven block eligibility.
- A path cannot use a label discovered after the decision.
- Shared IP alone cannot terminate in a block explanation.
- Every edge exposes type, direction, observed time, source event, confidence, decay state, and review state.
- If no defensible path exists, the reason must say `insufficient_graph_evidence`; the model score may still route to review but not model-driven block.

Reason-code families:

- `DEVICE_SHARING`
- `IDENTITY_OVERLAP`
- `IP_VELOCITY`
- `TOKEN_REUSE`
- `BENEFICIARY_CONVERGENCE`
- `MONEY_FLOW_CYCLE`
- `RECOVERY_BEHAVIOR`
- `COMPONENT_GROWTH`
- `NEIGHBOR_OUTCOME`
- `LEGITIMATE_SHARED_CONTEXT`
- `EDGE_CONFIDENCE_LIMIT`

## 11. Corrections and counterfactual replay

The demo supports one reversible simulation action: reject or reinstate an inferred edge.

On rejection:

1. Append a reviewer assessment with effective time.
2. Rebuild local graph features without the edge.
3. Recompute paths and graph-model probability.
4. Re-run the same policy version.
5. Display old and new features, scores, paths, and action.

The original event and decision remain immutable. The browser performs the provided counterfactual from precomputed export data; it does not run XGBoost directly.

## 12. Evaluation

Primary metrics:

- Area under the precision-recall curve.
- Precision and recall at fixed review capacity.
- Recall by fraud archetype and campaign.
- False-positive rate by legitimate confounder, merchant segment, channel, and synthetic region.
- Expected prevented loss, review cost, step-up cost, and false-decline cost.
- Brier score and expected calibration error.
- Evidence-path availability and independent-evidence-family count.

Secondary metrics:

- ROC AUC, reported only with precision-recall metrics.
- Component-level campaign discovery.
- Time from first malicious event to first review.
- Rule and model overlap.
- Decision reproduction rate.

Acceptance targets on the canonical seeded profile:

- Graph-enhanced PR AUC at least 1.25 times the row-only baseline.
- Graph-enhanced recall at 0.5% review capacity at least 15 percentage points above baseline.
- At least 80% of mature campaigns with five or more confirmed events discovered by rule, review, or block.
- A defensible evidence path for at least 95% of graph-driven reviews and 100% of graph-driven blocks.
- Exact reproduction of scores and actions from a stored decision manifest.

Targets measure whether the synthetic benchmark expresses the intended graph problem. They are not production performance claims.

