from __future__ import annotations

import hashlib
import json
import pickle
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    precision_recall_curve,
    roc_auc_score,
)

from .builder import GRAPH_FEATURES, ROW_FEATURES
from .io import safe_prepare_output, sha256_file, sql_path, write_json


def _metric_record(y_true: np.ndarray, probability: np.ndarray) -> dict[str, Any]:
    precision, recall, thresholds = precision_recall_curve(y_true, probability)
    indexes = np.unique(np.linspace(0, len(precision) - 1, min(160, len(precision))).astype(int))
    curve = [
        {
            "precision": round(float(precision[index]), 6),
            "recall": round(float(recall[index]), 6),
            "threshold": (
                round(float(thresholds[min(index, len(thresholds) - 1)]), 6)
                if len(thresholds)
                else 0.0
            ),
        }
        for index in indexes
    ]
    positives = int(y_true.sum())
    return {
        "transactions": len(y_true),
        "positives": positives,
        "prevalence": float(positives / max(len(y_true), 1)),
        "average_precision": float(average_precision_score(y_true, probability))
        if positives
        else 0.0,
        "roc_auc": float(roc_auc_score(y_true, probability))
        if 0 < positives < len(y_true)
        else 0.5,
        "brier_score": float(brier_score_loss(y_true, probability)),
        "pr_curve": curve,
        "review_capacity": {
            f"{capacity:.4f}": _at_capacity(y_true, probability, capacity)
            for capacity in (0.001, 0.0025, 0.005, 0.01, 0.02)
        },
    }


def _at_capacity(y_true: np.ndarray, probability: np.ndarray, capacity: float) -> dict[str, Any]:
    count = max(1, round(len(y_true) * capacity))
    selected = np.argpartition(probability, -count)[-count:]
    true_positives = int(y_true[selected].sum())
    positives = int(y_true.sum())
    return {
        "reviewed": int(count),
        "true_positives": true_positives,
        "precision": float(true_positives / count),
        "recall": float(true_positives / positives) if positives else 0.0,
    }


def _training_sample(frame: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, np.ndarray]:
    positives = frame[frame.is_fraud == 1]
    negatives = frame[frame.is_fraud == 0]
    if positives.empty:
        raise ValueError("Training split contains no confirmed fraud labels")
    desired_negatives = min(len(negatives), len(positives) * 4)
    sampled_negatives = negatives.sample(n=desired_negatives, random_state=seed, replace=False)
    sampled = pd.concat([positives, sampled_negatives], ignore_index=True).sample(
        frac=1, random_state=seed
    )
    negative_weight = len(negatives) / max(len(sampled_negatives), 1)
    weights = np.where(sampled.is_fraud.to_numpy() == 1, 1.0, negative_weight)
    return sampled, weights


def _model(seed: int) -> xgb.XGBClassifier:
    return xgb.XGBClassifier(
        n_estimators=600,
        max_depth=6,
        learning_rate=0.05,
        min_child_weight=10,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_lambda=2.0,
        reg_alpha=0.1,
        eval_metric="aucpr",
        tree_method="hist",
        random_state=seed,
        n_jobs=-1,
        early_stopping_rounds=40,
    )


def _fit_one(
    train: pd.DataFrame,
    validation: pd.DataFrame,
    features: list[str],
    weights: np.ndarray,
    seed: int,
) -> tuple[xgb.XGBClassifier, IsotonicRegression]:
    model = _model(seed)
    model.fit(
        train[features].fillna(0),
        train.is_fraud,
        sample_weight=weights,
        eval_set=[(validation[features].fillna(0), validation.is_fraud)],
        verbose=False,
    )
    raw_validation = model.predict_proba(validation[features].fillna(0))[:, 1]
    calibrator = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
    calibrator.fit(raw_validation, validation.is_fraud)
    return model, calibrator


def _rules(frame: pd.DataFrame) -> tuple[list[list[str]], list[list[str]]]:
    matches: list[list[str]] = []
    reasons: list[list[str]] = []
    for row in frame.itertuples(index=False):
        row_rules: list[str] = []
        row_reasons: list[str] = []
        if row.device_txn_10m >= 20 and row.token_accounts_90d >= 8:
            row_rules.append("R_CARD_TEST_10M")
            row_reasons.extend(["DEVICE_SHARING", "TOKEN_REUSE"])
        if row.beneficiary_accounts_30d >= 8 and row.beneficiary_txn_24h >= 8:
            row_rules.append("R_BENEFICIARY_CONVERGENCE_24H")
            row_reasons.append("BENEFICIARY_CONVERGENCE")
        if row.device_new_to_account and row.amount_to_account_mean >= 5 and row.amount_usd >= 250:
            row_rules.append("R_ATO_RECOVERY_SPEND_1H")
            row_reasons.append("RECOVERY_BEHAVIOR")
        if row.independent_evidence_families >= 3:
            row_reasons.append("COMPONENT_GROWTH")
        matches.append(sorted(set(row_rules)))
        reasons.append(sorted(set(row_reasons)))
    return matches, reasons


def _policy(probability: float, evidence_families: int, rules: list[str]) -> str:
    if "R_CARD_TEST_10M" in rules and probability >= 0.98:
        return "block"
    if probability >= 0.98 and evidence_families >= 2:
        return "block"
    if rules or probability >= 0.65:
        return "review"
    if probability >= 0.35:
        return "step_up"
    return "allow"


