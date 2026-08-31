import { describe, expect, it } from "vitest";

import { activeEvidencePaths, explainRecommendation } from "./evidence";
import type { CaseDocument } from "./types";

function caseDocument(): CaseDocument {
  return {
    scores: {
      row_probability: 0.2,
      graph_probability: 0.72,
    },
    decision: {
      matched_rule_ids: [],
    },
    evidence_paths: [
      {
        path_id: "path_1",
        node_ids: ["account_1", "device_1", "account_2"],
        edge_ids: ["edge_1", "edge_2"],
        reason_codes: ["DEVICE_SHARING"],
        independent_evidence_families: 2,
        total_cost: 0.1,
      },
      {
        path_id: "path_2",
        node_ids: ["account_1", "ip_1", "account_3"],
        edge_ids: ["edge_3", "edge_4"],
        reason_codes: ["IP_VELOCITY"],
        independent_evidence_families: 2,
        total_cost: 0.2,
      },
    ],
    feature_contributions: [
      { feature: "device_accounts_30d", value: 7, contribution: 0.4, reason_code: "DEVICE_SHARING" },
      { feature: "account_age", value: 400, contribution: -0.2, reason_code: null },
    ],
    counterfactual: {
      edge_id: "edge_3",
      operation: "reject",
      graph_probability: 0.18,
      action: "allow",
      reason_codes: ["DEVICE_SHARING"],
      evidence_path_ids: ["path_1"],
      feature_deltas: [],
    },
  } as unknown as CaseDocument;
}

describe("recommendation evidence", () => {
  it("explains a review from the graph score and retained paths", () => {
    const explanation = explainRecommendation(caseDocument(), "review", false);

    expect(explanation.label).toBe("Fraud review recommended");
    expect(explanation.summary).toContain("65% review threshold");
    expect(explanation.scoreDirection).toBe("raised");
    expect(explanation.evidenceFamilies).toBe(2);
    expect(explanation.paths).toHaveLength(2);
  });

  it("removes a rejected path from the counterfactual explanation", () => {
    const document = caseDocument();
    const paths = activeEvidencePaths(document, true);
    const explanation = explainRecommendation(document, "allow", true);

    expect(paths.map((path) => path.path_id)).toEqual(["path_1"]);
    expect(explanation.label).toBe("No fraud escalation");
    expect(explanation.scoreDirection).toBe("reduced");
  });
});
