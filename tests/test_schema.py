from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models.schema import (
    CompetitiveSnapshot,
    Competitor,
    Feature,
    Plan,
    Source,
)


def _make_source(url: str = "https://www.salesforce.com/pricing") -> Source:
    return Source(
        url=url,
        source_type="official",
        evidence="Pricing page listing Sales Cloud tiers.",
    )


def _make_feature(
    name: str = "Lead Management",
    availability: str = "included",
) -> Feature:
    return Feature(name=name, availability=availability)


def _make_plan(
    plan_name: str = "Professional",
    price: float | None = 75.0,
    currency: str | None = "USD",
    source: Source | None = None,
) -> Plan:
    return Plan(
        plan_name=plan_name,
        price=price,
        currency=currency,
        billing_period="monthly",
        billing_commitment="annual",
        features=[_make_feature()],
        ai_features=[_make_feature(name="Einstein AI", availability="addon")],
        source=source or _make_source(),
    )


def test_valid_salesforce_example() -> None:
    competitor = Competitor(
        company="Salesforce",
        product="Sales Cloud",
        plans=[
            _make_plan(
                plan_name="Essentials",
                price=25.0,
                source=_make_source("https://www.salesforce.com/sales/pricing/"),
            ),
            _make_plan(
                plan_name="Professional",
                price=75.0,
                source=_make_source("https://www.salesforce.com/sales/pricing/"),
            ),
        ],
    )

    snapshot = CompetitiveSnapshot(
        schema_version="1.0",
        snapshot_id="sf-2026-08-26-001",
        retrieved_at=datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc),
        competitors=[competitor],
    )

    assert snapshot.schema_version == "1.0"
    assert snapshot.competitors[0].company == "Salesforce"
    assert snapshot.competitors[0].product == "Sales Cloud"
    assert len(snapshot.competitors[0].plans) == 2
    assert snapshot.competitors[0].plans[0].price == 25.0


def test_valid_zoho_example() -> None:
    zoho_source = Source(
        url="https://www.zoho.com/crm/pricing.html",
        source_type="official",
        evidence="Zoho CRM pricing table for Standard and Professional tiers.",
    )

    competitor = Competitor(
        company="Zoho",
        product="Zoho CRM",
        plans=[
            Plan(
                plan_name="Standard",
                price=14.0,
                currency="USD",
                billing_period="monthly",
                billing_commitment="monthly",
                features=[
                    Feature(name="Pipeline Management", availability="included"),
                    Feature(name="Workflow Rules", availability="limited"),
                ],
                ai_features=[
                    Feature(name="Zia AI Assistant", availability="included"),
                ],
                source=zoho_source,
            ),
            Plan(
                plan_name="Professional",
                price=23.0,
                currency="USD",
                billing_period="monthly",
                billing_commitment="annual",
                features=[
                    Feature(name="Sales Forecasting", availability="included"),
                ],
                ai_features=[
                    Feature(name="Predictive AI", availability="addon"),
                ],
                source=zoho_source,
            ),
        ],
    )

    snapshot = CompetitiveSnapshot(
        schema_version="1.0",
        snapshot_id="zoho-2026-08-26-001",
        retrieved_at=datetime(2026, 8, 26, 12, 30, tzinfo=timezone.utc),
        competitors=[competitor],
    )

    assert snapshot.competitors[0].company == "Zoho"
    assert snapshot.competitors[0].product == "Zoho CRM"
    assert snapshot.competitors[0].plans[1].billing_commitment == "annual"
    assert snapshot.competitors[0].plans[0].features[1].availability == "limited"


def test_invalid_availability_literal() -> None:
    with pytest.raises(ValidationError) as exc_info:
        Feature(name="Custom Dashboards", availability="premium_only")

    errors = exc_info.value.errors()
    assert any(error["loc"] == ("availability",) for error in errors)


def test_invalid_strict_typing_price_must_be_float() -> None:
    with pytest.raises(ValidationError) as exc_info:
        Plan(
            plan_name="Enterprise",
            price="199.99",
            currency="USD",
            billing_period="monthly",
            billing_commitment="annual",
            features=[_make_feature()],
            ai_features=[],
            source=_make_source(),
        )

    errors = exc_info.value.errors()
    assert any(error["loc"] == ("price",) for error in errors)


def test_invalid_company_name() -> None:
    with pytest.raises(ValidationError) as exc_info:
        Competitor(
            company="HubSpot",
            product="Sales Cloud",
            plans=[_make_plan()],
        )

    errors = exc_info.value.errors()
    assert any(error["loc"] == ("company",) for error in errors)
