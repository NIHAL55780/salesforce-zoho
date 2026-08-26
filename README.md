# Salesforce vs Zoho CRM - B2B Competitive Pricing & Feature Tracker

Academic Python project comparing **Salesforce Sales Cloud** and **Zoho CRM** pricing and features using an end-to-end data pipeline with strict Pydantic schemas.

## Business Scenario

Track and compare B2B CRM competitive intelligence between:

- **Salesforce** — Sales Cloud
- **Zoho** — Zoho CRM

## Project Structure

```
salesforce-zoho-competitive-tracker/
├── app/
│   ├── __init__.py
│   └── models/
│       ├── __init__.py
│       └── schema.py          # Pydantic v2 data models
├── tests/
│   └── test_schema.py         # Schema validation tests
├── schemas/                   # JSON schema exports (future)
├── data/
│   ├── raw/                   # Unvalidated extracted data (future)
│   └── validated/             # Validated snapshot output (future)
├── requirements.txt
├── .gitignore
└── README.md
```

## Requirements

- Python 3.11+
- Pydantic v2

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

## Run Tests

```bash
pytest
```

## Data Models

| Model | Description |
|-------|-------------|
| `Source` | Provenance for extracted data (URL, type, evidence) |
| `Feature` | A product feature and its availability tier |
| `Plan` | A pricing plan with features, AI features, and source |
| `Competitor` | A vendor (`Salesforce` or `Zoho`) with its product plans |
| `CompetitiveSnapshot` | A versioned, timestamped comparison snapshot |

All models use `ConfigDict(strict=True)` for strict type validation.

## Current Scope

This step implements the **project foundation and Pydantic data models** only. Web search, LLM integration, prompt injection protection, and pipeline stages are planned for later steps.
