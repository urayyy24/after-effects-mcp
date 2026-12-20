#!/usr/bin/env python3
"""
One-Command Installer for the Optional Anime Mask Tracking Add-on
=================================================================
Installs optional computer-vision dependencies (opencv-python, numpy, pillow)
and verifies the add-on is ready for the main After Effects MCP server.
"""

import shutil
import subprocess
import sys
from pathlib import Path

ADDON_DIR = Path(__file__).resolve().parent
REQ_FILE = ADDON_DIR / "requirements.txt"


def main() -> int:
    print("=== After Effects MCP — Anime Mask Tracking Add-on Installer ===")
    if not REQ_FILE.is_file():
        print(f"[error] Missing {REQ_FILE}")
        return 1

    print(f"Installing dependencies from {REQ_FILE.name}...")
    res = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(REQ_FILE)])
    if res.returncode != 0:
        print("[error] pip install failed. Fix the error above and retry.")
        return res.returncode

    # Verify core imports
    missing = []
    for mod in ("cv2", "numpy", "PIL"):
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    if missing:
        print(f"[error] Could not import: {', '.join(missing)}")
        return 1

    print("[ok] opencv-python, numpy, and Pillow are ready.")
    ff = shutil.which("ffmpeg")
    if ff:
        print(f"[ok] ffmpeg detected: {ff} (luma_matte video export enabled)")
    else:
        print("[info] ffmpeg not found — editable `ae_mask` keyframes still work; install ffmpeg if you also want `luma_matte` MP4 export.")

    print("\nAdd-on is active automatically in the Normal and Full MCP profiles!")
    print("Restart or refresh MCP servers in your AI client to see the tracking options on `ae_mask`.")
    print("To disable without deleting, set env: AE_MCP_DISABLE_ADDONS=anime-mask")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
