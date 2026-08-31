# User Experience Specification

## 1. Experience goal

The application must make one relationship clear:

```text
ordinary transaction row
  -> connected context
  -> typed evidence
  -> controlled decision
```

It must feel like an investigation tool, not a generic network visualization. Every node, edge, color, label, and transition must help the user answer:

- What changed when graph context became available?
- Which relationship affected the decision?
- How reliable and recent is that relationship?
- What legitimate explanation could fit the same structure?
- What changes if an edge is wrong?

## 2. Information architecture

The browser application has two top-level modes.

### 2.1 Story mode

Story mode is the default route and article companion. It uses one curated case and five acts:

1. `The row`: Show amount, merchant, channel, time, account age, and row-only probability. The transaction appears ordinary.
2. `The first connection`: Reveal a shared device or identity edge and explain that sharing is not proof.
3. `The flow`: Reveal accounts, merchants, and a beneficiary that create a repeated money-flow pattern.
4. `The decision`: Compare row-only and graph-enhanced probabilities, rules, evidence path, and simulated action.
5. `The challenge`: Reject a weak edge or enable legitimate context and show the counterfactual score and path.

The reader advances with `Next` and `Back`. Scrolling may change explanatory copy, but it must not be the only way to operate the story.

### 2.2 Investigator workspace

The workspace contains:

- Portfolio header and metric strip.
- Case queue and filters.
- Graph canvas.
- Layer and time controls.
- Transaction and entity detail drawer.
- Evidence-path panel.
- Score comparison and policy trace.
- Event timeline.
- Edge lineage and correction panel.
- Model-performance drawer.

The selected case, graph filters, time, and focused entity are encoded in the URL query string so a view can be reproduced.

## 3. Desktop layout

At widths of at least 1200 pixels:

```text
+-----------------------------------------------------------------------+
| Product title | Story / Investigate | Dataset | Model | Help          |
+-----------------------------------------------------------------------+
| Portfolio metrics and row-vs-graph comparison                         |
+----------------+-----------------------------------+------------------+
| Case queue     | Graph canvas                      | Evidence and     |
| and filters    |                                   | decision panel   |
| 280 px         | flexible                          | 360 px           |
+----------------+-----------------------------------+------------------+
| Timeline and event details                                            |
+-----------------------------------------------------------------------+
```

- Minimum usable desktop width: 1024 pixels.
- The graph receives at least 45% of available width.
- The queue and evidence columns can collapse independently.
- Opening an entity detail drawer must not reset the graph layout.

## 4. Mobile layout

Below 768 pixels:

- Story mode remains fully available.
- Investigator panels become a tab sequence: `Cases`, `Graph`, `Evidence`, `Timeline`, `Metrics`.
- The graph uses the full viewport width and at least 55% of viewport height.
- Filters and layer controls open in a bottom sheet.
- A persistent selected-entity chip preserves context when moving between tabs.
- Graph gestures must not trap normal page scrolling; provide explicit zoom buttons and a `Fit graph` action.

## 5. Portfolio header

Display:

- Transaction count and activity window.
- Confirmed-fraud rate and total-dispute rate, marked `Synthetic scenario`.
- Review capacity.
- Row-only and graph-enhanced PR AUC.
- Recall at the selected review capacity.
- Estimated prevented loss and false-positive cost.
- Current data, feature, model, and policy versions.

Metric tooltips must define the numerator, denominator, time basis, and label-maturity view.

## 6. Case queue

Each row shows:

- Case title and focal transaction ID.
- Current action and calibrated probability.
- Row-to-graph probability change.
- Primary reason code.
- Fraud archetype if known in retrospective evaluation, clearly marked as evaluation truth.
- Label state and maturity.
- Merchant segment and event date.

Filters:

- Action: allow, step-up, review, block.
- Outcome: true positive, false positive, false negative, true negative, unresolved.
- Archetype.
- Confounder.
- Graph layer responsible for the largest score change.
- Label-maturity view.

Sort options:

- Risk probability.
- Probability lift from graph features.
- Amount.
- Event time.
- Component growth.
- Evidence quality.

## 7. Graph canvas

### 7.1 Node encoding

Use both color and shape:

| Entity | Shape | Color role |
|---|---|---|
| Account | Circle | Blue |
| Device | Rounded rectangle | Violet |
| Payment token | Hexagon | Teal |
| IP address | Diamond | Slate |
| Address or contact point | Rectangle | Amber |
| Merchant | Store-like octagon | Green |
| Beneficiary | Triangle | Orange |
| Focal transaction | Double-ring circle | White with risk outline |
| Previously known-risk entity | Any entity shape | Red outer ring, never red fill alone |

Entity type must remain understandable in monochrome through shape and text.

### 7.2 Edge encoding

- Solid line: deterministic observed relationship.
- Dashed line: inferred entity-resolution relationship.
- Arrow: directed money or event flow.
- Width: bounded relationship strength.
- Opacity: current decayed weight.
- Small clock marker: expired or historical edge shown for audit.
- Strike marker: reviewer-rejected edge.

