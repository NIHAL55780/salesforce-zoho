"""Generate JSON Schema for the CompetitiveSnapshot Pydantic model."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.models.schema import CompetitiveSnapshot

OUTPUT_PATH = PROJECT_ROOT / "schemas" / "competitive_schema.json"


def generate_schema() -> dict:
    """Return the JSON Schema dict for CompetitiveSnapshot."""
    return CompetitiveSnapshot.model_json_schema()


def write_schema(output_path: Path = OUTPUT_PATH) -> Path:
    """Generate and persist the JSON Schema to disk."""
    schema = generate_schema()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as schema_file:
        json.dump(schema, schema_file, indent=2)
        schema_file.write("\n")
    return output_path


def main() -> None:
    output_path = write_schema()
    print(f"Wrote JSON Schema to {output_path}")


if __name__ == "__main__":
    main()
