"""Deterministic comparison engine for validated competitive snapshots."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.models.schema import CompetitiveSnapshot, Competitor, Feature, Plan


def normalize_feature_name(name: str) -> str:
    """Normalize a feature name for exact matching without inventing equivalence."""
    return " ".join(name.strip().lower().split())


def normalize_plan_name(name: str) -> str:
    """Normalize a plan name for exact matching."""
    return " ".join(name.strip().lower().split())


class PlanInfo(BaseModel):
    model_config = ConfigDict(strict=True)

    plan_name: str
    price: float | None
    currency: str | None
    billing_period: str
    billing_commitment: str


class PlanPriceDifference(BaseModel):
    model_config = ConfigDict(strict=True)

    comparison_key: str
    salesforce_plan_name: str
    zoho_plan_name: str
    salesforce_price: float | None
    zoho_price: float | None
    currency: str | None
    price_difference: float | None
    comparable: bool
    reason: str | None = None


class FeatureAvailabilityComparison(BaseModel):
    model_config = ConfigDict(strict=True)

    normalized_name: str
    salesforce_availability: str | None
    zoho_availability: str | None


class FeatureComparisonSection(BaseModel):
    model_config = ConfigDict(strict=True)

    common: list[str]
    salesforce_only: list[str]
    zoho_only: list[str]
    different_availability: list[FeatureAvailabilityComparison]


class ComparisonResult(BaseModel):
    model_config = ConfigDict(strict=True)

    snapshot_id: str
    salesforce_plans: list[PlanInfo]
    zoho_plans: list[PlanInfo]
    price_differences: list[PlanPriceDifference]
    features: FeatureComparisonSection
    ai_features: FeatureComparisonSection
    missing_information: list[str]


def _require_competitor(
    snapshot: CompetitiveSnapshot,
    company: str,
) -> Competitor:
    for competitor in snapshot.competitors:
        if competitor.company == company:
            return competitor
    raise ValueError(f"Snapshot is missing required competitor: {company}")


def _plan_to_info(plan: Plan) -> PlanInfo:
    return PlanInfo(
        plan_name=plan.plan_name,
        price=plan.price,
        currency=plan.currency,
        billing_period=plan.billing_period,
        billing_commitment=plan.billing_commitment,
    )


def _collect_features(plans: list[Plan]) -> dict[str, str]:
    features: dict[str, str] = {}
    for plan in plans:
        for feature in plan.features:
            key = normalize_feature_name(feature.name)
            features.setdefault(key, feature.name)
    return features


def _collect_ai_features(plans: list[Plan]) -> dict[str, str]:
    features: dict[str, str] = {}
    for plan in plans:
        for feature in plan.ai_features:
            key = normalize_feature_name(feature.name)
            features.setdefault(key, feature.name)
    return features


def _feature_availability_map(
    plans: list[Plan],
    *,
    ai: bool = False,
) -> dict[str, str]:
    availability: dict[str, str] = {}
    for plan in plans:
        feature_list = plan.ai_features if ai else plan.features
        for feature in feature_list:
            key = normalize_feature_name(feature.name)
            if key not in availability:
                availability[key] = feature.availability
    return availability


def _compare_feature_sets(
    salesforce_names: dict[str, str],
    zoho_names: dict[str, str],
) -> FeatureComparisonSection:
    salesforce_keys = set(salesforce_names)
    zoho_keys = set(zoho_names)

    common_keys = sorted(salesforce_keys & zoho_keys)
    salesforce_only_keys = sorted(salesforce_keys - zoho_keys)
    zoho_only_keys = sorted(zoho_keys - salesforce_keys)

    return FeatureComparisonSection(
        common=[salesforce_names[key] for key in common_keys],
        salesforce_only=[salesforce_names[key] for key in salesforce_only_keys],
        zoho_only=[zoho_names[key] for key in zoho_only_keys],
        different_availability=[],
    )


def _compare_feature_sets_with_availability(
    salesforce_plans: list[Plan],
    zoho_plans: list[Plan],
    *,
    ai: bool = False,
) -> FeatureComparisonSection:
    salesforce_names = _collect_ai_features(salesforce_plans) if ai else _collect_features(salesforce_plans)
    zoho_names = _collect_ai_features(zoho_plans) if ai else _collect_features(zoho_plans)
    salesforce_availability = _feature_availability_map(salesforce_plans, ai=ai)
    zoho_availability = _feature_availability_map(zoho_plans, ai=ai)

    section = _compare_feature_sets(salesforce_names, zoho_names)

    different_availability: list[FeatureAvailabilityComparison] = []
    for key in sorted(set(salesforce_names) & set(zoho_names)):
        sf_availability = salesforce_availability.get(key)
        zoho_av = zoho_availability.get(key)
        if sf_availability != zoho_av:
            different_availability.append(
                FeatureAvailabilityComparison(
                    normalized_name=key,
                    salesforce_availability=sf_availability,
                    zoho_availability=zoho_av,
                )
            )

    return FeatureComparisonSection(
        common=section.common,
        salesforce_only=section.salesforce_only,
        zoho_only=section.zoho_only,
        different_availability=different_availability,
    )


def compare_snapshot(snapshot: CompetitiveSnapshot) -> ComparisonResult:
    """Compare Salesforce Sales Cloud vs Zoho CRM from validated snapshot data."""
    salesforce = _require_competitor(snapshot, "Salesforce")
    zoho = _require_competitor(snapshot, "Zoho")

    salesforce_plans = [_plan_to_info(plan) for plan in salesforce.plans]
    zoho_plans = [_plan_to_info(plan) for plan in zoho.plans]

    missing_information = _collect_missing_information(salesforce, zoho)
    price_differences = _compare_plan_prices(salesforce.plans, zoho.plans, missing_information)

    return ComparisonResult(
        snapshot_id=snapshot.snapshot_id,
        salesforce_plans=salesforce_plans,
        zoho_plans=zoho_plans,
        price_differences=price_differences,
        features=_compare_feature_sets_with_availability(salesforce.plans, zoho.plans, ai=False),
        ai_features=_compare_feature_sets_with_availability(salesforce.plans, zoho.plans, ai=True),
        missing_information=sorted(set(missing_information)),
    )


def _compare_plan_prices(
    salesforce_plans: list[Plan],
    zoho_plans: list[Plan],
    missing_information: list[str],
) -> list[PlanPriceDifference]:
    zoho_by_name = {normalize_plan_name(plan.plan_name): plan for plan in zoho_plans}
    comparisons: list[PlanPriceDifference] = []

    for salesforce_plan in salesforce_plans:
        key = normalize_plan_name(salesforce_plan.plan_name)
        zoho_plan = zoho_by_name.get(key)
        if zoho_plan is None:
            continue

        comparison = _build_price_difference(salesforce_plan, zoho_plan, key)
        comparisons.append(comparison)
        if not comparison.comparable and comparison.reason:
            missing_information.append(comparison.reason)

    return comparisons


def _build_price_difference(
    salesforce_plan: Plan,
    zoho_plan: Plan,
    comparison_key: str,
) -> PlanPriceDifference:
    sf_price = salesforce_plan.price
    zoho_price = zoho_plan.price
    sf_currency = salesforce_plan.currency
    zoho_currency = zoho_plan.currency

    if sf_price is None and zoho_price is None:
        return PlanPriceDifference(
            comparison_key=comparison_key,
            salesforce_plan_name=salesforce_plan.plan_name,
            zoho_plan_name=zoho_plan.plan_name,
            salesforce_price=None,
            zoho_price=None,
            currency=sf_currency or zoho_currency,
            price_difference=None,
            comparable=False,
            reason=(
                f"Plan '{salesforce_plan.plan_name}' has no published price for either competitor."
            ),
        )

    if sf_price is None or zoho_price is None:
        return PlanPriceDifference(
            comparison_key=comparison_key,
            salesforce_plan_name=salesforce_plan.plan_name,
            zoho_plan_name=zoho_plan.plan_name,
            salesforce_price=sf_price,
            zoho_price=zoho_price,
            currency=sf_currency or zoho_currency,
            price_difference=None,
            comparable=False,
            reason=(
                f"Plan '{salesforce_plan.plan_name}' is missing price data for one competitor."
            ),
        )

    if sf_currency is None or zoho_currency is None:
        return PlanPriceDifference(
            comparison_key=comparison_key,
            salesforce_plan_name=salesforce_plan.plan_name,
            zoho_plan_name=zoho_plan.plan_name,
            salesforce_price=sf_price,
            zoho_price=zoho_price,
            currency=sf_currency or zoho_currency,
            price_difference=None,
            comparable=False,
            reason=(
                f"Plan '{salesforce_plan.plan_name}' is missing currency information."
            ),
        )

    if sf_currency != zoho_currency:
        return PlanPriceDifference(
            comparison_key=comparison_key,
            salesforce_plan_name=salesforce_plan.plan_name,
            zoho_plan_name=zoho_plan.plan_name,
            salesforce_price=sf_price,
            zoho_price=zoho_price,
            currency=None,
            price_difference=None,
            comparable=False,
            reason=(
                f"Plan '{salesforce_plan.plan_name}' uses different currencies "
                f"({sf_currency} vs {zoho_currency}) and cannot be directly compared "
                "without currency normalization."
            ),
        )

    return PlanPriceDifference(
        comparison_key=comparison_key,
        salesforce_plan_name=salesforce_plan.plan_name,
        zoho_plan_name=zoho_plan.plan_name,
        salesforce_price=sf_price,
        zoho_price=zoho_price,
        currency=sf_currency,
        price_difference=round(sf_price - zoho_price, 2),
        comparable=True,
        reason=None,
    )


def _collect_missing_information(
    salesforce: Competitor,
    zoho: Competitor,
) -> list[str]:
    notes: list[str] = []

    for competitor in (salesforce, zoho):
        for plan in competitor.plans:
            if plan.price is not None and plan.currency is None:
                notes.append(
                    f"{competitor.company} plan '{plan.plan_name}' has price without currency."
                )
            if plan.price is None:
                notes.append(
                    f"{competitor.company} plan '{plan.plan_name}' has no published price."
                )
            if plan.billing_period == "unknown":
                notes.append(
                    f"{competitor.company} plan '{plan.plan_name}' has unknown billing period."
                )
            if plan.billing_commitment == "unknown":
                notes.append(
                    f"{competitor.company} plan '{plan.plan_name}' has unknown billing commitment."
                )
            notes.extend(_missing_feature_notes(competitor.company, plan.features, "feature"))
            notes.extend(
                _missing_feature_notes(competitor.company, plan.ai_features, "AI feature")
            )

    return notes


def _missing_feature_notes(
    company: str,
    features: list[Feature],
    feature_kind: str,
) -> list[str]:
    notes: list[str] = []
    for feature in features:
        if feature.availability == "unknown":
            notes.append(
                f"{company} {feature_kind} '{feature.name}' has unknown availability."
            )
    return notes
