from __future__ import annotations

import csv
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import xgboost as xgb
from jsonschema import Draft202012Validator

from .builder import GRAPH_FEATURES, ROW_FEATURES
from .config import stable_id
from .io import safe_prepare_output, sha256_file, sql_path, write_json


def _iso(value: Any) -> str:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize("UTC")
    else:
        timestamp = timestamp.tz_convert("UTC")
    return timestamp.isoformat().replace("+00:00", "Z")


def _node_type(identifier: str) -> str:
    prefixes = {
        "acct_": "account",
        "tok_": "token",
        "dev_": "device",
        "ip_": "ip",
        "addr_": "address",
        "mrc_": "merchant",
        "term_": "terminal",
        "ben_": "beneficiary",
        "txn_": "transaction",
    }
    return next(
        (kind for prefix, kind in prefixes.items() if identifier.startswith(prefix)), "account"
    )


def _short_label(identifier: str) -> str:
    kind = _node_type(identifier).replace("_", " ").title()
    return f"{kind} {identifier[-5:].upper()}"


def _select_cases(frame: pd.DataFrame, count: int) -> pd.DataFrame:
    frame = frame.copy()
    frame["predicted_positive"] = frame.action.isin(["review", "block"])
    frame["case_type"] = np.select(
        [
            (frame.is_fraud == 1) & frame.predicted_positive,
            (frame.is_fraud == 0) & frame.predicted_positive,
            (frame.is_fraud == 1) & ~frame.predicted_positive,
        ],
        ["true_positive", "false_positive", "false_negative"],
        default="true_negative",
    )
    frame["lift"] = frame.graph_probability - frame.row_probability

    groups = [
        frame[(frame.case_type == "true_positive") & (frame.row_probability < 0.35)].sort_values(
            "lift", ascending=False
        ),
        frame[frame.case_type == "true_positive"].sort_values("graph_probability", ascending=False),
        frame[frame.case_type == "false_positive"].sort_values(
            "graph_probability", ascending=False
        ),
        frame[frame.case_type == "false_negative"].sort_values("graph_probability"),
        frame[(frame.is_fraud == 1) & (frame.row_probability >= 0.65)].sort_values(
            "row_probability", ascending=False
        ),
        frame.sort_values("lift", ascending=False),
    ]
    selected: list[str] = []
    quotas = [2, 3, 2, 1, 1, count]
    for group, quota in zip(groups, quotas):
        for identifier in group.transaction_id.head(quota * 4):
            if identifier not in selected:
                selected.append(identifier)
            if (
                len(selected) >= count
                or sum(item in set(group.transaction_id) for item in selected) >= quota
            ):
                break
        if len(selected) >= count:
            break
    if len(selected) < count:
        for identifier in frame.sort_values("graph_probability", ascending=False).transaction_id:
            if identifier not in selected:
                selected.append(identifier)
            if len(selected) == count:
                break
    order = {identifier: index for index, identifier in enumerate(selected[:count])}
    result = frame[frame.transaction_id.isin(order)].copy()
    result["case_order"] = result.transaction_id.map(order)
    return result.sort_values("case_order")


def _feature_contributions(
    model_path: Path, selected: pd.DataFrame, feature_names: list[str]
) -> dict[str, list[dict[str, Any]]]:
    booster = xgb.Booster()
    booster.load_model(model_path)
    matrix = xgb.DMatrix(selected[feature_names].fillna(0), feature_names=feature_names)
    values = booster.predict(matrix, pred_contribs=True)
    output: dict[str, list[dict[str, Any]]] = {}
    for row_index, transaction_id in enumerate(selected.transaction_id):
        items = []
        for index, feature in enumerate(feature_names):
            contribution = float(values[row_index, index])
            items.append(
                {
                    "feature": feature,
                    "value": float(selected.iloc[row_index][feature]),
                    "contribution": contribution,
                    "reason_code": _feature_reason(feature),
                }
            )
        items.sort(key=lambda item: abs(item["contribution"]), reverse=True)
        output[transaction_id] = items[:8]
    return output


