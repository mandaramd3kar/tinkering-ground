import "./styles.css";

import { renderPrecisionRecallChart } from "./charts";
import { activeEvidencePaths, explainRecommendation } from "./evidence";
import { percent } from "./format";
import { clearGraphSelection, fitGraph, focusGraphElement, mountGraph } from "./graph";
import type {
  Action,
  CaseDocument,
  CaseIndex,
  CaseIndexEntry,
  GraphFilters,
  GraphLayer,
  Manifest,
  ModelMetrics,
  PortfolioSummary,
} from "./types";

const appElement = document.querySelector<HTMLDivElement>("#app");
if (!appElement) throw new Error("Application root not found");
const app: HTMLDivElement = appElement;

const story = [
  {
    eyebrow: "01 · The row",
    title: "Nothing here looks dramatic.",
    body: "The amount is plausible. The merchant is familiar. The token is valid. A transaction model sees a routine payment and moves on.",
    cue: "Start with the decision as it appeared in a table.",
  },
  {
    eyebrow: "02 · The first connection",
    title: "A device adds context, not proof.",
    body: "The account is not alone. Other accounts used the same device. That can mean coordination, but it can also mean a family tablet or an assisted-service desk.",
    cue: "Identity edges are purple. Dashed edges are inferred.",
  },
  {
    eyebrow: "03 · The flow",
    title: "The network develops a shape.",
    body: "Accounts that overlap on access infrastructure also converge on merchants or beneficiaries. Independent evidence families make the pattern harder to dismiss as coincidence.",
    cue: "Money-flow edges are green. Behavior edges are amber.",
  },
  {
    eyebrow: "04 · The decision",
    title: "Graph context changes the question.",
    body: "The model does not declare guilt. It raises a controlled review and exposes the short path that changed the result.",
    cue: "Compare the row score, graph score, matched rules, and policy trace.",
  },
  {
    eyebrow: "05 · The challenge",
    title: "What if one relationship is wrong?",
    body: "Reject the weak inferred edge. The source history remains, but graph features, the evidence path, and the simulated policy decision are recalculated.",
    cue: "A defensible system must be correctable, not merely explainable.",
  },
];

interface State {
  mode: "story" | "investigate";
  storyStep: number;
  activeCaseId: string;
  layers: Set<GraphLayer>;
  confidence: number;
  snapshotIndex: number;
  evidenceOnly: boolean;
  corrected: boolean;
  reviewOnly: boolean;
  selectedKind: "node" | "edge" | null;
  selectedId: string | null;
}

let manifest: Manifest;
let portfolio: PortfolioSummary;
let metrics: ModelMetrics;
let caseIndex: CaseIndex;
let activeCase: CaseDocument;
let state: State;

async function fetchJson<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`Could not load ${path}: ${response.status}`);
  return (await response.json()) as T;
}

async function bootstrap(): Promise<void> {
  [manifest, portfolio, metrics, caseIndex] = await Promise.all([
    fetchJson<Manifest>("./data/manifest.json"),
    fetchJson<PortfolioSummary>("./data/portfolio-summary.json"),
    fetchJson<ModelMetrics>("./data/model-metrics.json"),
    fetchJson<CaseIndex>("./data/case-index.json"),
  ]);
  const params = new URLSearchParams(window.location.search);
  const requestedCase = params.get("case");
  const firstCase =
    caseIndex.cases.find((item) => item.case_id === requestedCase) ?? caseIndex.cases[0];
  if (!firstCase) throw new Error("The demo export contains no investigation cases");
  activeCase = await fetchJson<CaseDocument>(`./data/${firstCase.path}`);
  state = {
    mode: params.get("mode") === "investigate" ? "investigate" : "story",
    storyStep: 0,
    activeCaseId: activeCase.case_id,
    layers: new Set<GraphLayer>(["identity", "money_flow", "behavior"]),
    confidence: 0.5,
    snapshotIndex: Math.max(0, (activeCase.snapshots?.length ?? 1) - 1),
    evidenceOnly: true,
    corrected: false,
    reviewOnly: true,
    selectedKind: null,
    selectedId: null,
  };
  render();
}

