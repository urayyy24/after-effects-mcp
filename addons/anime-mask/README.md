# Anime Mask Tracking Add-on (Optional)

An optional drop-in add-on for **[after-effects-mcp](../../README.md)** that unlocks subject-targeted, every-frame mask tracking & propagation on **`ae_mask`**—tuned specifically for **anime cel animation**.

> **Zero bloat for core users:** The main MCP server runs without OpenCV or NumPy. If this folder is removed (or disabled with `AE_MCP_DISABLE_ADDONS=anime-mask`), `ae_mask` shrinks back to its smaller schema automatically to save tokens.

## Features Added to `ae_mask`
- **`action: "track_subject"`** & **`action: "propagate"`** (continue an existing AE mask across every frame).
- **Subject prompting:** `rect`, `fgPoints` (keep), `bgPoints` (erase), and **`previewOnly: true`** inline seed-frame check.
- **Anime cel mode (`style: "anime"`):**
  - **3-Phase Dead-Frame Compaction (Cut → Track → Restore):**
    1. **Cut dead frames first:** removes duplicate held frames ("on 2s / on 3s") AND short 1–3 frame black/white flash dead frames before tracking.
    2. **Mask & track ONLY unique live drawings:** runs optical flow, GrabCut, and contour tracing only on real drawings (**2–3× faster**, and bridges cleanly right over 1-frame flash dead frames without losing the character!).
    3. **Restore to exact original duration:** expands `luma_matte` MP4 back to the exact original frame count & FPS, and writes `ae_mask` HOLD keyframes ONLY on unique transitions at their exact original timestamps (3× lighter timeline, 0.0 px boil on held drawings).
  - Bilateral compression-noise flattening + **dark ink-line edge snapping**.
  - Tight corner preservation (`corner_deg=42`) so hair spikes, chins, and collars stay sharp.
  - **Hard scene-cut stop** (`cutDetectedAtFrames` — prevents smearing into the next shot).
  - **Coarse jump tracking** for fast sakuga leaps before dense optical flow.
- **Output modes:**
  - `outputMode: "ae_mask"` — editable cubic-Bézier `ADBE Mask Shape` keyframes (`hold` or twist-free `smooth_aligned`).
  - `outputMode: "luma_matte"` — crisp H.264 Luma Track Matte MP4 via `ffmpeg` (+ optional `Simple Choker` / `Gaussian Blur`).
  - `outputMode: "both"`.
- **Bonus mask management:** `list`, `delete`, `clear`, and `keyframe`.

## Install
From the repository root:
```powershell
python addons/anime-mask/install_addon.py
```
*(Or during initial setup: `python install.py --with-anime-mask`.)*

If you downloaded this add-on standalone as a ZIP from Releases, extract it to `addons/anime-mask/` inside your `after-effects-mcp` folder and run `install_addon.py`.

## Disable or Uninstall
- **Disable temporarily (keeps files):** set environment variable `AE_MCP_DISABLE_ADDONS=anime-mask`.
- **Uninstall completely:** delete the `addons/anime-mask/` folder.

## Optional Extras
- **`ffmpeg`**: required only for `outputMode: "luma_matte"` MP4 export (`ae_mask` keyframe mode works without it).
- **`onnxruntime` + local `.onnx` matting model**: pass `engine: "onnx"` and `modelPath: "path/to/model.onnx"` to use a local neural segmentation model.
