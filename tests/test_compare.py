from datetime import datetime, timezone

from app.comparison.compare import compare_snapshot
from app.models.schema import (
    CompetitiveSnapshot,
    Competitor,
    Feature,
    Plan,
    Source,
)


def _make_source(url: str = "https://example.com/pricing") -> Source:
    return Source(
        url=url,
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


def _make_snapshot(
    salesforce_plans: list[Plan],
    zoho_plans: list[Plan],
) -> CompetitiveSnapshot:
    return CompetitiveSnapshot(
        schema_version="1.0",
        snapshot_id="comparison-test-001",
        retrieved_at=datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc),
        competitors=[
            Competitor(
                company="Salesforce",
                product="Sales Cloud",
                plans=salesforce_plans,
            ),
            Competitor(
                company="Zoho",
                product="Zoho CRM",
                plans=zoho_plans,
            ),
        ],
    )


def test_same_currency_price_comparison() -> None:
    snapshot = _make_snapshot(
        salesforce_plans=[_make_plan("Professional", price=75.0, currency="USD")],
        zoho_plans=[_make_plan("Professional", price=50.0, currency="USD")],
    )

    result = compare_snapshot(snapshot)

    assert len(result.price_differences) == 1
    comparison = result.price_differences[0]
    assert comparison.comparable is True
    assert comparison.currency == "USD"
    assert comparison.price_difference == 25.0


def test_different_currency_handling() -> None:
    snapshot = _make_snapshot(
        salesforce_plans=[_make_plan("Professional", price=75.0, currency="USD")],
        zoho_plans=[_make_plan("Professional", price=6000.0, currency="INR")],
    )

    result = compare_snapshot(snapshot)

    assert len(result.price_differences) == 1
    comparison = result.price_differences[0]
    assert comparison.comparable is False
    assert comparison.price_difference is None
    assert comparison.reason is not None
    assert "USD" in comparison.reason
    assert "INR" in comparison.reason
    assert "cannot be directly compared" in comparison.reason


def test_common_feature() -> None:
    snapshot = _make_snapshot(
        salesforce_plans=[
            _make_plan(
                "Standard",
                features=[Feature(name="Lead Management", availability="included")],
            )
        ],
        zoho_plans=[
            _make_plan(
                "Standard",
                features=[Feature(name="lead management", availability="included")],
            )
        ],
    )

    result = compare_snapshot(snapshot)

    assert "Lead Management" in result.features.common
    assert result.features.salesforce_only == []
    assert result.features.zoho_only == []


def test_salesforce_only_feature() -> None:
    snapshot = _make_snapshot(
        salesforce_plans=[
            _make_plan(
                "Enterprise",
                features=[Feature(name="Einstein Forecasting", availability="addon")],
            )
        ],
        zoho_plans=[_make_plan("Enterprise", features=[])],
    )

    result = compare_snapshot(snapshot)

    assert "Einstein Forecasting" in result.features.salesforce_only
    assert result.features.zoho_only == []


def test_zoho_only_feature() -> None:
    snapshot = _make_snapshot(
        salesforce_plans=[_make_plan("Standard", features=[])],
        zoho_plans=[
            _make_plan(
                "Standard",
                features=[Feature(name="Blueprint", availability="included")],
            )
        ],
    )

    result = compare_snapshot(snapshot)

    assert "Blueprint" in result.features.zoho_only
    assert result.features.salesforce_only == []


def test_different_feature_availability() -> None:
    snapshot = _make_snapshot(
        salesforce_plans=[
            _make_plan(
                "Professional",
                features=[Feature(name="Workflow Rules", availability="included")],
            )
        ],
        zoho_plans=[
            _make_plan(
                "Professional",
                features=[Feature(name="Workflow Rules", availability="limited")],
            )
        ],
    )

    result = compare_snapshot(snapshot)

    assert "Workflow Rules" in result.features.common
    assert len(result.features.different_availability) == 1
    diff = result.features.different_availability[0]
    assert diff.normalized_name == "workflow rules"
    assert diff.salesforce_availability == "included"
    assert diff.zoho_availability == "limited"


def test_plans_listed_for_each_competitor() -> None:
    snapshot = _make_snapshot(
        salesforce_plans=[
            _make_plan("Essentials", price=25.0, currency="USD", billing_commitment="monthly"),
            _make_plan("Professional", price=75.0, currency="USD"),
        ],
        zoho_plans=[
            _make_plan("Standard", price=14.0, currency="USD", billing_commitment="monthly"),
        ],
    )

    result = compare_snapshot(snapshot)

    assert [plan.plan_name for plan in result.salesforce_plans] == ["Essentials", "Professional"]
    assert [plan.plan_name for plan in result.zoho_plans] == ["Standard"]
    assert result.salesforce_plans[0].billing_commitment == "monthly"
    assert result.zoho_plans[0].billing_period == "monthly"