function render(): void {
  const rowMetric = metrics.models.find((model) => model.model_id === "row");
  const graphMetric = metrics.models.find((model) => model.model_id === "graph");
  if (!rowMetric || !graphMetric) throw new Error("Both row and graph model metrics are required");
  const displayScore = state.corrected && activeCase.counterfactual
    ? activeCase.counterfactual.graph_probability
    : activeCase.scores.graph_probability;
  const displayAction = currentAction();
  const content = state.mode === "story" ? storyMarkup(displayScore, displayAction) : investigateMarkup(displayScore, displayAction);

  app.innerHTML = `
    <header class="app-header">
      <a class="brand" href="?mode=story" aria-label="Relationship Lab home">
        <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>
        <span><strong>Relationship Lab</strong><small>Graph fraud intelligence</small></span>
      </a>
      <nav class="mode-nav" aria-label="Application mode">
        <button type="button" data-mode="story" aria-current="${state.mode === "story" ? "page" : "false"}">Story</button>
        <button type="button" data-mode="investigate" aria-current="${state.mode === "investigate" ? "page" : "false"}">Investigate</button>
      </nav>
      <div class="header-context">
        <span class="synthetic-dot"></span>
        Synthetic portfolio
        <code>${escapeHtml(manifest.artifact_version)}</code>
      </div>
    </header>
    <main id="main-content">
      <section class="portfolio-strip" aria-label="Portfolio and model summary">
        ${metric("Attempts", compactNumber(portfolio.transactions), "Current deterministic demo run")}
        ${metric("Confirmed fraud", percent(portfolio.confirmed_fraud_rate, 2), `${compactNumber(portfolio.confirmed_fraud)} mature labels`)}
        ${metric("Row model AP", percent(rowMetric.average_precision), "Transaction context only")}
        ${metric("Graph model AP", percent(graphMetric.average_precision), `${metrics.comparison.average_precision_ratio.toFixed(2)}× row baseline`, "positive")}
        ${metric("Recall lift", signedPercent(metrics.comparison.recall_at_0_5pct_lift), "At 0.5% review capacity", "positive")}
      </section>
      ${content}
    </main>
    <footer class="app-footer">
      <span>All people, accounts, devices, payments, and outcomes are synthetic.</span>
      <span>Dataset ${escapeHtml(manifest.dataset.dataset_id)} · Seed ${manifest.dataset.seed}</span>
    </footer>
    <div class="sr-only" aria-live="polite" id="live-region"></div>
  `;

  bindEvents();
  renderGraph();
  const chart = document.querySelector<HTMLElement>("#pr-chart");
  if (chart) renderPrecisionRecallChart(chart, metrics);
  updateSelectedDetails();
}

function metric(label: string, value: string, context: string, tone = ""): string {
  return `<div class="portfolio-metric ${tone}"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong><small>${escapeHtml(context)}</small></div>`;
}

function storyMarkup(displayScore: number, displayAction: Action): string {
  const step = story[state.storyStep];
  const focalTimeline = activeCase.timeline.find((event) =>
    event.node_ids?.includes(activeCase.nodes.find((node) => node.entity_type === "merchant")?.id ?? ""),
  ) ?? activeCase.timeline[0];
  const merchant = activeCase.nodes.find((node) => node.entity_type === "merchant");
  return `
    <section class="story-shell">
      <aside class="story-copy">
        <div>
          <p class="eyebrow">${step.eyebrow}</p>
          <h1>${step.title}</h1>
          <p class="story-body">${step.body}</p>
          <p class="story-cue">${step.cue}</p>
        </div>
        <div class="story-transaction" aria-label="Focal transaction">
          <div><span>Transaction</span><code>${activeCase.focal_transaction_id.slice(-10).toUpperCase()}</code></div>
          <div><span>Merchant</span><strong>${escapeHtml(merchant?.label ?? "Synthetic merchant")}</strong></div>
          <div><span>Outcome</span><strong>${escapeHtml(focalTimeline?.label ?? "Approved payment")}</strong></div>
          <div><span>Row score</span><strong>${percent(activeCase.scores.row_probability)}</strong></div>
        </div>
        <div class="story-progress" aria-label="Story progress">
          ${story.map((_, index) => `<span class="${index <= state.storyStep ? "complete" : ""}"></span>`).join("")}
        </div>
        <div class="story-actions">
          <button type="button" class="button ghost" data-story="back" ${state.storyStep === 0 ? "disabled" : ""}>Back</button>
          <button type="button" class="button primary" data-story="next">${state.storyStep === story.length - 1 ? "Open investigation" : "Reveal next"}</button>
        </div>
      </aside>
      <section class="story-stage" aria-label="Transaction relationship graph">
        <div class="stage-header">
          <div><span class="section-kicker">Case ${activeCase.case_id.slice(-5).toUpperCase()}</span><h2>${escapeHtml(activeCase.title)}</h2></div>
          <div class="stage-score ${displayAction}"><span>${labelAction(displayAction)}</span><strong>${percent(displayScore)}</strong></div>
        </div>
        ${graphCanvasMarkup()}
      </section>
      <aside class="story-evidence">
        ${scoreComparison(displayScore)}
        ${evidenceMarkup(state.storyStep >= 3)}
        ${state.storyStep === 4 ? correctionMarkup() : ""}
      </aside>
    </section>
  `;
}

