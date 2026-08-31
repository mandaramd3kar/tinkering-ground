# Test and Acceptance Plan

## 1. Test strategy

Testing must prove four properties:

1. The synthetic portfolio matches its declared contract.
2. The detector sees only information available at decision time.
3. Graph context adds measurable signal without hiding errors on legitimate shared structures.
4. The browser presents the same facts, paths, scores, and decisions that the offline pipeline exported.

Tests use two fixed profiles:

- `smoke-50k`: 50,000 attempts with the same schemas and scaled campaign minimums.
- `marketplace-5m`: the canonical acceptance profile with seed `20260910`.

The smoke profile runs on every change. The full profile runs before release and when generator, feature, graph, model, policy, or export logic changes.

## 2. Generator tests

### 2.1 Determinism

- Run the smoke profile twice with the same seed and different chunk sizes. Logical rows, IDs, sorted checksums, and manifests excluding runtime metadata must match.
- Run with one and four workers. Logical output must match.
- Change the seed. At least 99% of generated IDs and stochastic values must differ while configured totals remain fixed.

### 2.2 Exact counts

For the canonical profile, assert:

- 5,000,000 authorization attempts.
- 4,250,000 CNP and 750,000 CP attempts.
- 4,475,000 approved, 490,000 declined, 25,000 blocked, and 10,000 review-held attempts.
- 30,000 truth-level malicious attempts.
- 6,000 eventually confirmed-fraud labels.
- 17,500 disputes: 5,000 fraud-coded and 12,500 non-fraud.
- Entity counts match [DATA_SPEC.md](DATA_SPEC.md).
- Fraud archetype attempt counts match the canonical allocation exactly.

### 2.3 Distribution tolerance

- Merchant segment counts: exact.
- Transaction-share targets: within 0.5 percentage points by segment.
- Daily volume profile: within 2% of configured total for ordinary days after normalization.
- Final 21-day uplift: 18% to 22% versus comparable earlier weekdays.
- Amount medians: within 10% of configured segment median.
- Account-activity concentration and merchant concentration: within configured profile bounds.
- Label-delay medians: within two days of target.

Use distribution tests and quantile checks. Do not rely only on means.

### 2.4 Referential and temporal integrity

- Every foreign ID exists and has the expected entity type.
- `event_time <= ingested_at <= discovered_at` where discovery applies.
- `valid_from < valid_to` when `valid_to` is present.
- Every source edge references an existing provenance event.
- Closed entities receive no new deterministic ownership event after closure.
- Card-present transactions have a valid terminal belonging to the merchant.
- Money fields use integer minor units and known configured currency codes.

### 2.5 Safety

- No emitted token passes the Luhn check as a valid PAN-like number.
- No emitted IP address is publicly routable.
- No string matches values sampled from host usernames, environment variables, or working-directory names.
- Restricted-truth fields appear only in `restricted_truth` files and retrospective benchmark output.

## 3. Campaign and confounder tests

### 3.1 Fraud topology

For each planted campaign, assert its declared topology:

- Card testing has required token fan-out, compact time window, failure ratio, and success pattern.
- Account takeover has prior normal history, a new access or recovery sequence, and a post-change action.
- Mule convergence creates the configured many-to-few beneficiary pattern.
- Synthetic identity creates weak attribute overlap before bust-out behavior.
- Refund collusion links purchase and refund destinations without fabricating a direct identity edge.
- Promotion abuse reuses configured entities inside an incentive window.
- Friendly fraud can remain graph-sparse.

At least 60 campaigns exist, every archetype has at least five, and configured cross-merchant, multi-layer, and multi-window proportions hold.

### 3.2 Legitimate confounders

Assert every minimum instance count in [DATA_SPEC.md](DATA_SPEC.md). Each confounder must create the suspicious-looking feature it is meant to challenge and retain a legitimate truth outcome.

Examples:

- Corporate NAT creates high account-per-IP fan-out.
- Household sharing creates high-confidence device or address overlap.
- Subscription retry traffic creates rapid failures but matches a known merchant retry pattern.
- Batch payout creates beneficiary convergence but has verified merchant-beneficiary context.
- Address reassignment produces old adverse history outside the current validity period.

## 4. Leakage tests

Leakage failures stop the pipeline.

### 4.1 Feature mutation test

Select transactions across all splits. Modify source events, labels, and corrections after each transaction's decision time. Rebuild features. The original feature vectors must not change.

### 4.2 Discovery-time test

Create the same event with two discovery times. It must affect only decisions at or after its declared discovery.

### 4.3 Snapshot test

For every graph feature, verify that the joined snapshot is the latest snapshot at or before decision time. Future snapshot IDs are prohibited.

### 4.4 Restricted-truth access test

Run feature SQL in a DuckDB connection that does not register restricted-truth files. Static scan SQL and Python code for prohibited truth column names. Any access is a failure.

### 4.5 Split test

Assert account and entity histories can cross time splits, but transactions cannot move between splits. Model fitting and early stopping must not read test labels.

## 5. Graph tests

### 5.1 Unit graphs

Use hand-built graphs with known results for:

- Directed and undirected edge handling.
- Connected components under the 0.80 confidence threshold.
- Decay and edge expiry.
- Weighted PageRank ordering.
- Leiden community determinism.
- Component growth between snapshots.
- Rejected-edge exclusion after effective time.
- Shortest evidence path under confidence and ambiguity cost.

### 5.2 Full graph invariants

- Vertex IDs are unique and deterministically ordered.
- No transaction event is materialized as a permanent vertex in the full entity graph.
- Strict identity components exclude low-confidence edges.
- A shared IP alone never produces an eligible block evidence path.
- Daily graph totals reconcile to source-edge counts after validity filters.
- Approximate betweenness runs only on eligible bounded components.

