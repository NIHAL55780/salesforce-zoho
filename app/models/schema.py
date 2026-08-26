from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Source(BaseModel):
    model_config = ConfigDict(strict=True)

    url: str = Field(min_length=1)
    source_type: Literal["official", "third_party"]
    evidence: str = Field(min_length=1)


class Feature(BaseModel):
    model_config = ConfigDict(strict=True)

    name: str = Field(min_length=1)
    availability: Literal[
        "included",
        "limited",
        "addon",
        "not_included",
        "unknown",
    ]


class Plan(BaseModel):
    model_config = ConfigDict(strict=True)

    plan_name: str = Field(min_length=1)
    price: float | None = None
    currency: str | None = None
    billing_period: Literal[
        "monthly",
        "annual",
        "one_time",
        "usage_based",
        "unknown",
    ]
    billing_commitment: Literal[
        "monthly",
        "annual",
        "unknown",
    ]
    features: list[Feature]
    ai_features: list[Feature]
    source: Source


class Competitor(BaseModel):
    model_config = ConfigDict(strict=True)

    company: Literal["Salesforce", "Zoho"]
    product: Literal["Sales Cloud", "Zoho CRM"]
    plans: list[Plan]


class CompetitiveSnapshot(BaseModel):
    model_config = ConfigDict(strict=True)

    schema_version: Literal["1.0"]
    snapshot_id: str = Field(min_length=1)
    retrieved_at: datetime
    competitors: list[Competitor]