function investigateMarkup(displayScore: number, displayAction: Action): string {
  return `
    <section class="investigation-shell">
      <aside class="case-rail">
        <div class="rail-heading"><div><p class="eyebrow">Investigation queue</p><h1>Relationship reviews</h1></div><span>${caseIndex.cases.length}</span></div>
        <label class="search-field"><span class="sr-only">Filter cases</span><input id="case-search" type="search" placeholder="Filter cases" autocomplete="off" /></label>
        <div class="case-list" id="case-list">
          ${caseIndex.cases.map(caseQueueItem).join("")}
        </div>
      </aside>
      <section class="graph-workspace">
        <div class="workspace-heading">
          <div><p class="eyebrow">${escapeHtml(activeCase.case_type.replaceAll("_", " "))}</p><h2>${escapeHtml(activeCase.title)}</h2><p>${escapeHtml(activeCase.summary)}</p></div>
          <div class="stage-score ${displayAction}"><span>${labelAction(displayAction)}</span><strong>${percent(displayScore)}</strong></div>
        </div>
        ${filterMarkup()}
        ${graphCanvasMarkup()}
        ${timelineMarkup()}
        ${textGraphMarkup()}
      </section>
      <aside class="evidence-rail">
        ${scoreComparison(displayScore)}
        ${evidenceMarkup(true)}
        ${correctionMarkup()}
        ${contributionsMarkup()}
      </aside>
    </section>
    <section class="model-section">
      <div class="model-copy"><p class="eyebrow">Future holdout</p><h2>Graph context earns its place.</h2><p>The comparison preserves the natural synthetic positive rate. It measures the same transactions, labels, and time split.</p>
        <div class="model-proof"><div><strong>${metrics.comparison.average_precision_ratio.toFixed(2)}×</strong><span>average precision ratio</span></div><div><strong>${signedPercent(metrics.comparison.recall_at_0_5pct_lift)}</strong><span>recall lift at review capacity</span></div></div>
      </div>
      <div class="chart-panel"><div class="chart-legend"><span><i class="row"></i>Row only</span><span><i class="graph"></i>Graph enhanced</span></div><div id="pr-chart"></div></div>
    </section>
  `;
}

function caseQueueItem(item: CaseIndexEntry): string {
  return `
    <button type="button" class="case-item ${item.case_id === state.activeCaseId ? "active" : ""}" data-case-id="${item.case_id}" data-search="${escapeHtml(`${item.title} ${item.reason_code} ${item.archetype ?? ""}`.toLowerCase())}">
      <span class="case-item-top"><span class="action-dot ${item.action}"></span><strong>${escapeHtml(item.title)}</strong><small>${percent(item.graph_probability)}</small></span>
      <span class="case-item-bottom"><span>${escapeHtml(humanize(item.reason_code))}</span><span class="lift ${item.probability_lift >= 0 ? "up" : "down"}">${item.probability_lift >= 0 ? "+" : ""}${percent(item.probability_lift)}</span></span>
    </button>
  `;
}

function filterMarkup(): string {
  const snapshots = activeCase.snapshots ?? [];
  return `
    <div class="graph-toolbar" aria-label="Graph filters">
      <div class="layer-controls" role="group" aria-label="Graph layers">
        ${layerToggle("identity", "Identity")}
        ${layerToggle("money_flow", "Money flow")}
        ${layerToggle("behavior", "Behavior")}
      </div>
      <label class="range-control">Confidence <output>${state.confidence.toFixed(2)}</output><input id="confidence" type="range" min="0.5" max="1" step="0.01" value="${state.confidence}" /></label>
      <label class="range-control">Time <output>${state.snapshotIndex + 1}/${Math.max(1, snapshots.length)}</output><input id="snapshot" type="range" min="0" max="${Math.max(0, snapshots.length - 1)}" step="1" value="${state.snapshotIndex}" ${snapshots.length < 2 ? "disabled" : ""} /></label>
      <button type="button" class="tool-button ${state.evidenceOnly ? "active" : ""}" id="evidence-only" aria-pressed="${state.evidenceOnly}">${state.evidenceOnly ? "Evidence only" : "Show evidence only"}</button>
      <button type="button" class="tool-button" id="fit-graph">Fit graph</button>
    </div>
  `;
}

