#!/usr/bin/env python3
"""After Effects MCP Server — Lightweight Profile (lowest token usage, core basics only)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402

if __name__ == "__main__":
    server.main(profile="lightweight")
