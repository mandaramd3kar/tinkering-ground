from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
from jsonschema import Draft202012Validator

from .config import read_profile
from .io import sql_path


def validate_all(
    *,
    profile_path: str | Path | None = None,
    data_path: str | Path | None = None,
    artifacts_path: str | Path | None = None,
    schemas_path: str | Path | None = None,
    scope: str = "all",
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    if scope in {"profile", "all"}:
        if profile_path is None:
            raise ValueError("profile_path is required for profile validation")
        profile = read_profile(profile_path)
        checks.append({"name": "profile", "status": "passed", "profile": profile["profile_name"]})

    if scope in {"data", "all"}:
        if data_path is None:
            raise ValueError("data_path is required for data validation")
        checks.extend(_validate_data(Path(data_path)))

    if scope in {"demo", "all"} and artifacts_path is not None:
        if schemas_path is None:
            raise ValueError("schemas_path is required for demo validation")
        checks.extend(_validate_demo(Path(artifacts_path), Path(schemas_path)))

    return {"status": "passed", "scope": scope, "checks": checks}


def _validate_data(data: Path) -> list[dict[str, Any]]:
    manifest_path = data / "dataset-manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    connection = duckdb.connect()
    tx_path = sql_path(data / "transactions" / "**" / "*.parquet")
    labels_path = sql_path(data / "labels" / "**" / "*.parquet")
    actual_transactions = connection.execute(
        f"SELECT count(*) FROM read_parquet('{tx_path}', hive_partitioning=true)"
    ).fetchone()[0]
    actual_confirmed = connection.execute(
        f"SELECT count(*) FROM read_parquet('{labels_path}', hive_partitioning=true) WHERE label_type='fraud'"
    ).fetchone()[0]
    actual_disputes = connection.execute(
        f"SELECT count(*) FROM read_parquet('{labels_path}', hive_partitioning=true) WHERE label_type='dispute'"
    ).fetchone()[0]
    truth_leak = connection.execute(
        f"SELECT count(*) FROM (DESCRIBE SELECT * FROM read_parquet('{tx_path}', hive_partitioning=true)) WHERE column_name LIKE '%truth%'"
    ).fetchone()[0]
    bad_times = connection.execute(
        f"SELECT count(*) FROM read_parquet('{tx_path}', hive_partitioning=true) WHERE event_time > ingested_at OR ingested_at > decision_time"
    ).fetchone()[0]
    connection.close()

    expected = manifest["row_counts"]
    assertions = {
        "transaction_count": actual_transactions == expected["transactions"],
        "confirmed_fraud_count": actual_confirmed == expected["confirmed_fraud"],
        "dispute_count": actual_disputes == expected["disputes"],
        "restricted_truth_absent_from_transactions": truth_leak == 0,
        "transaction_time_order": bad_times == 0,
    }
    failed = [name for name, passed in assertions.items() if not passed]
    if failed:
        raise ValueError("Data validation failed: " + ", ".join(failed))
    return [{"name": name, "status": "passed"} for name in assertions]


def _validate_demo(artifacts: Path, schemas: Path) -> list[dict[str, Any]]:
    manifest = json.loads((artifacts / "manifest.json").read_text(encoding="utf-8"))
    manifest_schema = json.loads((schemas / "manifest.schema.json").read_text(encoding="utf-8"))
    case_schema = json.loads((schemas / "case.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(manifest_schema).validate(manifest)
    validator = Draft202012Validator(case_schema)
    case_count = 0
    for entry in manifest["cases"]:
        case_path = artifacts / entry["path"]
        document = json.loads(case_path.read_text(encoding="utf-8"))
        validator.validate(document)
        node_ids = {node["id"] for node in document["nodes"]}
        edge_ids = {edge["id"] for edge in document["edges"]}
        if len(node_ids) != len(document["nodes"]) or len(edge_ids) != len(document["edges"]):
            raise ValueError(f"Duplicate graph identifiers in {case_path.name}")
        for edge in document["edges"]:
            if edge["source"] not in node_ids or edge["target"] not in node_ids:
                raise ValueError(f"Dangling edge in {case_path.name}: {edge['id']}")
        for path in document["evidence_paths"]:
            if not set(path["node_ids"]).issubset(node_ids) or not set(path["edge_ids"]).issubset(
                edge_ids
            ):
                raise ValueError(f"Dangling evidence path in {case_path.name}: {path['path_id']}")
        case_count += 1
    return [
        {"name": "demo_manifest_schema", "status": "passed"},
        {"name": "demo_case_schemas", "status": "passed", "cases": case_count},
        {"name": "demo_graph_references", "status": "passed"},
    ]
