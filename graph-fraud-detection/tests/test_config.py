from pathlib import Path

from fraud_graph.config import largest_remainder, read_profile, scaled_counts, stable_id

ROOT = Path(__file__).resolve().parents[1]


def test_canonical_profile_is_consistent() -> None:
    profile = read_profile(ROOT / "profiles" / "marketplace-5m.yaml")
    counts = scaled_counts(profile)
    assert counts.transactions == 5_000_000
    assert sum(counts.channels.values()) == counts.transactions
    assert sum(counts.states.values()) == counts.transactions
    assert sum(counts.archetypes.values()) == counts.malicious == 30_000
    assert counts.entities["devices"] == 350_000


def test_smoke_profile_preserves_exact_allocations() -> None:
    profile = read_profile(ROOT / "profiles" / "marketplace-5m.yaml")
    counts = scaled_counts(profile, 50_000)
    assert sum(counts.channels.values()) == 50_000
    assert sum(counts.states.values()) == 50_000
    assert sum(counts.archetypes.values()) == counts.malicious
    assert counts.confirmed <= counts.malicious


def test_largest_remainder_is_exact_and_stable() -> None:
    assert largest_remainder(11, [0.5, 0.3, 0.2]) == [6, 3, 2]


def test_stable_id_is_deterministic_and_typed() -> None:
    first = stable_id("acct", 42, 7)
    assert first == stable_id("acct", 42, 7)
    assert first != stable_id("acct", 43, 7)
    assert first.startswith("acct_")
