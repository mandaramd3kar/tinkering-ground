from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb
import igraph as ig

from .io import safe_prepare_output, sha256_file, sql_path, write_json

ROW_FEATURES = [
    "amount_usd",
    "is_cnp",
    "is_recurring",
    "is_shipping_mismatch",
    "account_prior_count",
    "token_prior_count",
    "account_txn_24h",
    "token_txn_24h",
    "account_mean_amount_90d",
    "amount_to_account_mean",
    "device_new_to_account",
    "hour_sin",
    "hour_cos",
]

GRAPH_FEATURES = [
    "device_accounts_30d",
    "token_accounts_90d",
    "ip_accounts_24h",
    "beneficiary_accounts_30d",
    "device_txn_10m",
    "ip_txn_10m",
    "beneficiary_txn_24h",
    "component_pressure",
    "independent_evidence_families",
]


def _glob(root: Path, family: str) -> str:
    return sql_path(root / family / "**" / "*.parquet")


def build_graph(
    data_path: str | Path,
    output_path: str | Path,
    *,
    project_root: str | Path,
    overwrite: bool = True,
    workers: int = 4,
) -> dict[str, Any]:
    data = Path(data_path).resolve()
    manifest_path = data / "dataset-manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Dataset manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    output = safe_prepare_output(output_path, overwrite=overwrite, project_root=Path(project_root))

    connection = duckdb.connect()
    connection.execute(f"SET threads={max(1, int(workers))}")
    connection.execute("SET preserve_insertion_order=false")
    connection.execute("SET memory_limit='6GB'")
    connection.execute(
        f"CREATE VIEW transactions AS SELECT * FROM read_parquet('{_glob(data, 'transactions')}', hive_partitioning=true)"
    )
    connection.execute(
        f"CREATE VIEW labels AS SELECT * FROM read_parquet('{_glob(data, 'labels')}', hive_partitioning=true)"
    )

    edges_path = output / "edges.parquet"
    connection.execute(
        f"""
        COPY (
          WITH relations AS (
            SELECT account_id AS src_id, device_id AS dst_id, 'used_device' AS edge_type,
                   'identity' AS graph_layer, min(event_time) AS first_seen,
                   max(event_time) AS last_seen, count(*)::BIGINT AS event_count,
                   sum(amount_minor)::BIGINT AS amount_minor
            FROM transactions GROUP BY account_id, device_id
            UNION ALL
            SELECT account_id, token_id, 'used_token', 'identity', min(event_time), max(event_time),
                   count(*)::BIGINT, sum(amount_minor)::BIGINT
            FROM transactions WHERE token_id IS NOT NULL GROUP BY account_id, token_id
            UNION ALL
            SELECT account_id, ip_id, 'used_ip', 'behavior', min(event_time), max(event_time),
                   count(*)::BIGINT, sum(amount_minor)::BIGINT
            FROM transactions WHERE ip_id IS NOT NULL GROUP BY account_id, ip_id
            UNION ALL
            SELECT account_id, merchant_id, 'paid_merchant', 'money_flow', min(event_time), max(event_time),
                   count(*)::BIGINT, sum(amount_minor)::BIGINT
            FROM transactions GROUP BY account_id, merchant_id
            UNION ALL
            SELECT account_id, beneficiary_id, 'sent_to_beneficiary', 'money_flow', min(event_time), max(event_time),
                   count(*)::BIGINT, sum(amount_minor)::BIGINT
            FROM transactions WHERE beneficiary_id IS NOT NULL GROUP BY account_id, beneficiary_id
          )
          SELECT
            'edge_' || substr(md5(src_id || ':' || edge_type || ':' || dst_id), 1, 20) AS edge_id,
            src_id, dst_id, edge_type, graph_layer,
            edge_type IN ('paid_merchant', 'sent_to_beneficiary') AS is_directed,
            first_seen AS event_time,
            first_seen + INTERVAL '50 milliseconds' AS ingested_at,
            first_seen + INTERVAL '50 milliseconds' AS discovered_at,
            first_seen AS valid_from,
            NULL::TIMESTAMP AS valid_to,
            'evt_' || substr(md5(src_id || ':' || edge_type || ':' || dst_id || ':source'), 1, 20) AS provenance_event_id,
            'aggregated_transaction_events' AS provenance_type,
            CASE WHEN edge_type = 'used_ip' THEN 0.72 ELSE 1.0 END::DOUBLE AS confidence,
            CASE WHEN edge_type = 'used_ip' THEN 'probabilistic' ELSE 'deterministic' END AS resolution_method,
            'unreviewed' AS review_status,
            NULL::VARCHAR AS reviewer_id,
            NULL::TIMESTAMP AS reviewed_at,
            event_count,
            amount_minor,
            '1.0.0' AS schema_version
          FROM relations
        ) TO '{sql_path(edges_path)}' (FORMAT PARQUET, COMPRESSION ZSTD)
        """
    )

    activity_start = manifest["activity_start"].replace("Z", "")
    observation_end = manifest["observation_end"].replace("Z", "")
    features_path = output / "features.parquet"
    connection.execute(
        f"""
        COPY (
          WITH mature_labels AS (
            SELECT transaction_id,
                   max(CASE WHEN label_type = 'fraud' AND label_value = 'confirmed' THEN 1 ELSE 0 END) AS is_fraud,
                   max(CASE WHEN label_type = 'dispute' THEN 1 ELSE 0 END) AS is_disputed
            FROM labels
            WHERE discovered_at <= TIMESTAMP '{observation_end}'
            GROUP BY transaction_id
          ), windows AS (
            SELECT
              t.*,
              coalesce(l.is_fraud, 0)::INTEGER AS is_fraud,
              coalesce(l.is_disputed, 0)::INTEGER AS is_disputed,
              (row_number() OVER (PARTITION BY account_id ORDER BY event_time, transaction_id) - 1)::BIGINT AS account_prior_count,
              (row_number() OVER (PARTITION BY token_id ORDER BY event_time, transaction_id) - 1)::BIGINT AS token_prior_count,
              count(*) OVER (
                PARTITION BY account_id ORDER BY event_time
                RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND INTERVAL '1 microsecond' PRECEDING
              )::BIGINT AS account_txn_24h,
              count(*) OVER (
                PARTITION BY token_id ORDER BY event_time
                RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND INTERVAL '1 microsecond' PRECEDING
              )::BIGINT AS token_txn_24h,
              count(*) OVER (
                PARTITION BY device_id ORDER BY event_time
                RANGE BETWEEN INTERVAL '10 minutes' PRECEDING AND CURRENT ROW
              )::BIGINT AS device_txn_10m,
              count(*) OVER (
                PARTITION BY ip_id ORDER BY event_time
                RANGE BETWEEN INTERVAL '10 minutes' PRECEDING AND CURRENT ROW
              )::BIGINT AS ip_txn_10m,
              count(*) OVER (
                PARTITION BY beneficiary_id ORDER BY event_time
                RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND CURRENT ROW
              )::BIGINT AS beneficiary_txn_24h,
              count(DISTINCT account_id) OVER (
                PARTITION BY device_id ORDER BY event_time
                RANGE BETWEEN INTERVAL '30 days' PRECEDING AND CURRENT ROW
              )::BIGINT AS device_accounts_30d,
              count(DISTINCT account_id) OVER (
                PARTITION BY token_id ORDER BY event_time
                RANGE BETWEEN INTERVAL '90 days' PRECEDING AND CURRENT ROW
              )::BIGINT AS token_accounts_90d,
              count(DISTINCT account_id) OVER (
                PARTITION BY ip_id ORDER BY event_time
                RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND CURRENT ROW
              )::BIGINT AS ip_accounts_24h,
              count(DISTINCT account_id) OVER (
                PARTITION BY beneficiary_id ORDER BY event_time
                RANGE BETWEEN INTERVAL '30 days' PRECEDING AND CURRENT ROW
              )::BIGINT AS beneficiary_accounts_30d,
              avg(amount_minor) OVER (
                PARTITION BY account_id ORDER BY event_time
                RANGE BETWEEN INTERVAL '90 days' PRECEDING AND INTERVAL '1 microsecond' PRECEDING
              )::DOUBLE AS account_mean_amount_minor_90d,
              min(event_time) OVER (PARTITION BY account_id, device_id) = event_time AS device_new_to_account
            FROM transactions t LEFT JOIN mature_labels l USING (transaction_id)
          ), converted AS (
            SELECT
              *,
              amount_minor / 100.0 * CASE currency
                WHEN 'EUR' THEN 1.10 WHEN 'GBP' THEN 1.28 WHEN 'CAD' THEN 0.74 ELSE 1.0 END AS amount_usd,
              account_mean_amount_minor_90d / 100.0 * CASE currency
                WHEN 'EUR' THEN 1.10 WHEN 'GBP' THEN 1.28 WHEN 'CAD' THEN 0.74 ELSE 1.0 END AS account_mean_amount_90d
            FROM windows
          )
          SELECT
            transaction_id, account_id, token_id, device_id, ip_id, merchant_id,
            terminal_id, billing_address_id, shipping_address_id, beneficiary_id,
            event_time, decision_time, amount_minor, currency, channel, initial_state,
            is_fraud, is_disputed,
            CASE
              WHEN event_time < TIMESTAMP '{activity_start}' + INTERVAL '120 days' THEN 'train'
              WHEN event_time < TIMESTAMP '{activity_start}' + INTERVAL '150 days' THEN 'validation'
              ELSE 'test' END AS split,
            amount_usd,
            (channel = 'cnp')::INTEGER AS is_cnp,
            is_recurring::INTEGER AS is_recurring,
            (billing_address_id <> shipping_address_id)::INTEGER AS is_shipping_mismatch,
            account_prior_count,
            token_prior_count,
            account_txn_24h,
            token_txn_24h,
            coalesce(account_mean_amount_90d, amount_usd) AS account_mean_amount_90d,
            amount_usd / greatest(coalesce(account_mean_amount_90d, amount_usd), 1.0) AS amount_to_account_mean,
            device_new_to_account::INTEGER AS device_new_to_account,
            sin(2 * pi() * extract(hour FROM event_time) / 24.0) AS hour_sin,
            cos(2 * pi() * extract(hour FROM event_time) / 24.0) AS hour_cos,
            device_accounts_30d,
            token_accounts_90d,
            ip_accounts_24h,
            coalesce(beneficiary_accounts_30d, 0) AS beneficiary_accounts_30d,
            device_txn_10m,
            ip_txn_10m,
            coalesce(beneficiary_txn_24h, 0) AS beneficiary_txn_24h,
            ln(1 + device_accounts_30d) + ln(1 + ip_accounts_24h)
              + ln(1 + coalesce(beneficiary_accounts_30d, 0)) AS component_pressure,
            ((device_accounts_30d >= 4)::INTEGER
              + (token_accounts_90d >= 3)::INTEGER
              + (ip_accounts_24h >= 8)::INTEGER
              + (coalesce(beneficiary_accounts_30d, 0) >= 4)::INTEGER)::INTEGER
              AS independent_evidence_families,
            '1.0.0' AS feature_set_version
          FROM converted
        ) TO '{sql_path(features_path)}' (FORMAT PARQUET, COMPRESSION ZSTD)
        """
    )

    graph_metrics = _compute_graph_metrics(connection, edges_path)
    feature_contract = {
        "feature_set_version": "1.0.0",
        "row_features": ROW_FEATURES,
        "graph_features": GRAPH_FEATURES,
        "source_dataset_id": manifest["dataset_id"],
        "decision_time_rule": "event, ingestion, and discovery time must be <= decision_time",
    }
    feature_contract["lineage_manifest_hash"] = hashlib.sha256(
        json.dumps(feature_contract, sort_keys=True).encode()
    ).hexdigest()
    write_json(output / "feature-manifest.json", feature_contract)
    write_json(output / "graph-metrics.json", graph_metrics)

    result = {
        "schema_version": "1.0.0",
        "dataset_id": manifest["dataset_id"],
        "features": str(features_path),
        "edges": str(edges_path),
        "feature_manifest_sha256": sha256_file(output / "feature-manifest.json"),
        "row_count": connection.execute(
            f"SELECT count(*) FROM read_parquet('{sql_path(features_path)}')"
        ).fetchone()[0],
        "graph": graph_metrics,
    }
    write_json(output / "build-result.json", result)
    connection.close()
    return result


