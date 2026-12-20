"""Write a service's OpenAPI spec to contracts/<service>.json.

Run from the service directory: python ../../scripts/export_contracts.py <service>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from app.main import app  # noqa: E402

service = sys.argv[1]
out = Path(__file__).resolve().parent.parent / "contracts" / f"{service}.json"
out.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")
print(f"wrote {out}")