Hover and keyboard focus reveal edge type, time, confidence, provenance, decay, and review status. Edge color represents graph layer, not risk.

### 7.3 Layout

- Default to Cytoscape.js `fcose` for investigation cases.
- Use a deterministic layout seed and persist exported starting coordinates.
- Story cases may use authored coordinates to support narrative reveal.
- Money-flow mode can switch to a left-to-right breadth-first layout.
- Never rerun layout when only labels, confidence, or a path highlight changes.

### 7.4 Controls

- Layer toggles: Identity, Money flow, Behavior.
- Confidence threshold from 0.50 to 1.00.
- Time range and decision-time slider.
- Hop limit from one to four.
- `Show evidence path`, `Show all context`, and `Fit graph`.
- Search by synthetic entity or transaction ID.
- Legend and keyboard-shortcuts panel.

The default view shows the evidence path plus one-hop context. `Show all context` reveals the bounded case export, never the complete portfolio graph.

## 8. Time replay

The time slider moves through event time while respecting discovery time.

At each point:

- Future events are hidden.
- Undiscovered labels and inferred edges are hidden.
- Expired relationships are shown only when `Historical edges` is enabled.
- Component size, graph features, score, and action update from precomputed snapshots.
- A vertical marker identifies the original decision time.

`Play` advances through meaningful event timestamps, not constant wall-clock increments. Playback pauses when the user focuses an edge or opens lineage details.

## 9. Evidence and decision panel

Present information in this order:

1. Final simulated action.
2. Row-only and graph-enhanced calibrated probabilities.
3. Matched rules and suppressions.
4. Plain-language reason codes.
5. One primary evidence path and up to two alternatives.
6. Positive and negative feature contributions.
7. Policy trace.
8. Evidence quality warning.

Example reason statement:

> Review: 11 recently created accounts used Device D-104 and seven sent funds to Beneficiary B-22 within 24 hours. The device association is high confidence. A known corporate-network suppression does not apply.

Do not use text such as `fraudster`, `criminal`, or `proven fraud` for model predictions. Use `risk`, `association`, `confirmed outcome`, and `synthetic generator truth` precisely.

## 10. Edge lineage and correction

Selecting an edge shows:

- Source and target entity.
- Edge type and graph layer.
- Observed, ingested, discovered, valid-from, and valid-to times.
- Source event ID and provenance type.
- Resolution method and confidence.
- Existing reviewer assessment.

For inferred edges, provide `Reject association` and `Reinstate association`. Because the browser is static, the action applies a precomputed counterfactual included in the case export.

The comparison view shows:

| Before | Change | After |
|---|---|---|
| Edge active | Reviewer rejects association | Edge excluded from future risk features |
| Graph probability | Feature deltas | Counterfactual probability |
| Evidence path | Removed or replaced edge | New path or no path |
| Policy action | Policy trace delta | Counterfactual action |

The UI must state that source history is preserved.

## 11. Model-performance drawer

Include:

- Precision-recall curves for row-only and graph-enhanced models.
- Recall and precision at 0.1%, 0.25%, 0.5%, 1%, and 2% review capacity.
- Results by fraud archetype.
- False-positive rates by legitimate confounder and merchant segment.
- Calibration plot.
- Rule and model overlap.
- Mature retrospective versus operational-as-of label views.

Every chart requires a textual summary and downloadable CSV generated from the same source data.

## 12. Visual and editorial style

- Use a restrained fintech palette with off-white background, dark navy text, and layer-specific accents.
- Reserve red for confirmed adverse outcomes, active block actions, or known-risk outlines.
- Use sentence case and short, direct labels.
- Display numbers with separators and rates with enough precision to show low base rates.
- Mark all scenario rates and outcomes as synthetic.
- Avoid decorative animation. Use motion only for staged graph reveal, time replay, and focused transitions.
- Respect `prefers-reduced-motion` and provide immediate state changes.

## 13. Accessibility

Target WCAG 2.2 AA.

- All controls and graph selections must be keyboard accessible.
- Provide an ordered, text-based graph representation: node list, edge list, and evidence path.
- Announce graph changes through a polite live region.
- Provide visible focus and a skip link to the selected case evidence.
- Ensure text and meaningful graphical objects meet contrast requirements.
- Do not rely on hover, color, animation, or spatial position alone.
- Use table markup for metrics and reason-code details.

## 14. Telemetry and privacy

Version 1 sends no telemetry. All state remains in the browser. Shareable URLs contain only synthetic case IDs and display settings.

## 15. UX acceptance criteria

- A first-time reader can complete story mode and identify the decisive relationship without documentation.
- The graph, textual evidence path, and policy trace agree for all 12 cases.
- A user can select any visible node and edge with keyboard only.
- Rejecting the designated weak edge produces the documented counterfactual result.
- Layer toggles and time replay never reveal future or undiscovered information.
- Each case loads within three seconds on the reference computer.
- The application remains responsive at 300 nodes and 1,000 edges.

