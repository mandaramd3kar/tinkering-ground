from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from .config import ScenarioCounts, read_profile, scaled_counts
from .io import safe_prepare_output, sha256_tree, sql_path, write_json

SCHEMA_VERSION = "1.0.0"


def _coprime_multiplier(total: int, candidate: int) -> int:
    value = candidate % total if total > 1 else 1
    value = max(value, 1)
    while math.gcd(value, total) != 1:
        value += 1
    return value


def _id_sql(prefix: str, ordinal: str, seed: int) -> str:
    return f"'{prefix}_' || substr(md5('{seed}:{prefix}:' || CAST(({ordinal}) AS VARCHAR)), 1, 20)"


def _timestamp_literal(value: str) -> str:
    parsed = datetime.fromisoformat(value).astimezone(UTC)
    return parsed.strftime("%Y-%m-%d %H:%M:%S")


def _scaled_merchant_segments(
    profile: dict[str, Any], counts: ScenarioCounts
) -> list[tuple[str, int]]:
    names = list(profile["merchant_segments"])
    canonical = int(profile["scale"]["entities"]["merchants"])
    target = counts.entities["merchants"]
    raw = [
        target * int(profile["merchant_segments"][name]["merchant_count"]) / canonical
        for name in names
    ]
    values = [math.floor(value) for value in raw]
    for index in sorted(range(len(raw)), key=lambda i: raw[i] - values[i], reverse=True)[
        : target - sum(values)
    ]:
        values[index] += 1
    return list(zip(names, values))


def _archetype_case(counts: ScenarioCounts, slot: str) -> str:
    clauses = []
    cursor = 0
    for name, count in counts.archetypes.items():
        cursor += count
        clauses.append(f"WHEN {slot} < {cursor} THEN '{name}'")
    return "CASE " + " ".join(clauses) + " ELSE NULL END"


def _state_case(counts: ScenarioCounts, slot: str) -> str:
    cursor = 0
    clauses = []
    for name, count in counts.states.items():
        cursor += count
        clauses.append(f"WHEN {slot} < {cursor} THEN '{name}'")
    return "CASE " + " ".join(clauses) + " ELSE 'approved' END"


def _channel_case(counts: ScenarioCounts, slot: str) -> str:
    cnp = counts.channels["cnp"]
    return f"CASE WHEN {slot} < {cnp} THEN 'cnp' ELSE 'cp' END"