function layerToggle(layer: GraphLayer, label: string): string {
  return `<label class="layer-toggle ${layer}"><input type="checkbox" data-layer="${layer}" ${state.layers.has(layer) ? "checked" : ""} /><span></span>${label}</label>`;
}

function graphCanvasMarkup(): string {
  return `
    <div class="graph-frame">
      <div id="graph" role="img" aria-label="Interactive relationship graph for ${escapeHtml(activeCase.title)}"></div>
      <div class="graph-legend" aria-label="Graph legend">
        <span><i class="node account"></i>Account</span>
        <span><i class="node device"></i>Device</span>
        <span><i class="node merchant"></i>Merchant</span>
        <span><i class="node beneficiary"></i>Beneficiary</span>
        <span><i class="edge inferred"></i>Inferred</span>
      </div>
      <p class="graph-count" id="graph-count"></p>
      <aside id="selected-details" class="selected-details" aria-live="polite" aria-label="Selected graph item details" hidden></aside>
    </div>
  `;
}

function scoreComparison(displayScore: number): string {
  return `
    <section class="evidence-section score-section">
      <div class="section-title"><h3>Decision comparison</h3><span>Calibrated</span></div>
      ${scoreBar("Transaction row", activeCase.scores.row_probability, "row")}
      ${scoreBar(state.corrected ? "Graph · corrected" : "Graph context", displayScore, "graph")}
      <div class="score-delta"><span>Relationship lift</span><strong>${signedPercent(displayScore - activeCase.scores.row_probability)}</strong></div>
    </section>
  `;
}

function scoreBar(label: string, score: number, variant: string): string {
  return `<div class="score-bar"><div><span>${escapeHtml(label)}</span><strong>${percent(score)}</strong></div><div class="score-track"><i class="${variant}" style="width:${Math.max(1, score * 100)}%"></i><b style="left:65%" aria-hidden="true"></b></div></div>`;
}

function evidenceMarkup(expanded: boolean): string {
  const displayAction = currentAction();
  const explanation = explainRecommendation(activeCase, displayAction, state.corrected);
  const paths = activeEvidencePaths(activeCase, state.corrected);
  const nodeMap = new Map(activeCase.nodes.map((node) => [node.id, node.label]));
  const edgeMap = new Map(activeCase.edges.map((edge) => [edge.id, edge]));
  const uniqueEdges = new Map(
    paths.flatMap((path) => path.edge_ids).map((edgeId) => [edgeId, edgeMap.get(edgeId)]),
  );
  const observedLinks = [...uniqueEdges.values()].filter(
    (edge) => edge?.resolution_method === "deterministic",
  ).length;
  const inferredLinks = [...uniqueEdges.values()].filter(
    (edge) => edge?.resolution_method === "probabilistic",
  ).length;
  const displayScore = state.corrected && activeCase.counterfactual
    ? activeCase.counterfactual.graph_probability
    : activeCase.scores.graph_probability;
  const currentReasons = state.corrected && activeCase.counterfactual
    ? activeCase.counterfactual.reason_codes
    : activeCase.decision.reason_codes;
  return `
    <section class="evidence-section recommendation-evidence ${expanded ? "" : "muted-section"}">
      <div class="section-title"><h3>Why this recommendation</h3><span>Decision-time evidence</span></div>
      <div class="recommendation-verdict ${displayAction}">
        <strong>${escapeHtml(explanation.label)}</strong>
        <p>${escapeHtml(explanation.summary)}</p>
      </div>
      <div class="decision-chain" aria-label="Decision score flow">
        <div><span>Row score</span><strong>${percent(activeCase.scores.row_probability)}</strong></div>
        <i aria-hidden="true">&rarr;</i>
        <div><span>Graph context</span><strong>${signedPercent(explanation.scoreDelta)}</strong></div>
        <i aria-hidden="true">&rarr;</i>
        <div><span>Graph score</span><strong>${percent(displayScore)}</strong></div>
        <i aria-hidden="true">&rarr;</i>
        <div class="decision-chain-action"><span>Policy action</span><strong>${labelAction(displayAction)}</strong></div>
      </div>
      <p class="relationship-explanation">Relationship evidence ${explanation.scoreDirection} the transaction-only score by ${percent(Math.abs(explanation.scoreDelta))}. The policy then applied the thresholds and controls shown above.</p>
      <div class="evidence-strength">
        <div><span>Independent evidence</span><strong>${explanation.evidenceFamilies} families across ${paths.length} retained paths</strong></div>
        <div><span>Link quality</span><strong>${observedLinks} observed${inferredLinks ? `, ${inferredLinks} inferred` : ""}</strong></div>
      </div>
      ${expanded && paths.length > 0
        ? `<div class="path-explanations">${paths.slice(0, 3).map((path, index) => evidencePathMarkup(path, index, nodeMap, edgeMap)).join("")}</div>`
        : `<p class="locked-copy">Reveal the surrounding network to inspect the decision paths.</p>`}
      <div class="reason-list">${currentReasons.map((reason) => `<span>${escapeHtml(humanize(reason))}</span>`).join("")}</div>
      ${activeCase.decision.matched_rule_ids.length ? `<div class="rule-note"><span>Matched rule</span><code>${escapeHtml(activeCase.decision.matched_rule_ids.join(", "))}</code></div>` : ""}
      <details class="policy-trace" ${expanded ? "open" : "disabled"}><summary>Policy trace</summary><ol>${activeCase.decision.policy_trace.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ol></details>
    </section>
  `;
}

