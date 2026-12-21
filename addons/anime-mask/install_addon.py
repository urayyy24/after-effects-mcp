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
    try:
        import cv2  # type: ignore
        has_dis = hasattr(cv2, "DISOpticalFlow_create")
        print(f"[ok] OpenCV {cv2.__version__} (DISOpticalFlow fast tracker: {'enabled' if has_dis else 'fallback'})")
    except Exception:
        pass

    # Optional --gpu flag installs DirectML/CUDA ONNX acceleration for local .onnx anime models (e.g. isnet-anime)
    if "--gpu" in sys.argv[1:]:
        gpu_pkg = "onnxruntime-directml" if sys.platform == "win32" else "onnxruntime-gpu"
        print(f"Installing optional GPU ONNX accelerator ({gpu_pkg})...")
        # Avoid onnxruntime CPU/GPU namespace collision on Windows
        subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "onnxruntime"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        g_res = subprocess.run([sys.executable, "-m", "pip", "install", gpu_pkg])
        if g_res.returncode != 0:
            print(f"[warn] Could not install {gpu_pkg} for this Python version; CPU/OpenCV DIS tracking still works great.")

    try:
        import onnxruntime as ort  # type: ignore
        print(f"[ok] ONNX Runtime providers: {', '.join(ort.get_available_providers())}")
    except Exception:
        print("[info] Optional ONNX Runtime not installed. Pass --gpu to add GPU ONNX support for local anime .onnx models.")

    ff = shutil.which("ffmpeg")
    if ff:
        nv = False
        try:
            enc = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=5)
            nv = enc.returncode == 0 and "h264_nvenc" in (enc.stdout or "")
        except Exception:
            pass
        print(f"[ok] ffmpeg detected: {ff} (luma_matte video export enabled; NVENC GPU: {'ON' if nv else 'CPU libx264'})")
    else:
        print("[info] ffmpeg not found — editable `ae_mask` keyframes still work; install ffmpeg if you also want `luma_matte` MP4 export.")

    print("\nAdd-on is active automatically in the Normal and Full MCP profiles!")
    print("Restart or refresh MCP servers in your AI client to see the tracking options on `ae_mask`.")
    print("To disable without deleting, set env: AE_MCP_DISABLE_ADDONS=anime-mask")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