def generate(
    profile_path: str | Path,
    output_path: str | Path,
    *,
    project_root: str | Path,
    seed: int | None = None,
    transactions: int | None = None,
    chunk_size: int = 250_000,
    workers: int = 4,
    overwrite: bool = False,
) -> dict[str, Any]:
    profile = read_profile(profile_path)
    effective_seed = int(profile["seed"] if seed is None else seed)
    counts = scaled_counts(profile, transactions)
    root = Path(project_root).resolve()
    output = safe_prepare_output(output_path, overwrite=overwrite, project_root=root)

    connection = duckdb.connect()
    connection.execute(f"SET threads={max(1, int(workers))}")
    connection.execute("SET preserve_insertion_order=false")
    connection.execute("SET memory_limit='6GB'")

    start_text = _timestamp_literal(profile["time"]["activity_start"])
    activity_days = int(profile["time"]["activity_days"])
    seconds = activity_days * 86_400
    start = datetime.fromisoformat(profile["time"]["activity_start"])
    activity_end = start + timedelta(days=activity_days) - timedelta(microseconds=1)
    observation_end = activity_end + timedelta(days=int(profile["time"]["label_observation_days"]))

    entity_map = [
        ("account", "acct", counts.entities["accounts"]),
        ("token", "tok", counts.entities["payment_tokens"]),
        ("device", "dev", counts.entities["devices"]),
        ("ip", "ip", counts.entities["ip_addresses"]),
        ("address", "addr", counts.entities["addresses"]),
        ("merchant", "mrc", counts.entities["merchants"]),
        ("terminal", "term", counts.entities["terminals"]),
        ("beneficiary", "ben", counts.entities["beneficiaries"]),
    ]
    segment_ranges: list[tuple[int, str]] = []
    merchant_cursor = 0
    for name, count in _scaled_merchant_segments(profile, counts):
        merchant_cursor += count
        segment_ranges.append((merchant_cursor, name))

    for entity_type, prefix, count in entity_map:
        directory = output / "entities" / f"entity_type={entity_type}"
        directory.mkdir(parents=True, exist_ok=True)
        if entity_type == "merchant":
            segment_case = (
                "CASE "
                + " ".join(f"WHEN i < {limit} THEN '{name}'" for limit, name in segment_ranges)
                + " ELSE 'services_other' END"
            )
            attributes = f"json_object('segment', {segment_case}, 'synthetic', true)::VARCHAR"
        elif entity_type == "account":
            attributes = (
                "json_object('segment', CASE hash(i, "
                f"{effective_seed + 91}) % 100 WHEN 0 THEN 'marketplace_power_buyer' "
                "WHEN 1 THEN 'small_business_buyer' ELSE 'consumer_retail' END, "
                "'synthetic', true)::VARCHAR"
            )
        else:
            attributes = "json_object('synthetic', true, 'ordinal_band', i % 10)::VARCHAR"
        created = (
            f"TIMESTAMP '{start_text}' - CAST(hash(i, {effective_seed + 17}) % 157680000 AS BIGINT) "
            "* INTERVAL '1 second'"
        )
        query = f"""
            COPY (
                SELECT
                    {_id_sql(prefix, "i", effective_seed)} AS entity_id,
                    '{entity_type}' AS entity_type,
                    {created} AS created_at,
                    NULL::TIMESTAMP AS closed_at,
                    'X' || chr(65 + CAST(hash(i, {effective_seed + 23}) % 6 AS INTEGER)) AS synthetic_region,
                    {attributes} AS attributes_json,
                    '{SCHEMA_VERSION}' AS schema_version
                FROM range({count}) AS source(i)
            ) TO '{sql_path(directory / "part-000.parquet")}'
            (FORMAT PARQUET, COMPRESSION ZSTD)
        """
        connection.execute(query)

    total = counts.transactions
    truth_multiplier = _coprime_multiplier(total, 6_364_136_223_846_793_005)
    state_multiplier = _coprime_multiplier(total, 1_442_695_040_888_963_407)
    channel_multiplier = _coprime_multiplier(total, 3_202_034_522_624_059_733)
    truth_offset = effective_seed % total
    state_offset = (effective_seed * 17 + 3) % total
    channel_offset = (effective_seed * 31 + 7) % total
    campaigns = max(12, round(60 * total / int(profile["scale"]["transactions"])))

    archetype_case = _archetype_case(counts, "truth_slot")
    state_case = _state_case(counts, "state_slot")
    account_count = counts.entities["accounts"]
    token_count = counts.entities["payment_tokens"]
    device_count = counts.entities["devices"]
    ip_count = counts.entities["ip_addresses"]
    address_count = counts.entities["addresses"]
    merchant_count = counts.entities["merchants"]
    terminal_count = counts.entities["terminals"]
    beneficiary_count = counts.entities["beneficiaries"]
    malicious_accounts = min(account_count, max(campaigns * 16, counts.malicious // 3))

    connection.execute(
        f"""
        CREATE TEMP TABLE tx_source AS
        WITH slots AS (
            SELECT
                i::BIGINT AS i,
                ((i * {truth_multiplier} + {truth_offset}) % {total})::BIGINT AS truth_slot,
                ((i * {state_multiplier} + {state_offset}) % {total})::BIGINT AS state_slot,
                ((i * {channel_multiplier} + {channel_offset}) % {total})::BIGINT AS channel_slot
            FROM range({total}) AS source(i)
        ), classified AS (
            SELECT
                *,
                truth_slot < {counts.malicious} AS is_malicious_truth,
                {archetype_case} AS archetype_truth,
                CASE WHEN truth_slot < {counts.malicious} THEN truth_slot % {campaigns} ELSE NULL END AS campaign_ordinal,
                {state_case} AS initial_state,
                {_channel_case(counts, "channel_slot")} AS channel
            FROM slots
        ), ordinals AS (
            SELECT
                *,
                CASE
                    WHEN is_malicious_truth THEN
                        (campaign_ordinal * 16 + hash(truth_slot, {effective_seed + 101}) % 12) % {malicious_accounts}
                    ELSE hash(i, {effective_seed + 103}) % {account_count}
                END::BIGINT AS account_ordinal,
                (hash(i, {effective_seed + 107}) % {token_count})::BIGINT AS token_ordinal,
                CASE
                    WHEN archetype_truth IN ('card_testing', 'promotion_trial_abuse', 'synthetic_identity_bust_out')
                        THEN campaign_ordinal % {device_count}
                    WHEN archetype_truth = 'account_takeover'
                        THEN ({device_count} - 1 - truth_slot % greatest(1, least({device_count}, 500)))
                    ELSE hash(i, {effective_seed + 109}) % {device_count}
                END::BIGINT AS device_ordinal,
                CASE
                    WHEN archetype_truth = 'card_testing' THEN campaign_ordinal % {ip_count}
                    ELSE hash(i, {effective_seed + 113}) % {ip_count}
                END::BIGINT AS ip_ordinal,
                (hash(i, {effective_seed + 127}) % {address_count})::BIGINT AS address_ordinal,
                CASE
                    WHEN archetype_truth = 'merchant_refund_collusion' THEN campaign_ordinal % {merchant_count}
                    ELSE hash(i, {effective_seed + 131}) % {merchant_count}
                END::BIGINT AS merchant_ordinal,
                CASE
                    WHEN archetype_truth IN ('mule_payout_convergence', 'merchant_refund_collusion')
                        THEN campaign_ordinal % {beneficiary_count}
                    WHEN hash(i, {effective_seed + 137}) % 4 = 0
                        THEN hash(i, {effective_seed + 139}) % {beneficiary_count}
                    ELSE NULL
                END::BIGINT AS beneficiary_ordinal,
                TIMESTAMP '{start_text}'
                    + CAST(hash(i, {effective_seed + 149}) % {seconds} AS BIGINT) * INTERVAL '1 second'
                    + CAST(hash(i, {effective_seed + 151}) % 1000000 AS BIGINT) * INTERVAL '1 microsecond'
                    AS event_time
            FROM classified
        )
        SELECT
            i,
            truth_slot,
            is_malicious_truth,
            archetype_truth,
            campaign_ordinal,
            {_id_sql("txn", "i", effective_seed)} AS transaction_id,
            {_id_sql("acct", "account_ordinal", effective_seed)} AS account_id,
            {_id_sql("tok", "token_ordinal", effective_seed)} AS token_id,
            {_id_sql("dev", "device_ordinal", effective_seed)} AS device_id,
            {_id_sql("ip", "ip_ordinal", effective_seed)} AS ip_id,
            {_id_sql("mrc", "merchant_ordinal", effective_seed)} AS merchant_id,
            CASE WHEN channel = 'cp'
                THEN {_id_sql("term", f"merchant_ordinal % {terminal_count}", effective_seed)}
                ELSE NULL END AS terminal_id,
            {_id_sql("addr", "address_ordinal", effective_seed)} AS billing_address_id,
            CASE WHEN hash(i, {effective_seed + 157}) % 10 < 8
                THEN {_id_sql("addr", "address_ordinal", effective_seed)}
                ELSE {_id_sql("addr", f"(address_ordinal + 1 + hash(i, {effective_seed + 163}) % 31) % {address_count}", effective_seed)}
                END AS shipping_address_id,
            CASE WHEN beneficiary_ordinal IS NULL THEN NULL
                ELSE {_id_sql("ben", "beneficiary_ordinal", effective_seed)} END AS beneficiary_id,
            event_time,
            event_time + INTERVAL '50 milliseconds' AS ingested_at,
            event_time + INTERVAL '120 milliseconds' AS decision_time,
            CAST(event_time AS DATE) AS event_date,
            CASE
                WHEN archetype_truth = 'card_testing' THEN 100 + CAST(hash(i, {effective_seed + 167}) % 400 AS BIGINT)
                WHEN archetype_truth = 'account_takeover' THEN 25000 + CAST(hash(i, {effective_seed + 173}) % 175000 AS BIGINT)
                WHEN archetype_truth = 'synthetic_identity_bust_out' THEN 10000 + CAST(hash(i, {effective_seed + 179}) % 90000 AS BIGINT)
                ELSE 500 + CAST(hash(i, {effective_seed + 181}) % 60000 AS BIGINT)
            END AS amount_minor,
            CASE hash(i, {effective_seed + 191}) % 20
                WHEN 0 THEN 'CAD' WHEN 1 THEN 'GBP' WHEN 2 THEN 'GBP'
                WHEN 3 THEN 'EUR' WHEN 4 THEN 'EUR' WHEN 5 THEN 'EUR'
                ELSE 'USD' END AS currency,
            channel,
            CASE WHEN channel = 'cp' THEN 'chip' ELSE 'ecommerce' END AS entry_mode,
            hash(i, {effective_seed + 193}) % 10 = 0 AS is_recurring,
            initial_state,
            CASE WHEN initial_state = 'declined' THEN
                CASE WHEN hash(i, {effective_seed + 197}) % 3 = 0 THEN 'insufficient_funds'
                     WHEN hash(i, {effective_seed + 197}) % 3 = 1 THEN 'issuer_decline'
                     ELSE 'technical_decline' END
                ELSE NULL END AS decline_reason,
            '{SCHEMA_VERSION}' AS schema_version
        FROM ordinals
        """
    )

    transaction_dir = output / "transactions"
    transaction_dir.mkdir(parents=True, exist_ok=True)
    connection.execute(
        f"""
        COPY (
            SELECT * EXCLUDE (i, truth_slot, is_malicious_truth, archetype_truth, campaign_ordinal)
            FROM tx_source ORDER BY event_time, transaction_id
        ) TO '{sql_path(transaction_dir)}'
        (FORMAT PARQUET, COMPRESSION ZSTD, PARTITION_BY (event_date), OVERWRITE_OR_IGNORE true)
        """
    )

    truth_dir = output / "restricted_truth"
    truth_dir.mkdir(parents=True, exist_ok=True)
    connection.execute(
        f"""
        COPY (
            SELECT
                'truth_' || substr(md5(transaction_id || ':truth'), 1, 20) AS truth_id,
                transaction_id,
                is_malicious_truth,
                CASE WHEN campaign_ordinal IS NULL THEN NULL
                    ELSE 'campaign_' || lpad(CAST(campaign_ordinal AS VARCHAR), 4, '0') END AS campaign_id_truth,
                archetype_truth,
                NULL::VARCHAR AS confounder_truth,
                CASE WHEN is_malicious_truth
                    THEN 'actor_' || lpad(CAST(campaign_ordinal % greatest(1, {campaigns // 3}) AS VARCHAR), 4, '0')
                    ELSE NULL END AS actor_id_truth,
                '{SCHEMA_VERSION}' AS schema_version
            FROM tx_source
        ) TO '{sql_path(truth_dir / "truth.parquet")}' (FORMAT PARQUET, COMPRESSION ZSTD)
        """
    )

    labels_dir = output / "labels"
    labels_dir.mkdir(parents=True, exist_ok=True)
    connection.execute(
        f"""
        COPY (
            WITH label_rows AS (
                SELECT
                    transaction_id,
                    'fraud' AS label_type,
                    'confirmed' AS label_value,
                    event_time,
                    event_time + (1 + hash(i, {effective_seed + 211}) % 120) * INTERVAL '1 day' AS discovered_at,
                    CASE WHEN truth_slot < {counts.fraud_disputes} THEN 'fraud_dispute' ELSE 'investigator' END AS source,
                    1.0::DOUBLE AS confidence
                FROM tx_source WHERE truth_slot < {counts.confirmed}
                UNION ALL
                SELECT
                    transaction_id,
                    'dispute' AS label_type,
                    CASE WHEN truth_slot < {counts.fraud_disputes} THEN 'fraud' ELSE 'non_fraud' END AS label_value,
                    event_time,
                    event_time + (7 + hash(i, {effective_seed + 223}) % 114) * INTERVAL '1 day' AS discovered_at,
                    'cardholder_dispute' AS source,
                    1.0::DOUBLE AS confidence
                FROM tx_source
                WHERE truth_slot < {counts.fraud_disputes}
                   OR truth_slot BETWEEN {counts.malicious} AND {counts.malicious + counts.nonfraud_disputes - 1}
            )
            SELECT
                'label_' || substr(md5(transaction_id || ':' || label_type), 1, 20) AS label_id,
                transaction_id,
                label_type,
                label_value,
                event_time,
                discovered_at,
                CAST(discovered_at AS DATE) AS discovered_date,
                source,
                confidence,
                NULL::VARCHAR AS supersedes_label_id,
                '{SCHEMA_VERSION}' AS schema_version
            FROM label_rows
        ) TO '{sql_path(labels_dir)}'
        (FORMAT PARQUET, COMPRESSION ZSTD, PARTITION_BY (discovered_date), OVERWRITE_OR_IGNORE true)
        """
    )

    behavior_dir = output / "behavior_events"
    behavior_dir.mkdir(parents=True, exist_ok=True)
    connection.execute(
        f"""
        COPY (
            SELECT
                'evt_' || substr(md5(transaction_id || ':behavior'), 1, 20) AS event_id,
                CASE WHEN archetype_truth = 'account_takeover' THEN 'credential_change'
                     WHEN initial_state = 'declined' THEN 'checkout_failure'
                     ELSE 'checkout_attempt' END AS event_type,
                account_id AS actor_entity_id,
                device_id AS subject_entity_id,
                event_time - CASE WHEN archetype_truth = 'account_takeover' THEN INTERVAL '20 minutes' ELSE INTERVAL '0 seconds' END AS event_time,
                ingested_at,
                ingested_at AS discovered_at,
                NULL::BIGINT AS amount_minor,
                NULL::VARCHAR AS currency,
                json_object('synthetic', true, 'ip_id', ip_id)::VARCHAR AS attributes_json,
                CAST(event_time AS DATE) AS event_date,
                '{SCHEMA_VERSION}' AS schema_version
            FROM tx_source
            WHERE archetype_truth = 'account_takeover'
               OR initial_state = 'declined'
               OR hash(i, {effective_seed + 227}) % 20 = 0
        ) TO '{sql_path(behavior_dir)}'
        (FORMAT PARQUET, COMPRESSION ZSTD, PARTITION_BY (event_date, event_type), OVERWRITE_OR_IGNORE true)
        """
    )

    money_dir = output / "money_events"
    money_dir.mkdir(parents=True, exist_ok=True)
    connection.execute(
        f"""
        COPY (
            SELECT
                'evt_' || substr(md5(transaction_id || ':money'), 1, 20) AS event_id,
                'payout_association' AS event_type,
                account_id AS actor_entity_id,
                beneficiary_id AS subject_entity_id,
                event_time,
                ingested_at,
                ingested_at AS discovered_at,
                amount_minor,
                currency,
                json_object('transaction_id', transaction_id, 'synthetic', true)::VARCHAR AS attributes_json,
                event_date,
                '{SCHEMA_VERSION}' AS schema_version
            FROM tx_source WHERE beneficiary_id IS NOT NULL
        ) TO '{sql_path(money_dir)}'
        (FORMAT PARQUET, COMPRESSION ZSTD, PARTITION_BY (event_date, event_type), OVERWRITE_OR_IGNORE true)
        """
    )

    row_counts = {
        "transactions": connection.execute("SELECT count(*) FROM tx_source").fetchone()[0],
        "confirmed_fraud": counts.confirmed,
        "disputes": counts.fraud_disputes + counts.nonfraud_disputes,
        "malicious_truth": counts.malicious,
        **{f"entities_{key}": value for key, value in counts.entities.items()},
    }
    effective = {
        "schema_version": SCHEMA_VERSION,
        "profile_name": profile["profile_name"],
        "profile_sha256": profile["_sha256"],
        "seed": effective_seed,
        "chunk_size": int(chunk_size),
        "workers": int(workers),
        "counts": counts.as_dict(),
    }
    write_json(output / "effective-config.json", effective)
    files = sha256_tree(output)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": f"{profile['profile_name']}-seed-{effective_seed}-n-{total}",
        "profile_name": profile["profile_name"],
        "profile_sha256": profile["_sha256"],
        "generator_version": "0.1.0",
        "seed": effective_seed,
        "activity_start": start.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "activity_end": activity_end.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "observation_end": observation_end.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "row_counts": row_counts,
        "files": files,
    }
    write_json(output / "dataset-manifest.json", manifest)
    connection.close()
    return {
        "dataset_id": manifest["dataset_id"],
        "manifest": str(output / "dataset-manifest.json"),
        "row_counts": row_counts,
    }