function evidencePathMarkup(
  path: CaseDocument["evidence_paths"][number],
  pathIndex: number,
  nodeMap: Map<string, string>,
  edgeMap: Map<string, CaseDocument["edges"][number]>,
): string {
  const route: string[] = [];
  path.node_ids.forEach((nodeId, index) => {
    route.push(`<li class="path-node"><button type="button" data-focus-id="${nodeId}">${escapeHtml(nodeMap.get(nodeId) ?? nodeId)}</button></li>`);
    const edgeId = path.edge_ids[index];
    const edge = edgeId ? edgeMap.get(edgeId) : undefined;
    if (edge) {
      const sourceType = edge.resolution_method === "probabilistic" ? "inferred" : "observed";
      route.push(`<li class="path-edge"><button type="button" data-focus-id="${edge.id}"><span>${escapeHtml(humanize(edge.edge_type))}</span><small>${sourceType} at ${percent(edge.confidence, 0)} confidence</small></button></li>`);
    }
  });
  const reasons = path.reason_codes.map(humanize).join(" + ");
  return `
    <article class="evidence-path-card">
      <header><span>Path ${pathIndex + 1}</span><strong>${escapeHtml(reasons || "Relationship signal")}</strong></header>
      <ol class="path-route">${route.join("")}</ol>
    </article>
  `;
}

function correctionMarkup(): string {
  if (!activeCase.counterfactual) return "";
  return `
    <section class="evidence-section correction-section">
      <div class="section-title"><h3>Challenge the graph</h3><span>Correction right</span></div>
      <p>The selected IP association is inferred at 0.72 confidence. Rejecting it preserves history and excludes it from future risk features.</p>
      <button type="button" class="button ${state.corrected ? "ghost" : "warning"}" id="toggle-correction">${state.corrected ? "Reinstate association" : "Reject weak association"}</button>
      ${state.corrected ? `<div class="correction-result"><span>Counterfactual action</span><strong>${labelAction(currentAction())} · ${percent(activeCase.counterfactual.graph_probability)}</strong></div>` : ""}
    </section>
  `;
}

function contributionsMarkup(): string {
  const items = activeCase.feature_contributions.slice(0, 6);
  const maximum = Math.max(...items.map((item) => Math.abs(item.contribution)), 0.0001);
  return `
    <section class="evidence-section">
      <div class="section-title"><h3>Model contributors</h3><span>Associative</span></div>
      <div class="contribution-list">
        ${items.map((item) => {
          const width = Math.max(4, Math.abs(item.contribution) / maximum * 100);
          return `<div><span>${escapeHtml(humanize(item.feature))}</span><strong>${formatValue(item.value)}</strong><i class="${item.contribution >= 0 ? "risk" : "protective"}" style="width:${width}%"></i></div>`;
        }).join("")}
      </div>
      <p class="fine-print">Feature contributions explain model output. They do not establish cause.</p>
    </section>
  `;
}

