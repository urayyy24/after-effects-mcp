#!/usr/bin/env python3
"""
Subject-Targeted Frame-by-Frame Masking & Propagation Engine (`ae_roto_mask.py`)
=================================================================================
Improves `ae_mask` so an AI agent or user can:
  1. Target a specific subject via bounding box (`rect`), foreground/background
     points (`fgPoints` / `bgPoints`), an existing AE mask (`maskName`), or
     polygon vertices (`seedVertices`).
  2. Segment every single frame accurately using multi-iteration GrabCut +
     guided/bilateral edge refinement (or optional local ONNX matting model).
  3. Continue/propagate the mask across every frame (forward, backward, or
     bidirectional from a seed frame) using backward dense optical flow
     (Farneback) + boundary trimap re-refinement + connected-component subject
     lock + motion-adaptive temporal smoothing (anti-flicker).
  4. Write the result back into After Effects as:
       - `ae_mask`    : editable per-frame cubic-Bezier `ADBE Mask Shape`
                        keyframes (`hold` or twist-free `smooth_aligned` mode).
       - `luma_matte` : pixel-exact full-resolution grayscale matte video
                        stacked & auto-linked via Luma Track Matte (+ optional
                        Simple Choker & Feather).
       - `both`       : both outputs together.

Zero mandatory downloads — works immediately with OpenCV + NumPy + Pillow +
ffmpeg, and optionally accelerates with a local ONNX model via onnxruntime.
"""

import json
import math
import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

try:
    import cv2  # type: ignore
    import numpy as np  # type: ignore
    HAS_CV2 = True
except Exception:
    cv2 = None  # type: ignore
    np = None  # type: ignore
    HAS_CV2 = False

try:
    import onnxruntime as ort  # type: ignore
    HAS_ORT = True
except Exception:
    ort = None  # type: ignore
    HAS_ORT = False

import sys as _sys
_REPO_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)

try:
    from ae_extensions import encode_image_for_mcp  # type: ignore
except Exception:
    encode_image_for_mcp = None  # type: ignore

from ae_roadmap_paths import fit_smooth_tangents, simplify_closed_ring

