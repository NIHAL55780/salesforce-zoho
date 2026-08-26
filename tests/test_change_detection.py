from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.comparison.change_detection import (
    ChangeEvent,
    detect_changes,
    load_snapshots_from_directory,
)
from app.models.schema import (
    CompetitiveSnapshot,
    Competitor,
    Feature,
    Plan,
    Source,
)


def _make_source() -> Source:
    return Source(
        url="https://example.com/pricing",
        source_type="official",
        evidence="Official pricing evidence.",
    )


def _make_plan(
    plan_name: str,
    *,
    price: float | None = 75.0,
    currency: str | None = "USD",
    billing_period: str = "monthly",
    billing_commitment: str = "annual",
    features: list[Feature] | None = None,
    ai_features: list[Feature] | None = None,
) -> Plan:
    return Plan(
        plan_name=plan_name,
        price=price,
        currency=currency,
        billing_period=billing_period,
        billing_commitment=billing_commitment,
        features=features or [],
        ai_features=ai_features or [],
        source=_make_source(),
    )


def _make_competitor(
    company: str,
    product: str,
    plans: list[Plan],
) -> Competitor:
    return Competitor(
        company=company,
        product=product,
        plans=plans,
    )


def _make_snapshot(
    snapshot_id: str,
    retrieved_at: datetime,
    competitors: list[Competitor],
) -> CompetitiveSnapshot:
    return CompetitiveSnapshot(
        schema_version="1.0",
        snapshot_id=snapshot_id,
        retrieved_at=retrieved_at,
        competitors=competitors,
    )


def _base_competitors(plans: list[Plan]) -> list[Competitor]:
    return [
        _make_competitor("Salesforce", "Sales Cloud", plans),
        _make_competitor("Zoho", "Zoho CRM", [_make_plan("Standard", price=14.0)]),
    ]


def _detect_single_company_change(
    previous_plans: list[Plan],
    current_plans: list[Plan],
    *,
    change_type: str,
) -> ChangeEvent:
    previous = _make_snapshot(
        "previous-001",
        datetime(2026, 8, 25, 12, 0, tzinfo=timezone.utc),
        _base_competitors(previous_plans),
    )
    current = _make_snapshot(
        "current-001",
        datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc),
        _base_competitors(current_plans),
    )

    result = detect_changes(previous, current)
    matches = [
        change for change in result.changes if change.change_type == change_type
    ]
    assert len(matches) == 1
    return matches[0]


def test_price_changed() -> None:
    change = _detect_single_company_change(
        [_make_plan("Professional", price=75.0)],
        [_make_plan("Professional", price=80.0)],
        change_type="price_changed",
    )

    assert change.company == "Salesforce"
    assert change.plan_name == "Professional"
    assert change.field == "price"
    assert change.previous_value == "75.0"
    assert change.current_value == "80.0"


def test_billing_period_changed() -> None:
    change = _detect_single_company_change(
        [_make_plan("Professional", billing_period="monthly")],
        [_make_plan("Professional", billing_period="annual")],
        change_type="billing_period_changed",
    )

    assert change.field == "billing_period"
    assert change.previous_value == "monthly"
    assert change.current_value == "annual"


def test_plan_added() -> None:
    change = _detect_single_company_change(
        [_make_plan("Essentials", price=25.0)],
        [
            _make_plan("Essentials", price=25.0),
            _make_plan("Enterprise", price=150.0),
        ],
        change_type="plan_added",
    )

    assert change.field == "plan"
    assert change.previous_value is None
    assert change.current_value == "Enterprise"


def test_plan_removed() -> None:
    change = _detect_single_company_change(
        [
            _make_plan("Essentials", price=25.0),
            _make_plan("Enterprise", price=150.0),
        ],
        [_make_plan("Essentials", price=25.0)],
        change_type="plan_removed",
    )

    assert change.field == "plan"
    assert change.previous_value == "Enterprise"
    assert change.current_value is None


def test_feature_added() -> None:
    change = _detect_single_company_change(
        [_make_plan("Professional", features=[])],
        [
            _make_plan(
                "Professional",
                features=[Feature(name="Lead Management", availability="included")],
            )
        ],
        change_type="feature_added",
    )

    assert change.field == "feature"
    assert change.previous_value is None
    assert change.current_value == "Lead Management"


def test_feature_removed() -> None:
    change = _detect_single_company_change(
        [
            _make_plan(
                "Professional",
                features=[Feature(name="Lead Management", availability="included")],
            )
        ],
        [_make_plan("Professional", features=[])],
        change_type="feature_removed",
    )

    assert change.field == "feature"
    assert change.previous_value == "Lead Management"
    assert change.current_value is None


def test_feature_availability_changed() -> None:
    change = _detect_single_company_change(
        [
            _make_plan(
                "Professional",
                features=[Feature(name="Workflow Rules", availability="included")],
            )
        ],
        [
            _make_plan(
                "Professional",
                features=[Feature(name="Workflow Rules", availability="limited")],
            )
        ],
        change_type="feature_availability_changed",
    )

    assert change.field == "feature_availability"
    assert change.previous_value == "included"
    assert change.current_value == "limited"


def test_detect_changes_sets_detected_at_from_current_snapshot() -> None:
    detected_at = datetime(2026, 8, 26, 15, 30, tzinfo=timezone.utc)
    previous = _make_snapshot(
        "previous-002",
        datetime(2026, 8, 25, 12, 0, tzinfo=timezone.utc),
        _base_competitors([_make_plan("Professional", price=75.0)]),
    )
    current = _make_snapshot(
        "current-002",
        detected_at,
        _base_competitors([_make_plan("Professional", price=80.0)]),
    )

    result = detect_changes(previous, current)

    assert result.detected_at == detected_at
    assert result.changes[0].detected_at == detected_at


def test_load_snapshots_from_directory_sorted_by_retrieved_at(tmp_path: Path) -> None:
    older = _make_snapshot(
        "older",
        datetime(2026, 8, 25, 12, 0, tzinfo=timezone.utc),
        _base_competitors([_make_plan("Professional", price=75.0)]),
    )
    newer = _make_snapshot(
        "newer",
        datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc),
        _base_competitors([_make_plan("Professional", price=80.0)]),
    )

    (tmp_path / "b-newer.json").write_text(newer.model_dump_json(indent=2), encoding="utf-8")
    (tmp_path / "a-older.json").write_text(older.model_dump_json(indent=2), encoding="utf-8")

    snapshots = load_snapshots_from_directory(tmp_path)

    assert [snapshot.snapshot_id for snapshot in snapshots] == ["older", "newer"]


def test_detect_changes_requires_different_snapshot_ids() -> None:
    snapshot = _make_snapshot(
        "same-id",
        datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc),
        _base_competitors([_make_plan("Professional")]),
    )

    with pytest.raises(ValueError, match="must be different"):
        detect_changes(snapshot, snapshot)
