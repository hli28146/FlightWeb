from copy import deepcopy
import json
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT_KEY = hashlib.sha256(str(ROOT).encode("utf8")).hexdigest()[:20]
BACKEND_VERSION = hashlib.sha256(
    b"".join(path.read_bytes() for path in sorted(ROOT.glob("*.py")))
).hexdigest()[:20]
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf8"))


def asset(key):
    return ROOT / CONFIG["files"][key]


def template_with_options(template):
    result = deepcopy(template)
    options = CONFIG.get("templateOptions", {}).get(result["id"], {})
    if "generation" in options:
        result["generation"] = options["generation"]
    if "instructions" in options:
        result.setdefault("extraction", {})["instructions"] = options["instructions"]
    return result
