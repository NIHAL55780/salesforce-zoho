"""Business-rule validation for competitive pricing snapshots."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, ValidationError

from app.models.schema import CompetitiveSnapshot, Feature, Plan

# Re-export for callers that need to distinguish validation layers.
SchemaValidationError = ValidationError

VALID_AVAILABILITY_VALUES = frozenset(
    {
        "included",
        "limited",
        "addon",
        "not_included",
        "unknown",
    }
)

VALID_COMPANIES = frozenset({"Salesforce", "Zoho"})

MONTHLY_BILLING_COMMITMENTS = frozenset({"monthly", "annual", "unknown"})
ANNUAL_BILLING_COMMITMENTS = frozenset({"annual", "unknown"})


class BusinessRuleViolation(BaseModel):
    model_config = ConfigDict(strict=True)

    rule: str
    message: str
    location: str


class BusinessValidationResult(BaseModel):
    model_config = ConfigDict(strict=True)

    is_valid: bool
    violations: list[BusinessRuleViolation]


class BusinessValidationError(Exception):
    """Raised when one or more business rules fail."""

    def __init__(self, violations: list[BusinessRuleViolation]) -> None:
        self.violations = violations
        summary = "; ".join(
            f"{violation.rule} at {violation.location}: {violation.message}"
            for violation in violations
        )
        super().__init__(summary)


def validate_business_rules(snapshot: CompetitiveSnapshot) -> BusinessValidationResult:
    """Validate business rules for a schema-valid CompetitiveSnapshot."""
    violations: list[BusinessRuleViolation] = []

    for competitor_index, competitor in enumerate(snapshot.competitors):
        competitor_location = f"competitors[{competitor_index}]"

        if competitor.company not in VALID_COMPANIES:
            violations.append(
                BusinessRuleViolation(
                    rule="RULE_8",
                    message=(
                        f"Company must be one of {sorted(VALID_COMPANIES)}, "
                        f"got {competitor.company!r}."
                    ),
                    location=f"{competitor_location}.company",
                )
            )

        for plan_index, plan in enumerate(competitor.plans):
            plan_location = f"{competitor_location}.plans[{plan_index}]"
            violations.extend(_validate_plan(plan, plan_location))

    return BusinessValidationResult(
        is_valid=not violations,
        violations=violations,
    )


def assert_business_rules(snapshot: CompetitiveSnapshot) -> None:
    """Raise BusinessValidationError if any business rule fails."""
    result = validate_business_rules(snapshot)
    if not result.is_valid:
        raise BusinessValidationError(result.violations)


def _validate_plan(plan: Plan, location: str) -> list[BusinessRuleViolation]:
    violations: list[BusinessRuleViolation] = []

    violations.extend(_validate_price_and_currency(plan, location))
    violations.extend(_validate_billing_combination(plan, location))
    violations.extend(_validate_source_url(plan, location))

    for feature_index, feature in enumerate(plan.features):
        violations.extend(
            _validate_feature_availability(
                feature,
                f"{location}.features[{feature_index}]",
            )
        )

    for feature_index, feature in enumerate(plan.ai_features):
        violations.extend(
            _validate_feature_availability(
                feature,
                f"{location}.ai_features[{feature_index}]",
            )
        )

    return violations


def _validate_price_and_currency(
    plan: Plan,
    location: str,
) -> list[BusinessRuleViolation]:
    violations: list[BusinessRuleViolation] = []

    if plan.price is not None and plan.price < 0:
        violations.append(
            BusinessRuleViolation(
                rule="RULE_1",
                message="Price cannot be negative.",
                location=f"{location}.price",
            )
        )

    if plan.price is not None and plan.currency is None:
        violations.append(
            BusinessRuleViolation(
                rule="RULE_2",
                message="Currency is required when price is provided.",
                location=f"{location}.currency",
            )
        )

    return violations


def _validate_billing_combination(
    plan: Plan,
    location: str,
) -> list[BusinessRuleViolation]:
    violations: list[BusinessRuleViolation] = []

    if plan.billing_period == "monthly":
        if plan.billing_commitment not in MONTHLY_BILLING_COMMITMENTS:
            violations.append(
                BusinessRuleViolation(
                    rule="RULE_4",
                    message=(
                        "Plans billed monthly must have billing_commitment of "
                        "'monthly', 'annual', or 'unknown'."
                    ),
                    location=f"{location}.billing_commitment",
                )
            )
    elif plan.billing_period == "annual":
        if plan.billing_commitment not in ANNUAL_BILLING_COMMITMENTS:
            violations.append(
                BusinessRuleViolation(
                    rule="RULE_5",
                    message=(
                        "Plans billed annually must have billing_commitment of "
                        "'annual' or 'unknown'."
                    ),
                    location=f"{location}.billing_commitment",
                )
            )

    return violations


def _validate_source_url(plan: Plan, location: str) -> list[BusinessRuleViolation]:
    url = plan.source.url.strip()
    if not url:
        return [
            BusinessRuleViolation(
                rule="RULE_6",
                message="Every plan must include a non-empty source URL.",
                location=f"{location}.source.url",
            )
        ]
    return []


def _validate_feature_availability(
    feature: Feature,
    location: str,
) -> list[BusinessRuleViolation]:
    if feature.availability in VALID_AVAILABILITY_VALUES:
        return []

    return [
        BusinessRuleViolation(
            rule="RULE_7",
            message=(
                f"Feature availability must be one of "
                f"{sorted(VALID_AVAILABILITY_VALUES)}, "
                f"got {feature.availability!r}."
            ),
            location=f"{location}.availability",
        )
    ]