function timelineMarkup(): string {
  return `
    <section class="timeline-section">
      <div class="section-title"><h3>Observed sequence</h3><span>${activeCase.timeline.length} events</span></div>
      <div class="timeline-track">
        ${activeCase.timeline.slice(0, 14).map((event, index) => `<button type="button" class="timeline-event ${index === 0 ? "focal" : ""}" data-focus-id="${event.node_ids?.[0] ?? ""}" style="--position:${activeCase.timeline.length > 1 ? index / Math.min(activeCase.timeline.length - 1, 13) * 100 : 0}%"><i></i><span>${formatTime(event.event_time)}</span><strong>${escapeHtml(event.label)}</strong></button>`).join("")}
      </div>
    </section>
  `;
}

function textGraphMarkup(): string {
  const evidenceNodeIds = new Set(activeCase.evidence_paths.flatMap((path) => path.node_ids));
  const evidenceEdgeIds = new Set(activeCase.evidence_paths.flatMap((path) => path.edge_ids));
  return `
    <details class="text-graph">
      <summary>Accessible graph details</summary>
      <div><h3>Evidence nodes</h3><ul>${activeCase.nodes.filter((node) => evidenceNodeIds.has(node.id)).map((node) => `<li><button type="button" data-focus-id="${node.id}">${escapeHtml(node.label)}</button> · ${escapeHtml(node.entity_type)}</li>`).join("")}</ul></div>
      <div><h3>Evidence edges</h3><ul>${activeCase.edges.filter((edge) => evidenceEdgeIds.has(edge.id)).map((edge) => `<li><button type="button" data-focus-id="${edge.id}">${escapeHtml(humanize(edge.edge_type))}</button> · ${edge.confidence.toFixed(2)} confidence</li>`).join("")}</ul></div>
    </details>
  `;
}

function renderGraph(): void {
  const graphElement = document.querySelector<HTMLElement>("#graph");
  if (!graphElement) return;
  const filters = effectiveGraphFilters();
  const graph = mountGraph(graphElement, activeCase, filters, {
    onSelect: (kind, identifier) => {
      state.selectedKind = kind === "background" ? null : kind;
      state.selectedId = identifier ?? null;
      updateSelectedDetails();
    },
  });
  const count = document.querySelector<HTMLElement>("#graph-count");
  if (count) count.textContent = `${graph.nodes().length} nodes · ${graph.edges().length} links · select a node for details`;
}

function effectiveGraphFilters(): GraphFilters {
  if (state.mode === "investigate") {
    return {
      layers: state.layers,
      confidence: state.confidence,
      snapshotIndex: state.snapshotIndex,
      evidenceOnly: state.evidenceOnly,
      corrected: state.corrected,
    };
  }
  const step = state.storyStep;
  const layerMap: GraphLayer[][] = [
    ["behavior"],
    ["identity"],
    ["identity", "money_flow", "behavior"],
    ["identity", "money_flow", "behavior"],
    ["identity", "money_flow", "behavior"],
  ];
  return {
    layers: new Set(layerMap[step]),
    confidence: step === 0 ? 1 : 0.5,
    snapshotIndex: Math.min(step, Math.max(0, (activeCase.snapshots?.length ?? 1) - 1)),
    evidenceOnly: step === 3,
    corrected: state.corrected && step === 4,
  };
}

