import type { Action, CaseDocument, EvidencePath, FeatureContribution } from "./types";

export const STEP_UP_THRESHOLD = 0.35;
export const REVIEW_THRESHOLD = 0.65;
export const MODEL_BLOCK_THRESHOLD = 0.98;

export interface RecommendationExplanation {
  label: string;
  summary: string;
  scoreDirection: "raised" | "reduced" | "unchanged";
  scoreDelta: number;
  paths: EvidencePath[];
  evidenceFamilies: number;
  riskFactors: FeatureContribution[];
  offsetFactors: FeatureContribution[];
}

export function activeEvidencePaths(document: CaseDocument, corrected: boolean): EvidencePath[] {
  if (!corrected || !document.counterfactual) return document.evidence_paths;
  const retained = new Set(document.counterfactual.evidence_path_ids);
  return document.evidence_paths.filter((path) => retained.has(path.path_id));
}

export function explainRecommendation(
  document: CaseDocument,
  action: Action,
  corrected: boolean,
): RecommendationExplanation {
  const score = corrected && document.counterfactual
    ? document.counterfactual.graph_probability
    : document.scores.graph_probability;
  const delta = score - document.scores.row_probability;
  const paths = activeEvidencePaths(document, corrected);
  const evidenceFamilies = paths.reduce(
    (maximum, path) => Math.max(maximum, path.independent_evidence_families),
    0,
  );
  const matchedRules = document.decision.matched_rule_ids;

  let label: string;
  let summary: string;
  if (action === "block") {
    label = "Simulated fraud block";
    summary = matchedRules.length > 0
      ? `A verified control (${matchedRules.join(", ")}) requires a block.`
      : `The graph score is at least 98%, and ${evidenceFamilies} independent evidence families support the simulated block.`;
  } else if (action === "review") {
    label = "Fraud review recommended";
    summary = matchedRules.length > 0
      ? `The matched control (${matchedRules.join(", ")}) requires analyst review.`
      : "The graph score is at or above the 65% review threshold.";
  } else if (action === "step_up") {
    label = "Additional verification recommended";
    summary = "The graph score is between the 35% step-up threshold and the 65% review threshold.";
  } else {
    label = "No fraud escalation";
    summary = "The graph score is below the 35% step-up threshold, and no higher-severity control matched.";
  }

  const sortedContributions = [...document.feature_contributions].sort(
    (left, right) => Math.abs(right.contribution) - Math.abs(left.contribution),
  );

  return {
    label,
    summary,
    scoreDirection: delta > 0.0005 ? "raised" : delta < -0.0005 ? "reduced" : "unchanged",
    scoreDelta: delta,
    paths,
    evidenceFamilies,
    riskFactors: sortedContributions.filter((item) => item.contribution > 0).slice(0, 3),
    offsetFactors: sortedContributions.filter((item) => item.contribution < 0).slice(0, 2),
  };
}
