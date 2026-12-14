#!/usr/bin/env python3
"""After Effects MCP Server — Full Profile (all 66 capabilities, merged & token-optimized)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402

if __name__ == "__main__":
    server.main(profile="full")
