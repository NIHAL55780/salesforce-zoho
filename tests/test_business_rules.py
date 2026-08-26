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
from app.validation.business_rules import (
    BusinessValidationError,
    SchemaValidationError,
    assert_business_rules,
    validate_business_rules,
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
    billing_period: str = "monthly",
    billing_commitment: str = "annual",
    source: Source | None = None,
) -> Plan:
    return Plan(
        plan_name=plan_name,
        price=price,
        currency=currency,
        billing_period=billing_period,
        billing_commitment=billing_commitment,
        features=[_make_feature()],
        ai_features=[_make_feature(name="Einstein AI", availability="addon")],
        source=source or _make_source(),
    )


def _make_snapshot(competitors: list[Competitor]) -> CompetitiveSnapshot:
    return CompetitiveSnapshot(
        schema_version="1.0",
        snapshot_id="test-snapshot-001",
        retrieved_at=datetime(2026, 8, 26, 12, 0, tzinfo=timezone.utc),
        competitors=competitors,
    )


def _make_salesforce_snapshot() -> CompetitiveSnapshot:
    return _make_snapshot(
        [
            Competitor(
                company="Salesforce",
                product="Sales Cloud",
                plans=[
                    _make_plan(
                        plan_name="Essentials",
                        price=25.0,
                        billing_commitment="annual",
                        source=_make_source(
                            "https://www.salesforce.com/sales/pricing/"
                        ),
                    ),
                ],
            )
        ]
    )


def _make_zoho_snapshot() -> CompetitiveSnapshot:
    zoho_source = Source(
        url="https://www.zoho.com/crm/pricing.html",
        source_type="official",
        evidence="Zoho CRM pricing table.",
    )
    return _make_snapshot(
        [
            Competitor(
                company="Zoho",
                product="Zoho CRM",
                plans=[
                    Plan(
                        plan_name="Standard",
                        price=14.0,
                        currency="USD",
                        billing_period="monthly",
                        billing_commitment="monthly",
                        features=[_make_feature(name="Pipeline Management")],
                        ai_features=[_make_feature(name="Zia AI Assistant")],
                        source=zoho_source,
                    ),
                ],
            )
        ]
    )


def test_valid_salesforce_plan_passes_business_rules() -> None:
    snapshot = _make_salesforce_snapshot()

    result = validate_business_rules(snapshot)

    assert result.is_valid is True
    assert result.violations == []
    assert_business_rules(snapshot)


def test_valid_zoho_plan_passes_business_rules() -> None:
    snapshot = _make_zoho_snapshot()

    result = validate_business_rules(snapshot)

    assert result.is_valid is True
    assert result.violations == []


def test_negative_price_fails_business_rules() -> None:
    snapshot = _make_snapshot(
        [
            Competitor(
                company="Salesforce",
                product="Sales Cloud",
                plans=[_make_plan(price=-10.0, currency="USD")],
            )
        ]
    )

    result = validate_business_rules(snapshot)

    assert result.is_valid is False
    assert len(result.violations) == 1
    assert result.violations[0].rule == "RULE_1"
    assert result.violations[0].location.endswith(".price")

    with pytest.raises(BusinessValidationError) as exc_info:
        assert_business_rules(snapshot)

    assert exc_info.value.violations[0].rule == "RULE_1"


def test_missing_currency_fails_business_rules() -> None:
    snapshot = _make_snapshot(
        [
            Competitor(
                company="Zoho",
                product="Zoho CRM",
                plans=[_make_plan(price=99.0, currency=None)],
            )
        ]
    )

    result = validate_business_rules(snapshot)

    assert result.is_valid is False
    assert len(result.violations) == 1
    assert result.violations[0].rule == "RULE_2"
    assert result.violations[0].location.endswith(".currency")


def test_missing_source_url_fails_business_rules() -> None:
    blank_source = Source.model_construct(
        url="   ",
        source_type="official",
        evidence="Whitespace-only URL should fail business validation.",
    )
    snapshot = _make_snapshot(
        [
            Competitor(
                company="Salesforce",
                product="Sales Cloud",
                plans=[_make_plan(source=blank_source)],
            )
        ]
    )

    result = validate_business_rules(snapshot)

    assert result.is_valid is False
    assert len(result.violations) == 1
    assert result.violations[0].rule == "RULE_6"
    assert result.violations[0].location.endswith(".source.url")


def test_contact_sales_no_price_passes_business_rules() -> None:
    snapshot = _make_snapshot(
        [
            Competitor(
                company="Salesforce",
                product="Sales Cloud",
                plans=[
                    _make_plan(
                        plan_name="Enterprise",
                        price=None,
                        currency=None,
                        billing_commitment="unknown",
                    )
                ],
            )
        ]
    )

    result = validate_business_rules(snapshot)

    assert result.is_valid is True
    assert result.violations == []


def test_invalid_billing_combination_fails_business_rules() -> None:
    snapshot = _make_snapshot(
        [
            Competitor(
                company="Zoho",
                product="Zoho CRM",
                plans=[
                    _make_plan(
                        billing_period="annual",
                        billing_commitment="monthly",
                    )
                ],
            )
        ]
    )

    result = validate_business_rules(snapshot)

    assert result.is_valid is False
    assert len(result.violations) == 1
    assert result.violations[0].rule == "RULE_5"
    assert result.violations[0].location.endswith(".billing_commitment")


def test_schema_validation_error_is_distinct_from_business_validation() -> None:
    with pytest.raises(SchemaValidationError) as schema_exc:
        Plan(
            plan_name="Enterprise",
            price="not-a-number",
            currency="USD",
            billing_period="monthly",
            billing_commitment="annual",
            features=[_make_feature()],
            ai_features=[],
            source=_make_source(),
        )

    assert isinstance(schema_exc.value, ValidationError)

    valid_plan = _make_plan(price=50.0, currency="USD")
    business_result = validate_business_rules(
        _make_snapshot(
            [Competitor(company="Salesforce", product="Sales Cloud", plans=[valid_plan])]
        )
    )

    assert business_result.is_valid is True
    assert not isinstance(business_result, ValidationError)


def test_invalid_feature_availability_detected_at_business_layer() -> None:
    invalid_feature = Feature.model_construct(
        name="Custom Dashboards",
        availability="premium_only",
    )
    plan = Plan.model_construct(
        plan_name="Enterprise",
        price=100.0,
        currency="USD",
        billing_period="monthly",
        billing_commitment="annual",
        features=[invalid_feature],
        ai_features=[],
        source=_make_source(),
    )
    snapshot = _make_snapshot(
        [Competitor(company="Salesforce", product="Sales Cloud", plans=[plan])]
    )

    result = validate_business_rules(snapshot)

    assert result.is_valid is False
    assert result.violations[0].rule == "RULE_7"