function updateSelectedDetails(): void {
  const container = document.querySelector<HTMLElement>("#selected-details");
  if (!container) return;
  if (!state.selectedId || !state.selectedKind) {
    container.hidden = true;
    container.innerHTML = "";
    return;
  }
  container.hidden = false;
  if (state.selectedKind === "node") {
    const node = activeCase.nodes.find((item) => item.id === state.selectedId);
    if (!node) return;
    const connectedEdges = activeCase.edges.filter(
      (edge) => edge.source === node.id || edge.target === node.id,
    );
    const paths = activeEvidencePaths(activeCase, state.corrected).filter(
      (path) => path.node_ids.includes(node.id),
    );
    const reasons = [...new Set(paths.flatMap((path) => path.reason_codes).map(humanize))];
    const status = node.known_risk_at_decision
      ? "Known risk at decision time"
      : node.is_focal
        ? "Focal case entity"
        : paths.length > 0
          ? "Decision-path entity"
          : "Context entity";
    container.innerHTML = `
      <div class="selected-details-header">
        <div><span>${escapeHtml(humanize(node.entity_type))}</span><h3>${escapeHtml(node.label)}</h3></div>
        <button type="button" data-close-details aria-label="Close node details">Close</button>
      </div>
      <p class="selected-status">${escapeHtml(status)}</p>
      <div class="selected-detail-grid">
        <div><span>Connections</span><strong>${connectedEdges.length}</strong></div>
        <div><span>Evidence paths</span><strong>${paths.length}</strong></div>
        <div><span>First observed</span><strong>${formatDate(node.first_seen)}</strong></div>
        <div><span>Last observed</span><strong>${formatDate(node.last_seen)}</strong></div>
      </div>
      <div class="selected-why"><span>Why it matters</span><p>${paths.length > 0
        ? `This node is part of ${paths.length} retained decision ${paths.length === 1 ? "path" : "paths"}${reasons.length ? `: ${reasons.join(", ")}` : ""}.`
        : "This node provides network context but is not part of a retained decision path."}</p></div>
      <div class="selected-identifier"><span>Entity identifier</span><code>${escapeHtml(node.id)}</code></div>
    `;
  } else {
    const edge = activeCase.edges.find((item) => item.id === state.selectedId);
    if (!edge) return;
    const source = activeCase.nodes.find((node) => node.id === edge.source);
    const target = activeCase.nodes.find((node) => node.id === edge.target);
    const paths = activeEvidencePaths(activeCase, state.corrected).filter(
      (path) => path.edge_ids.includes(edge.id),
    );
    container.innerHTML = `
      <div class="selected-details-header">
        <div><span>${escapeHtml(humanize(edge.graph_layer))} link</span><h3>${escapeHtml(humanize(edge.edge_type))}</h3></div>
        <button type="button" data-close-details aria-label="Close link details">Close</button>
      </div>
      <p class="selected-status">${paths.length > 0 ? "Retained decision-path link" : "Context link"}</p>
      <div class="selected-endpoints">
        <button type="button" data-focus-id="${escapeHtml(edge.source)}">${escapeHtml(source?.label ?? edge.source)}</button>
        <span>${edge.directed ? "to" : "linked with"}</span>
        <button type="button" data-focus-id="${escapeHtml(edge.target)}">${escapeHtml(target?.label ?? edge.target)}</button>
      </div>
      <div class="selected-detail-grid">
        <div><span>Confidence</span><strong>${percent(edge.confidence, 0)}</strong></div>
        <div><span>Resolution</span><strong>${escapeHtml(humanize(edge.resolution_method))}</strong></div>
        <div><span>Observed</span><strong>${formatDate(edge.event_time)}</strong></div>
        <div><span>Review status</span><strong>${escapeHtml(humanize(edge.review_status))}</strong></div>
      </div>
      <div class="selected-why"><span>Why it matters</span><p>${paths.length > 0
        ? `This link is used by ${paths.length} retained decision ${paths.length === 1 ? "path" : "paths"}. Its provenance is available for review.`
        : "This link adds context but does not support the current recommendation."}</p></div>
      <div class="selected-identifier"><span>Provenance event</span><code>${escapeHtml(edge.provenance_event_id)}</code></div>
    `;
  }
  bindFocusControls(container);
  container.querySelector<HTMLButtonElement>("[data-close-details]")?.addEventListener("click", () => {
    state.selectedKind = null;
    state.selectedId = null;
    clearGraphSelection();
    updateSelectedDetails();
  });
}

function bindFocusControls(root: ParentNode = document): void {
  root.querySelectorAll<HTMLButtonElement>("[data-focus-id]").forEach((button) => {
    button.addEventListener("click", () => {
      const identifier = button.dataset.focusId;
      if (identifier) {
        focusGraphElement(identifier);
        state.selectedId = identifier;
        state.selectedKind = identifier.startsWith("edge_") ? "edge" : "node";
        updateSelectedDetails();
      }
    });
  });
}