### 5.3 Planted recovery

For every mature campaign, record whether it is surfaced by a rule, top 0.5% model review ranking, or community alert. At least 80% of campaigns with five or more confirmed events must be discovered.

## 6. Rule and policy tests

- One positive, boundary, negative, and suppression case for every rule.
- Exact threshold inclusivity, window boundaries, amount conversion, and unique-entity counting.
- Rule source facts are available at decision time.
- Suppression is recorded and visible; it does not delete the original rule match.
- A model score alone cannot block below 0.98.
- A model-driven block requires two independent evidence families.
- A shared-IP-only case cannot block.
- The review-only safety switch converts model-driven blocks to review without changing score or evidence.
- Policy order is stable and recorded by version.

## 7. Model tests

### 7.1 Training integrity

- Row and graph models use identical transaction IDs, labels, sample weights, and splits.
- The row model has no graph or neighbor feature.
- Sampled training positives are 20% within rounding tolerance; validation and test retain natural rates.
- Calibration is fit on validation only.
- All XGBoost seeds and thread-sensitive deterministic options are recorded.

### 7.2 Metric acceptance

On `marketplace-5m` seed `20260910`:

- Graph-model PR AUC is at least 1.25 times baseline PR AUC.
- Graph-model recall at 0.5% review capacity exceeds baseline by at least 15 percentage points.
- Mature campaign discovery meets 80%.
- Graph-driven evidence path availability is at least 95% for reviews and 100% for blocks.
- Brier score and expected calibration error are reported for both models.
- Metrics include numerator and denominator and are finite.

If targets fail, do not tune the hidden truth or test split directly. Diagnose generator separability, feature bugs, leakage, or model configuration and document any profile-level change.

### 7.3 Segment safety

Report false-positive rate, precision, and recall for every merchant segment, channel, synthetic region, account-age band, and confounder. Fail acceptance when:

- A confounder has more than three times the portfolio false-positive rate without an explicit documented reason.
- A segment with at least 1,000 test transactions has zero recall and at least five confirmed positives.
- Any segment report silently drops null or unknown values.

### 7.4 Explanation consistency

- XGBoost signed contributions plus bias reconstruct raw margin within `1e-6`.
- Displayed top features use the correct transaction and model version.
- Feature contributions are labeled associative, not causal.
- Reason codes map to feature values, rules, or evidence paths present in the case.

## 8. Replay and correction tests

- Replaying a stored decision reproduces probabilities within `1e-9` and all discrete outputs exactly.
- Rejecting the designated inferred edge changes only graph-dependent features.
- The correction is effective only at or after `reviewed_at`.
- Original source events, decisions, and paths remain available for audit.
- Reinstate returns to the expected precomputed state.
- If the rejected edge was the only defensible path, the counterfactual reports no path and cannot remain a model-driven block.

## 9. Browser contract tests

- Validate every artifact against its JSON Schema.
- Reject path traversal and absolute artifact paths.
- Check unique node and edge IDs and all internal references.
- Check maximum 300 nodes and 1,000 edges for canonical exports.
- Check that generator-truth fields do not appear in case graph data except the explicitly marked retrospective evaluation label.
- Check that queue metadata matches its case document.
- Check that chart CSV totals match JSON metrics.

## 10. User-interface tests

### Unit and interaction

- Layer, confidence, hop, and time filters.
- Stable layout when labels or highlights change.
- URL state serialization and restoration.
- Policy trace and reason-code rendering.
- Text graph representation.
- Before-and-after correction comparison.
- Reduced-motion behavior.

### End-to-end

1. Complete all five story acts with mouse and keyboard.
2. Open a case from the queue, select an edge, inspect lineage, and highlight its evidence path.
3. Replay a campaign and verify future events and undiscovered labels remain hidden.
4. Reject the weak edge and verify the documented score, path, and action change.
5. Switch between mature and operational label views and verify metrics update.
6. Open a shareable URL in a fresh browser and reproduce case state.

### Accessibility

- Automated axe checks with no serious or critical violations.
- Keyboard access to all controls and graph entities.
- Visible focus and logical tab order.
- Screen-reader labels for nodes, edges, scores, and charts.
- Contrast checks for text and non-text graph objects.
- A complete text alternative for each evidence path.

Test current stable Chromium, Firefox, and WebKit engines at desktop and 390-pixel mobile widths.

## 11. Performance tests

Reference computer: 8 logical or physical cores available to the process, 16 GB RAM, local SSD.

| Workload | Target |
|---|---:|
| Smoke generate through export | Less than 90 seconds |
| Full generate through export | Less than 15 minutes |
| Full pipeline peak resident memory | Less than 8 GB |
| Demo initial shell load on local server | Less than 1.5 seconds |
| Individual case load | Less than 3 seconds |
| Time-slider state update | Less than 100 ms after data is loaded |
| Graph interaction at 300 nodes and 1,000 edges | No task longer than 200 ms during ordinary pan, select, and filter actions |

Record CPU model, available memory, package versions, wall time, and peak memory. Performance failure does not permit reducing the canonical data scale.

## 12. Release acceptance

A release candidate passes only when:

- All smoke tests pass in clean setup.
- Full seeded data invariants and performance targets pass.
- Leakage suite passes with no exceptions.
- Model and campaign targets pass.
- All 12 exported cases validate and agree with offline decisions.
- Browser end-to-end and accessibility tests pass.
- Decision replay is exact.
- Research assumptions and profile hashes are current.
- Generated full data, model binaries, local databases, and dependency directories are absent from Git changes.

