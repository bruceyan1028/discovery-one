"""UTF-8 snapshot encoding shared by the board and channel exports."""

import json
from typing import Any

# The UTF-8 codec used by FastAPI avoids materialising the entire multilingual
# snapshot as a four-byte-per-character Python string. Older CLI installs can
# still read and write the same files using the standard library.
try:
    from pydantic_core import from_json, to_json
except ImportError:
    from_json = json.loads

    def to_json(value: Any) -> bytes:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
