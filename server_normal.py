#!/usr/bin/env python3
"""After Effects MCP Server — Normal Profile (full 2D/motion suite + basic 3D, no heavy 3D builders)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402

if __name__ == "__main__":
    server.main(profile="normal")