ALLOWED_MEDIA_EXTS = {
    ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mpg", ".mpeg", ".wmv",
    ".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}
HARD_MAX_FRAMES = 1800
DEFAULT_MAX_FRAMES = 300


def js_val(v: Any) -> str:
    return json.dumps(v)


def _find_ffmpeg() -> Optional[str]:
    env_ff = os.environ.get("AE_FFMPEG_PATH", "").strip()
    if env_ff and Path(env_ff).is_file():
        return env_ff
    return shutil.which("ffmpeg")


def _get_roto_output_dir() -> Path:
    d = Path(tempfile.gettempdir()) / "antigravity_ae_mcp" / "roto"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _creationflags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


# ---------------------------------------------------------------------------
# Fast Guided / Edge-Snapping Alpha Filter (pure NumPy + OpenCV)
# ---------------------------------------------------------------------------

def _edge_refine_alpha(gray_u8: Any, alpha_f32: Any, radius: int = 4, eps: float = 0.002) -> Any:
    """Fast guided filter snapping a soft mask probability map cleanly to RGB/luma edges."""
    if not HAS_CV2:
        return alpha_f32
    I = gray_u8.astype(np.float32) / 255.0
    p = np.clip(alpha_f32.astype(np.float32), 0.0, 1.0)
    k = max(3, int(radius) * 2 + 1)
    mean_I = cv2.boxFilter(I, cv2.CV_32F, (k, k))
    mean_p = cv2.boxFilter(p, cv2.CV_32F, (k, k))
    mean_Ip = cv2.boxFilter(I * p, cv2.CV_32F, (k, k))
    cov_Ip = mean_Ip - mean_I * mean_p
    mean_II = cv2.boxFilter(I * I, cv2.CV_32F, (k, k))
    var_I = np.maximum(0.0, mean_II - mean_I * mean_I)
    a = cov_Ip / (var_I + eps)
    b = mean_p - a * mean_I
    mean_a = cv2.boxFilter(a, cv2.CV_32F, (k, k))
    mean_b = cv2.boxFilter(b, cv2.CV_32F, (k, k))
    q = mean_a * I + mean_b
    return np.clip(q, 0.0, 1.0)


def _fill_small_holes(mask_u8: Any, max_hole_ratio: float = 0.05) -> Any:
    """Fill interior holes inside foreground mask up to max_hole_ratio of image area."""
    h, w = mask_u8.shape[:2]
    max_area = max(16.0, float(h * w) * float(max_hole_ratio))
    inv = (mask_u8 == 0).astype(np.uint8)
    num_lbl, labels, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    out = mask_u8.copy()
    for lbl in range(1, num_lbl):
        x, y, bw, bh, area = stats[lbl]
        touches_border = (x == 0 or y == 0 or (x + bw) >= w or (y + bh) >= h)
        if not touches_border and area <= max_area:
            out[labels == lbl] = 255
    return out


def _lock_to_subject_component(mask_u8: Any, ref_mask_u8: Optional[Any], min_area_px: int = 25) -> Any:
    """Keep foreground connected components that overlap the reference/previous subject mask."""
    num_lbl, labels, stats, _ = cv2.connectedComponentsWithStats((mask_u8 > 127).astype(np.uint8), connectivity=8)
    if num_lbl <= 1:
        return mask_u8
    out = np.zeros_like(mask_u8, dtype=np.uint8)

    if ref_mask_u8 is not None and np.any(ref_mask_u8 > 127):
        ref_bin = ref_mask_u8 > 127
        kept = False
        best_lbl = 0
        best_overlap = 0
        for lbl in range(1, num_lbl):
            area = int(stats[lbl, cv2.CC_STAT_AREA])
            if area < min_area_px:
                continue
            comp = labels == lbl
            overlap = int(np.count_nonzero(comp & ref_bin))
            if overlap > best_overlap:
                best_overlap = overlap
                best_lbl = lbl
            # Keep any substantial part overlapping >= 12% of its own area or >= 25% of ref
            if overlap > 0 and (overlap >= area * 0.12 or overlap >= max(20, np.count_nonzero(ref_bin) * 0.08)):
                out[comp] = 255
                kept = True
        if not kept and best_lbl > 0:
            out[labels == best_lbl] = 255
        return out

    # No reference mask: keep the single largest connected component
    best_lbl = 1
    best_area = int(stats[1, cv2.CC_STAT_AREA])
    for lbl in range(2, num_lbl):
        a = int(stats[lbl, cv2.CC_STAT_AREA])
        if a > best_area:
            best_area = a
            best_lbl = lbl
    out[labels == best_lbl] = 255
    return out


# ---------------------------------------------------------------------------
# Optional Local ONNX Segmentation Backend (U2-Net / IS-Net / MODNet style)
# ---------------------------------------------------------------------------

class _OnnxSubjectSegmenter:
    """Generic single-input [1,3,H,W] -> alpha matte ONNX runner (U2-Net/IS-Net/MODNet compatible)."""

    def __init__(self, model_path: str):
        if not HAS_ORT:
            raise RuntimeError("onnxruntime is not installed.")
        p = Path(model_path)
        if p.suffix.lower() != ".onnx" or not p.is_file():
            raise FileNotFoundError(f"ONNX model not found or invalid extension: {model_path}")
        available = ort.get_available_providers()
        providers = [pr for pr in ("CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider") if pr in available]
        if not providers:
            providers = ["CPUExecutionProvider"]
        self.session = ort.InferenceSession(str(p), providers=providers)
        active_provs = self.session.get_providers()
        self.provider_used = active_provs[0] if active_provs else "CPUExecutionProvider"
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        shape = inp.shape
        self.in_h = int(shape[2]) if len(shape) >= 4 and isinstance(shape[2], int) and shape[2] > 0 else 320
        self.in_w = int(shape[3]) if len(shape) >= 4 and isinstance(shape[3], int) and shape[3] > 0 else 320

    def predict_alpha(self, bgr: Any, roi_rect: Optional[Tuple[int, int, int, int]] = None) -> Any:
        h, w = bgr.shape[:2]
        if roi_rect is not None:
            rx, ry, rw, rh = roi_rect
            pad_x = max(8, int(rw * 0.15))
            pad_y = max(8, int(rh * 0.15))
            x0 = max(0, rx - pad_x)
            y0 = max(0, ry - pad_y)
            x1 = min(w, rx + rw + pad_x)
            y1 = min(h, ry + rh + pad_y)
            crop = bgr[y0:y1, x0:x1]
            if crop.size == 0:
                crop = bgr
                x0, y0, x1, y1 = 0, 0, w, h
        else:
            crop = bgr
            x0, y0, x1, y1 = 0, 0, w, h

        rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (self.in_w, self.in_h), interpolation=cv2.INTER_AREA)
        arr = resized.astype(np.float32) / 255.0
        # Standard ImageNet/salient normalization (works cleanly for U2-Net/IS-Net)
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        arr = ((arr - mean) / std).transpose(2, 0, 1)[None, ...]
        outs = self.session.run(None, {self.input_name: arr})
        pred = np.squeeze(outs[0]).astype(np.float32)
        pmin, pmax = float(pred.min()), float(pred.max())
        if pmax - pmin > 1e-6:
            pred = (pred - pmin) / (pmax - pmin)
        else:
            pred = np.zeros((self.in_h, self.in_w), dtype=np.float32)
        crop_alpha = cv2.resize(pred, (x1 - x0, y1 - y0), interpolation=cv2.INTER_LINEAR)
        full = np.zeros((h, w), dtype=np.float32)
        full[y0:y1, x0:x1] = crop_alpha
        return np.clip(full, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Anime Cel-Animation Helpers (Ink-Edge Snap, Held Frames, Hard Cuts, Jumps)
# ---------------------------------------------------------------------------

def _flatten_cel_image(bgr: Any) -> Any:
    """Flatten H.264 compression grain on cel-shaded colors while keeping ink outlines razor sharp."""
    return cv2.bilateralFilter(bgr, d=5, sigmaColor=36, sigmaSpace=36)


def _detect_anime_ink_edges(gray_u8: Any) -> Any:
    """Detect crisp anime line-art / ink boundaries using black-hat morphology + Canny edges."""
    k_bh = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    blackhat = cv2.morphologyEx(gray_u8, cv2.MORPH_BLACKHAT, k_bh)
    _, dark_lines = cv2.threshold(blackhat, 26, 255, cv2.THRESH_BINARY)
    canny = cv2.Canny(gray_u8, 60, 150)
    combined = cv2.bitwise_or(dark_lines, canny)
    return combined


def _snap_mask_to_ink_edges(fg_bin: Any, gray_u8: Any, ink_edges: Any, snap_px: int = 3) -> Any:
    """Snap uncertain anime mask boundaries cleanly onto nearby detected ink outlines."""
    if snap_px <= 0 or not np.any(ink_edges > 0):
        return fg_bin
    k_sz = max(3, int(snap_px) * 2 + 1)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_sz, k_sz))
    edge_band = cv2.bitwise_xor(cv2.dilate(fg_bin, k), cv2.erode(fg_bin, k))
    # Remove fuzzy ink-exterior spill using thin ink wall inside the narrow boundary band
    wall = cv2.bitwise_and(ink_edges, edge_band)
    if not np.any(wall > 0):
        return fg_bin
    # Close tiny gaps along the mask perimeter where ink outlines stop abruptly
    snapped = fg_bin.copy()
    # Any pixel strictly on an ink edge touching foreground becomes part of the crisp outline
    dil_fg = cv2.dilate(fg_bin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    keep_outline = cv2.bitwise_and(wall, dil_fg)
    snapped[keep_outline > 0] = 255
    # Crisp median edge pass eliminates 1-px stair-steps without rounding anime spikes
    return cv2.medianBlur(snapped, 3)


def _is_held_anime_frame(prev_bgr: Any, curr_bgr: Any, mad_threshold: float = 1.6) -> bool:
    """Detect anime 'on 2s / on 3s' duplicate drawings (ignores subtle H.264 compression noise)."""
    diff = cv2.absdiff(prev_bgr, curr_bgr)
    mad = float(np.mean(diff))
    if mad > mad_threshold:
        return False
    # Check 99.5th percentile so a tiny blinking eye / mouth lip-flap isn't mistaken for a held frame
    p99 = float(np.percentile(diff, 99.5))
    return p99 < 18.0


def _is_blank_dead_frame(bgr: Any) -> bool:
    """Detect single/short solid-black or solid-white anime flash/impact dead frames."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    mean_v = float(np.mean(gray))
    if not (mean_v < 12.0 or mean_v > 243.0):
        return False
    return float(np.std(gray)) < 4.5


def _compact_dead_frames(
    work_frames_bgr: List[Any],
    seed_idx: int,
    cut_duplicates: bool = True,
    cut_blanks: bool = True,
    max_blank_run: int = 3,
) -> Dict[str, Any]:
    """
    Phase 1 (Cut Dead Frames First):
      Strips duplicate held frames ('on 2s / on 3s') and short solid black/white flash
      dead frames BEFORE optical flow / GrabCut / contour tracing, returning a lossless
      restoration map back to the exact original timeline duration.
    """
    n = len(work_frames_bgr)
    if n <= 1 or (not cut_duplicates and not cut_blanks):
        return {
            "liveIndices": list(range(n)),
            "compactSeedIdx": seed_idx,
            "frameMap": [("live", i) for i in range(n)],
            "duplicateFramesCut": 0,
            "blankFramesCut": 0,
        }

    # First identify short blank black/white flash runs (1..max_blank_run consecutive frames, never cutting seed_idx)
    is_blank = [False] * n
    if cut_blanks:
        raw_blank = [(_is_blank_dead_frame(work_frames_bgr[i]) and i != seed_idx) for i in range(n)]
        i = 0
        while i < n:
            if raw_blank[i]:
                j = i
                while j < n and raw_blank[j]:
                    j += 1
                if (j - i) <= max_blank_run:
                    for k in range(i, j):
                        is_blank[k] = True
                i = j
            else:
                i += 1

    live_indices: List[int] = []
    frame_map: List[Tuple[str, int]] = []
    dup_cut = 0
    blank_cut = 0
    compact_seed_idx = 0
    last_live_bgr: Optional[Any] = None
    last_live_pos = -1

    for i in range(n):
        if is_blank[i]:
            frame_map.append(("blank", -1))
            blank_cut += 1
            continue

        cur_bgr = work_frames_bgr[i]
        if cut_duplicates and last_live_bgr is not None and _is_held_anime_frame(last_live_bgr, cur_bgr):
            frame_map.append(("hold", last_live_pos))
            dup_cut += 1
            if i == seed_idx:
                compact_seed_idx = last_live_pos
            continue

        pos = len(live_indices)
        live_indices.append(i)
        frame_map.append(("live", pos))
        last_live_bgr = cur_bgr
        last_live_pos = pos
        if i == seed_idx:
            compact_seed_idx = pos

    return {
        "liveIndices": live_indices,
        "compactSeedIdx": compact_seed_idx,
        "frameMap": frame_map,
        "duplicateFramesCut": dup_cut,
        "blankFramesCut": blank_cut,
    }


def _is_scene_cut(prev_bgr: Any, curr_bgr: Any, hist_corr_threshold: float = 0.50) -> bool:
    """Detect hard anime shot cuts / transitions using HSV histogram correlation + pixel MAD."""
    mad = float(np.mean(cv2.absdiff(prev_bgr, curr_bgr)))
    if mad < 18.0:
        return False
    h1 = cv2.calcHist([cv2.cvtColor(prev_bgr, cv2.COLOR_BGR2HSV)], [0, 1], None, [24, 16], [0, 180, 0, 256])
    h2 = cv2.calcHist([cv2.cvtColor(curr_bgr, cv2.COLOR_BGR2HSV)], [0, 1], None, [24, 16], [0, 180, 0, 256])
    cv2.normalize(h1, h1)
    cv2.normalize(h2, h2)
    corr = float(cv2.compareHist(h1, h2, cv2.HISTCMP_CORREL))
    return corr < hist_corr_threshold or mad > 58.0


def _estimate_coarse_shift(prev_gray: Any, prev_bin: Any, curr_gray: Any, max_shift_px: int = 56) -> Tuple[int, int]:
    """Catch fast anime snap motion / sakuga jumps using masked template matching before optical flow."""
    h, w = prev_gray.shape[:2]
    ys, xs = np.where(prev_bin > 127)
    if xs.size < 25:
        return (0, 0)
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    tw, th = x1 - x0 + 1, y1 - y0 + 1
    if tw < 12 or th < 12 or tw >= w - 8 or th >= h - 8:
        return (0, 0)

    sx0 = max(0, x0 - max_shift_px)
    sy0 = max(0, y0 - max_shift_px)
    sx1 = min(w, x1 + 1 + max_shift_px)
    sy1 = min(h, y1 + 1 + max_shift_px)
    if (sx1 - sx0) <= tw or (sy1 - sy0) <= th:
        return (0, 0)

    tpl = prev_gray[y0:y1 + 1, x0:x1 + 1]
    search = curr_gray[sy0:sy1, sx0:sx1]
    res = cv2.matchTemplate(search, tpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    if max_val < 0.45:
        return (0, 0)
    dx = (sx0 + max_loc[0]) - x0
    dy = (sy0 + max_loc[1]) - y0
    # Only apply coarse shift when movement is large enough that Farneback might miss it
    if math.hypot(dx, dy) < 8.0:
        return (0, 0)
    return (int(dx), int(dy))


# ---------------------------------------------------------------------------
# Seed Frame & Per-Frame Trimap GrabCut Segmentation
# ---------------------------------------------------------------------------

def _safe_grabcut(bgr: Any, gc_mask: Any, rect: Optional[Tuple[int, int, int, int]], mode: int, iters: int) -> Any:
    """Run cv2.grabCut safely without crashing on degenerate single-class masks."""
    h, w = bgr.shape[:2]
    if mode == cv2.GC_INIT_WITH_RECT:
        if rect is None:
            return None
        rx, ry, rw, rh = rect
        rx = max(1, min(w - 3, int(rx)))
        ry = max(1, min(h - 3, int(ry)))
        rw = max(2, min(w - rx - 1, int(rw)))
        rh = max(2, min(h - ry - 1, int(rh)))
        bgd_m = np.zeros((1, 65), np.float64)
        fgd_m = np.zeros((1, 65), np.float64)
        cv2.grabCut(bgr, gc_mask, (rx, ry, rw, rh), bgd_m, fgd_m, max(1, iters), cv2.GC_INIT_WITH_RECT)
    else:
        has_fg = np.any((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD))
        has_bg = np.any((gc_mask == cv2.GC_BGD) | (gc_mask == cv2.GC_PR_BGD))
        if not (has_fg and has_bg):
            return None
        bgd_m = np.zeros((1, 65), np.float64)
        fgd_m = np.zeros((1, 65), np.float64)
        cv2.grabCut(bgr, gc_mask, None, bgd_m, fgd_m, max(1, iters), cv2.GC_INIT_WITH_MASK)

    fg_bin = ((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD)).astype(np.uint8) * 255
    return fg_bin


_DIS_FLOW_LOCAL = threading.local()
_NVENC_CACHE: Dict[str, bool] = {}


def _has_nvenc(ffmpeg_exe: str) -> bool:
    """Detect once whether ffmpeg supports NVIDIA h264_nvenc hardware encoding."""
    if ffmpeg_exe in _NVENC_CACHE:
        return _NVENC_CACHE[ffmpeg_exe]
    ok = False
    try:
        res = subprocess.run(
            [ffmpeg_exe, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=_creationflags(),
        )
        ok = (res.returncode == 0) and ("h264_nvenc" in (res.stdout or ""))
    except Exception:
        ok = False
    _NVENC_CACHE[ffmpeg_exe] = ok
    return ok


def _compute_optical_flow(curr_gray: Any, base_gray: Any) -> Any:
    """Compute dense backward optical flow (curr -> base) via fast OpenCV DIS (5-10x faster than Farneback)."""
    dis_ctor = getattr(cv2, "DISOpticalFlow_create", None)
    if dis_ctor is not None and curr_gray.shape[0] >= 24 and curr_gray.shape[1] >= 24:
        dis = getattr(_DIS_FLOW_LOCAL, "dis", None)
        if dis is None:
            preset = getattr(cv2, "DISOPTICAL_FLOW_PRESET_MEDIUM", 1)
            dis = dis_ctor(preset)
            try:
                dis.setUseMeanNormalization(True)
                dis.setUseSpatialPropagation(True)
            except Exception:
                pass
            _DIS_FLOW_LOCAL.dis = dis
        return dis.calc(np.ascontiguousarray(curr_gray), np.ascontiguousarray(base_gray), None)
    return cv2.calcOpticalFlowFarneback(
        curr_gray, base_gray, None,
        pyr_scale=0.5, levels=3, winsize=15, iterations=3, poly_n=5, poly_sigma=1.2, flags=0,
    )


def _segment_seed_frame(
    bgr: Any,
    rect: Optional[Tuple[int, int, int, int]] = None,
    fg_points: Optional[List[Tuple[int, int]]] = None,
    bg_points: Optional[List[Tuple[int, int]]] = None,
    seed_vertices: Optional[List[Tuple[float, float]]] = None,
    iters: int = 5,
    fill_holes: bool = True,
    onnx_seg: Optional[_OnnxSubjectSegmenter] = None,
    style: str = "general",
    _cropped: bool = False,
) -> Any:
    """Segment the seed frame into a refined float32 alpha probability map [0..1]."""
    h, w = bgr.shape[:2]

    # Seed-frame ROI cropping: when a tight subject rect is provided, run bilateral + GrabCut + ink snap
    # ONLY inside a padded subject window (3x-5x faster + sharper local background model!).
    if not _cropped and onnx_seg is None and rect is not None and not seed_vertices:
        rx, ry, rw, rh = [int(v) for v in rect]
        pad = max(32, int(max(rw, rh) * 0.35))
        x0 = max(0, rx - pad)
        y0 = max(0, ry - pad)
        x1 = min(w, rx + rw + pad)
        y1 = min(h, ry + rh + pad)
        for pts_list in (fg_points, bg_points):
            if pts_list:
                for px, py in pts_list:
                    x0 = min(x0, max(0, int(px) - 16))
                    y0 = min(y0, max(0, int(py) - 16))
                    x1 = max(x1, min(w, int(px) + 17))
                    y1 = max(y1, min(h, int(py) + 17))
        if (x1 - x0) >= 24 and (y1 - y0) >= 24 and ((x1 - x0) * (y1 - y0)) < (h * w * 0.72):
            sub_rect = (rx - x0, ry - y0, rw, rh)
            sub_fg = [(px - x0, py - y0) for px, py in fg_points] if fg_points else None
            sub_bg = [(px - x0, py - y0) for px, py in bg_points] if bg_points else None
            sub_alpha = _segment_seed_frame(
                bgr[y0:y1, x0:x1],
                rect=sub_rect,
                fg_points=sub_fg,
                bg_points=sub_bg,
                seed_vertices=None,
                iters=iters,
                fill_holes=fill_holes,
                onnx_seg=None,
                style=style,
                _cropped=True,
            )
            full_alpha = np.zeros((h, w), dtype=np.float32)
            full_alpha[y0:y1, x0:x1] = sub_alpha
            return full_alpha

    is_anime = str(style).lower() == "anime"
    work_bgr = _flatten_cel_image(bgr) if is_anime else bgr
    gray = cv2.cvtColor(work_bgr, cv2.COLOR_BGR2GRAY)
    pt_r = max(3, int(round(min(h, w) * 0.022)))

    if onnx_seg is not None:
        alpha = onnx_seg.predict_alpha(bgr, roi_rect=rect)
        alpha = _edge_refine_alpha(gray, alpha, radius=2 if is_anime else 4, eps=0.0005 if is_anime else 0.002)
        mask_u8 = (alpha >= 0.5).astype(np.uint8) * 255
        if fg_points:
            ref = np.zeros((h, w), dtype=np.uint8)
            for px, py in fg_points:
                cv2.circle(ref, (int(px), int(py)), pt_r * 2, 255, -1)
            mask_u8 = _lock_to_subject_component(mask_u8, ref)
        if fill_holes:
            mask_u8 = _fill_small_holes(mask_u8)
        return np.where(mask_u8 > 127, np.maximum(alpha, 0.75), np.minimum(alpha, 0.25)).astype(np.float32)

    gc_mask = np.full((h, w), cv2.GC_BGD, dtype=np.uint8)
    ref_prior: Optional[Any] = None

    if seed_vertices and len(seed_vertices) >= 3:
        poly = np.array([[int(round(x)), int(round(y))] for x, y in seed_vertices], dtype=np.int32)
        poly_mask = np.zeros((h, w), dtype=np.uint8)
        cv2.fillPoly(poly_mask, [poly], 255)
        band = max(4, int(round(min(h, w) * 0.025)))
        k_er = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (band * 2 + 1, band * 2 + 1))
        k_di = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (band * 3 + 1, band * 3 + 1))
        sure_fg = cv2.erode(poly_mask, k_er)
        outer = cv2.dilate(poly_mask, k_di)
        gc_mask[outer > 0] = cv2.GC_PR_BGD
        gc_mask[poly_mask > 0] = cv2.GC_PR_FGD
        gc_mask[sure_fg > 0] = cv2.GC_FGD
        ref_prior = poly_mask
        use_mode = cv2.GC_INIT_WITH_MASK
    elif rect is not None:
        rx, ry, rw, rh = rect
        rx = max(1, min(w - 3, int(rx)))
        ry = max(1, min(h - 3, int(ry)))
        rw = max(2, min(w - rx - 1, int(rw)))
        rh = max(2, min(h - ry - 1, int(rh)))
        gc_mask[ry:ry + rh, rx:rx + rw] = cv2.GC_PR_FGD
        ref_prior = np.zeros((h, w), dtype=np.uint8)
        ref_prior[ry:ry + rh, rx:rx + rw] = 255
        use_mode = cv2.GC_INIT_WITH_MASK if (fg_points or bg_points) else cv2.GC_INIT_WITH_RECT
        if use_mode == cv2.GC_INIT_WITH_MASK:
            # Ensure strong background margin outside box for GrabCut stability
            gc_mask[:ry, :] = cv2.GC_BGD
            gc_mask[ry + rh:, :] = cv2.GC_BGD
            gc_mask[:, :rx] = cv2.GC_BGD
            gc_mask[:, rx + rw:] = cv2.GC_BGD
    elif fg_points or bg_points:
        gc_mask[:, :] = cv2.GC_PR_BGD
        use_mode = cv2.GC_INIT_WITH_MASK
    else:
        # Adaptive center-subject fallback box
        rx = max(2, int(w * 0.12))
        ry = max(2, int(h * 0.08))
        rw = max(4, int(w * 0.76))
        rh = max(4, int(h * 0.84))
        rect = (rx, ry, rw, rh)
        gc_mask[ry:ry + rh, rx:rx + rw] = cv2.GC_PR_FGD
        ref_prior = np.zeros((h, w), dtype=np.uint8)
        ref_prior[ry:ry + rh, rx:rx + rw] = 255
        use_mode = cv2.GC_INIT_WITH_RECT

    if fg_points:
        if ref_prior is None:
            ref_prior = np.zeros((h, w), dtype=np.uint8)
        for px, py in fg_points:
            ix, iy = max(0, min(w - 1, int(px))), max(0, min(h - 1, int(py)))
            cv2.circle(gc_mask, (ix, iy), pt_r, int(cv2.GC_FGD), -1)
            cv2.circle(ref_prior, (ix, iy), pt_r * 2, 255, -1)

    if bg_points:
        for px, py in bg_points:
            ix, iy = max(0, min(w - 1, int(px))), max(0, min(h - 1, int(py)))
            cv2.circle(gc_mask, (ix, iy), pt_r, int(cv2.GC_BGD), -1)

    fg_bin = _safe_grabcut(work_bgr, gc_mask, rect, use_mode, iters)
    if fg_bin is None:
        fg_bin = ref_prior if ref_prior is not None else np.zeros((h, w), dtype=np.uint8)

    # Clean noise & lock onto the prompted subject
    k_clean = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg_bin = cv2.morphologyEx(fg_bin, cv2.MORPH_OPEN, k_clean)
    fg_bin = cv2.morphologyEx(fg_bin, cv2.MORPH_CLOSE, k_clean)
    fg_bin = _lock_to_subject_component(fg_bin, ref_prior)
    if fill_holes:
        fg_bin = _fill_small_holes(fg_bin)

    if is_anime:
        ink = _detect_anime_ink_edges(gray)
        fg_bin = _snap_mask_to_ink_edges(fg_bin, gray, ink, snap_px=2)
        alpha = _edge_refine_alpha(gray, fg_bin.astype(np.float32) / 255.0, radius=2, eps=0.0005)
        # Keep anime cel edges crisp (hard anti-aliased transition, not mushy)
        return np.clip((alpha - 0.35) / 0.30, 0.0, 1.0).astype(np.float32)

    alpha = _edge_refine_alpha(gray, fg_bin.astype(np.float32) / 255.0, radius=4, eps=0.002)
    return np.clip(alpha, 0.0, 1.0)


def _propagate_one_frame(
    prev_gray: Any,
    prev_alpha: Any,
    curr_bgr: Any,
    curr_gray: Any,
    band_px: int = 10,
    iters: int = 3,
    temporal_smooth: float = 0.25,
    fill_holes: bool = True,
    onnx_seg: Optional[_OnnxSubjectSegmenter] = None,
    style: str = "general",
) -> Any:
    """Propagate previous alpha matte to the next frame via coarse shift + ROI-cropped backward optical flow + trimap GrabCut."""
    h, w = curr_gray.shape[:2]
    is_anime = str(style).lower() == "anime"
    prev_bin = (prev_alpha >= 0.5).astype(np.uint8) * 255
    if not np.any(prev_bin > 0):
        return np.zeros((h, w), dtype=np.float32)

    # Step A: Coarse shift handles fast anime snap motion / sakuga jumps before dense optical flow
    base_gray = prev_gray
    base_alpha = prev_alpha.astype(np.float32)
    if is_anime:
        dx, dy = _estimate_coarse_shift(prev_gray, prev_bin, curr_gray)
        if dx != 0 or dy != 0:
            M = np.float32([[1, 0, dx], [0, 1, dy]])
            base_gray = cv2.warpAffine(prev_gray, M, (w, h), borderMode=cv2.BORDER_REPLICATE)
            base_alpha = cv2.warpAffine(base_alpha, M, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)

    # Step A.5: Tight padded subject ROI crop — runs bilateral filter, Farneback optical flow,
    # GrabCut, and ink-edge snapping ONLY on the active subject region (4x-8x faster + sharper local BG GMM!)
    ys_b, xs_b = np.where(base_alpha >= 0.5)
    if ys_b.size == 0:
        return np.zeros((h, w), dtype=np.float32)

    b = max(4, int(band_px))
    pad = max(40, b * 4)
    y0 = max(0, int(ys_b.min()) - pad)
    y1 = min(h, int(ys_b.max()) + 1 + pad)
    x0 = max(0, int(xs_b.min()) - pad)
    x1 = min(w, int(xs_b.max()) + 1 + pad)
    rh, rw = y1 - y0, x1 - x0

    roi_curr_bgr = curr_bgr[y0:y1, x0:x1]
    roi_curr_gray = curr_gray[y0:y1, x0:x1]
    roi_base_gray = base_gray[y0:y1, x0:x1]
    roi_base_alpha = base_alpha[y0:y1, x0:x1]

    # Step B: Backward optical flow (curr -> base) inside subject ROI via fast OpenCV DIS (5-10x faster!)
    flow = _compute_optical_flow(roi_curr_gray, roi_base_gray)
    grid_x, grid_y = np.meshgrid(np.arange(rw, dtype=np.float32), np.arange(rh, dtype=np.float32))
    map_x = grid_x + flow[..., 0]
    map_y = grid_y + flow[..., 1]
    warped_alpha = cv2.remap(roi_base_alpha, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    warped_bin = (warped_alpha >= 0.5).astype(np.uint8) * 255

    if not np.any(warped_bin > 0):
        return np.zeros((h, w), dtype=np.float32)

    out_alpha = np.zeros((h, w), dtype=np.float32)

    if onnx_seg is not None:
        wys, wxs = np.where(warped_bin > 0)
        roi = (
            x0 + int(wxs.min()),
            y0 + int(wys.min()),
            int(wxs.max() - wxs.min() + 1),
            int(wys.max() - wys.min() + 1),
        )
        raw_alpha = onnx_seg.predict_alpha(curr_bgr, roi_rect=roi)[y0:y1, x0:x1]
        blended = (1.0 - temporal_smooth) * raw_alpha + temporal_smooth * warped_alpha
        refined = _edge_refine_alpha(roi_curr_gray, blended, radius=2 if is_anime else 3, eps=0.0005 if is_anime else 0.002)
        mask_u8 = _lock_to_subject_component((refined >= 0.5).astype(np.uint8) * 255, warped_bin)
        if fill_holes:
            mask_u8 = _fill_small_holes(mask_u8)
        out_alpha[y0:y1, x0:x1] = np.where(mask_u8 > 127, np.maximum(refined, 0.55), np.minimum(refined, 0.45)).astype(np.float32)
        return out_alpha

    work_bgr = _flatten_cel_image(roi_curr_bgr) if is_anime else roi_curr_bgr

    # Build adaptive trimap around the warped subject boundary inside ROI (just like AE Roto Brush)
    k_er = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (b + 1, b + 1))
    k_di_in = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (b * 2 + 1, b * 2 + 1))
    k_di_out = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (b * 4 + 1, b * 4 + 1))

    sure_fg = cv2.erode(warped_bin, k_er)
    near_band = cv2.dilate(warped_bin, k_di_in)
    outer_bg = cv2.dilate(warped_bin, k_di_out)

    gc_mask = np.full((rh, rw), cv2.GC_BGD, dtype=np.uint8)
    gc_mask[outer_bg > 0] = cv2.GC_PR_BGD
    gc_mask[near_band > 0] = cv2.GC_PR_FGD
    gc_mask[sure_fg > 0] = cv2.GC_FGD

    # Fallback if eroded core vanished on a very thin object
    if not np.any(gc_mask == cv2.GC_FGD):
        gc_mask[warped_bin > 0] = cv2.GC_FGD

    fg_bin = _safe_grabcut(work_bgr, gc_mask, None, cv2.GC_INIT_WITH_MASK, iters)
    if fg_bin is None:
        fg_bin = warped_bin

    k_clean = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg_bin = cv2.morphologyEx(fg_bin, cv2.MORPH_OPEN, k_clean)
    fg_bin = cv2.morphologyEx(fg_bin, cv2.MORPH_CLOSE, k_clean)
    fg_bin = _lock_to_subject_component(fg_bin, warped_bin)
    if fill_holes:
        fg_bin = _fill_small_holes(fg_bin)

    if is_anime:
        ink = _detect_anime_ink_edges(roi_curr_gray)
        fg_bin = _snap_mask_to_ink_edges(fg_bin, roi_curr_gray, ink, snap_px=2)

    curr_alpha = fg_bin.astype(np.float32) / 255.0

    # Motion-adaptive temporal smoothing (lighter in anime mode so crisp lines don't ghost)
    eff_smooth = (temporal_smooth * 0.6) if is_anime else temporal_smooth
    if eff_smooth > 0.0:
        flow_mag = np.sqrt(flow[..., 0] ** 2 + flow[..., 1] ** 2)
        motion_w = np.clip(1.0 - flow_mag / 14.0, 0.20, 1.0)
        alpha_blend = eff_smooth * motion_w
        curr_alpha = (1.0 - alpha_blend) * curr_alpha + alpha_blend * warped_alpha

    if is_anime:
        refined = _edge_refine_alpha(roi_curr_gray, curr_alpha, radius=2, eps=0.0005)
        out_alpha[y0:y1, x0:x1] = np.clip((refined - 0.35) / 0.30, 0.0, 1.0).astype(np.float32)
        return out_alpha

    refined = _edge_refine_alpha(roi_curr_gray, curr_alpha, radius=3, eps=0.002)
    out_alpha[y0:y1, x0:x1] = np.clip(refined, 0.0, 1.0)
    return out_alpha


# ---------------------------------------------------------------------------
# Contour Extraction & Twist-Free Vertex Alignment for Keyframed AE Masks
# ---------------------------------------------------------------------------

def _resample_closed_ring(pts: List[Tuple[float, float]], target_n: int) -> List[Tuple[float, float]]:
    """Resample a closed polygon ring uniformly by arc length to exactly `target_n` vertices."""
    if len(pts) < 3 or target_n < 3:
        return pts
    closed = list(pts) + [pts[0]]
    segs = [0.0]
    total = 0.0
    for i in range(len(pts)):
        total += math.hypot(closed[i + 1][0] - closed[i][0], closed[i + 1][1] - closed[i][1])
        segs.append(total)
    if total < 1e-6:
        return [pts[0]] * target_n

    out: List[Tuple[float, float]] = []
    step = total / float(target_n)
    seg_i = 0
    for k in range(target_n):
        dist = k * step
        while seg_i < len(pts) - 1 and segs[seg_i + 1] < dist:
            seg_i += 1
        d0, d1 = segs[seg_i], segs[seg_i + 1]
        t = (dist - d0) / max(1e-9, d1 - d0)
        x = closed[seg_i][0] + t * (closed[seg_i + 1][0] - closed[seg_i][0])
        y = closed[seg_i][1] + t * (closed[seg_i + 1][1] - closed[seg_i][1])
        out.append((x, y))
    return out


def _ensure_cw_winding(pts: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    area2 = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area2 += (x1 * y2 - x2 * y1)
    if area2 < 0.0:
        return list(reversed(pts))
    return pts


def _align_ring_to_previous(curr: List[Tuple[float, float]], prev: Optional[List[Tuple[float, float]]]) -> List[Tuple[float, float]]:
    """Circular-shift `curr` vertex index 0 to minimize total L2 displacement from `prev` (prevents AE mask twisting)."""
    if prev is None or len(curr) != len(prev) or len(curr) < 3:
        return curr
    n = len(curr)
    if np is not None:
        # Exact O(N log N) circular cross-correlation via FFT (min ||a_s - b||^2 == max sum a[(i+s)%n] . b[i])
        a = np.asarray(curr, dtype=np.float64)
        b = np.asarray(prev, dtype=np.float64)
        fx = np.fft.rfft(a[:, 0]) * np.conj(np.fft.rfft(b[:, 0]))
        fy = np.fft.rfft(a[:, 1]) * np.conj(np.fft.rfft(b[:, 1]))
        corr = np.fft.irfft(fx + fy, n=n)
        best_shift = int(np.argmax(corr))
        return curr[best_shift:] + curr[:best_shift]
    best_shift = 0
    best_cost = float("inf")
    stride = 2 if n > 48 else 1
    for s in range(n):
        cost = 0.0
        for i in range(0, n, stride):
            p_curr = curr[(i + s) % n]
            p_prev = prev[i]
            dx = p_curr[0] - p_prev[0]
            dy = p_curr[1] - p_prev[1]
            cost += dx * dx + dy * dy
            if cost >= best_cost:
                break
        if cost < best_cost:
            best_cost = cost
            best_shift = s
    return curr[best_shift:] + curr[:best_shift]


def alpha_to_ae_contours(
    alpha_f32: Any,
    simplify_tolerance: float = 2.0,
    smoothness: float = 0.35,
    resample_vertices: Optional[int] = None,
    prev_outer_pts: Optional[List[Tuple[float, float]]] = None,
    include_holes: bool = True,
    corner_deg: float = 65.0,
    coord_scale_x: float = 1.0,
    coord_scale_y: float = 1.0,
) -> Tuple[List[Dict[str, Any]], Optional[List[Tuple[float, float]]]]:
    """Extract outer (+ optional inner hole) cubic-Bezier AE shapes from a float32 [0..1] alpha matte."""
    mask_u8 = (alpha_f32 >= 0.5).astype(np.uint8) * 255
    contours, hierarchy = cv2.findContours(mask_u8, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if not contours or hierarchy is None:
        return [], prev_outer_pts

    h_arr = hierarchy[0]
    h_img, w_img = mask_u8.shape[:2]
    min_area = max(8.0, float(h_img * w_img) * 0.0005)

    # Identify largest outer contour
    outer_candidates = []
    for i, c in enumerate(contours):
        if h_arr[i][3] == -1:  # top-level outer contour
            a = cv2.contourArea(c)
            if a >= min_area:
                outer_candidates.append((a, i))
    if not outer_candidates:
        return [], prev_outer_pts

    outer_candidates.sort(key=lambda t: t[0], reverse=True)
    _, main_idx = outer_candidates[0]

    def _convert_contour(cnt: Any, is_hole: bool, align_prev: Optional[List[Tuple[float, float]]] = None):
        pts = [(float(p[0][0]) * coord_scale_x, float(p[0][1]) * coord_scale_y) for p in cnt]
        if len(pts) < 3:
            return None, None
        pts = _ensure_cw_winding(pts)
        if resample_vertices is not None and resample_vertices >= 8 and not is_hole:
            pts = _resample_closed_ring(pts, int(resample_vertices))
            pts = _align_ring_to_previous(pts, align_prev)
        else:
            pts = simplify_closed_ring(pts, max(0.5, float(simplify_tolerance)))
            if len(pts) < 3:
                return None, None
        verts, in_t, out_t = fit_smooth_tangents(pts, closed=True, smoothness=smoothness, corner_deg=corner_deg)
        return {
            "vertices": verts,
            "inTangents": in_t,
            "outTangents": out_t,
            "closed": True,
            "isHole": is_hole,
        }, pts

    shapes: List[Dict[str, Any]] = []
    main_shape, main_pts = _convert_contour(contours[main_idx], is_hole=False, align_prev=prev_outer_pts)
    if main_shape is not None:
        shapes.append(main_shape)

    # Optional inner holes belonging to the main subject (e.g. gap between arm & torso)
    if include_holes:
        hole_idx = int(h_arr[main_idx][2])
        holes_added = 0
        while hole_idx != -1 and holes_added < 6:
            if cv2.contourArea(contours[hole_idx]) >= max(12.0, min_area * 0.6):
                h_shape, _ = _convert_contour(contours[hole_idx], is_hole=True)
                if h_shape is not None:
                    shapes.append(h_shape)
                    holes_added += 1
            hole_idx = int(h_arr[hole_idx][0])

    return shapes, main_pts


# ---------------------------------------------------------------------------
# Frame Reader & Grayscale Matte Encoder (Video via OpenCV/ffmpeg, or Still Image)
# ---------------------------------------------------------------------------

def _save_preview_overlay(
    bgr: Any,
    alpha_f32: Any,
    out_path: Path,
    rect: Optional[Tuple[int, int, int, int]] = None,
    fg_points: Optional[Sequence[Sequence[float]]] = None,
    bg_points: Optional[Sequence[Sequence[float]]] = None,
) -> Path:
    """Save a crisp visual confirmation overlay PNG (cyan subject fill + green contour + prompt markers)."""
    vis = bgr.copy()
    mask = alpha_f32 >= 0.5
    tint = np.zeros_like(vis)
    tint[:, :] = (255, 220, 40)  # cyan-yellow highlight (BGR)
    vis[mask] = (vis[mask].astype(np.float32) * 0.62 + tint[mask].astype(np.float32) * 0.38).astype(np.uint8)
    # Darken background slightly so subject pops unmistakably
    vis[~mask] = (vis[~mask].astype(np.float32) * 0.55).astype(np.uint8)

    contours, _ = cv2.findContours(mask.astype(np.uint8) * 255, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(vis, contours, -1, (80, 255, 100), 2)

    if rect is not None and len(rect) == 4:
        x, y, w, h = [int(round(v)) for v in rect]
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 220, 255), 2)
    if fg_points:
        for p in fg_points:
            cv2.circle(vis, (int(round(p[0])), int(round(p[1]))), 7, (60, 255, 80), -1)
            cv2.circle(vis, (int(round(p[0])), int(round(p[1]))), 7, (0, 0, 0), 1)
    if bg_points:
        for p in bg_points:
            cv2.circle(vis, (int(round(p[0])), int(round(p[1]))), 7, (60, 60, 255), -1)
            cv2.circle(vis, (int(round(p[0])), int(round(p[1]))), 7, (0, 0, 0), 1)

    cv2.imwrite(str(out_path), vis, [int(cv2.IMWRITE_PNG_COMPRESSION), 1])
    return out_path


def _run_ffmpeg_matte_pipe(
    ffmpeg: str,
    ew: int,
    eh: int,
    fps: float,
    out_path: Path,
    write_frames_fn: Callable[[Any], None],
    use_nvenc: bool = False,
) -> Tuple[int, str]:
    codec_args = (
        ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "16"]
        if use_nvenc
        else ["-c:v", "libx264", "-preset", "fast", "-crf", "14"]
    )
    cmd = [
        ffmpeg, "-y",
        "-f", "rawvideo",
        "-pix_fmt", "gray",
        "-s", f"{ew}x{eh}",
        "-r", f"{fps:.6f}",
        "-i", "-",
        *codec_args,
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(out_path),
    ]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=_creationflags(),
    )
    assert proc.stdin is not None
    try:
        write_frames_fn(proc.stdin)
        proc.stdin.close()
    except Exception as exc:
        proc.kill()
        raise RuntimeError(f"ffmpeg matte encoding failed: {exc}") from exc
    stderr = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
    proc.wait(timeout=120)
    return proc.returncode, stderr


def _encode_matte_video(alphas_u8: List[Any], fps: float, out_path: Path) -> Path:
    """Encode full-resolution grayscale alpha frames into a Luma Matte MP4 (GPU NVENC -> libx264 fallback)."""
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required to encode luma_matte video. Install ffmpeg or set AE_FFMPEG_PATH.")
    if not alphas_u8:
        raise ValueError("No matte frames to encode.")
    h, w = alphas_u8[0].shape[:2]
    ew = w - (w % 2)
    eh = h - (h % 2)

    def _writer(stdin_pipe: Any) -> None:
        for frame in alphas_u8:
            stdin_pipe.write(frame[:eh, :ew].tobytes())

    if _has_nvenc(ffmpeg):
        rc, _ = _run_ffmpeg_matte_pipe(ffmpeg, ew, eh, fps, out_path, _writer, use_nvenc=True)
        if rc == 0:
            return out_path
    rc, stderr = _run_ffmpeg_matte_pipe(ffmpeg, ew, eh, fps, out_path, _writer, use_nvenc=False)
    if rc != 0:
        raise RuntimeError(f"ffmpeg returned exit code {rc}: {stderr[-400:]}")
    return out_path


def _encode_matte_video_stream(
    live_alphas_w: List[Any],
    frame_map: List[Tuple[str, int]],
    orig_w: int,
    orig_h: int,
    fps: float,
    out_path: Path,
) -> Path:
    """Stream upscaled grayscale frames directly into ffmpeg (reusing held-frame byte buffers -> near-zero RAM)."""
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required to encode luma_matte video. Install ffmpeg or set AE_FFMPEG_PATH.")
    ew = orig_w - (orig_w % 2)
    eh = orig_h - (orig_h % 2)
    blank_bytes = bytes(ew * eh)

    def _writer(stdin_pipe: Any) -> None:
        last_c_pos = -2
        last_bytes = blank_bytes
        for kind, c_pos in frame_map:
            if kind == "blank" or c_pos < 0:
                stdin_pipe.write(blank_bytes)
                continue
            if c_pos != last_c_pos:
                aw = live_alphas_w[c_pos]
                af = cv2.resize(aw, (orig_w, orig_h), interpolation=cv2.INTER_LINEAR) if (aw.shape[1] != orig_w or aw.shape[0] != orig_h) else aw
                u8 = np.clip(af * 255.0, 0, 255).astype(np.uint8)
                last_bytes = u8[:eh, :ew].tobytes()
                last_c_pos = c_pos
            stdin_pipe.write(last_bytes)

    if _has_nvenc(ffmpeg):
        rc, _ = _run_ffmpeg_matte_pipe(ffmpeg, ew, eh, fps, out_path, _writer, use_nvenc=True)
        if rc == 0:
            return out_path
    rc, stderr = _run_ffmpeg_matte_pipe(ffmpeg, ew, eh, fps, out_path, _writer, use_nvenc=False)
    if rc != 0:
        raise RuntimeError(f"ffmpeg returned exit code {rc}: {stderr[-400:]}")
    return out_path


def run_subject_roto_tracking(
    source_path: str,
    src_start_sec: float = 0.0,
    src_end_sec: Optional[float] = None,
    seed_time_sec: Optional[float] = None,
    rect: Optional[Sequence[float]] = None,
    fg_points: Optional[Sequence[Sequence[float]]] = None,
    bg_points: Optional[Sequence[Sequence[float]]] = None,
    seed_vertices: Optional[Sequence[Sequence[float]]] = None,
    propagate: str = "both",
    engine: str = "auto",
    model_path: Optional[str] = None,
    max_work_dim: int = 480,
    max_frames: int = DEFAULT_MAX_FRAMES,
    temporal_smooth: float = 0.25,
    fill_holes: bool = True,
    band_px: int = 10,
    output_mode: str = "ae_mask",
    keyframe_mode: str = "hold",
    resample_vertices: int = 48,
    simplify_tolerance: float = 2.0,
    smoothness: float = 0.35,
    include_holes: bool = True,
    preview_only: bool = False,
    style: str = "general",
    detect_held_frames: Optional[bool] = None,
    stop_at_scene_cut: Optional[bool] = None,
    remove_dead_frames: Optional[bool] = None,
    cut_blank_flashes: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Core subject-targeted frame-by-frame segmentation and tracking pipeline.
    Returns per-frame AE mask shapes and/or an encoded Luma Matte MP4 + preview PNG.
    """
    if not HAS_CV2:
        raise RuntimeError(
            "OpenCV (cv2) and NumPy are required for the Anime Mask Tracking Add-on. "
            "Run: python addons/anime-mask/install_addon.py"
        )

    p = Path(source_path)
    if p.suffix.lower() not in ALLOWED_MEDIA_EXTS:
        raise ValueError(f"Unsupported media extension '{p.suffix}'.")
    if not p.is_file():
        raise FileNotFoundError(f"Source media not found: {source_path}")

    is_still = p.suffix.lower() in IMAGE_EXTS
    eng = str(engine or "auto").lower()
    onnx_seg: Optional[_OnnxSubjectSegmenter] = None
    if eng == "onnx" or (eng == "auto" and model_path):
        if not model_path:
            raise ValueError("engine='onnx' requires 'modelPath' pointing to a local .onnx segmentation model.")
        onnx_seg = _OnnxSubjectSegmenter(model_path)
        eng_used = f"onnx ({onnx_seg.provider_used})"
    else:
        eng_used = "grabcut_dis_flow"

    # Read & downscale frames on the fly (only keep 1 full-res seed frame in RAM -> ~10x less RAM!)
    cap_fps = 30.0
    work_dim = max(200, min(960, int(max_work_dim)))
    work_frames_bgr: List[Any] = []
    seed_orig_bgr: Optional[Any] = None
    orig_w = 0
    orig_h = 0
    scale = 1.0
    work_w = 16
    work_h = 16

    def _init_dims(h_src: int, w_src: int) -> None:
        nonlocal orig_h, orig_w, scale, work_w, work_h
        orig_h, orig_w = h_src, w_src
        scale = min(1.0, work_dim / float(max(orig_w, orig_h)))
        work_w = max(16, int(round(orig_w * scale)))
        work_h = max(16, int(round(orig_h * scale)))

    if is_still:
        img = cv2.imread(str(p), cv2.IMREAD_COLOR)
        if img is None:
            raise RuntimeError(f"Could not read image: {source_path}")
        _init_dims(img.shape[0], img.shape[1])
        seed_orig_bgr = img
        work_frames_bgr = [cv2.resize(img, (work_w, work_h), interpolation=cv2.INTER_AREA) if scale < 1.0 else img]
        src_start_sec = 0.0
        seed_idx = 0
    else:
        cap = cv2.VideoCapture(str(p))
        if not cap.isOpened():
            raise RuntimeError(f"Could not open video file: {source_path}")
        try:
            cap_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            if cap_fps <= 0.0 or math.isnan(cap_fps):
                cap_fps = 30.0
            total_src = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

            f_start = max(0, int(round(max(0.0, src_start_sec) * cap_fps)))
            if src_end_sec is not None:
                f_end = int(round(max(src_start_sec, src_end_sec) * cap_fps))
            else:
                f_end = (total_src - 1) if total_src > 0 else (f_start + max_frames - 1)
            if total_src > 0:
                f_end = min(total_src - 1, f_end)

            frame_cap = max(1, min(HARD_MAX_FRAMES, int(max_frames)))
            if f_end - f_start + 1 > frame_cap:
                f_end = f_start + frame_cap - 1

            # Determine seed frame index inside [f_start, f_end]
            if seed_time_sec is not None:
                s_abs = int(round(seed_time_sec * cap_fps))
                seed_idx = max(0, min(f_end - f_start, s_abs - f_start))
            else:
                seed_idx = 0

            cap.set(cv2.CAP_PROP_POS_FRAMES, f_start)
            if preview_only:
                cap.set(cv2.CAP_PROP_POS_FRAMES, f_start + seed_idx)
                ok, fr = cap.read()
                if not ok or fr is None:
                    raise RuntimeError("Could not read seed frame from video.")
                _init_dims(fr.shape[0], fr.shape[1])
                seed_orig_bgr = fr
                work_frames_bgr = [cv2.resize(fr, (work_w, work_h), interpolation=cv2.INTER_AREA) if scale < 1.0 else fr]
                src_start_sec = (f_start + seed_idx) / cap_fps
                seed_idx = 0
            else:
                for local_i in range(f_end - f_start + 1):
                    ok, fr = cap.read()
                    if not ok or fr is None:
                        break
                    if orig_w == 0:
                        _init_dims(fr.shape[0], fr.shape[1])
                    if local_i == seed_idx:
                        seed_orig_bgr = fr
                    wb = cv2.resize(fr, (work_w, work_h), interpolation=cv2.INTER_AREA) if scale < 1.0 else fr
                    work_frames_bgr.append(wb)
                src_start_sec = f_start / cap_fps
        finally:
            cap.release()

    if not work_frames_bgr:
        raise RuntimeError("No frames decoded from source media.")

    n_frames = len(work_frames_bgr)
    if seed_idx >= n_frames:
        seed_idx = n_frames - 1
    if seed_orig_bgr is None:
        seed_orig_bgr = (
            cv2.resize(work_frames_bgr[seed_idx], (orig_w, orig_h), interpolation=cv2.INTER_LINEAR)
            if scale < 1.0
            else work_frames_bgr[seed_idx]
        )

    # Scale prompts from source pixel coords -> working coords
    s_rect: Optional[Tuple[int, int, int, int]] = None
    if rect is not None and len(rect) == 4:
        s_rect = (
            int(round(float(rect[0]) * scale)),
            int(round(float(rect[1]) * scale)),
            int(round(float(rect[2]) * scale)),
            int(round(float(rect[3]) * scale)),
        )
    s_fg = [(int(round(pt[0] * scale)), int(round(pt[1] * scale))) for pt in fg_points] if fg_points else None
    s_bg = [(int(round(pt[0] * scale)), int(round(pt[1] * scale))) for pt in bg_points] if bg_points else None
    s_verts = [(float(pt[0]) * scale, float(pt[1]) * scale) for pt in seed_vertices] if seed_vertices else None

    # 1. Cut dead frames first (duplicate 'on 2s/3s' holds + short black/white flashes), then segment seed frame
    use_style = str(style or "general").lower()
    is_anime = use_style == "anime"
    if remove_dead_frames is not None:
        use_held = bool(remove_dead_frames)
        use_blanks = bool(remove_dead_frames) if cut_blank_flashes is None else bool(cut_blank_flashes)
    else:
        use_held = is_anime if detect_held_frames is None else bool(detect_held_frames)
        use_blanks = is_anime if cut_blank_flashes is None else bool(cut_blank_flashes)
    use_cut = is_anime if stop_at_scene_cut is None else bool(stop_at_scene_cut)

    if preview_only:
        seed_wb = work_frames_bgr[seed_idx]
        seed_alpha_w = _segment_seed_frame(
            seed_wb,
            rect=s_rect,
            fg_points=s_fg,
            bg_points=s_bg,
            seed_vertices=s_verts,
            iters=5,
            fill_holes=fill_holes,
            onnx_seg=onnx_seg,
            style=use_style,
        )
        out_dir = _get_roto_output_dir()
        run_id = uuid.uuid4().hex[:10]
        seed_alpha_full = cv2.resize(seed_alpha_w, (orig_w, orig_h), interpolation=cv2.INTER_LINEAR) if scale < 1.0 else seed_alpha_w
        preview_path = _save_preview_overlay(
            seed_orig_bgr,
            seed_alpha_full,
            out_dir / f"roto_preview_{run_id}.png",
            rect=tuple(rect) if rect and len(rect) == 4 else None,
            fg_points=fg_points,
            bg_points=bg_points,
        )
        fg_pct = round(float(np.count_nonzero(seed_alpha_full >= 0.5)) / float(orig_w * orig_h) * 100.0, 2)
        return {
            "previewOnly": True,
            "style": use_style,
            "engineUsed": eng_used,
            "sourceSize": [orig_w, orig_h],
            "seedTimeSec": round(src_start_sec, 4),
            "foregroundCoveragePercent": fg_pct,
            "previewPath": str(preview_path),
        }

    # Phase 1: Compact dead frames BEFORE masking & propagation
    compact = _compact_dead_frames(
        work_frames_bgr,
        seed_idx=seed_idx,
        cut_duplicates=use_held,
        cut_blanks=use_blanks,
    )
    live_indices: List[int] = compact["liveIndices"]
    c_seed_idx: int = compact["compactSeedIdx"]
    frame_map: List[Tuple[str, int]] = compact["frameMap"]
    dup_cut: int = compact["duplicateFramesCut"]
    blank_cut: int = compact["blankFramesCut"]
    n_live = len(live_indices)

    live_wb = [work_frames_bgr[i] for i in live_indices]
    live_wg = [cv2.cvtColor(wb, cv2.COLOR_BGR2GRAY) for wb in live_wb]

    seed_wb = live_wb[c_seed_idx]
    seed_wg = live_wg[c_seed_idx]
    seed_alpha_w = _segment_seed_frame(
        seed_wb,
        rect=s_rect,
        fg_points=s_fg,
        bg_points=s_bg,
        seed_vertices=s_verts,
        iters=5,
        fill_holes=fill_holes,
        onnx_seg=onnx_seg,
        style=use_style,
    )

    out_dir = _get_roto_output_dir()
    run_id = uuid.uuid4().hex[:10]
    seed_alpha_full = cv2.resize(seed_alpha_w, (orig_w, orig_h), interpolation=cv2.INTER_LINEAR) if scale < 1.0 else seed_alpha_w
    preview_path = _save_preview_overlay(
        seed_orig_bgr,
        seed_alpha_full,
        out_dir / f"roto_preview_{run_id}.png",
        rect=tuple(rect) if rect and len(rect) == 4 else None,
        fg_points=fg_points,
        bg_points=bg_points,
    )

    # Phase 2: Propagate ONLY across compacted unique live frames (forward & backward in parallel when 'both'!)
    live_alphas_w: List[Any] = [None] * n_live
    live_alphas_w[c_seed_idx] = seed_alpha_w
    prop_dir = str(propagate or "both").lower()
    cut_frames: List[int] = []
    eff_band = max(4, int(round(band_px * max(0.5, scale))))
    eff_ts = max(0.0, min(0.7, float(temporal_smooth)))

    def _propagate_seq(seq_indices: Sequence[int]) -> Tuple[Dict[int, Any], List[int]]:
        local_alphas: Dict[int, Any] = {}
        local_cuts: List[int] = []
        prev_b, prev_g, prev_a = seed_wb, seed_wg, seed_alpha_w
        for ci in seq_indices:
            wb, wg = live_wb[ci], live_wg[ci]
            if use_cut and _is_scene_cut(prev_b, wb):
                local_cuts.append(live_indices[ci])
                break
            curr_a = _propagate_one_frame(
                prev_g, prev_a, wb, wg,
                band_px=eff_band,
                iters=3,
                temporal_smooth=eff_ts,
                fill_holes=fill_holes,
                onnx_seg=onnx_seg,
                style=use_style,
            )
            local_alphas[ci] = curr_a
            prev_b, prev_g, prev_a = wb, wg, curr_a
        return local_alphas, local_cuts

    fwd_seq = list(range(c_seed_idx + 1, n_live)) if (n_live > 1 and prop_dir in ("forward", "both")) else []
    bwd_seq = list(range(c_seed_idx - 1, -1, -1)) if (n_live > 1 and prop_dir in ("backward", "both")) else []

    if fwd_seq and bwd_seq:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_fwd = pool.submit(_propagate_seq, fwd_seq)
            f_bwd = pool.submit(_propagate_seq, bwd_seq)
            for res_a, res_c in (f_fwd.result(), f_bwd.result()):
                for ci, a_val in res_a.items():
                    live_alphas_w[ci] = a_val
                cut_frames.extend(res_c)
    else:
        for seq in (fwd_seq, bwd_seq):
            if seq:
                res_a, res_c = _propagate_seq(seq)
                for ci, a_val in res_a.items():
                    live_alphas_w[ci] = a_val
                cut_frames.extend(res_c)

    # Fill any unpropagated live frames (e.g. after hard cut) with empty mask
    zero_w = np.zeros((work_h, work_w), dtype=np.float32)
    for ci in range(n_live):
        if live_alphas_w[ci] is None:
            live_alphas_w[ci] = zero_w

    # Trace contours directly at working resolution & scale vertices to orig coords (8x-15x faster, 0 4K buffers!)
    out_mode = str(output_mode or "ae_mask").lower()
    want_mask = out_mode in ("ae_mask", "both")
    want_matte = out_mode in ("luma_matte", "both")
    kf_mode = str(keyframe_mode or "hold").lower()
    coord_sx = float(orig_w) / float(work_w)
    coord_sy = float(orig_h) / float(work_h)
    eff_smoothness = (smoothness * 0.65) if is_anime else smoothness
    eff_corner = 42.0 if is_anime else 65.0

    live_shapes: List[List[Dict[str, Any]]] = []
    if want_mask:
        if kf_mode == "hold":
            def _extract_hold(ci: int) -> List[Dict[str, Any]]:
                shapes, _ = alpha_to_ae_contours(
                    live_alphas_w[ci],
                    simplify_tolerance=simplify_tolerance,
                    smoothness=eff_smoothness,
                    resample_vertices=None,
                    prev_outer_pts=None,
                    include_holes=include_holes,
                    corner_deg=eff_corner,
                    coord_scale_x=coord_sx,
                    coord_scale_y=coord_sy,
                )
                return shapes

            if n_live >= 4:
                workers = min(8, os.cpu_count() or 4, n_live)
                with ThreadPoolExecutor(max_workers=workers) as cpool:
                    live_shapes = list(cpool.map(_extract_hold, range(n_live)))
            else:
                live_shapes = [_extract_hold(ci) for ci in range(n_live)]
        else:
            prev_outer: Optional[List[Tuple[float, float]]] = None
            for ci in range(n_live):
                shapes, prev_outer = alpha_to_ae_contours(
                    live_alphas_w[ci],
                    simplify_tolerance=simplify_tolerance,
                    smoothness=eff_smoothness,
                    resample_vertices=int(resample_vertices),
                    prev_outer_pts=prev_outer,
                    include_holes=False,
                    corner_deg=eff_corner,
                    coord_scale_x=coord_sx,
                    coord_scale_y=coord_sy,
                )
                live_shapes.append(shapes)

    # Phase 3: Restore back to 100% EXACT original duration & frame timestamps!
    mask_frames: List[Dict[str, Any]] = []
    if want_mask:
        for orig_idx in range(n_frames):
            kind, c_pos = frame_map[orig_idx]
            shapes = [] if (kind == "blank" or c_pos < 0) else live_shapes[c_pos]
            mask_frames.append({
                "frameIndex": orig_idx,
                "srcTime": round(src_start_sec + orig_idx / cap_fps, 5),
                "shapes": shapes,
                "isDeadFrame": kind != "live",
                "deadReason": None if kind == "live" else kind,
            })

    matte_path: Optional[Path] = None
    if want_matte:
        if is_still:
            matte_path = out_dir / f"roto_matte_{run_id}.png"
            aw0 = live_alphas_w[0]
            af0 = cv2.resize(aw0, (orig_w, orig_h), interpolation=cv2.INTER_LINEAR) if (aw0.shape[1] != orig_w or aw0.shape[0] != orig_h) else aw0
            cv2.imwrite(str(matte_path), np.clip(af0 * 255.0, 0, 255).astype(np.uint8), [int(cv2.IMWRITE_PNG_COMPRESSION), 1])
        else:
            matte_path = _encode_matte_video_stream(
                live_alphas_w,
                frame_map,
                orig_w,
                orig_h,
                cap_fps,
                out_dir / f"roto_matte_{run_id}.mp4",
            )

    return {
        "previewOnly": False,
        "style": use_style,
        "engineUsed": eng_used,
        "sourceSize": [orig_w, orig_h],
        "fps": round(cap_fps, 4),
        "frameCount": n_frames,
        "originalFrameCount": n_frames,
        "uniqueLiveFrames": n_live,
        "deadFramesCut": dup_cut + blank_cut,
        "duplicateFramesCut": dup_cut,
        "blankFramesCut": blank_cut,
        "heldFramesReused": dup_cut,
        "seedFrameIndex": seed_idx,
        "srcStartSec": round(src_start_sec, 5),
        "propagate": prop_dir,
        "cutDetectedAtFrames": sorted(cut_frames),
        "outputMode": out_mode,
        "keyframeMode": kf_mode,
        "previewPath": str(preview_path),
        "mattePath": str(matte_path) if matte_path else None,
        "maskFrames": mask_frames,
    }


# ---------------------------------------------------------------------------
# ExtendScript Helpers (ES3-safe)
# ---------------------------------------------------------------------------

JSX_PROBE_LAYER_SOURCE = r"""
var args = __ARGS__;
var comp = __agyFindComp(args.compName);
var lyr = __agyFindLayer(comp, args.layer);
if (!(lyr instanceof AVLayer) || !lyr.source || !(lyr.source instanceof FootageItem) || !lyr.source.file) {
    throw new Error("Layer '" + lyr.name + "' does not have a file-backed FootageItem source. Pass a footage/image/video layer (or provide sourcePath).");
}
var srcFile = lyr.source.file;
var srcDur = lyr.source.duration || 0;
var isStill = Boolean(lyr.source.mainSource && lyr.source.mainSource.isStill);
var tIn = (args.startTime !== undefined && args.startTime !== null) ? Number(args.startTime) : lyr.inPoint;
var tOut = (args.endTime !== undefined && args.endTime !== null) ? Number(args.endTime) : lyr.outPoint;
if (tOut < tIn) { var tmp = tIn; tIn = tOut; tOut = tmp; }
var stretchFactor = (lyr.stretch && lyr.stretch !== 0) ? (100.0 / lyr.stretch) : 1.0;
var srcStart = Math.max(0, (tIn - lyr.startTime) * stretchFactor);
var srcEnd = isStill ? 0 : Math.max(srcStart, (tOut - lyr.startTime) * stretchFactor);
if (!isStill && srcDur > 0) srcEnd = Math.min(srcDur, srcEnd);

var seedVertices = null;
var maskParade = lyr.property("ADBE Mask Parade");
if (args.useExistingMask && maskParade && maskParade.numProperties > 0) {
    var mRef = args.maskName ? maskParade.property(String(args.maskName)) : maskParade.property(1);
    if (mRef) {
        var mShp = mRef.property("ADBE Mask Shape").valueAtTime(tIn, false);
        if (mShp && mShp.vertices && mShp.vertices.length >= 3) {
            seedVertices = mShp.vertices;
        }
    }
}

return {
    layerName: lyr.name,
    layerIndex: lyr.index,
    compName: comp.name,
    compFps: comp.frameRate,
    compStartTime: lyr.startTime,
    compInPoint: tIn,
    compOutPoint: tOut,
    stretch: lyr.stretch,
    sourcePath: srcFile.fsName,
    sourceWidth: lyr.source.width,
    sourceHeight: lyr.source.height,
    sourceDuration: srcDur,
    isStill: isStill,
    srcStartSec: srcStart,
    srcEndSec: srcEnd,
    seedVertices: seedVertices
};
"""

JSX_APPLY_ROTO_RESULT = r"""
var args = __ARGS__;
var frames = __FRAMES__;
var mattePath = __MATTE_PATH__;
var meta = __META__;
var comp = __agyFindComp(args.compName);
var lyr = __agyFindLayer(comp, args.layer);
if (lyr.locked) throw new Error("Layer '" + lyr.name + "' is locked.");

var outMode = String(args.outputMode || "ae_mask").toLowerCase();
var kfMode = String(args.keyframeMode || "hold").toLowerCase();
var stretchBack = (meta.stretch && meta.stretch !== 0) ? (meta.stretch / 100.0) : 1.0;

var appliedMasks = 0;
var totalKeyframes = 0;
var matteLayerName = null;

// 1. Apply per-frame keyframed editable AE Mask(s)
if ((outMode === "ae_mask" || outMode === "both") && frames && frames.length > 0) {
    var maskParade = lyr.property("ADBE Mask Parade");
    if (!maskParade) throw new Error("Layer '" + lyr.name + "' does not support masks.");

    var baseName = args.maskName ? String(args.maskName) : "Roto Subject Mask";
    var outerMask = maskParade.property(baseName);
    if (!outerMask) {
        outerMask = maskParade.addProperty("ADBE Mask Atom");
        outerMask.name = baseName;
    }
    outerMask.maskMode = MaskMode.ADD;
    if (args.inverted !== undefined) outerMask.inverted = Boolean(args.inverted);
    if (args.feather !== undefined && args.feather !== null) {
        var fVal = (typeof args.feather === "number") ? [args.feather, args.feather] : args.feather;
        outerMask.property("ADBE Mask Feather").setValue(fVal);
    }
    if (args.opacity !== undefined && args.opacity !== null) {
        outerMask.property("ADBE Mask Opacity").setValue(Number(args.opacity));
    }
    if (args.expansion !== undefined && args.expansion !== null) {
        outerMask.property("ADBE Mask Offset").setValue(Number(args.expansion));
    }
    if (outMode === "both") {
        // When paired with pixel-exact Luma Matte, disable mask visually so user can tweak it on demand
        outerMask.maskMode = MaskMode.NONE;
    }

    var clearKeys = (args.clearExistingKeys !== false);
    var shapeProp = outerMask.property("ADBE Mask Shape");
    if (clearKeys && shapeProp.numKeys > 0) {
        for (var rk = shapeProp.numKeys; rk >= 1; rk--) {
            try { shapeProp.removeKey(rk); } catch (_) {}
        }
    }

    // Collect batched keyframe arrays first so AE writes all mask keys in ONE native C++ setValuesAtTimes() call!
    var outerTimes = [];
    var outerShapes = [];
    var holeTimes = [];
    var holeShapes = [];
    var prevWasVisible = false;

    for (var fi = 0; fi < frames.length; fi++) {
        var fr = frames[fi];
        // In HOLD mode, skip redundant duplicate held frames — AE's HOLD keyframe already restores original duration!
        if (kfMode === "hold" && fr.isDeadFrame && fr.deadReason === "hold") {
            continue;
        }
        var tComp = meta.compStartTime + fr.srcTime * stretchBack;
        var shpList = fr.shapes || [];
        if (shpList.length === 0) {
            if (prevWasVisible && frames.length > 1) {
                // Cleanly collapse mask on blank flash dead frames or after a hard scene cut
                var emptyOuter = new Shape();
                emptyOuter.vertices = [[0, 0], [0, 0], [0, 0]];
                emptyOuter.closed = true;
                outerTimes.push(tComp);
                outerShapes.push(emptyOuter);
                for (var chv = 0; chv < holeTimes.length; chv++) {
                    var emptyHM = new Shape();
                    emptyHM.vertices = [[0, 0], [0, 0], [0, 0]];
                    emptyHM.closed = true;
                    holeTimes[chv].push(tComp);
                    holeShapes[chv].push(emptyHM);
                }
                prevWasVisible = false;
            }
            continue;
        }
        prevWasVisible = true;

        var outerDef = shpList[0];
        var shp = new Shape();
        shp.vertices = outerDef.vertices;
        shp.inTangents = outerDef.inTangents;
        shp.outTangents = outerDef.outTangents;
        shp.closed = Boolean(outerDef.closed);
        outerTimes.push(tComp);
        outerShapes.push(shp);

        // Track interior holes on separate SUBTRACT masks (in hold mode); collapse vanished holes cleanly
        if (kfMode === "hold") {
            for (var hi = 1; hi < shpList.length; hi++) {
                var hDef = shpList[hi];
                var hSlot = hi - 1;
                if (!holeTimes[hSlot]) {
                    holeTimes[hSlot] = [];
                    holeShapes[hSlot] = [];
                }
                var hShp = new Shape();
                hShp.vertices = hDef.vertices;
                hShp.inTangents = hDef.inTangents;
                hShp.outTangents = hDef.outTangents;
                hShp.closed = true;
                holeTimes[hSlot].push(tComp);
                holeShapes[hSlot].push(hShp);
            }
            for (var hv = shpList.length - 1; hv < holeTimes.length; hv++) {
                var emptyH = new Shape();
                emptyH.vertices = [[0, 0], [0, 0], [0, 0]];
                emptyH.closed = true;
                holeTimes[hv].push(tComp);
                holeShapes[hv].push(emptyH);
            }
        }
    }

    var holdInterp = KeyframeInterpolationType.HOLD;
    if (frames.length === 1 && outerShapes.length === 1) {
        shapeProp.setValue(outerShapes[0]);
        totalKeyframes = 1;
    } else if (outerTimes.length > 0) {
        shapeProp.setValuesAtTimes(outerTimes, outerShapes);
        totalKeyframes = outerTimes.length;
        if (kfMode === "hold") {
            if (clearKeys) {
                for (var ok = 1; ok <= shapeProp.numKeys; ok++) {
                    shapeProp.setInterpolationTypeAtKey(ok, holdInterp, holdInterp);
                }
            } else {
                for (var oi = 0; oi < outerTimes.length; oi++) {
                    var oki = shapeProp.nearestKeyIndex(outerTimes[oi]);
                    shapeProp.setInterpolationTypeAtKey(oki, holdInterp, holdInterp);
                }
            }
        }
    }

    for (var hs = 0; hs < holeTimes.length; hs++) {
        if (!holeTimes[hs] || holeTimes[hs].length === 0) continue;
        var hmName = baseName + " Hole " + (hs + 1);
        var hm = maskParade.property(hmName);
        if (!hm) {
            hm = maskParade.addProperty("ADBE Mask Atom");
            hm.name = hmName;
        }
        hm.maskMode = (outMode === "both") ? MaskMode.NONE : MaskMode.SUBTRACT;
        if (args.feather !== undefined && args.feather !== null) {
            var hf = (typeof args.feather === "number") ? [args.feather, args.feather] : args.feather;
            hm.property("ADBE Mask Feather").setValue(hf);
        }
        var hProp = hm.property("ADBE Mask Shape");
        if (clearKeys && hProp.numKeys > 0) {
            for (var hrk = hProp.numKeys; hrk >= 1; hrk--) {
                try { hProp.removeKey(hrk); } catch (_) {}
            }
        }
        if (frames.length === 1 && holeShapes[hs].length === 1) {
            hProp.setValue(holeShapes[hs][0]);
        } else {
            hProp.setValuesAtTimes(holeTimes[hs], holeShapes[hs]);
            if (clearKeys) {
                for (var hk = 1; hk <= hProp.numKeys; hk++) {
                    hProp.setInterpolationTypeAtKey(hk, holdInterp, holdInterp);
                }
            } else {
                for (var hti = 0; hti < holeTimes[hs].length; hti++) {
                    var hki = hProp.nearestKeyIndex(holeTimes[hs][hti]);
                    hProp.setInterpolationTypeAtKey(hki, holdInterp, holdInterp);
                }
            }
        }
    }
    appliedMasks = 1 + holeTimes.length;
}

// 2. Import & wire pixel-exact Luma Track Matte (ideal for hair, complex silhouettes, motion blur)
if ((outMode === "luma_matte" || outMode === "both") && mattePath) {
    var io = new ImportOptions(new File(mattePath));
    var matteItem = app.project.importFile(io);
    matteItem.name = lyr.name + " [Roto Matte]";
    var matteLayer = comp.layers.add(matteItem);
    matteLayer.name = lyr.name + " [Roto Matte]";
    matteLayer.moveBefore(lyr);
    matteLayer.startTime = meta.compInPoint;
    matteLayer.inPoint = meta.compInPoint;
    matteLayer.outPoint = meta.compOutPoint;
    matteLayer.label = 10; // Purple matte label

    // Copy transform so matte aligns identically even if layer is moved/scaled/rotated (handles separated XYZ position)
    var srcTr = lyr.property("ADBE Transform Group");
    var dstTr = matteLayer.property("ADBE Transform Group");
    try { dstTr.property("ADBE Anchor Point").setValue(srcTr.property("ADBE Anchor Point").value); } catch (_) {}
    try {
        var sp = srcTr.property("ADBE Position");
        if (sp.dimensionsSeparated) {
            var px = srcTr.property("ADBE Position_0").value;
            var py = srcTr.property("ADBE Position_1").value;
            dstTr.property("ADBE Position").setValue([px, py]);
        } else {
            dstTr.property("ADBE Position").setValue(sp.value);
        }
    } catch (_) {}
    try { dstTr.property("ADBE Scale").setValue(srcTr.property("ADBE Scale").value); } catch (_) {}
    try { dstTr.property("ADBE Rotate Z").setValue(srcTr.property("ADBE Rotate Z").value); } catch (_) {}

    // Optional Roto Brush-style edge polish on the matte layer
    var fxP = matteLayer.property("ADBE Effect Parade");
    if (args.expansion !== undefined && args.expansion !== null && Number(args.expansion) !== 0) {
        try {
            var choker = fxP.addProperty("ADBE Simple Choker");
            choker.name = "Roto Edge Shift";
            choker.property(1).setValue(-Number(args.expansion));
        } catch (_) {}
    }
    if (args.feather !== undefined && args.feather !== null && Number(args.feather) > 0) {
        try {
            var blur = fxP.addProperty("ADBE Box Blur2");
            blur.name = "Roto Edge Feather";
            blur.property("Blur Radius").setValue(Number(args.feather) * 1.2);
            try { blur.property("Iterations").setValue(2); } catch (_) {}
            try { blur.property("Repeat Edge Pixels").setValue(1); } catch (_) {}
        } catch (_) {
            try {
                var gBlur = fxP.addProperty("ADBE Gaussian Blur 2");
                gBlur.name = "Roto Edge Feather";
                gBlur.property("Blurriness").setValue(Number(args.feather) * 1.5);
            } catch (_2) {}
        }
    }

    var mType = args.inverted ? TrackMatteType.LUMA_INVERTED : TrackMatteType.LUMA;
    try {
        // AE 2023+ modern non-positional Track Matte API
        lyr.setTrackMatte(matteLayer, mType);
    } catch (_) {
        // Legacy AE 2021-2022 fallback
        lyr.trackMatteType = mType;
    }
    matteLayer.enabled = false;
    matteLayerName = matteLayer.name;
}

return {
    layer: lyr.name,
    outputMode: outMode,
    keyframeMode: kfMode,
    masksApplied: appliedMasks,
    keyframesWritten: totalKeyframes,
    matteLayer: matteLayerName
};
"""

JSX_MANAGE_MASKS = r"""
var args = __ARGS__;
var comp = __agyFindComp(args.compName);
var lyr = __agyFindLayer(comp, args.layer);
var maskParade = lyr.property("ADBE Mask Parade");
if (!maskParade) throw new Error("Layer '" + lyr.name + "' does not support masks.");
var act = String(args.action || "list").toLowerCase();

if (act === "list") {
    var out = [];
    for (var i = 1; i <= maskParade.numProperties; i++) {
        var m = maskParade.property(i);
        var mp = m.property("ADBE Mask Shape");
        out.push({
            index: i,
            name: m.name,
            inverted: m.inverted,
            numKeys: mp.numKeys,
            feather: m.property("ADBE Mask Feather").value,
            opacity: m.property("ADBE Mask Opacity").value,
            expansion: m.property("ADBE Mask Offset").value
        });
    }
    return { layer: lyr.name, maskCount: out.length, masks: out };
}

if (act === "clear") {
    var removed = maskParade.numProperties;
    for (var c = maskParade.numProperties; c >= 1; c--) maskParade.property(c).remove();
    return { layer: lyr.name, removedCount: removed };
}

if (act === "delete") {
    var tgt = args.maskName ? maskParade.property(String(args.maskName)) : (args.maskIndex ? maskParade.property(Number(args.maskIndex)) : null);
    if (!tgt) throw new Error("Mask not found on layer '" + lyr.name + "'.");
    var dName = tgt.name;
    tgt.remove();
    return { layer: lyr.name, deleted: dName };
}

if (act === "keyframe") {
    var kMask = args.maskName ? maskParade.property(String(args.maskName)) : (maskParade.numProperties > 0 ? maskParade.property(1) : null);
    if (!kMask) {
        kMask = maskParade.addProperty("ADBE Mask Atom");
        if (args.maskName) kMask.name = String(args.maskName);
    }
    var kProp = kMask.property("ADBE Mask Shape");
    var kfs = args.keyframes || [];
    var kTimes = [];
    var kShapes = [];
    var holdTimes = [];
    for (var k = 0; k < kfs.length; k++) {
        var kf = kfs[k];
        var ks = new Shape();
        ks.vertices = kf.vertices;
        if (kf.inTangents) ks.inTangents = kf.inTangents;
        if (kf.outTangents) ks.outTangents = kf.outTangents;
        ks.closed = (kf.closed === undefined) ? true : Boolean(kf.closed);
        var kt = Number(kf.time);
        kTimes.push(kt);
        kShapes.push(ks);
        if (String(kf.interpolation || "").toLowerCase() === "hold") {
            holdTimes.push(kt);
        }
    }
    if (kTimes.length > 0) {
        kProp.setValuesAtTimes(kTimes, kShapes);
        for (var hi = 0; hi < holdTimes.length; hi++) {
            var ki = kProp.nearestKeyIndex(holdTimes[hi]);
            kProp.setInterpolationTypeAtKey(ki, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        }
    }
    return { layer: lyr.name, maskName: kMask.name, keyframesSet: kfs.length, totalKeys: kProp.numKeys };
}

throw new Error("Unknown mask action: " + act);
"""


def _fill(template: str, **tokens: str) -> str:
    out = template
    for key, val in tokens.items():
        out = out.replace(f"__{key}__", val)
    return out


# ---------------------------------------------------------------------------
# Public Tool Handler Entrypoint
# ---------------------------------------------------------------------------

def handle_roto_mask_action(
    args: Dict[str, Any],
    run_extendscript: Callable[..., Dict[str, Any]],
) -> Dict[str, Any]:
    """Handle advanced `ae_set_layer_mask` actions: list, delete, clear, keyframe, track_subject, propagate."""
    act = str(args.get("action") or "").lower()

    if act in ("list", "delete", "clear", "keyframe"):
        jsx = _fill(JSX_MANAGE_MASKS, ARGS=js_val(args))
        return run_extendscript(jsx, undo_name=f"Mask {act.title()}", label="ae_mask_" + act)

    if act not in ("track_subject", "propagate"):
        return {"ok": False, "error": f"Unknown mask action '{act}'."}

    # 1. Probe target layer's source file, timing, and optional existing mask vertices from AE
    meta: Dict[str, Any]
    source_override = args.get("sourcePath")
    if source_override:
        meta = {
            "layerName": str(args.get("layer")),
            "compStartTime": float(args.get("startTime") or 0.0),
            "compInPoint": float(args.get("startTime") or 0.0),
            "compOutPoint": float(args.get("endTime") or 0.0),
            "stretch": 100.0,
            "sourcePath": str(source_override),
            "srcStartSec": float(args.get("startTime") or 0.0),
            "srcEndSec": args.get("endTime"),
            "seedVertices": args.get("vertices"),
        }
    else:
        probe_args = dict(args)
        if act == "propagate":
            probe_args["useExistingMask"] = True
        probe_res = run_extendscript(
            _fill(JSX_PROBE_LAYER_SOURCE, ARGS=js_val(probe_args)),
            undo_name=None,
            label="ae_mask_probe_source",
        )
        if not probe_res.get("ok"):
            return probe_res
        meta = probe_res["result"]
        if args.get("vertices") and not meta.get("seedVertices"):
            meta["seedVertices"] = args["vertices"]

    if act == "propagate" and not meta.get("seedVertices") and not args.get("rect") and not args.get("fgPoints"):
        return {
            "ok": False,
            "error": "No existing mask found to propagate. Provide `maskName`, `vertices`, `rect`, or `fgPoints`.",
        }

    # 2. Run subject-targeted segmentation + every-frame optical flow & trimap GrabCut tracking
    try:
        seed_src_time = None
        if args.get("seedTime") is not None:
            st = float(args["seedTime"])
            stretch_f = (100.0 / meta["stretch"]) if meta.get("stretch") else 1.0
            seed_src_time = max(0.0, (st - float(meta["compStartTime"])) * stretch_f)

        roto_out = run_subject_roto_tracking(
            source_path=meta["sourcePath"],
            src_start_sec=float(meta.get("srcStartSec") or 0.0),
            src_end_sec=meta.get("srcEndSec") if not meta.get("isStill") else None,
            seed_time_sec=seed_src_time,
            rect=args.get("rect"),
            fg_points=args.get("fgPoints"),
            bg_points=args.get("bgPoints"),
            seed_vertices=meta.get("seedVertices"),
            propagate=str(args.get("propagate", "both")),
            engine=str(args.get("engine", "auto")),
            model_path=args.get("modelPath"),
            max_work_dim=int(args.get("maxWorkDim", 480)),
            max_frames=int(args.get("maxFrames", DEFAULT_MAX_FRAMES)),
            temporal_smooth=float(args.get("temporalSmooth", 0.25)),
            fill_holes=bool(args.get("fillHoles", True)),
            band_px=int(args.get("bandPx", 10)),
            output_mode=str(args.get("outputMode", "ae_mask")),
            keyframe_mode=str(args.get("keyframeMode", "hold")),
            resample_vertices=int(args.get("resampleVertices", 48)),
            simplify_tolerance=float(args.get("simplifyTolerance", 2.0)),
            smoothness=float(args.get("smoothness", 0.35)),
            include_holes=bool(args.get("includeHoles", True)),
            preview_only=bool(args.get("previewOnly", False)),
            style=str(args.get("style", "general")),
            detect_held_frames=args.get("detectHeldFrames"),
            stop_at_scene_cut=args.get("stopAtSceneCut"),
            remove_dead_frames=args.get("removeDeadFrames"),
            cut_blank_flashes=args.get("cutBlankFlashes"),
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    # 3. Preview-only mode: return seed frame overlay inline for instant visual verification
    if roto_out.get("previewOnly"):
        resp: Dict[str, Any] = {"ok": True, "result": roto_out}
        if encode_image_for_mcp and roto_out.get("previewPath"):
            img_blk = encode_image_for_mcp(Path(roto_out["previewPath"]))
            if img_blk:
                resp["_mcp_images"] = [img_blk]
        return resp

    # 4. Apply every-frame mask keyframes and/or pixel-exact Luma Matte back into After Effects
    # In HOLD mode, omit redundant held-frame duplicates from the JSX payload (AE's HOLD keyframe restores exact duration!)
    kf_mode_used = roto_out.get("keyframeMode", "hold")
    jsx_frames = roto_out["maskFrames"]
    if kf_mode_used == "hold" and len(jsx_frames) > 1:
        jsx_frames = [
            fr for fr in jsx_frames
            if not (fr.get("isDeadFrame") and fr.get("deadReason") == "hold")
        ]

    apply_jsx = _fill(
        JSX_APPLY_ROTO_RESULT,
        ARGS=js_val(args),
        FRAMES=js_val(jsx_frames),
        MATTE_PATH=js_val(roto_out["mattePath"]),
        META=js_val(meta),
    )
    apply_res = run_extendscript(
        apply_jsx,
        undo_name="Subject Roto Track Mask",
        label="ae_mask_track_subject",
        timeout=120.0,
    )
    if apply_res.get("ok") and isinstance(apply_res.get("result"), dict):
        apply_res["result"].update({
            "style": roto_out["style"],
            "engineUsed": roto_out["engineUsed"],
            "frameCount": roto_out["frameCount"],
            "originalFrameCount": roto_out["originalFrameCount"],
            "uniqueLiveFrames": roto_out["uniqueLiveFrames"],
            "deadFramesCut": roto_out["deadFramesCut"],
            "duplicateFramesCut": roto_out["duplicateFramesCut"],
            "blankFramesCut": roto_out["blankFramesCut"],
            "heldFramesReused": roto_out["heldFramesReused"],
            "cutDetectedAtFrames": roto_out["cutDetectedAtFrames"],
            "fps": roto_out["fps"],
            "propagate": roto_out["propagate"],
            "previewPath": roto_out["previewPath"],
            "mattePath": roto_out["mattePath"],
        })
        if encode_image_for_mcp and args.get("returnInlinePreview", True) and roto_out.get("previewPath"):
            img_blk = encode_image_for_mcp(Path(roto_out["previewPath"]))
            if img_blk:
                apply_res["_mcp_images"] = [img_blk]
    return apply_res