function bindEvents(): void {
  document.querySelectorAll<HTMLButtonElement>("[data-mode]").forEach((button) => {
    button.addEventListener("click", () => {
      state.mode = button.dataset.mode as State["mode"];
      state.selectedId = null;
      syncUrl();
      render();
    });
  });
  document.querySelector<HTMLButtonElement>("[data-story='back']")?.addEventListener("click", () => {
    state.storyStep = Math.max(0, state.storyStep - 1);
    if (state.storyStep < 4) state.corrected = false;
    render();
  });
  document.querySelector<HTMLButtonElement>("[data-story='next']")?.addEventListener("click", () => {
    if (state.storyStep === story.length - 1) {
      state.mode = "investigate";
      syncUrl();
    } else {
      state.storyStep += 1;
    }
    render();
  });
  document.querySelectorAll<HTMLButtonElement>("[data-case-id]").forEach((button) => {
    button.addEventListener("click", () => void selectCase(button.dataset.caseId ?? ""));
  });
  document.querySelector<HTMLInputElement>("#case-search")?.addEventListener("input", (event) => {
    const value = (event.target as HTMLInputElement).value.trim().toLowerCase();
    document.querySelectorAll<HTMLElement>("[data-search]").forEach((item) => {
      item.hidden = value.length > 0 && !(item.dataset.search ?? "").includes(value);
    });
  });
  document.querySelectorAll<HTMLInputElement>("[data-layer]").forEach((input) => {
    input.addEventListener("change", () => {
      const layer = input.dataset.layer as GraphLayer;
      if (input.checked) state.layers.add(layer);
      else if (state.layers.size > 1) state.layers.delete(layer);
      else input.checked = true;
      renderGraph();
    });
  });
  document.querySelector<HTMLInputElement>("#confidence")?.addEventListener("input", (event) => {
    state.confidence = Number((event.target as HTMLInputElement).value);
    render();
  });
  document.querySelector<HTMLInputElement>("#snapshot")?.addEventListener("input", (event) => {
    state.snapshotIndex = Number((event.target as HTMLInputElement).value);
    render();
  });
  document.querySelector<HTMLButtonElement>("#evidence-only")?.addEventListener("click", () => {
    state.evidenceOnly = !state.evidenceOnly;
    render();
  });
  document.querySelector<HTMLButtonElement>("#fit-graph")?.addEventListener("click", fitGraph);
  document.querySelector<HTMLButtonElement>("#toggle-correction")?.addEventListener("click", () => {
    state.corrected = !state.corrected;
    announce(state.corrected ? "Weak association rejected. Counterfactual score applied." : "Association reinstated.");
    render();
  });
  bindFocusControls();
}

async function selectCase(caseId: string): Promise<void> {
  const entry = caseIndex.cases.find((item) => item.case_id === caseId);
  if (!entry) return;
  activeCase = await fetchJson<CaseDocument>(`./data/${entry.path}`);
  state.activeCaseId = caseId;
  state.snapshotIndex = Math.max(0, (activeCase.snapshots?.length ?? 1) - 1);
  state.corrected = false;
  state.selectedId = null;
  syncUrl();
  render();
  announce(`Loaded ${activeCase.title}`);
}

function currentAction(): Action {
  const action = state.corrected && activeCase.counterfactual
    ? activeCase.counterfactual.action
    : activeCase.decision.action;
  if (state.reviewOnly && action === "block" && activeCase.decision.matched_rule_ids.length === 0) {
    return "review";
  }
  return action;
}

function syncUrl(): void {
  const url = new URL(window.location.href);
  url.searchParams.set("mode", state.mode);
  url.searchParams.set("case", state.activeCaseId);
  window.history.replaceState({}, "", url);
}

function announce(message: string): void {
  const region = document.querySelector<HTMLElement>("#live-region");
  if (region) region.textContent = message;
}

function signedPercent(value: number): string {
  return `${value >= 0 ? "+" : ""}${percent(value)}`;
}

function compactNumber(value: number): string {
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

function labelAction(action: Action): string {
  return action === "step_up" ? "Step up" : action.charAt(0).toUpperCase() + action.slice(1);
}

function humanize(value: string): string {
  return value.replace(/^R_/, "").replaceAll("_", " ").toLowerCase().replace(/^./, (letter) => letter.toUpperCase());
}

function formatValue(value: unknown): string {
  if (typeof value === "number") return value >= 100 ? value.toFixed(0) : value.toFixed(2);
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return value == null ? "—" : String(value);
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: "UTC" }).format(new Date(value));
}

function formatTime(value: string): string {
  return new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone: "UTC" }).format(new Date(value));
}

function escapeHtml(value: string): string {
  return value.replace(/[&<>'"]/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[character] ?? character);
}

bootstrap().catch((error: unknown) => {
  const message = error instanceof Error ? error.message : String(error);
  app.innerHTML = `<main class="fatal-error"><p class="eyebrow">Demo unavailable</p><h1>The generated artifacts could not be loaded.</h1><p>${escapeHtml(message)}</p><code>Run the pipeline export command, then reload this page.</code></main>`;
});
