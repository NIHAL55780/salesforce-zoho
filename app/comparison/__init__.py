"""Salesforce vs Zoho competitive comparison."""

from app.comparison.change_detection import (
    ChangeDetectionResult,
    ChangeEvent,
    detect_changes,
    detect_changes_from_directory,
    load_snapshot_from_file,
    load_snapshots_from_directory,
)
from app.comparison.compare import (
    ComparisonResult,
    FeatureAvailabilityComparison,
    PlanInfo,
    PlanPriceDifference,
    compare_snapshot,
    normalize_feature_name,
)

__all__ = [
    "ChangeDetectionResult",
    "ChangeEvent",
    "ComparisonResult",
    "FeatureAvailabilityComparison",
    "PlanInfo",
    "PlanPriceDifference",
    "compare_snapshot",
    "detect_changes",
    "detect_changes_from_directory",
    "load_snapshot_from_file",
    "load_snapshots_from_directory",
    "normalize_feature_name",
]
