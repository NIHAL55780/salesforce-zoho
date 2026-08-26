import json
from pathlib import Path

import pytest

from scripts.generate_schema import OUTPUT_PATH, generate_schema, write_schema

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def generated_schema_file() -> Path:
    return write_schema()


@pytest.fixture(scope="module")
def schema(generated_schema_file: Path) -> dict:
    with generated_schema_file.open(encoding="utf-8") as schema_file:
        return json.load(schema_file)


def test_schema_file_exists(generated_schema_file: Path) -> None:
    assert generated_schema_file.exists()
    assert generated_schema_file == PROJECT_ROOT / "schemas" / "competitive_schema.json"


def test_schema_is_valid_json(generated_schema_file: Path) -> None:
    with generated_schema_file.open(encoding="utf-8") as schema_file:
        loaded = json.load(schema_file)

    assert isinstance(loaded, dict)


def test_root_schema_represents_competitive_snapshot(schema: dict) -> None:
    expected = generate_schema()

    assert schema["title"] == "CompetitiveSnapshot"
    assert schema["type"] == "object"
    assert schema == expected


def test_required_root_fields_present(schema: dict) -> None:
    assert set(schema["required"]) == {
        "schema_version",
        "snapshot_id",
        "retrieved_at",
        "competitors",
    }

    root_properties = schema["properties"]
    assert "schema_version" in root_properties
    assert "snapshot_id" in root_properties
    assert "retrieved_at" in root_properties
    assert "competitors" in root_properties


def test_competitor_information_is_represented(schema: dict) -> None:
    competitor_schema = schema["$defs"]["Competitor"]

    assert competitor_schema["title"] == "Competitor"
    assert set(competitor_schema["required"]) == {"company", "product", "plans"}

    company_property = competitor_schema["properties"]["company"]
    assert company_property["enum"] == ["Salesforce", "Zoho"]

    product_property = competitor_schema["properties"]["product"]
    assert product_property["enum"] == ["Sales Cloud", "Zoho CRM"]

    plans_property = competitor_schema["properties"]["plans"]
    assert plans_property["type"] == "array"
    assert plans_property["items"]["$ref"] == "#/$defs/Plan"


def test_plan_information_is_represented(schema: dict) -> None:
    plan_schema = schema["$defs"]["Plan"]

    assert plan_schema["title"] == "Plan"
    assert set(plan_schema["required"]) == {
        "plan_name",
        "billing_period",
        "billing_commitment",
        "features",
        "ai_features",
        "source",
    }

    plan_properties = plan_schema["properties"]
    assert plan_properties["plan_name"]["type"] == "string"
    assert plan_properties["billing_period"]["enum"] == [
        "monthly",
        "annual",
        "one_time",
        "usage_based",
        "unknown",
    ]
    assert plan_properties["features"]["items"]["$ref"] == "#/$defs/Feature"
    assert plan_properties["ai_features"]["items"]["$ref"] == "#/$defs/Feature"
    assert plan_properties["source"]["$ref"] == "#/$defs/Source"
