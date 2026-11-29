"""claude.ai's own sessions API: archive a chat, read its metadata."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path


def call(method: str, path: str) -> dict:
    """The claude.ai sessions API the CLI itself calls (found in its bundle,
    not documented), with their existing login. Raises on any failure."""
    home = Path.home()
    token = json.loads((home / ".claude/.credentials.json").read_text())["claudeAiOauth"]["accessToken"]
    org = json.loads((home / ".claude.json").read_text())["oauthAccount"]["organizationUuid"]
    req = urllib.request.Request(
        f"https://api.anthropic.com{path}",
        method=method,
        data=b"{}" if method == "POST" else None,
        headers={
            "Authorization": f"Bearer {token}",
            "anthropic-beta": "ccr-byoc-2025-07-29",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
            "x-organization-uuid": org,
        },
    )
    return json.load(urllib.request.urlopen(req, timeout=10))
