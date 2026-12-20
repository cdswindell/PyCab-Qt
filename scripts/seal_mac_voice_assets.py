"""Record the optional native-resource build without models or credentials."""

import hashlib
import json
from pathlib import Path
import platform
import os
import sys

root = Path(sys.argv[1]).resolve()
files = [
    path
    for path in root.rglob("*")
    if path.is_file()
    and path.name != "assets.json"
    and not any(part.startswith(".") for part in path.relative_to(root).parts)
]
(root / "assets.json").write_text(
    json.dumps(
        {
            "architecture": platform.machine(),
            "deployment_target": os.environ.get("MACOSX_DEPLOYMENT_TARGET", platform.mac_ver()[0]),
            "sha256": {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest() for path in files},
        },
        indent=2,
    )
    + "\n"
)