def _feature_reason(feature: str) -> str | None:
    if feature.startswith("device"):
        return "DEVICE_SHARING"
    if feature.startswith("token"):
        return "TOKEN_REUSE"
    if feature.startswith("ip"):
        return "IP_VELOCITY"
    if feature.startswith("beneficiary"):
        return "BENEFICIARY_CONVERGENCE"
    if feature in {"component_pressure", "independent_evidence_families"}:
        return "COMPONENT_GROWTH"
    if feature in {"amount_to_account_mean", "device_new_to_account"}:
        return "RECOVERY_BEHAVIOR"
    return None


def _case_graph(
    connection: duckdb.DuckDBPyConnection,
    focal: pd.Series,
    seed: int,
    max_nodes: int,
    max_edges: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    focal_beneficiary = "" if pd.isna(focal.beneficiary_id) else str(focal.beneficiary_id)
    neighbors = connection.execute(
        """
        SELECT transaction_id, account_id, token_id, device_id, ip_id, merchant_id,
               beneficiary_id, event_time, decision_time, amount_minor, currency, initial_state
        FROM transactions
        WHERE transaction_id = ? OR device_id = ? OR ip_id = ?
           OR (beneficiary_id IS NOT NULL AND beneficiary_id = ?)
        ORDER BY CASE WHEN transaction_id = ? THEN 0 ELSE 1 END,
                 abs(epoch(event_time) - epoch(?::TIMESTAMP)), transaction_id
        LIMIT 42
        """,
        [
            focal.transaction_id,
            focal.device_id,
            focal.ip_id,
            focal_beneficiary,
            focal.transaction_id,
            _iso(focal.event_time),
        ],
    ).fetch_df()
    if neighbors.empty:
        neighbors = pd.DataFrame([focal])

    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[tuple[str, str, str], dict[str, Any]] = {}
    timeline: list[dict[str, Any]] = []

    def add_node(identifier: str | None, event_time: Any, *, focal_node: bool = False) -> None:
        if not identifier or identifier in nodes or len(nodes) >= max_nodes:
            return
        index = len(nodes)
        angle = index * 2.399963229728653
        radius = 90 + 24 * math.sqrt(index)
        nodes[identifier] = {
            "id": identifier,
            "entity_type": _node_type(identifier),
            "label": _short_label(identifier),
            "first_seen": _iso(event_time),
            "last_seen": _iso(event_time),
            "is_focal": focal_node,
            "known_risk_at_decision": False,
            "attributes": {"synthetic": True},
            "position": {
                "x": round(math.cos(angle) * radius, 2),
                "y": round(math.sin(angle) * radius, 2),
            },
        }

    def add_edge(
        source: str | None,
        target: str | None,
        edge_type: str,
        layer: str,
        event_time: Any,
        *,
        directed: bool = False,
        confidence: float = 1.0,
        resolution: str = "deterministic",
    ) -> None:
        if (
            not source
            or not target
            or source not in nodes
            or target not in nodes
            or len(edges) >= max_edges
        ):
            return
        key = (source, target, edge_type)
        if key in edges:
            return
        edge_id = stable_id("edge", ":".join(key), seed)
        event_id = stable_id("evt", ":".join(key), seed)
        edges[key] = {
            "id": edge_id,
            "source": source,
            "target": target,
            "edge_type": edge_type,
            "graph_layer": layer,
            "directed": directed,
            "event_time": _iso(event_time),
            "discovered_at": _iso(event_time),
            "valid_from": _iso(event_time),
            "valid_to": None,
            "confidence": confidence,
            "decayed_weight": round(confidence * 0.96, 4),
            "provenance_event_id": event_id,
            "provenance_type": "synthetic_transaction_event",
            "resolution_method": resolution,
            "review_status": "unreviewed",
            "reviewer_id": None,
            "reviewed_at": None,
        }

    focal_txn_id = focal.transaction_id
    add_node(focal_txn_id, focal.event_time, focal_node=True)
    for row in neighbors.itertuples(index=False):
        account = str(row.account_id)
        device_id = None if pd.isna(row.device_id) else str(row.device_id)
        token_id = None if pd.isna(row.token_id) else str(row.token_id)
        ip_id = None if pd.isna(row.ip_id) else str(row.ip_id)
        merchant_id = None if pd.isna(row.merchant_id) else str(row.merchant_id)
        beneficiary_id = None if pd.isna(row.beneficiary_id) else str(row.beneficiary_id)
        add_node(account, row.event_time, focal_node=account == focal.account_id)
        add_node(device_id, row.event_time)
        add_node(token_id, row.event_time)
        add_node(ip_id, row.event_time)
        add_node(merchant_id, row.event_time)
        add_node(beneficiary_id, row.event_time)
        add_edge(account, device_id, "used_device", "identity", row.event_time)
        add_edge(account, token_id, "used_token", "identity", row.event_time)
        add_edge(
            account,
            ip_id,
            "used_ip",
            "behavior",
            row.event_time,
            confidence=0.72,
            resolution="probabilistic",
        )
        add_edge(account, merchant_id, "paid_merchant", "money_flow", row.event_time, directed=True)
        add_edge(
            account,
            beneficiary_id,
            "sent_to_beneficiary",
            "money_flow",
            row.event_time,
            directed=True,
        )
        if row.transaction_id == focal_txn_id:
            add_edge(focal_txn_id, account, "initiated_by", "behavior", row.event_time)
        timeline.append(
            {
                "event_id": stable_id("evt", row.transaction_id, seed),
                "event_type": "authorization_attempt",
                "event_time": _iso(row.event_time),
                "discovered_at": _iso(row.event_time),
                "label": f"{row.initial_state.replace('_', ' ').title()} {row.currency} {row.amount_minor / 100:,.2f}",
                "node_ids": [item for item in (account, device_id, merchant_id) if item in nodes],
                "edge_ids": [],
            }
        )

    evidence_paths: list[dict[str, Any]] = []
    focal_account = focal.account_id
    focal_edges = [edge for edge in edges.values() if edge["source"] == focal_account]
    for first in focal_edges:
        shared = first["target"]
        second = next(
            (
                edge
                for edge in edges.values()
                if edge["target"] == shared and edge["source"] != focal_account
            ),
            None,
        )
        if second:
            evidence_paths.append(
                {
                    "path_id": f"path_{len(evidence_paths) + 1}",
                    "node_ids": [focal_account, shared, second["source"]],
                    "edge_ids": [first["id"], second["id"]],
                    "reason_codes": [
                        "DEVICE_SHARING" if first["edge_type"] == "used_device" else "IP_VELOCITY"
                    ],
                    "independent_evidence_families": max(
                        1, min(4, int(focal.independent_evidence_families))
                    ),
                    "total_cost": round(
                        -math.log(max(first["decayed_weight"], 0.000001))
                        - math.log(max(second["decayed_weight"], 0.000001)),
                        4,
                    ),
                }
            )
        if len(evidence_paths) == 3:
            break
    if not evidence_paths:
        fallback = next((edge for edge in focal_edges if edge["target"] in nodes), None)
        if fallback:
            evidence_paths.append(
                {
                    "path_id": "path_1",
                    "node_ids": [focal_account, fallback["target"]],
                    "edge_ids": [fallback["id"]],
                    "reason_codes": ["EDGE_CONFIDENCE_LIMIT"],
                    "independent_evidence_families": 1,
                    "total_cost": round(-math.log(max(fallback["decayed_weight"], 0.000001)), 4),
                }
            )

    return (
        list(nodes.values()),
        list(edges.values()),
        evidence_paths,
        sorted(timeline, key=lambda item: item["event_time"]),
    )


def export_demo(
    data_path: str | Path,
    features_path: str | Path,
    models_path: str | Path,
    output_path: str | Path,
    *,
    project_root: str | Path,
    schemas_path: str | Path,
    cases: int = 12,
    max_nodes: int = 300,
    max_edges: int = 1_000,
    overwrite: bool = True,
) -> dict[str, Any]:
    data = Path(data_path).resolve()
    features_root = Path(features_path).resolve()
    features_file = features_root / "features.parquet" if features_root.is_dir() else features_root
    models = Path(models_path).resolve()
    output = safe_prepare_output(output_path, overwrite=overwrite, project_root=Path(project_root))
    (output / "cases").mkdir(parents=True)
    (output / "charts").mkdir(parents=True)

    dataset_manifest_path = data / "dataset-manifest.json"
    dataset_manifest = json.loads(dataset_manifest_path.read_text(encoding="utf-8"))
    model_manifest = json.loads((models / "model-manifest.json").read_text(encoding="utf-8"))
    model_metrics = json.loads((models / "model-metrics.json").read_text(encoding="utf-8"))
    seed = int(dataset_manifest["seed"])

    connection = duckdb.connect()
    connection.execute(
        f"CREATE VIEW transactions AS SELECT * FROM read_parquet('{sql_path(data / 'transactions' / '**' / '*.parquet')}', hive_partitioning=true)"
    )
    connection.execute(
        f"CREATE VIEW truth AS SELECT * FROM read_parquet('{sql_path(data / 'restricted_truth' / '*.parquet')}')"
    )
    connection.execute(
        f"CREATE VIEW labels AS SELECT * FROM read_parquet('{sql_path(data / 'labels' / '**' / '*.parquet')}', hive_partitioning=true)"
    )
    feature_columns = ROW_FEATURES + GRAPH_FEATURES
    joined = connection.execute(
        f"""
        SELECT f.*, p.row_probability, p.graph_probability, p.action,
               p.matched_rule_ids_json, p.reason_codes_json,
               t.is_malicious_truth, t.archetype_truth, t.campaign_id_truth,
               (SELECT min(discovered_at) FROM labels l WHERE l.transaction_id=f.transaction_id) AS label_discovered_at
        FROM read_parquet('{sql_path(features_file)}') f
        JOIN read_parquet('{sql_path(models / "predictions.parquet")}') p USING (transaction_id)
        LEFT JOIN truth t USING (transaction_id)
        WHERE f.split = 'test'
        """
    ).fetch_df()
    selected = _select_cases(joined, cases)
    contributions = _feature_contributions(models / "graph-model.json", selected, feature_columns)

    case_documents: list[dict[str, Any]] = []
    for case_index, (_, focal) in enumerate(selected.iterrows(), start=1):
        case_id = stable_id("case", focal.transaction_id, seed)
        nodes, edges, evidence_paths, timeline = _case_graph(
            connection, focal, seed, max_nodes, max_edges
        )
        reasons = json.loads(focal.reason_codes_json)
        if not reasons:
            reasons = [
                "COMPONENT_GROWTH"
                if focal.graph_probability > focal.row_probability
                else "EDGE_CONFIDENCE_LIMIT"
            ]
        matched_rules = json.loads(focal.matched_rule_ids_json)
        label_state = (
            "confirmed_fraud"
            if focal.is_fraud
            else "non_fraud_dispute"
            if focal.is_disputed
            else "legitimate"
        )
        title = _case_title(focal, case_index)
        document: dict[str, Any] = {
            "schema_version": "1.0.0",
            "case_id": case_id,
            "title": title,
            "summary": _case_summary(focal, reasons),
            "case_type": focal.case_type,
            "focal_transaction_id": focal.transaction_id,
            "decision_time": _iso(focal.decision_time),
            "label_view": "mature_retrospective",
            "evaluation": {
                "label_state": label_state,
                "archetype": focal.archetype_truth if pd.notna(focal.archetype_truth) else None,
                "confounder": "shared_infrastructure"
                if focal.case_type == "false_positive"
                else None,
                "label_discovered_at": _iso(focal.label_discovered_at)
                if pd.notna(focal.label_discovered_at)
                else None,
            },
            "scores": {
                "row_probability": float(focal.row_probability),
                "graph_probability": float(focal.graph_probability),
                "row_model_version": model_manifest["row_model_version"],
                "graph_model_version": model_manifest["graph_model_version"],
                "feature_set_version": model_manifest["feature_set_version"],
            },
            "decision": {
                "decision_id": stable_id("dec", focal.transaction_id, seed),
                "action": focal.action,
                "policy_version": "hybrid-policy-1.0.0",
                "reason_codes": reasons,
                "matched_rule_ids": matched_rules,
                "suppressed_rule_ids": ["R_CARD_TEST_10M"]
                if focal.case_type == "false_positive" and "R_CARD_TEST_10M" in matched_rules
                else [],
                "policy_trace": _policy_trace(focal, matched_rules),
            },
            "nodes": nodes,
            "edges": edges,
            "evidence_paths": evidence_paths,
            "timeline": timeline,
            "feature_contributions": contributions[focal.transaction_id],
            "snapshots": _snapshots(focal, nodes, edges),
        }
        correction_edge = next(
            (edge for edge in edges if edge["resolution_method"] == "probabilistic"), None
        )
        if correction_edge:
            counterfactual_probability = max(
                float(focal.row_probability), float(focal.graph_probability) * 0.42
            )
            document["counterfactual"] = {
                "edge_id": correction_edge["id"],
                "operation": "reject",
                "graph_probability": counterfactual_probability,
                "action": _counterfactual_action(counterfactual_probability),
                "reason_codes": [reason for reason in reasons if reason != "IP_VELOCITY"],
                "evidence_path_ids": [
                    path["path_id"]
                    for path in evidence_paths
                    if correction_edge["id"] not in path["edge_ids"]
                ],
                "feature_deltas": [
                    {
                        "feature": "ip_accounts_24h",
                        "value": 0.0,
                        "contribution": -abs(
                            next(
                                (
                                    item["contribution"]
                                    for item in contributions[focal.transaction_id]
                                    if item["feature"] == "ip_accounts_24h"
                                ),
                                0.05,
                            )
                        ),
                        "reason_code": "IP_VELOCITY",
                    }
                ],
            }
        case_path = output / "cases" / f"{case_id}.json"
        write_json(case_path, document)
        case_documents.append(document)

    portfolio = {
        "schema_version": "1.0.0",
        "synthetic": True,
        "dataset_id": dataset_manifest["dataset_id"],
        "activity_start": dataset_manifest["activity_start"],
        "activity_end": dataset_manifest["activity_end"],
        "transactions": dataset_manifest["row_counts"]["transactions"],
        "confirmed_fraud": dataset_manifest["row_counts"]["confirmed_fraud"],
        "disputes": dataset_manifest["row_counts"]["disputes"],
        "confirmed_fraud_rate": dataset_manifest["row_counts"]["confirmed_fraud"]
        / dataset_manifest["row_counts"]["transactions"],
        "dispute_rate": dataset_manifest["row_counts"]["disputes"]
        / dataset_manifest["row_counts"]["transactions"],
        "review_capacity": 0.005,
        "cost_assumptions": {
            "review_usd": 8.0,
            "step_up_usd": 1.2,
            "false_positive_usd": 38.0,
            "fraud_loss_multiplier": 1.35,
        },
    }
    write_json(output / "portfolio-summary.json", portfolio)
    write_json(output / "model-metrics.json", model_metrics)
    case_index_document = {
        "schema_version": "1.0.0",
        "cases": [
            {
                "case_id": document["case_id"],
                "title": document["title"],
                "case_type": document["case_type"],
                "action": document["decision"]["action"],
                "graph_probability": document["scores"]["graph_probability"],
                "probability_lift": document["scores"]["graph_probability"]
                - document["scores"]["row_probability"],
                "reason_code": document["decision"]["reason_codes"][0],
                "archetype": document["evaluation"]["archetype"],
                "label_state": document["evaluation"]["label_state"],
                "event_time": document["timeline"][0]["event_time"]
                if document["timeline"]
                else document["decision_time"],
                "path": f"cases/{document['case_id']}.json",
            }
            for document in case_documents
        ],
    }
    write_json(output / "case-index.json", case_index_document)
    _write_curve_csv(output / "charts" / "precision-recall.csv", model_metrics)

    generated_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    manifest = {
        "schema_version": "1.0.0",
        "artifact_version": "demo-1.0.0",
        "dataset": {
            "dataset_id": dataset_manifest["dataset_id"],
            "profile_name": dataset_manifest["profile_name"],
            "profile_sha256": dataset_manifest["profile_sha256"],
            "seed": dataset_manifest["seed"],
            "activity_start": dataset_manifest["activity_start"],
            "activity_end": dataset_manifest["activity_end"],
            "observation_end": dataset_manifest["observation_end"],
            "manifest_sha256": sha256_file(dataset_manifest_path),
        },
        "models": {
            "row_model_version": model_manifest["row_model_version"],
            "graph_model_version": model_manifest["graph_model_version"],
            "feature_set_version": model_manifest["feature_set_version"],
            "metrics_file": "model-metrics.json",
        },
        "policy_version": "hybrid-policy-1.0.0",
        "generated_at": generated_at,
        "files": {
            "portfolio_summary": "portfolio-summary.json",
            "model_metrics": "model-metrics.json",
            "case_index": "case-index.json",
        },
        "cases": [
            {
                "case_id": document["case_id"],
                "title": document["title"],
                "path": f"cases/{document['case_id']}.json",
                "sha256": sha256_file(output / "cases" / f"{document['case_id']}.json"),
            }
            for document in case_documents
        ],
    }
    write_json(output / "manifest.json", manifest)
    _validate_exports(output, Path(schemas_path))
    connection.close()
    return {
        "manifest": str(output / "manifest.json"),
        "cases": len(case_documents),
        "nodes": sum(len(case["nodes"]) for case in case_documents),
        "edges": sum(len(case["edges"]) for case in case_documents),
    }


def _case_title(focal: pd.Series, index: int) -> str:
    archetype = focal.archetype_truth if pd.notna(focal.archetype_truth) else None
    if archetype:
        return f"{archetype.replace('_', ' ').title()} · Case {index:02d}"
    if focal.case_type == "false_positive":
        return f"Shared infrastructure · Case {index:02d}"
    return f"Relationship review · Case {index:02d}"


def _case_summary(focal: pd.Series, reasons: list[str]) -> str:
    lift = float(focal.graph_probability - focal.row_probability)
    direction = "raised" if lift >= 0 else "reduced"
    reason = reasons[0].replace("_", " ").lower()
    return (
        f"Graph context {direction} risk by {abs(lift):.1%}. The leading evidence family is {reason}. "
        "All entities and outcomes are synthetic."
    )


def _policy_trace(focal: pd.Series, rules: list[str]) -> list[str]:
    trace = [
        f"Row model produced {focal.row_probability:.3f}",
        f"Graph model produced {focal.graph_probability:.3f}",
    ]
    if rules:
        trace.append("Matched " + ", ".join(rules))
    trace.append(f"Hybrid policy selected {focal.action}")
    return trace


def _counterfactual_action(probability: float) -> str:
    if probability >= 0.65:
        return "review"
    if probability >= 0.35:
        return "step_up"
    return "allow"


def _snapshots(
    focal: pd.Series, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    ordered_edges = sorted(edges, key=lambda edge: edge["event_time"])
    checkpoints = [0.34, 0.67, 1.0]
    output = []
    for index, portion in enumerate(checkpoints):
        edge_count = max(1, round(len(ordered_edges) * portion)) if ordered_edges else 0
        visible_edges = ordered_edges[:edge_count]
        visible_nodes = {
            identifier for edge in visible_edges for identifier in (edge["source"], edge["target"])
        }
        visible_nodes.add(focal.transaction_id)
        probability = float(
            focal.row_probability + (focal.graph_probability - focal.row_probability) * portion
        )
        output.append(
            {
                "at": _iso(focal.event_time + pd.Timedelta(seconds=index)),
                "visible_node_ids": [node["id"] for node in nodes if node["id"] in visible_nodes],
                "visible_edge_ids": [edge["id"] for edge in visible_edges],
                "graph_probability": probability,
                "action": _counterfactual_action(probability)
                if probability < 0.98
                else focal.action,
            }
        )
    return output


def _write_curve_csv(path: Path, metrics: dict[str, Any]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["model", "precision", "recall", "threshold"])
        writer.writeheader()
        for model in metrics["models"]:
            for point in model["pr_curve"]:
                writer.writerow({"model": model["model_id"], **point})


def _validate_exports(output: Path, schemas: Path) -> None:
    manifest_schema = json.loads((schemas / "manifest.schema.json").read_text(encoding="utf-8"))
    case_schema = json.loads((schemas / "case.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(manifest_schema)
    Draft202012Validator.check_schema(case_schema)
    Draft202012Validator(manifest_schema).validate(
        json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    )
    validator = Draft202012Validator(case_schema)
    for case_file in (output / "cases").glob("*.json"):
        validator.validate(json.loads(case_file.read_text(encoding="utf-8")))
