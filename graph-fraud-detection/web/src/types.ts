export type Action = "allow" | "step_up" | "review" | "block";
export type GraphLayer = "identity" | "money_flow" | "behavior";

export interface Manifest {
  schema_version: string;
  artifact_version: string;
  dataset: {
    dataset_id: string;
    profile_name: string;
    seed: number;
    activity_start: string;
    activity_end: string;
  };
  models: {
    row_model_version: string;
    graph_model_version: string;
    feature_set_version: string;
  };
  policy_version: string;
  generated_at: string;
  cases: Array<{ case_id: string; title: string; path: string }>;
}

export interface PortfolioSummary {
  schema_version: string;
  synthetic: boolean;
  dataset_id: string;
  activity_start: string;
  activity_end: string;
  transactions: number;
  confirmed_fraud: number;
  disputes: number;
  confirmed_fraud_rate: number;
  dispute_rate: number;
  review_capacity: number;
}

export interface ModelMetric {
  model_id: "row" | "graph";
  model_version: string;
  transactions: number;
  positives: number;
  prevalence: number;
  average_precision: number;
  roc_auc: number;
  brier_score: number;
  pr_curve: Array<{ precision: number; recall: number; threshold: number }>;
  review_capacity: Record<
    string,
    { reviewed: number; true_positives: number; precision: number; recall: number }
  >;
}

export interface ModelMetrics {
  schema_version: string;
  label_view: string;
  models: ModelMetric[];
  comparison: {
    average_precision_ratio: number;
    recall_at_0_5pct_lift: number;
    acceptance_pr_auc_ratio: boolean;
    acceptance_recall_lift: boolean;
  };
}

export interface CaseIndexEntry {
  case_id: string;
  title: string;
  case_type: string;
  action: Action;
  graph_probability: number;
  probability_lift: number;
  reason_code: string;
  archetype: string | null;
  label_state: string;
  event_time: string;
  path: string;
}

export interface CaseIndex {
  schema_version: string;
  cases: CaseIndexEntry[];
}

export interface GraphNode {
  id: string;
  entity_type: string;
  label: string;
  first_seen: string;
  last_seen: string;
  is_focal: boolean;
  known_risk_at_decision: boolean;
  attributes: Record<string, unknown>;
  position: { x: number; y: number };
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  edge_type: string;
  graph_layer: GraphLayer;
  directed: boolean;
  event_time: string;
  discovered_at: string;
  valid_from: string;
  valid_to: string | null;
  confidence: number;
  decayed_weight: number;
  provenance_event_id: string;
  provenance_type: string;
  resolution_method: string;
  review_status: string;
  reviewer_id: string | null;
  reviewed_at: string | null;
}

export interface EvidencePath {
  path_id: string;
  node_ids: string[];
  edge_ids: string[];
  reason_codes: string[];
  independent_evidence_families: number;
  total_cost: number;
}

export interface FeatureContribution {
  feature: string;
  value: number | string | boolean | null;
  contribution: number;
  reason_code: string | null;
}

export interface CaseDocument {
  schema_version: string;
  case_id: string;
  title: string;
  summary: string;
  case_type: string;
  focal_transaction_id: string;
  decision_time: string;
  label_view: string;
  evaluation: {
    label_state: string;
    archetype: string | null;
    confounder: string | null;
    label_discovered_at: string | null;
  };
  scores: {
    row_probability: number;
    graph_probability: number;
    row_model_version: string;
    graph_model_version: string;
    feature_set_version: string;
  };
  decision: {
    decision_id: string;
    action: Action;
    policy_version: string;
    reason_codes: string[];
    matched_rule_ids: string[];
    suppressed_rule_ids: string[];
    policy_trace: string[];
  };
  nodes: GraphNode[];
  edges: GraphEdge[];
  evidence_paths: EvidencePath[];
  timeline: Array<{
    event_id: string;
    event_type: string;
    event_time: string;
    discovered_at: string;
    label: string;
    node_ids?: string[];
    edge_ids?: string[];
  }>;
  feature_contributions: FeatureContribution[];
  snapshots?: Array<{
    at: string;
    visible_node_ids: string[];
    visible_edge_ids: string[];
    graph_probability: number;
    action: Action;
  }>;
  counterfactual?: {
    edge_id: string;
    operation: "reject" | "reinstate";
    graph_probability: number;
    action: Action;
    reason_codes: string[];
    evidence_path_ids: string[];
    feature_deltas: FeatureContribution[];
  };
}

export interface GraphFilters {
  layers: Set<GraphLayer>;
  confidence: number;
  snapshotIndex: number;
  evidenceOnly: boolean;
  corrected: boolean;
}