def _compute_graph_metrics(
    connection: duckdb.DuckDBPyConnection, edges_path: Path
) -> dict[str, Any]:
    candidate_rows = connection.execute(
        f"""
        WITH degrees AS (
          SELECT dst_id, count(DISTINCT src_id) AS degree
          FROM read_parquet('{sql_path(edges_path)}')
          WHERE edge_type IN ('used_device', 'sent_to_beneficiary')
          GROUP BY dst_id HAVING count(DISTINCT src_id) >= 3
        )
        SELECT e.src_id, e.dst_id, e.event_count
        FROM read_parquet('{sql_path(edges_path)}') e JOIN degrees d USING (dst_id)
        WHERE e.edge_type IN ('used_device', 'sent_to_beneficiary')
        ORDER BY e.event_count DESC, e.src_id, e.dst_id
        LIMIT 250000
        """
    ).fetchall()
    if not candidate_rows:
        return {
            "vertices": 0,
            "edges": 0,
            "components": 0,
            "largest_component": 0,
            "communities": 0,
        }
    graph = ig.Graph.TupleList(
        [(source, target, weight) for source, target, weight in candidate_rows],
        directed=False,
        edge_attrs=["weight"],
    )
    components = graph.connected_components()
    if graph.ecount() < 2:
        communities = len(components)
    else:
        communities = len(
            graph.community_leiden(
                objective_function="modularity",
                weights="weight",
                resolution=1.0,
                n_iterations=2,
            )
        )
    return {
        "vertices": graph.vcount(),
        "edges": graph.ecount(),
        "components": len(components),
        "largest_component": max(len(component) for component in components),
        "communities": communities,
        "candidate_edge_limit": 250000,
    }
