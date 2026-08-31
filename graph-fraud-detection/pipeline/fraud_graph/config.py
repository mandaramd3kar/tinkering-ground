from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


class ConfigurationError(ValueError):
    """Raised when a scenario profile is internally inconsistent."""


def read_profile(path: str | Path) -> dict[str, Any]:
    profile_path = Path(path).resolve()
    with profile_path.open("r", encoding="utf-8") as handle:
        profile = yaml.safe_load(handle)
    if not isinstance(profile, dict):
        raise ConfigurationError("Profile root must be a mapping")
    validate_profile(profile)
    profile["_path"] = str(profile_path)
    profile["_sha256"] = hashlib.sha256(profile_path.read_bytes()).hexdigest()
    return profile


def validate_profile(profile: dict[str, Any]) -> None:
    required = {"schema_version", "profile_name", "seed", "time", "scale", "fraud"}
    missing = sorted(required.difference(profile))
    if missing:
        raise ConfigurationError(f"Missing profile fields: {', '.join(missing)}")

    total = int(profile["scale"]["transactions"])
    if total <= 0:
        raise ConfigurationError("scale.transactions must be positive")

    _assert_count_sum(profile, "channel_mix", total)
    _assert_count_sum(profile, "initial_state_mix", total)

    segment_total = sum(
        int(item["transaction_count"]) for item in profile["merchant_segments"].values()
    )
    if segment_total != total:
        raise ConfigurationError(
            f"merchant segment transaction counts total {segment_total}, expected {total}"
        )

    merchant_total = sum(
        int(item["merchant_count"]) for item in profile["merchant_segments"].values()
    )
    expected_merchants = int(profile["scale"]["entities"]["merchants"])
    if merchant_total != expected_merchants:
        raise ConfigurationError(
            f"merchant segment counts total {merchant_total}, expected {expected_merchants}"
        )

    fraud = profile["fraud"]
    malicious = int(fraud["malicious_attempts"]["count"])
    archetype_total = sum(int(item["attempts"]) for item in fraud["archetypes"].values())
    if archetype_total != malicious:
        raise ConfigurationError(
            f"fraud archetype attempts total {archetype_total}, expected {malicious}"
        )

    disputes = fraud["disputes"]
    parts = int(disputes["fraud_coded"]["count"]) + int(disputes["non_fraud"]["count"])
    if parts != int(disputes["total"]["count"]):
        raise ConfigurationError("Fraud and non-fraud dispute counts do not equal total disputes")


def _assert_count_sum(profile: dict[str, Any], key: str, expected: int) -> None:
    actual = sum(int(item["count"]) for item in profile[key].values())
    if actual != expected:
        raise ConfigurationError(f"{key} counts total {actual}, expected {expected}")


def largest_remainder(total: int, weights: list[float]) -> list[int]:
    if total < 0 or not weights or any(weight < 0 for weight in weights):
        raise ConfigurationError("Invalid largest-remainder inputs")
    weight_sum = sum(weights)
    if weight_sum <= 0:
        raise ConfigurationError("Allocation weights must have a positive sum")
    exact = [total * weight / weight_sum for weight in weights]
    result = [math.floor(value) for value in exact]
    remaining = total - sum(result)
    order = sorted(range(len(weights)), key=lambda i: (exact[i] - result[i], -i), reverse=True)
    for index in order[:remaining]:
        result[index] += 1
    return result


def scaled_counts(profile: dict[str, Any], transactions: int | None = None) -> ScenarioCounts:
    canonical = int(profile["scale"]["transactions"])
    target = canonical if transactions is None else int(transactions)
    if target <= 0:
        raise ConfigurationError("Transaction override must be positive")
    scale = target / canonical

    canonical_entities = profile["scale"]["entities"]
    floors = {
        "accounts": 2_000,
        "payment_tokens": 2_400,
        "devices": 1_000,
        "ip_addresses": 500,
        "addresses": 1_800,
        "merchants": 60,
        "terminals": 90,
        "beneficiaries": 200,
    }
    entities: dict[str, int] = {}
    for key, value in canonical_entities.items():
        if target == canonical:
            entities[key] = int(value)
        else:
            entities[key] = min(int(value), max(floors[key], round(int(value) * scale)))

    channel_names = list(profile["channel_mix"])
    channel = dict(
        zip(
            channel_names,
            largest_remainder(
                target, [float(profile["channel_mix"][name]["share"]) for name in channel_names]
            ),
        )
    )
    state_names = list(profile["initial_state_mix"])
    states = dict(
        zip(
            state_names,
            largest_remainder(
                target, [float(profile["initial_state_mix"][name]["share"]) for name in state_names]
            ),
        )
    )

    malicious = max(30, round(target * float(profile["fraud"]["malicious_attempts"]["share"])))
    confirmed = max(6, round(target * float(profile["fraud"]["confirmed_fraud"]["share"])))
    fraud_disputes = max(
        5, round(target * float(profile["fraud"]["disputes"]["fraud_coded"]["share"]))
    )
    nonfraud_disputes = max(
        12, round(target * float(profile["fraud"]["disputes"]["non_fraud"]["share"]))
    )
    confirmed = min(confirmed, malicious)
    fraud_disputes = min(fraud_disputes, confirmed)
    nonfraud_disputes = min(nonfraud_disputes, target - malicious)

    archetype_names = list(profile["fraud"]["archetypes"])
    archetype_counts = dict(
        zip(
            archetype_names,
            largest_remainder(
                malicious,
                [float(profile["fraud"]["archetypes"][name]["share"]) for name in archetype_names],
            ),
        )
    )

    return ScenarioCounts(
        transactions=target,
        entities=entities,
        channels=channel,
        states=states,
        malicious=malicious,
        confirmed=confirmed,
        fraud_disputes=fraud_disputes,
        nonfraud_disputes=nonfraud_disputes,
        archetypes=archetype_counts,
    )


@dataclass(frozen=True)
class ScenarioCounts:
    transactions: int
    entities: dict[str, int]
    channels: dict[str, int]
    states: dict[str, int]
    malicious: int
    confirmed: int
    fraud_disputes: int
    nonfraud_disputes: int
    archetypes: dict[str, int]

    def as_dict(self) -> dict[str, Any]:
        return {
            "transactions": self.transactions,
            "entities": self.entities,
            "channels": self.channels,
            "states": self.states,
            "malicious": self.malicious,
            "confirmed": self.confirmed,
            "fraud_disputes": self.fraud_disputes,
            "nonfraud_disputes": self.nonfraud_disputes,
            "archetypes": self.archetypes,
        }


def stable_id(prefix: str, value: str | int, seed: int) -> str:
    digest = hashlib.blake2b(f"{seed}:{prefix}:{value}".encode(), digest_size=10).hexdigest()
    return f"{prefix}_{digest}"


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
