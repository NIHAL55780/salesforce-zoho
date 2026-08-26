"""Historical snapshot change detection."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.comparison.compare import normalize_feature_name, normalize_plan_name
from app.models.schema import CompetitiveSnapshot, Competitor, Feature, Plan

ChangeType = Literal[
    "price_changed",
    "billing_period_changed",
    "plan_added",
    "plan_removed",
    "feature_added",
    "feature_removed",
    "feature_availability_changed",
]

CompanyName = Literal["Salesforce", "Zoho"]
ProductName = Literal["Sales Cloud", "Zoho CRM"]

DEFAULT_VALIDATED_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "validated"


class ChangeEvent(BaseModel):
    model_config = ConfigDict(strict=True)

    change_type: ChangeType
    company: CompanyName
    product: ProductName
    plan_name: str = Field(min_length=1)
    field: str = Field(min_length=1)
    previous_value: str | None = None
    current_value: str | None = None
    detected_at: datetime


class ChangeDetectionResult(BaseModel):
    model_config = ConfigDict(strict=True)

    previous_snapshot_id: str
    current_snapshot_id: str
    detected_at: datetime
    changes: list[ChangeEvent]


def load_snapshot_from_file(path: Path) -> CompetitiveSnapshot:
    """Load a validated snapshot JSON file."""
    return CompetitiveSnapshot.model_validate_json(path.read_text(encoding="utf-8"))


def load_snapshots_from_directory(
    directory: Path = DEFAULT_VALIDATED_DIR,
) -> list[CompetitiveSnapshot]:
    """Load all validated snapshots sorted by retrieval time."""
    if not directory.exists():
        return []

    snapshots = [
        load_snapshot_from_file(path)
        for path in directory.glob("*.json")
        if path.is_file()
    ]
    return sorted(snapshots, key=lambda snapshot: snapshot.retrieved_at)


def detect_changes(
    previous: CompetitiveSnapshot,
    current: CompetitiveSnapshot,
) -> ChangeDetectionResult:
    """Detect deterministic changes between two validated snapshots."""
    if previous.snapshot_id == current.snapshot_id:
        raise ValueError("Previous and current snapshots must be different.")

    changes: list[ChangeEvent] = []
    detected_at = current.retrieved_at

    previous_competitors = {competitor.company: competitor for competitor in previous.competitors}
    current_competitors = {competitor.company: competitor for competitor in current.competitors}

    for company in sorted(set(previous_competitors) | set(current_competitors)):
        previous_competitor = previous_competitors.get(company)
        current_competitor = current_competitors.get(company)

        if previous_competitor is None or current_competitor is None:
            continue

        changes.extend(
            _detect_competitor_changes(
                previous_competitor,
                current_competitor,
                detected_at=detected_at,
            )
        )

    return ChangeDetectionResult(
        previous_snapshot_id=previous.snapshot_id,
        current_snapshot_id=current.snapshot_id,
        detected_at=detected_at,
        changes=changes,
    )


def detect_changes_from_directory(
    directory: Path = DEFAULT_VALIDATED_DIR,
) -> ChangeDetectionResult | None:
    """Compare the two most recent validated snapshots in a directory."""
    snapshots = load_snapshots_from_directory(directory)
    if len(snapshots) < 2:
        return None
    return detect_changes(snapshots[-2], snapshots[-1])


def _detect_competitor_changes(
    previous: Competitor,
    current: Competitor,
    *,
    detected_at: datetime,
) -> list[ChangeEvent]:
    changes: list[ChangeEvent] = []

    previous_plans = {
        normalize_plan_name(plan.plan_name): plan for plan in previous.plans
    }
    current_plans = {
        normalize_plan_name(plan.plan_name): plan for plan in current.plans
    }

    for plan_key, current_plan in current_plans.items():
        if plan_key not in previous_plans:
            changes.append(
                _build_event(
                    change_type="plan_added",
                    company=current.company,
                    product=current.product,
                    plan_name=current_plan.plan_name,
                    field="plan",
                    previous_value=None,
                    current_value=current_plan.plan_name,
                    detected_at=detected_at,
                )
            )

    for plan_key, previous_plan in previous_plans.items():
        if plan_key not in current_plans:
            changes.append(
                _build_event(
                    change_type="plan_removed",
                    company=previous.company,
                    product=previous.product,
                    plan_name=previous_plan.plan_name,
                    field="plan",
                    previous_value=previous_plan.plan_name,
                    current_value=None,
                    detected_at=detected_at,
                )
            )

    for plan_key, current_plan in current_plans.items():
        previous_plan = previous_plans.get(plan_key)
        if previous_plan is None:
            continue

        changes.extend(
            _detect_plan_field_changes(
                previous_plan,
                current_plan,
                company=current.company,
                product=current.product,
                detected_at=detected_at,
            )
        )
        changes.extend(
            _detect_feature_changes(
                previous_plan,
                current_plan,
                company=current.company,
                product=current.product,
                detected_at=detected_at,
                ai=False,
            )
        )
        changes.extend(
            _detect_feature_changes(
                previous_plan,
                current_plan,
                company=current.company,
                product=current.product,
                detected_at=detected_at,
                ai=True,
            )
        )

    return changes


def _detect_plan_field_changes(
    previous_plan: Plan,
    current_plan: Plan,
    *,
    company: CompanyName,
    product: ProductName,
    detected_at: datetime,
) -> list[ChangeEvent]:
    changes: list[ChangeEvent] = []

    if previous_plan.price != current_plan.price:
        changes.append(
            _build_event(
                change_type="price_changed",
                company=company,
                product=product,
                plan_name=current_plan.plan_name,
                field="price",
                previous_value=_stringify_value(previous_plan.price),
                current_value=_stringify_value(current_plan.price),
                detected_at=detected_at,
            )
        )

    if previous_plan.billing_period != current_plan.billing_period:
        changes.append(
            _build_event(
                change_type="billing_period_changed",
                company=company,
                product=product,
                plan_name=current_plan.plan_name,
                field="billing_period",
                previous_value=previous_plan.billing_period,
                current_value=current_plan.billing_period,
                detected_at=detected_at,
            )
        )

    return changes


def _detect_feature_changes(
    previous_plan: Plan,
    current_plan: Plan,
    *,
    company: CompanyName,
    product: ProductName,
    detected_at: datetime,
    ai: bool,
) -> list[ChangeEvent]:
    field_prefix = "ai_feature" if ai else "feature"
    previous_features = _feature_map(previous_plan, ai=ai)
    current_features = _feature_map(current_plan, ai=ai)

    changes: list[ChangeEvent] = []

    for feature_key, current_feature in current_features.items():
        if feature_key not in previous_features:
            changes.append(
                _build_event(
                    change_type="feature_added",
                    company=company,
                    product=product,
                    plan_name=current_plan.plan_name,
                    field=field_prefix,
                    previous_value=None,
                    current_value=current_feature.name,
                    detected_at=detected_at,
                )
            )

    for feature_key, previous_feature in previous_features.items():
        if feature_key not in current_features:
            changes.append(
                _build_event(
                    change_type="feature_removed",
                    company=company,
                    product=product,
                    plan_name=previous_plan.plan_name,
                    field=field_prefix,
                    previous_value=previous_feature.name,
                    current_value=None,
                    detected_at=detected_at,
                )
            )

    for feature_key, current_feature in current_features.items():
        previous_feature = previous_features.get(feature_key)
        if previous_feature is None:
            continue
        if previous_feature.availability != current_feature.availability:
            changes.append(
                _build_event(
                    change_type="feature_availability_changed",
                    company=company,
                    product=product,
                    plan_name=current_plan.plan_name,
                    field=f"{field_prefix}_availability",
                    previous_value=previous_feature.availability,
                    current_value=current_feature.availability,
                    detected_at=detected_at,
                )
            )

    return changes


def _feature_map(plan: Plan, *, ai: bool) -> dict[str, Feature]:
    features = plan.ai_features if ai else plan.features
    return {normalize_feature_name(feature.name): feature for feature in features}


def _stringify_value(value: float | None) -> str | None:
    if value is None:
        return None
    return str(value)


def _build_event(
    *,
    change_type: ChangeType,
    company: CompanyName,
    product: ProductName,
    plan_name: str,
    field: str,
    previous_value: str | None,
    current_value: str | None,
    detected_at: datetime,
) -> ChangeEvent:
    return ChangeEvent(
        change_type=change_type,
        company=company,
        product=product,
        plan_name=plan_name,
        field=field,
        previous_value=previous_value,
        current_value=current_value,
        detected_at=detected_at,
    )