def train_models(
    features_path: str | Path,
    output_path: str | Path,
    *,
    project_root: str | Path,
    seed: int = 20260910,
    overwrite: bool = True,
) -> dict[str, Any]:
    features_file = Path(features_path).resolve()
    if features_file.is_dir():
        features_file = features_file / "features.parquet"
    if not features_file.exists():
        raise FileNotFoundError(f"Features not found: {features_file}")
    output = safe_prepare_output(output_path, overwrite=overwrite, project_root=Path(project_root))

    columns = [
        "transaction_id",
        "split",
        "is_fraud",
        "is_disputed",
        *ROW_FEATURES,
        *GRAPH_FEATURES,
    ]
    connection = duckdb.connect()
    frame = connection.execute(
        f"SELECT {', '.join(columns)} FROM read_parquet('{sql_path(features_file)}') ORDER BY transaction_id"
    ).fetch_df()
    connection.close()

    training_natural = frame[frame.split == "train"].copy()
    validation = frame[frame.split == "validation"].copy()
    test = frame[frame.split == "test"].copy()
    sampled, weights = _training_sample(training_natural, seed)
    if validation.is_fraud.sum() == 0 or test.is_fraud.sum() == 0:
        raise ValueError("Validation and test splits each require at least one positive label")

    row_model, row_calibrator = _fit_one(sampled, validation, ROW_FEATURES, weights, seed)
    all_features = ROW_FEATURES + GRAPH_FEATURES
    graph_model, graph_calibrator = _fit_one(sampled, validation, all_features, weights, seed + 1)

    row_raw = row_model.predict_proba(frame[ROW_FEATURES].fillna(0))[:, 1]
    graph_raw = graph_model.predict_proba(frame[all_features].fillna(0))[:, 1]
    row_probability = np.asarray(row_calibrator.predict(row_raw), dtype=float)
    graph_probability = np.asarray(graph_calibrator.predict(graph_raw), dtype=float)

    matches, reasons = _rules(frame)
    actions = [
        _policy(probability, int(evidence), rules)
        for probability, evidence, rules in zip(
            graph_probability, frame.independent_evidence_families.to_numpy(), matches
        )
    ]

    predictions = pd.DataFrame(
        {
            "transaction_id": frame.transaction_id,
            "split": frame.split,
            "is_fraud": frame.is_fraud.astype("int8"),
            "is_disputed": frame.is_disputed.astype("int8"),
            "row_probability": row_probability,
            "graph_probability": graph_probability,
            "action": actions,
            "matched_rule_ids_json": [json.dumps(value) for value in matches],
            "reason_codes_json": [json.dumps(value) for value in reasons],
            "row_model_version": "row-xgb-1.0.0",
            "graph_model_version": "graph-xgb-1.0.0",
            "feature_set_version": "1.0.0",
        }
    )
    predictions_path = output / "predictions.parquet"
    predictions.to_parquet(predictions_path, index=False, compression="zstd")

    row_model.save_model(output / "row-model.json")
    graph_model.save_model(output / "graph-model.json")
    with (output / "row-calibrator.pkl").open("wb") as handle:
        pickle.dump(row_calibrator, handle)
    with (output / "graph-calibrator.pkl").open("wb") as handle:
        pickle.dump(graph_calibrator, handle)

    test_mask = frame.split.to_numpy() == "test"
    y_test = frame.loc[test_mask, "is_fraud"].to_numpy(dtype=int)
    row_metrics = _metric_record(y_test, row_probability[test_mask])
    graph_metrics = _metric_record(y_test, graph_probability[test_mask])
    row_ap = row_metrics["average_precision"]
    graph_ap = graph_metrics["average_precision"]
    row_recall = row_metrics["review_capacity"]["0.0050"]["recall"]
    graph_recall = graph_metrics["review_capacity"]["0.0050"]["recall"]
    metrics = {
        "schema_version": "1.0.0",
        "label_view": "mature_retrospective",
        "models": [
            {"model_id": "row", "model_version": "row-xgb-1.0.0", **row_metrics},
            {"model_id": "graph", "model_version": "graph-xgb-1.0.0", **graph_metrics},
        ],
        "comparison": {
            "average_precision_ratio": float(graph_ap / max(row_ap, 1e-12)),
            "recall_at_0_5pct_lift": float(graph_recall - row_recall),
            "acceptance_pr_auc_ratio": graph_ap >= 1.25 * row_ap,
            "acceptance_recall_lift": graph_recall - row_recall >= 0.15,
        },
    }
    write_json(output / "model-metrics.json", metrics)

    manifest = {
        "schema_version": "1.0.0",
        "row_model_version": "row-xgb-1.0.0",
        "graph_model_version": "graph-xgb-1.0.0",
        "feature_set_version": "1.0.0",
        "row_features": ROW_FEATURES,
        "graph_features": GRAPH_FEATURES,
        "seed": seed,
        "train_rows_natural": len(training_natural),
        "train_rows_sampled": len(sampled),
        "validation_rows": len(validation),
        "test_rows": len(test),
        "positive_rate_natural": float(training_natural.is_fraud.mean()),
        "files": {},
    }
    for filename in (
        "row-model.json",
        "graph-model.json",
        "row-calibrator.pkl",
        "graph-calibrator.pkl",
        "predictions.parquet",
        "model-metrics.json",
    ):
        manifest["files"][filename] = sha256_file(output / filename)
    manifest["model_manifest_hash"] = hashlib.sha256(
        json.dumps(manifest, sort_keys=True).encode()
    ).hexdigest()
    write_json(output / "model-manifest.json", manifest)
    return {
        "model_manifest": str(output / "model-manifest.json"),
        "predictions": str(predictions_path),
        "row_average_precision": row_metrics["average_precision"],
        "graph_average_precision": graph_metrics["average_precision"],
        "comparison": metrics["comparison"],
    }
