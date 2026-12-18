"""The one settings file a user signs in to: read and update it without ever handing a secret back to the browser.

The staff launcher keeps it outside the app folder (WBB_ENV_FILE); in development it is wbb-scout/.env.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from app.config import ROOT, get_settings


def path() -> Path:
    return Path(os.environ["WBB_ENV_FILE"]) if os.environ.get("WBB_ENV_FILE") else ROOT / ".env"


def save(values: dict[str, str]) -> None:
    """Set KEY=value lines (replacing existing ones), keep everything else, and apply them to this process."""
    for k, v in values.items():
        if not k.isupper() or any(c in v for c in "\r\n") or v != v.strip():
            raise ValueError(f"{k}: values cannot contain line breaks or leading/trailing spaces.")
    p = path()
    lines = p.read_text().splitlines() if p.exists() else []
    left = dict(values)
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip()
        if key in left and not line.lstrip().startswith("#"):
            out.append(f"{key}={left.pop(key)}")
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in left.items()]
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".env.")  # created 0600; replaced atomically
    with os.fdopen(fd, "w") as fh:
        fh.write("\n".join(out) + "\n")
    os.replace(tmp, p)
    # environment variables outrank the file (see config.Settings), so a value set by the launcher or plugin would
    # otherwise hide what was just saved
    os.environ.update(values)
    reload()


def reload() -> None:
    from app import assistant

    get_settings.cache_clear()
    assistant._models_cache.clear()
    assistant.tool_definitions.cache_clear()
