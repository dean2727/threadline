"""Write the UI API's OpenAPI schema and every event payload's JSON Schema to schema/."""

import json
import sys
from pathlib import Path

from threadline.contracts.registry import registered
from threadline.surfaces.ui_api import create_ui_app

out = Path(sys.argv[1] if len(sys.argv) > 1 else "schema")
out.mkdir(exist_ok=True)
app = create_ui_app(None, token="x", port=0)  # type: ignore[arg-type]
(out / "openapi.json").write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")
events = {f"{t}@v{v}": cls.model_json_schema() for (t, v), cls in sorted(registered().items())}
(out / "events.json").write_text(json.dumps(events, indent=2, sort_keys=True) + "\n")
print(f"wrote {out}/openapi.json and {out}/events.json ({len(events)} event types)")
