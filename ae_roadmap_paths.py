#!/usr/bin/env python3
"""
Roadmap Batch 6:
  #5 — Shared SVG-to-AE Cubic Bezier Parser + Image-to-Mask/Shape Contour Tracer (`ae_trace_to_paths`)
  #7 — On-Demand Isolated-Comp Timeline Pixel Art ("Bad Apple!!", `ae_timeline_pixel_art`)

Pure Python (+ optional Pillow for raster image tracing / GIF frames) + ES3 ExtendScript.
"""

import json
import math
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

try:
    from PIL import Image, ImageSequence  # type: ignore
    HAS_PILLOW = True
except Exception:
    HAS_PILLOW = False


def js_val(v: Any) -> str:
    return json.dumps(v)


ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
ALLOWED_SVG_EXTS = {".svg"}
BUILTIN_PIXEL_PRESETS = ["bad_apple", "heart", "star", "smile", "wave"]


# ---------------------------------------------------------------------------
# Tool Schemas (Batch 6)
# ---------------------------------------------------------------------------

ROADMAP_PATH_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "ae_trace_to_paths",
        "description": "Convert an SVG path string (`d=\"...\"`), an `.svg` file, or a raster image silhouette (PNG/JPG/WebP) into smooth cubic-Bezier After Effects Masks (`outputType='mask'`, auto-ordering outer ADD masks above inner SUBTRACT holes) or a multi-path vector Shape Layer (`outputType='shape'`).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "outputType": {
                    "type": "string",
                    "enum": ["shape", "mask"],
                    "description": "'shape' creates a new Shape Layer (default); 'mask' applies ordered ADD/SUBTRACT masks onto an existing target layer.",
                },
                "layer": {
                    "description": "Target layer name or 1-based index (required when outputType='mask').",
                },
                "name": {"type": "string", "description": "Layer name when outputType='shape' (default: 'Traced Vector')."},
                "svgPath": {
                    "type": "string",
                    "description": "SVG path `d` attribute string supporting M/L/H/V/C/S/Q/T/A/Z (absolute & relative).",
                },
                "svgFilePath": {
                    "type": "string",
                    "description": "Absolute path to an `.svg` file whose `<path d=...>` elements will be parsed.",
                },
                "imagePath": {
                    "type": "string",
                    "description": "Absolute path to a PNG/JPG/WebP/BMP image to trace into smooth cubic-Bezier contours.",
                },
                "traceMode": {
                    "type": "string",
                    "enum": ["auto", "alpha", "luminance", "dark"],
                    "description": "For imagePath: 'auto' uses alpha if transparent else dark silhouette; 'alpha' traces opaque pixels; 'luminance' traces bright pixels; 'dark' traces dark pixels.",
                },
                "threshold": {
                    "type": "integer",
                    "description": "0..255 threshold for image tracing (default: 128).",
                },
                "invert": {"type": "boolean", "description": "Invert traced foreground/background mask (default: false)."},
                "simplifyTolerance": {
                    "type": "number",
                    "description": "Douglas-Peucker simplification tolerance in pixels (default: 2.0; higher = fewer vertices, smoother & faster in AE).",
                },
                "smoothness": {
                    "type": "number",
                    "description": "Bezier curve smoothing factor 0..1 (0 = sharp polygons, 0.35 = smooth default, 0.6 = very organic).",
                },
                "maxPaths": {
                    "type": "integer",
                    "description": "Safety cap on maximum contours/paths created (default: 40, max: 120).",
                },
                "targetRect": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Optional [x, y, width, height] rectangle to fit traced/SVG paths into (ideal for masks).",
                },
                "targetSize": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Optional [width, height] to fit a generated Shape Layer into (centered at [0,0], default: [600, 600] if SVG/image exceeds bounds).",
                },
                "position": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Comp position [x, y] for outputType='shape' (defaults to comp center).",
                },
                "fillColor": {"description": "Fill color (#hex or [r,g,b]) for outputType='shape'. Pass null for stroke-only."},
                "strokeColor": {"description": "Optional stroke color (#hex or [r,g,b]) for outputType='shape'."},
                "strokeWidth": {"type": "number", "description": "Stroke width in px (default: 4 if strokeColor is set)."},
                "addTrimPaths": {"type": "boolean", "description": "Add Trim Paths modifier on outputType='shape' (default: false)."},
                "feather": {"type": "number", "description": "Mask feather in px for outputType='mask' (default: 0)."},
                "expansion": {"type": "number", "description": "Mask expansion in px for outputType='mask' (default: 0)."},
                "clearExistingMasks": {"type": "boolean", "description": "Clear existing masks on target layer before adding traced masks (default: false)."},
            },
        },
    },
    {
        "name": "ae_timeline_pixel_art",
        "description": "ON-DEMAND FUN MODE ('Bad Apple!!' Timeline Pixel Art): ONLY call when the user explicitly requests timeline pixel art or Bad Apple. ALWAYS creates a brand-new isolated composition and NEVER modifies or disturbs the user's existing/active composition. Renders an image, animated GIF, or built-in monochrome animation either as horizontal AE Timeline layer bars (`mode='timeline_bars'`) or as a crisp vector pixel grid (`mode='comp_grid'`).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {
                    "type": "string",
                    "description": "Base name for the brand-new isolated composition (default: 'Pixel Art Display'; auto-numbered if it already exists so existing comps are never touched).",
                },
                "mode": {
                    "type": "string",
                    "enum": ["timeline_bars", "comp_grid"],
                    "description": "'timeline_bars' (default) draws the monochrome image as horizontal layer bars inside the AE Timeline panel; 'comp_grid' renders a crisp animated vector pixel grid inside the comp viewport.",
                },
                "imagePath": {
                    "type": "string",
                    "description": "Optional absolute path to a monochrome/high-contrast image or animated `.gif` to display.",
                },
                "preset": {
                    "type": "string",
                    "enum": BUILTIN_PIXEL_PRESETS,
                    "description": "Built-in monochrome pattern/animation if imagePath is omitted (default: 'bad_apple').",
                },
                "cols": {"type": "integer", "description": "Horizontal pixel resolution (default: 24, max: 48)."},
                "rows": {"type": "integer", "description": "Vertical pixel resolution (default: 18, max: 36)."},
                "fps": {"type": "number", "description": "Frame rate of the new isolated comp (default: 12)."},
                "durationSeconds": {"type": "number", "description": "Total duration in seconds (default: 4.0)."},
                "threshold": {"type": "integer", "description": "Luminance threshold 0..255 for black/white quantization (default: 128)."},
                "invert": {"type": "boolean", "description": "Invert black/white pixels (default: false)."},
                "maxFrames": {"type": "integer", "description": "Maximum frames for animated GIF / comp_grid animation (default: 24, max: 60)."},
                "maxBars": {"type": "integer", "description": "Safety cap on total timeline bars in timeline_bars mode (default: 300, max: 450)."},
                "onColor": {"description": "Pixel ON color in comp_grid mode (default: '#FFFFFF')."},
                "offColor": {"description": "Background color of the isolated comp (default: '#0A0A0D')."},
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Geometry & Polygon Utilities (Pure Python)
# ---------------------------------------------------------------------------

def _polygon_signed_area(pts: Sequence[Tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    area = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def _point_in_polygon(pt: Tuple[float, float], poly: Sequence[Tuple[float, float]]) -> bool:
    """Ray-casting point-in-polygon test."""
    x, y = pt
    inside = False
    n = len(poly)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _point_seg_dist_sq(p: Tuple[float, float], a: Tuple[float, float], b: Tuple[float, float]) -> float:
    vx, vy = b[0] - a[0], b[1] - a[1]
    wx, wy = p[0] - a[0], p[1] - a[1]
    c1 = vx * wx + vy * wy
    if c1 <= 0.0:
        return (p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2
    c2 = vx * vx + vy * vy
    if c2 <= c1:
        return (p[0] - b[0]) ** 2 + (p[1] - b[1]) ** 2
    t = c1 / c2
    px, py = a[0] + t * vx, a[1] + t * vy
    return (p[0] - px) ** 2 + (p[1] - py) ** 2


def _rdp_open(pts: List[Tuple[float, float]], tol_sq: float) -> List[Tuple[float, float]]:
    if len(pts) <= 2:
        return pts
    stack = [(0, len(pts) - 1)]
    keep = [False] * len(pts)
    keep[0] = True
    keep[-1] = True
    while stack:
        lo, hi = stack.pop()
        if hi <= lo + 1:
            continue
        max_d = -1.0
        idx = -1
        a, b = pts[lo], pts[hi]
        for i in range(lo + 1, hi):
            d = _point_seg_dist_sq(pts[i], a, b)
            if d > max_d:
                max_d = d
                idx = i
        if max_d > tol_sq and idx != -1:
            keep[idx] = True
            stack.append((lo, idx))
            stack.append((idx, hi))
    return [pts[i] for i, k in enumerate(keep) if k]


def simplify_closed_ring(pts: List[Tuple[float, float]], tolerance: float) -> List[Tuple[float, float]]:
    """Simplify a closed polygon ring with Ramer-Douglas-Peucker while preserving closure."""
    if len(pts) <= 4 or tolerance <= 0.0:
        return pts
    # Split at the two points farthest apart to avoid artificial seam kink
    p0 = pts[0]
    far_idx = max(range(1, len(pts)), key=lambda i: (pts[i][0] - p0[0]) ** 2 + (pts[i][1] - p0[1]) ** 2)
    tol_sq = tolerance * tolerance
    first_half = _rdp_open(pts[: far_idx + 1], tol_sq)
    second_half = _rdp_open(pts[far_idx:] + [pts[0]], tol_sq)
    merged = first_half[:-1] + second_half[:-1]
    return merged if len(merged) >= 3 else pts[:3]


def fit_smooth_tangents(
    pts: List[Tuple[float, float]],
    closed: bool = True,
    smoothness: float = 0.35,
    corner_deg: float = 65.0,
) -> Tuple[List[List[float]], List[List[float]], List[List[float]]]:
    """Compute AE-relative inTangents & outTangents using corner-preserving Catmull-Rom fitting."""
    n = len(pts)
    verts = [[round(p[0], 3), round(p[1], 3)] for p in pts]
    in_t: List[List[float]] = [[0.0, 0.0] for _ in range(n)]
    out_t: List[List[float]] = [[0.0, 0.0] for _ in range(n)]
    s = max(0.0, min(1.0, float(smoothness)))
    if n < 3 or s <= 0.0:
        return verts, in_t, out_t

    cos_thresh = math.cos(math.radians(180.0 - corner_deg))
    scale = s / 3.0  # Catmull-Rom 1/6 chord factor scaled cleanly

    for i in range(n):
        if not closed and (i == 0 or i == n - 1):
            continue
        prev_p = pts[(i - 1) % n]
        curr_p = pts[i]
        next_p = pts[(i + 1) % n]

        v1x, v1y = curr_p[0] - prev_p[0], curr_p[1] - prev_p[1]
        v2x, v2y = next_p[0] - curr_p[0], next_p[1] - curr_p[1]
        l1 = math.hypot(v1x, v1y)
        l2 = math.hypot(v2x, v2y)
        if l1 < 1e-6 or l2 < 1e-6:
            continue

        # Preserve sharp corners when bend angle exceeds corner_deg
        dot = (v1x * v2x + v1y * v2y) / (l1 * l2)
        if dot < -cos_thresh:
            continue

        tx, ty = next_p[0] - prev_p[0], next_p[1] - prev_p[1]
        tl = math.hypot(tx, ty)
        if tl < 1e-6:
            continue
        ux, uy = tx / tl, ty / tl
        in_len = min(l1 * scale, tl * 0.25)
        out_len = min(l2 * scale, tl * 0.25)
        in_t[i] = [round(-ux * in_len, 3), round(-uy * in_len, 3)]
        out_t[i] = [round(ux * out_len, 3), round(uy * out_len, 3)]

    return verts, in_t, out_t


def _classify_and_sort_shapes(shapes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Assign isHole via polygon nesting depth and sort outer ADD shapes before inner SUBTRACT holes."""
    if not shapes:
        return shapes
    polys = [[(float(v[0]), float(v[1])) for v in s["vertices"]] for s in shapes]
    areas = [abs(_polygon_signed_area(p)) for p in polys]

    for i, shp in enumerate(shapes):
        if not shp.get("closed", True) or len(polys[i]) < 3:
            shp["isHole"] = False
            shp["nestingDepth"] = 0
            continue
        probe = polys[i][0]
        depth = 0
        for j in range(len(shapes)):
            if i == j or not shapes[j].get("closed", True):
                continue
            if areas[j] > areas[i] + 1e-3 and _point_in_polygon(probe, polys[j]):
                depth += 1
        shp["nestingDepth"] = depth
        shp["isHole"] = (depth % 2) == 1

    # Outer ADD contours first (largest first), then inner SUBTRACT holes (by nestingDepth)
    indexed = list(enumerate(shapes))
    indexed.sort(key=lambda pair: (pair[1].get("isHole", False), pair[1].get("nestingDepth", 0), -areas[pair[0]]))
    return [pair[1] for pair in indexed]


def _transform_shapes(
    shapes: List[Dict[str, Any]],
    target_rect: Optional[Sequence[float]] = None,
    target_size: Optional[Sequence[float]] = None,
    center_at_origin: bool = False,
) -> List[Dict[str, Any]]:
    """Fit/scale/translate AE shapes (vertices + relative tangents) cleanly into target bounds."""
    if not shapes:
        return shapes

    xs: List[float] = []
    ys: List[float] = []
    for s in shapes:
        for v in s["vertices"]:
            xs.append(float(v[0]))
            ys.append(float(v[1]))
    if not xs:
        return shapes

    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    bw = max(1e-6, max_x - min_x)
    bh = max(1e-6, max_y - min_y)

    scale = 1.0
    tx, ty = 0.0, 0.0

    if target_rect is not None and len(target_rect) == 4:
        rx, ry, rw, rh = [float(v) for v in target_rect]
        scale = min(rw / bw, rh / bh)
        cx_dst = rx + rw / 2.0
        cy_dst = ry + rh / 2.0
        tx = cx_dst - ((min_x + max_x) / 2.0) * scale
        ty = cy_dst - ((min_y + max_y) / 2.0) * scale
    elif target_size is not None and len(target_size) >= 2:
        tw, th = float(target_size[0]), float(target_size[1])
        scale = min(tw / bw, th / bh)
        tx = -((min_x + max_x) / 2.0) * scale
        ty = -((min_y + max_y) / 2.0) * scale
    elif center_at_origin:
        tx = -(min_x + max_x) / 2.0
        ty = -(min_y + max_y) / 2.0
    else:
        return shapes

    out: List[Dict[str, Any]] = []
    for s in shapes:
        nv = [[round(v[0] * scale + tx, 3), round(v[1] * scale + ty, 3)] for v in s["vertices"]]
        ni = [[round(t[0] * scale, 3), round(t[1] * scale, 3)] for t in s["inTangents"]]
        no = [[round(t[0] * scale, 3), round(t[1] * scale, 3)] for t in s["outTangents"]]
        out.append({
            "vertices": nv,
            "inTangents": ni,
            "outTangents": no,
            "closed": bool(s.get("closed", True)),
            "isHole": bool(s.get("isHole", False)),
            "nestingDepth": int(s.get("nestingDepth", 0)),
        })
    return out


# ---------------------------------------------------------------------------
# Shared SVG Path `d` -> AE Cubic Bezier Parser (W3C SVG 1.1 / 2.0 compliant)
# ---------------------------------------------------------------------------

_SVG_CMD_RE = re.compile(r"[MmZzLlHhVvCcSsQqTtAa]")
_SVG_NUM_RE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _arc_to_cubics(
    x1: float, y1: float,
    rx: float, ry: float,
    phi_deg: float,
    large_arc: int, sweep: int,
    x2: float, y2: float,
) -> List[Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float]]]:
    """Convert an SVG elliptical arc into 1..4 cubic Bezier segments (cp1, cp2, end)."""
    if abs(x1 - x2) < 1e-9 and abs(y1 - y2) < 1e-9:
        return []
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-9 or ry < 1e-9:
        return [((x1, y1), (x2, y2), (x2, y2))]

    phi = math.radians(phi_deg % 360.0)
    cos_p, sin_p = math.cos(phi), math.sin(phi)

    dx2 = (x1 - x2) / 2.0
    dy2 = (y1 - y2) / 2.0
    x1p = cos_p * dx2 + sin_p * dy2
    y1p = -sin_p * dx2 + cos_p * dy2

    # Ensure radii are large enough (W3C F.6.6)
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        s_lam = math.sqrt(lam)
        rx *= s_lam
        ry *= s_lam

    rx2, ry2 = rx * rx, ry * ry
    x1p2, y1p2 = x1p * x1p, y1p * y1p
    num = max(0.0, rx2 * ry2 - rx2 * y1p2 - ry2 * x1p2)
    den = rx2 * y1p2 + ry2 * x1p2
    factor = math.sqrt(num / den) if den > 1e-12 else 0.0
    if large_arc == sweep:
        factor = -factor

    cxp = factor * (rx * y1p / ry)
    cyp = factor * (-ry * x1p / rx)

    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2.0
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2.0

    def _vec_angle(ux: float, uy: float, vx: float, vy: float) -> float:
        dot = max(-1.0, min(1.0, (ux * vx + uy * vy) / (math.hypot(ux, uy) * math.hypot(vx, vy) or 1e-12)))
        ang = math.acos(dot)
        if ux * vy - uy * vx < 0:
            ang = -ang
        return ang

    ux, uy = (x1p - cxp) / rx, (y1p - cyp) / ry
    vx, vy = (-x1p - cxp) / rx, (-y1p - cyp) / ry
    theta1 = _vec_angle(1.0, 0.0, ux, uy)
    dtheta = _vec_angle(ux, uy, vx, vy)
    if sweep == 0 and dtheta > 0:
        dtheta -= 2.0 * math.pi
    elif sweep == 1 and dtheta < 0:
        dtheta += 2.0 * math.pi

    segs = max(1, int(math.ceil(abs(dtheta) / (math.pi / 2.0))))
    delta = dtheta / segs
    alpha = (4.0 / 3.0) * math.tan(delta / 4.0)

    def _map(px: float, py: float) -> Tuple[float, float]:
        return (cos_p * rx * px - sin_p * ry * py + cx, sin_p * rx * px + cos_p * ry * py + cy)

    cubics = []
    for k in range(segs):
        t1 = theta1 + k * delta
        t2 = t1 + delta
        c1, s1 = math.cos(t1), math.sin(t1)
        c2, s2 = math.cos(t2), math.sin(t2)
        cp1 = _map(c1 - alpha * s1, s1 + alpha * c1)
        cp2 = _map(c2 + alpha * s2, s2 - alpha * c2)
        end = _map(c2, s2)
        cubics.append((cp1, cp2, end))
    return cubics


def _read_svg_number(d: str, pos: int) -> Tuple[float, int]:
    n = len(d)
    while pos < n and (d[pos].isspace() or d[pos] == ","):
        pos += 1
    m = _SVG_NUM_RE.match(d, pos)
    if not m:
        raise ValueError(f"Expected number in SVG path at index {pos}: {d[pos:pos+16]!r}")
    return float(m.group(0)), m.end()


def _read_svg_flag(d: str, pos: int) -> Tuple[int, int]:
    """Read a single '0' or '1' SVG arc flag (supports compact syntax like 'a5,5 0 0110,0')."""
    n = len(d)
    while pos < n and (d[pos].isspace() or d[pos] == ","):
        pos += 1
    if pos < n and d[pos] in ("0", "1"):
        return int(d[pos]), pos + 1
    raise ValueError(f"Expected arc flag (0 or 1) in SVG path at index {pos}: {d[pos:pos+16]!r}")


def svg_path_to_ae_shapes(
    svg_d: str,
    target_rect: Optional[Sequence[float]] = None,
    target_size: Optional[Sequence[float]] = None,
    center_at_origin: bool = False,
) -> List[Dict[str, Any]]:
    """Parse an SVG path `d` string into After Effects Shape dicts (vertices, inTangents, outTangents, closed, isHole)."""
    if not svg_d or not isinstance(svg_d, str):
        raise ValueError("svgPath must be a non-empty SVG path string.")

    d = svg_d.strip()
    n = len(d)
    pos = 0

    raw_subpaths: List[Dict[str, Any]] = []
    cur_verts: List[List[float]] = []
    cur_in: List[List[float]] = []
    cur_out: List[List[float]] = []

    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    last_cmd = ""
    last_cubic_cp: Optional[Tuple[float, float]] = None
    last_quad_cp: Optional[Tuple[float, float]] = None

    def _flush(closed: bool) -> None:
        nonlocal cur_verts, cur_in, cur_out
        if len(cur_verts) >= 2:
            # If closing back onto the first vertex, merge closing inTangent onto vertex 0
            if closed and len(cur_verts) >= 3:
                dx0 = cur_verts[-1][0] - cur_verts[0][0]
                dy0 = cur_verts[-1][1] - cur_verts[0][1]
                if math.hypot(dx0, dy0) < 1e-4:
                    cur_in[0] = cur_in[-1]
                    cur_verts.pop()
                    cur_in.pop()
                    cur_out.pop()
            raw_subpaths.append({
                "vertices": [[round(v[0], 3), round(v[1], 3)] for v in cur_verts],
                "inTangents": [[round(t[0], 3), round(t[1], 3)] for t in cur_in],
                "outTangents": [[round(t[0], 3), round(t[1], 3)] for t in cur_out],
                "closed": closed,
            })
        cur_verts, cur_in, cur_out = [], [], []

    def _add_cubic(cp1: Tuple[float, float], cp2: Tuple[float, float], end: Tuple[float, float]) -> None:
        nonlocal cx, cy
        if not cur_verts:
            cur_verts.append([cx, cy])
            cur_in.append([0.0, 0.0])
            cur_out.append([0.0, 0.0])
        cur_out[-1] = [cp1[0] - cx, cp1[1] - cy]
        cur_verts.append([end[0], end[1]])
        cur_in.append([cp2[0] - end[0], cp2[1] - end[1]])
        cur_out.append([0.0, 0.0])
        cx, cy = end[0], end[1]

    def _add_line(ex: float, ey: float) -> None:
        nonlocal cx, cy
        if not cur_verts:
            cur_verts.append([cx, cy])
            cur_in.append([0.0, 0.0])
            cur_out.append([0.0, 0.0])
        if math.hypot(ex - cx, ey - cy) < 1e-6:
            return
        cur_verts.append([ex, ey])
        cur_in.append([0.0, 0.0])
        cur_out.append([0.0, 0.0])
        cx, cy = ex, ey

    cmd = ""
    while pos < n:
        while pos < n and (d[pos].isspace() or d[pos] == ","):
            pos += 1
        if pos >= n:
            break

        if _SVG_CMD_RE.match(d[pos]):
            cmd = d[pos]
            pos += 1
        elif not cmd:
            raise ValueError(f"SVG path must start with a command (e.g. 'M'), got {d[pos]!r}")
        else:
            # Implicit repeated command (M -> L, m -> l per SVG spec)
            if cmd == "M":
                cmd = "L"
            elif cmd == "m":
                cmd = "l"

        if cmd in ("Z", "z"):
            _flush(closed=True)
            cx, cy = sx, sy
            last_cubic_cp = None
            last_quad_cp = None
            last_cmd = cmd
            cmd = ""
            continue

        if cmd in ("M", "m"):
            _flush(closed=False)
            x, pos = _read_svg_number(d, pos)
            y, pos = _read_svg_number(d, pos)
            if cmd == "m":
                x += cx
                y += cy
            cx, cy = x, y
            sx, sy = x, y
            cur_verts = [[cx, cy]]
            cur_in = [[0.0, 0.0]]
            cur_out = [[0.0, 0.0]]
            last_cubic_cp = None
            last_quad_cp = None
            last_cmd = cmd
            continue

        if cmd in ("L", "l"):
            x, pos = _read_svg_number(d, pos)
            y, pos = _read_svg_number(d, pos)
            if cmd == "l":
                x += cx
                y += cy
            _add_line(x, y)
            last_cubic_cp = None
            last_quad_cp = None
            last_cmd = cmd
            continue

        if cmd in ("H", "h"):
            x, pos = _read_svg_number(d, pos)
            if cmd == "h":
                x += cx
            _add_line(x, cy)
            last_cubic_cp = None
            last_quad_cp = None
            last_cmd = cmd
            continue

        if cmd in ("V", "v"):
            y, pos = _read_svg_number(d, pos)
            if cmd == "v":
                y += cy
            _add_line(cx, y)
            last_cubic_cp = None
            last_quad_cp = None
            last_cmd = cmd
            continue

        if cmd in ("C", "c"):
            x1, pos = _read_svg_number(d, pos)
            y1, pos = _read_svg_number(d, pos)
            x2, pos = _read_svg_number(d, pos)
            y2, pos = _read_svg_number(d, pos)
            x, pos = _read_svg_number(d, pos)
            y, pos = _read_svg_number(d, pos)
            if cmd == "c":
                x1 += cx; y1 += cy
                x2 += cx; y2 += cy
                x += cx; y += cy
            _add_cubic((x1, y1), (x2, y2), (x, y))
            last_cubic_cp = (x2, y2)
            last_quad_cp = None
            last_cmd = cmd
            continue

        if cmd in ("S", "s"):
            x2, pos = _read_svg_number(d, pos)
            y2, pos = _read_svg_number(d, pos)
            x, pos = _read_svg_number(d, pos)
            y, pos = _read_svg_number(d, pos)
            if cmd == "s":
                x2 += cx; y2 += cy
                x += cx; y += cy
            if last_cmd in ("C", "c", "S", "s") and last_cubic_cp is not None:
                x1 = 2.0 * cx - last_cubic_cp[0]
                y1 = 2.0 * cy - last_cubic_cp[1]
            else:
                x1, y1 = cx, cy
            _add_cubic((x1, y1), (x2, y2), (x, y))
            last_cubic_cp = (x2, y2)
            last_quad_cp = None
            last_cmd = cmd
            continue

        if cmd in ("Q", "q"):
            qx, pos = _read_svg_number(d, pos)
            qy, pos = _read_svg_number(d, pos)
            x, pos = _read_svg_number(d, pos)
            y, pos = _read_svg_number(d, pos)
            if cmd == "q":
                qx += cx; qy += cy
                x += cx; y += cy
            cp1 = (cx + (2.0 / 3.0) * (qx - cx), cy + (2.0 / 3.0) * (qy - cy))
            cp2 = (x + (2.0 / 3.0) * (qx - x), y + (2.0 / 3.0) * (qy - y))
            _add_cubic(cp1, cp2, (x, y))
            last_quad_cp = (qx, qy)
            last_cubic_cp = None
            last_cmd = cmd
            continue

        if cmd in ("T", "t"):
            x, pos = _read_svg_number(d, pos)
            y, pos = _read_svg_number(d, pos)
            if cmd == "t":
                x += cx; y += cy
            if last_cmd in ("Q", "q", "T", "t") and last_quad_cp is not None:
                qx = 2.0 * cx - last_quad_cp[0]
                qy = 2.0 * cy - last_quad_cp[1]
            else:
                qx, qy = cx, cy
            cp1 = (cx + (2.0 / 3.0) * (qx - cx), cy + (2.0 / 3.0) * (qy - cy))
            cp2 = (x + (2.0 / 3.0) * (qx - x), y + (2.0 / 3.0) * (qy - y))
            _add_cubic(cp1, cp2, (x, y))
            last_quad_cp = (qx, qy)
            last_cubic_cp = None
            last_cmd = cmd
            continue

        if cmd in ("A", "a"):
            rx, pos = _read_svg_number(d, pos)
            ry, pos = _read_svg_number(d, pos)
            rot, pos = _read_svg_number(d, pos)
            laf, pos = _read_svg_flag(d, pos)
            sf, pos = _read_svg_flag(d, pos)
            x, pos = _read_svg_number(d, pos)
            y, pos = _read_svg_number(d, pos)
            if cmd == "a":
                x += cx; y += cy
            for cp1, cp2, end in _arc_to_cubics(cx, cy, rx, ry, rot, laf, sf, x, y):
                _add_cubic(cp1, cp2, end)
            last_cubic_cp = None
            last_quad_cp = None
            last_cmd = cmd
            continue

    _flush(closed=False)
    if not raw_subpaths:
        raise ValueError("No valid subpaths could be parsed from SVG path.")

    classified = _classify_and_sort_shapes(raw_subpaths)
    return _transform_shapes(classified, target_rect=target_rect, target_size=target_size, center_at_origin=center_at_origin)


def extract_svg_paths_from_file(svg_file_path: str) -> str:
    """Safely read an `.svg` file and combine all `<path d="...">` strings."""
    p = Path(svg_file_path)
    if p.suffix.lower() not in ALLOWED_SVG_EXTS:
        raise ValueError("svgFilePath must point to an .svg file.")
    if not p.is_file():
        raise FileNotFoundError(f"SVG file not found: {svg_file_path}")
    if p.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("SVG file exceeds 5 MB safety cap.")
    text = p.read_text(encoding="utf-8", errors="ignore")
    matches = re.findall(r'<path\b[^>]*\bd\s*=\s*["\']([^"\']+)["\']', text, flags=re.IGNORECASE | re.DOTALL)
    if not matches:
        raise ValueError("No <path d='...'> elements found inside the SVG file.")
    return " ".join(matches)


# ---------------------------------------------------------------------------
# Image-to-Mask / Vector Contour Tracer (Marching Squares + RDP + Bezier Fit)
# ---------------------------------------------------------------------------

def _marching_squares_rings(grid: List[List[int]]) -> List[List[Tuple[float, float]]]:
    """Extract closed contour rings from a 2D binary grid (1=foreground, 0=background)."""
    h = len(grid)
    w = len(grid[0]) if h else 0
    if w < 2 or h < 2:
        return []

    # Build directed half-edges on pixel-boundary midpoints (quantized to half-integers for exact dict keys)
    # Edges are oriented counter-clockwise around foreground pixels (interior on left).
    adj: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}

    def _add_edge(a: Tuple[int, int], b: Tuple[int, int]) -> None:
        adj.setdefault(a, []).append(b)

    # Cell (x, y) has corners: TL=(x,y), TR=(x+1,y), BR=(x+1,y+1), BL=(x,y+1)
    # Using doubled coords so midpoints are exact integers:
    # Top=(2x+1, 2y), Right=(2x+2, 2y+1), Bottom=(2x+1, 2y+2), Left=(2x, 2y+1)
    for y in range(h - 1):
        row0 = grid[y]
        row1 = grid[y + 1]
        for x in range(w - 1):
            tl = row0[x]
            tr = row0[x + 1]
            br = row1[x + 1]
            bl = row1[x]
            code = (tl << 3) | (tr << 2) | (br << 1) | bl
            if code == 0 or code == 15:
                continue

            top = (2 * x + 1, 2 * y)
            right = (2 * x + 2, 2 * y + 1)
            bottom = (2 * x + 1, 2 * y + 2)
            left = (2 * x, 2 * y + 1)

            if code == 1:
                _add_edge(left, bottom)
            elif code == 2:
                _add_edge(bottom, right)
            elif code == 3:
                _add_edge(left, right)
            elif code == 4:
                _add_edge(right, top)
            elif code == 5:
                # Saddle: connect into 2 non-crossing loops
                _add_edge(left, top)
                _add_edge(right, bottom)
            elif code == 6:
                _add_edge(bottom, top)
            elif code == 7:
                _add_edge(left, top)
            elif code == 8:
                _add_edge(top, left)
            elif code == 9:
                _add_edge(top, bottom)
            elif code == 10:
                _add_edge(top, right)
                _add_edge(bottom, left)
            elif code == 11:
                _add_edge(top, right)
            elif code == 12:
                _add_edge(right, left)
            elif code == 13:
                _add_edge(right, bottom)
            elif code == 14:
                _add_edge(bottom, left)

    rings: List[List[Tuple[float, float]]] = []
    while adj:
        start = next(iter(adj))
        ring_i: List[Tuple[int, int]] = [start]
        curr = start
        while True:
            nbrs = adj.get(curr)
            if not nbrs:
                break
            nxt = nbrs.pop()
            if not nbrs:
                del adj[curr]
            if nxt == start:
                break
            ring_i.append(nxt)
            curr = nxt
            if len(ring_i) > 20000:
                break
        if len(ring_i) >= 4:
            # Convert doubled coords back to pixel coords (subtract 1-pixel border padding)
            rings.append([(pt[0] * 0.5 - 1.0, pt[1] * 0.5 - 1.0) for pt in ring_i])
    return rings


def _image_pixels(im: Any) -> List[Any]:
    """Read flattened pixels cleanly on Pillow 12-14+ without DeprecationWarning."""
    fn = getattr(im, "get_flattened_data", None)
    return list(fn() if callable(fn) else im.getdata())


def trace_image_to_ae_shapes(
    image_path: str,
    trace_mode: str = "auto",
    threshold: int = 128,
    invert: bool = False,
    simplify_tolerance: float = 2.0,
    smoothness: float = 0.35,
    max_paths: int = 40,
    target_rect: Optional[Sequence[float]] = None,
    target_size: Optional[Sequence[float]] = None,
    center_at_origin: bool = False,
) -> Dict[str, Any]:
    """Trace an image silhouette into simplified, smooth cubic-Bezier AE shapes (ADD outer + SUBTRACT holes)."""
    if not HAS_PILLOW:
        raise RuntimeError("Pillow (PIL) is required for image contour tracing.")
    p = Path(image_path)
    if p.suffix.lower() not in ALLOWED_IMAGE_EXTS:
        raise ValueError(f"Unsupported image extension '{p.suffix}'. Allowed: {sorted(ALLOWED_IMAGE_EXTS)}")
    if not p.is_file():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    with Image.open(p) as im:
        orig_w, orig_h = im.size
        # Downscale huge images for fast, clean tracing while preserving aspect ratio
        max_dim = 512
        scale_back = 1.0
        if max(orig_w, orig_h) > max_dim:
            scale_back = max(orig_w, orig_h) / float(max_dim)
            new_w = max(4, int(round(orig_w / scale_back)))
            new_h = max(4, int(round(orig_h / scale_back)))
            im_work = im.convert("RGBA").resize((new_w, new_h), Image.Resampling.BILINEAR)
        else:
            im_work = im.convert("RGBA")

        w, h = im_work.size
        px = _image_pixels(im_work)

    mode = str(trace_mode or "auto").lower()
    if mode == "auto":
        has_transparency = any(c[3] < 245 for c in px)
        mode = "alpha" if has_transparency else "dark"

    thr = max(1, min(254, int(threshold)))
    # Pad by 1px border of zeros so edge-touching silhouettes close cleanly
    grid: List[List[int]] = [[0] * (w + 2)]
    for y in range(h):
        row = [0] * (w + 2)
        base = y * w
        for x in range(w):
            r, g, b, a = px[base + x]
            if mode == "alpha":
                on = a >= thr
            else:
                lum = int(0.299 * r + 0.587 * g + 0.114 * b)
                on = (lum < thr) if mode == "dark" else (lum >= thr)
            if invert:
                on = not on
            row[x + 1] = 1 if on else 0
        grid.append(row)
    grid.append([0] * (w + 2))

    raw_rings = _marching_squares_rings(grid)
    tol_work = max(0.25, float(simplify_tolerance) / scale_back)
    min_area = max(9.0, 16.0 / (scale_back * scale_back))

    shapes: List[Dict[str, Any]] = []
    for ring in raw_rings:
        if abs(_polygon_signed_area(ring)) < min_area:
            continue
        simp = simplify_closed_ring(ring, tol_work)
        if len(simp) < 3:
            continue
        # Rescale back to original image pixel coordinates
        scaled = [(pt[0] * scale_back, pt[1] * scale_back) for pt in simp]
        verts, in_t, out_t = fit_smooth_tangents(scaled, closed=True, smoothness=smoothness)
        shapes.append({
            "vertices": verts,
            "inTangents": in_t,
            "outTangents": out_t,
            "closed": True,
        })

    if not shapes:
        raise ValueError("No contours found in image. Try adjusting 'threshold', 'traceMode', or 'invert'.")

    classified = _classify_and_sort_shapes(shapes)
    cap = max(1, min(120, int(max_paths)))
    if len(classified) > cap:
        classified = classified[:cap]

    final_shapes = _transform_shapes(
        classified,
        target_rect=target_rect,
        target_size=target_size,
        center_at_origin=center_at_origin,
    )
    return {
        "sourceSize": [orig_w, orig_h],
        "traceModeUsed": mode,
        "contourCount": len(final_shapes),
        "totalVertices": sum(len(s["vertices"]) for s in final_shapes),
        "shapes": final_shapes,
    }


def resolve_paths_input(
    args: Dict[str, Any],
    default_center_at_origin: bool = False,
) -> Dict[str, Any]:
    """Shared entry point for ae_trace_to_paths, ae_set_layer_mask, and ae_add_custom_shape_path."""
    svg_path = args.get("svgPath")
    svg_file = args.get("svgFilePath")
    image_path = args.get("imagePath")

    target_rect = args.get("targetRect")
    target_size = args.get("targetSize")

    if svg_file and not svg_path:
        svg_path = extract_svg_paths_from_file(str(svg_file))

    if svg_path:
        shapes = svg_path_to_ae_shapes(
            str(svg_path),
            target_rect=target_rect,
            target_size=target_size,
            center_at_origin=default_center_at_origin if (target_rect is None and target_size is None) else False,
        )
        return {
            "sourceType": "svg",
            "contourCount": len(shapes),
            "totalVertices": sum(len(s["vertices"]) for s in shapes),
            "shapes": shapes,
        }

    if image_path:
        traced = trace_image_to_ae_shapes(
            str(image_path),
            trace_mode=str(args.get("traceMode", "auto")),
            threshold=int(args.get("threshold", 128)),
            invert=bool(args.get("invert", False)),
            simplify_tolerance=float(args.get("simplifyTolerance", 2.0)),
            smoothness=float(args.get("smoothness", 0.35)),
            max_paths=int(args.get("maxPaths", 40)),
            target_rect=target_rect,
            target_size=target_size,
            center_at_origin=default_center_at_origin if (target_rect is None and target_size is None) else False,
        )
        traced["sourceType"] = "image"
        return traced

    raise ValueError("Provide one of 'svgPath', 'svgFilePath', or 'imagePath'.")


# ---------------------------------------------------------------------------
# Roadmap #7 — Monochrome Pixel Frame Generator ("Bad Apple!!" / Images / GIFs)
# ---------------------------------------------------------------------------

def _generate_builtin_pixel_frames(preset: str, cols: int, rows: int, num_frames: int) -> List[List[List[int]]]:
    """Generate clean procedural monochrome pixel-art animation frames."""
    p = str(preset or "bad_apple").lower()
    frames: List[List[List[int]]] = []
    for f in range(max(1, num_frames)):
        phase = (2.0 * math.pi * f) / max(1, num_frames)
        grid: List[List[int]] = []
        for y in range(rows):
            ny = (y + 0.5) / rows * 2.0 - 1.0  # -1..1
            row: List[int] = []
            for x in range(cols):
                nx = (x + 0.5) / cols * 2.0 - 1.0  # -1..1
                on = False
                if p == "bad_apple":
                    # Iconic animated apple silhouette with swaying stem + bite + shadow wave
                    sway = 0.14 * math.sin(phase)
                    ax = (nx - sway) * 1.15
                    ay = (ny - 0.10) * 1.15
                    # Two overlapping lobes for apple body
                    in_left = ((ax + 0.24) ** 2) / 0.32 + (ay ** 2) / 0.42 <= 1.0
                    in_right = ((ax - 0.24) ** 2) / 0.32 + (ay ** 2) / 0.42 <= 1.0
                    # Small bite out of right edge
                    in_bite = ((ax - 0.68) ** 2 + (ay + 0.06) ** 2) <= 0.11
                    # Stem + leaf at top
                    in_stem = abs(ax - 0.04 * math.cos(phase)) < 0.08 and -0.92 <= ay <= -0.48
                    in_leaf = ((ax - 0.24) ** 2) / 0.08 + ((ay + 0.72) ** 2) / 0.03 <= 1.0
                    on = ((in_left or in_right) and not in_bite) or in_stem or in_leaf
                elif p == "heart":
                    sc = 1.0 + 0.12 * math.sin(phase)
                    hx = (nx * 1.35) / sc
                    hy = (-ny * 1.35 + 0.15) / sc
                    val = (hx * hx + hy * hy - 1.0) ** 3 - hx * hx * (hy ** 3)
                    on = val <= 0.0
                elif p == "star":
                    ang = math.atan2(ny, nx) + phase * 0.5
                    rad = math.hypot(nx, ny)
                    r_star = 0.52 + 0.32 * math.cos(5.0 * ang)
                    on = rad <= r_star
                elif p == "smile":
                    rad = math.hypot(nx, ny)
                    ring = 0.72 <= rad <= 0.90
                    eye_l = math.hypot(nx + 0.30, ny + 0.22) <= 0.14
                    eye_r = math.hypot(nx - 0.30, ny + 0.22) <= (0.06 if math.sin(phase) > 0.75 else 0.14)
                    mouth = (0.36 <= rad <= 0.50) and ny > 0.12
                    on = ring or eye_l or eye_r or mouth
                else:  # "wave"
                    wave_y = 0.55 * math.sin(nx * 3.0 + phase)
                    on = abs(ny - wave_y) <= 0.26
                row.append(1 if on else 0)
            grid.append(row)
        frames.append(grid)
    return frames


def load_pixel_art_frames(
    image_path: Optional[str],
    preset: str,
    cols: int,
    rows: int,
    threshold: int,
    invert: bool,
    max_frames: int,
) -> List[List[List[int]]]:
    """Load monochrome binary grids from an image/GIF or generate a built-in preset."""
    if not image_path:
        return _generate_builtin_pixel_frames(preset, cols, rows, max_frames)

    if not HAS_PILLOW:
        raise RuntimeError("Pillow (PIL) is required to load imagePath for ae_timeline_pixel_art.")
    p = Path(image_path)
    if p.suffix.lower() not in ALLOWED_IMAGE_EXTS:
        raise ValueError(f"Unsupported image extension '{p.suffix}'.")
    if not p.is_file():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    thr = max(1, min(254, int(threshold)))
    frames: List[List[List[int]]] = []
    with Image.open(p) as im:
        for idx, frame in enumerate(ImageSequence.Iterator(im)):
            if idx >= max_frames:
                break
            small = frame.convert("L").resize((cols, rows), Image.Resampling.BILINEAR)
            data = _image_pixels(small)
            grid: List[List[int]] = []
            for y in range(rows):
                row = []
                base = y * cols
                for x in range(cols):
                    on = data[base + x] >= thr
                    if invert:
                        on = not on
                    row.append(1 if on else 0)
                grid.append(row)
            frames.append(grid)
    if not frames:
        raise ValueError("Could not read any frames from imagePath.")
    return frames


def compress_grid_to_timeline_bars(
    grid: List[List[int]],
    duration: float,
    max_bars: int,
) -> Tuple[List[Dict[str, Any]], bool]:
    """Convert a binary [rows][cols] grid into horizontal (row, inPoint, outPoint) layer bars."""
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    if rows == 0 or cols == 0:
        return [], False

    col_dur = duration / float(cols)
    bars: List[Dict[str, Any]] = []
    truncated = False
    for r in range(rows):
        c = 0
        while c < cols:
            if grid[r][c] == 1:
                c0 = c
                while c < cols and grid[r][c] == 1:
                    c += 1
                if len(bars) >= max_bars:
                    truncated = True
                    return bars, truncated
                bars.append({
                    "row": r + 1,
                    "inPoint": round(c0 * col_dur, 4),
                    "outPoint": round(c * col_dur, 4),
                })
            else:
                c += 1
    return bars, truncated


# ---------------------------------------------------------------------------
# ExtendScript Templates (ES3-safe raw strings)
# ---------------------------------------------------------------------------

JSX_APPLY_TRACED_PATHS = r"""
var args = __ARGS__;
var shapes = __SHAPES__;
var comp = __agyFindComp(args.compName);
var outType = String(args.outputType || "shape").toLowerCase();

if (outType === "mask") {
    var lyr = __agyFindLayer(comp, args.layer);
    if (lyr.locked) throw new Error("Layer '" + lyr.name + "' is locked.");
    var maskParade = lyr.property("ADBE Mask Parade");
    if (!maskParade) throw new Error("Layer '" + lyr.name + "' does not support masks.");

    if (args.clearExistingMasks) {
        for (var m = maskParade.numProperties; m >= 1; m--) {
            maskParade.property(m).remove();
        }
    }

    var createdMasks = [];
    for (var i = 0; i < shapes.length; i++) {
        var sd = shapes[i];
        var mask = maskParade.addProperty("ADBE Mask Atom");
        mask.name = (sd.isHole ? "Traced Hole " : "Traced Contour ") + (i + 1);
        var shp = new Shape();
        shp.vertices = sd.vertices;
        shp.inTangents = sd.inTangents;
        shp.outTangents = sd.outTangents;
        shp.closed = Boolean(sd.closed);
        mask.property("ADBE Mask Shape").setValue(shp);
        mask.maskMode = sd.isHole ? MaskMode.SUBTRACT : MaskMode.ADD;
        if (args.feather !== undefined && args.feather !== null) {
            var f = Number(args.feather);
            mask.property("ADBE Mask Feather").setValue([f, f]);
        }
        if (args.expansion !== undefined && args.expansion !== null) {
            mask.property("ADBE Mask Offset").setValue(Number(args.expansion));
        }
        createdMasks.push({ name: mask.name, mode: sd.isHole ? "SUBTRACT" : "ADD", vertices: sd.vertices.length });
    }
    return {
        outputType: "mask",
        layer: lyr.name,
        maskCount: createdMasks.length,
        masks: createdMasks
    };
}

// outputType === "shape"
var sLyr = comp.layers.addShape();
sLyr.name = String(args.name || "Traced Vector");
var rootV = sLyr.property("ADBE Root Vectors Group");
var outerGrp = rootV.addProperty("ADBE Vector Group");
outerGrp.name = "Traced Paths";
var contents = outerGrp.property("ADBE Vectors Group");

var hasHoles = false;
for (var j = 0; j < shapes.length; j++) {
    var sObj = shapes[j];
    if (sObj.isHole) hasHoles = true;
    var pItem = contents.addProperty("ADBE Vector Shape - Group");
    pItem.name = (sObj.isHole ? "Hole " : "Contour ") + (j + 1);
    var aeShp = new Shape();
    aeShp.vertices = sObj.vertices;
    aeShp.inTangents = sObj.inTangents;
    aeShp.outTangents = sObj.outTangents;
    aeShp.closed = Boolean(sObj.closed);
    pItem.property("ADBE Vector Shape").setValue(aeShp);
}

if (hasHoles && shapes.length > 1) {
    // Exclude Intersections creates clean vector holes automatically in Shape Layers
    var mp = contents.addProperty("ADBE Vector Filter - Merge");
    mp.property("ADBE Vector Merge Type").setValue(5);
}

var hasStroke = Boolean(args.strokeColor || (args.strokeWidth && Number(args.strokeWidth) > 0));
if (hasStroke) {
    var st = contents.addProperty("ADBE Vector Graphic - Stroke");
    st.property("ADBE Vector Stroke Color").setValue(__agyNormalizeColor(args.strokeColor, [1, 1, 1]));
    st.property("ADBE Vector Stroke Width").setValue(args.strokeWidth !== undefined ? Number(args.strokeWidth) : 4);
    st.property("ADBE Vector Stroke Line Join").setValue(2);
    st.property("ADBE Vector Stroke Line Cap").setValue(2);
}

if (args.fillColor !== null) {
    var fl = contents.addProperty("ADBE Vector Graphic - Fill");
    fl.property("ADBE Vector Fill Color").setValue(__agyNormalizeColor(args.fillColor, [0.95, 0.95, 0.98]));
    try { fl.property("ADBE Vector Fill Rule").setValue(2); } catch (_) {}
}

if (args.addTrimPaths) {
    contents.addProperty("ADBE Vector Filter - Trim");
}

var pos = args.position || [comp.width / 2.0, comp.height / 2.0];
sLyr.property("ADBE Transform Group").property("ADBE Position").setValue(pos);

return {
    outputType: "shape",
    layer: sLyr.name,
    index: sLyr.index,
    pathCount: shapes.length,
    hasHoles: hasHoles
};
"""


JSX_TIMELINE_PIXEL_ART = r"""
var cfg = __CFG__;
// SAFETY: Always create a brand-new isolated comp and NEVER touch the user's existing/active comp!
function uniqueCompName(baseName) {
    var existing = {};
    for (var i = 1; i <= app.project.numItems; i++) {
        existing[app.project.item(i).name] = true;
    }
    if (!existing[baseName]) return baseName;
    var n = 2;
    while (existing[baseName + " " + n]) n++;
    return baseName + " " + n;
}

var isolatedName = uniqueCompName(String(cfg.compName || "Pixel Art Display"));
var newComp = app.project.items.addComp(isolatedName, cfg.compWidth, cfg.compHeight, 1.0, cfg.duration, cfg.fps);
newComp.bgColor = __agyNormalizeColor(cfg.offColor, [0.04, 0.04, 0.05]);

if (cfg.mode === "timeline_bars") {
    var bars = cfg.bars;
    var created = 0;
    // Use empty Shape Layers (creates ZERO footage items in Project > Solids!) stacked top-to-bottom
    for (var b = bars.length - 1; b >= 0; b--) {
        var bar = bars[b];
        var nl = newComp.layers.addShape();
        nl.name = "R" + (bar.row < 10 ? "0" : "") + bar.row + "_bar";
        nl.label = (bar.row % 2 === 0) ? 9 : 14; // High-contrast alternating timeline bar colors
        nl.inPoint = Math.min(cfg.duration - (1.0 / cfg.fps), Math.max(0, bar.inPoint));
        nl.outPoint = Math.min(cfg.duration, Math.max(nl.inPoint + (1.0 / cfg.fps), bar.outPoint));
        created++;
    }
    try { newComp.openInViewer(); } catch (_) {}
    return {
        isolatedCompCreated: newComp.name,
        mode: "timeline_bars",
        grid: [cfg.cols, cfg.rows],
        barsCreated: created,
        truncated: Boolean(cfg.truncated),
        note: "Created in a brand-new isolated composition without touching any existing comp. Zoom the Timeline panel to view the pixel art!"
    };
}

// mode === "comp_grid": crisp animated vector pixel grid inside the isolated comp
var frames = cfg.frames;
var rows = cfg.rows;
var cols = cfg.cols;
var pad = 60;
var cellW = (cfg.compWidth - pad * 2) / cols;
var cellH = (cfg.compHeight - pad * 2) / rows;
var cellSz = Math.min(cellW, cellH);
var gridW = cellSz * cols;
var gridH = cellSz * rows;
var startX = -gridW / 2.0 + cellSz / 2.0;
var startY = -gridH / 2.0 + cellSz / 2.0;
var onCol = __agyNormalizeColor(cfg.onColor, [1, 1, 1]);

var gridLayer = newComp.layers.addShape();
gridLayer.name = "Pixel Grid (" + cols + "x" + rows + ")";
gridLayer.property("ADBE Transform Group").property("ADBE Position").setValue([cfg.compWidth / 2.0, cfg.compHeight / 2.0]);
var rootV = gridLayer.property("ADBE Root Vectors Group");

var frameDur = cfg.duration / Math.max(1, frames.length);
var activePixels = 0;

// Group pixels sharing identical on/off frame bitmasks into shared Shape Groups (5x-20x lighter & faster in AE!)
var patternGroups = {};
var patternOrder = [];
for (var r = 0; r < rows; r++) {
    for (var c = 0; c < cols; c++) {
        var everOn = false;
        var sigParts = [];
        for (var fi = 0; fi < frames.length; fi++) {
            var bit = frames[fi][r][c] === 1 ? "1" : "0";
            if (bit === "1") everOn = true;
            sigParts.push(bit);
        }
        if (!everOn) continue;
        activePixels++;
        var sig = sigParts.join("");
        if (!patternGroups[sig]) {
            patternGroups[sig] = [];
            patternOrder.push(sig);
        }
        patternGroups[sig].push([r, c]);
    }
}

for (var gi = 0; gi < patternOrder.length; gi++) {
    var key = patternOrder[gi];
    var cells = patternGroups[key];
    var grp = rootV.addProperty("ADBE Vector Group");
    grp.name = "Batch_" + (gi + 1) + " (" + cells.length + "px)";
    var gVec = grp.property("ADBE Vectors Group");
    for (var ci = 0; ci < cells.length; ci++) {
        var rc = gVec.addProperty("ADBE Vector Shape - Rect");
        rc.property("ADBE Vector Rect Size").setValue([cellSz * 0.90, cellSz * 0.90]);
        rc.property("ADBE Vector Rect Position").setValue([startX + cells[ci][1] * cellSz, startY + cells[ci][0] * cellSz]);
    }
    var fl = gVec.addProperty("ADBE Vector Graphic - Fill");
    fl.property("ADBE Vector Fill Color").setValue(onCol);
    var opProp = fl.property("ADBE Vector Fill Opacity");

    if (frames.length === 1 || key.indexOf("0") === -1) {
        opProp.setValue(100);
    } else {
        var prevVal = -1;
        var tArr = [], vArr = [];
        for (var fk = 0; fk < frames.length; fk++) {
            var v = key.charAt(fk) === "1" ? 100 : 0;
            if (v !== prevVal) {
                tArr.push(fk * frameDur);
                vArr.push(v);
                prevVal = v;
            }
        }
        if (tArr.length > 0) {
            opProp.setValuesAtTimes(tArr, vArr);
            for (var ki = 1; ki <= opProp.numKeys; ki++) {
                opProp.setInterpolationTypeAtKey(ki, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
            }
        }
    }
}

try { newComp.openInViewer(); } catch (_) {}

return {
    isolatedCompCreated: newComp.name,
    mode: "comp_grid",
    grid: [cols, rows],
    frameCount: frames.length,
    activePixelGroups: activePixels,
    note: "Created in a brand-new isolated composition without touching any existing comp."
};
"""


def _fill(template: str, **tokens: str) -> str:
    out = template
    for key, val in tokens.items():
        out = out.replace(f"__{key}__", val)
    return out


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------

def handle_path_tool(
    name: str,
    args: Dict[str, Any],
    run_extendscript: Callable[..., Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Execute Batch 6 path-tracing or isolated-comp pixel-art tools."""

    if name == "ae_trace_to_paths":
        out_type = str(args.get("outputType", "shape")).lower()
        if out_type not in ("shape", "mask"):
            return {"ok": False, "error": "outputType must be 'shape' or 'mask'."}
        if out_type == "mask" and args.get("layer") is None:
            return {"ok": False, "error": "layer is required when outputType='mask'."}

        try:
            resolved = resolve_paths_input(args, default_center_at_origin=(out_type == "shape"))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

        jsx = _fill(JSX_APPLY_TRACED_PATHS, ARGS=js_val(args), SHAPES=js_val(resolved["shapes"]))
        res = run_extendscript(jsx, undo_name="Trace Paths to AE", label="ae_trace_to_paths")
        if res.get("ok") and isinstance(res.get("result"), dict):
            res["result"]["sourceType"] = resolved.get("sourceType")
            res["result"]["totalVertices"] = resolved.get("totalVertices")
        return res

    if name == "ae_timeline_pixel_art":
        mode = str(args.get("mode", "timeline_bars")).lower()
        if mode not in ("timeline_bars", "comp_grid"):
            return {"ok": False, "error": "mode must be 'timeline_bars' or 'comp_grid'."}

        preset = str(args.get("preset", "bad_apple")).lower()
        if not args.get("imagePath") and preset not in BUILTIN_PIXEL_PRESETS:
            return {"ok": False, "error": f"preset must be one of {BUILTIN_PIXEL_PRESETS}."}

        cols = max(4, min(48, int(args.get("cols", 24))))
        rows = max(4, min(36, int(args.get("rows", 18))))
        fps = max(1.0, min(60.0, float(args.get("fps", 12.0))))
        duration = max(0.5, min(60.0, float(args.get("durationSeconds", 4.0))))
        threshold = int(args.get("threshold", 128))
        invert = bool(args.get("invert", False))
        max_frames = max(1, min(60, int(args.get("maxFrames", 24 if mode == "comp_grid" else 1))))
        max_bars = max(10, min(450, int(args.get("maxBars", 300))))

        try:
            frames = load_pixel_art_frames(
                args.get("imagePath"),
                preset=preset,
                cols=cols,
                rows=rows,
                threshold=threshold,
                invert=invert,
                max_frames=1 if mode == "timeline_bars" else max_frames,
            )
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

        cfg: Dict[str, Any] = {
            "compName": str(args.get("compName") or ("Bad Apple Pixel Art" if preset == "bad_apple" else "Pixel Art Display")),
            "mode": mode,
            "cols": cols,
            "rows": rows,
            "fps": fps,
            "duration": duration,
            "compWidth": 1280,
            "compHeight": 720,
            "onColor": args.get("onColor", "#FFFFFF"),
            "offColor": args.get("offColor", "#0A0A0D"),
        }
        if mode == "timeline_bars":
            bars, truncated = compress_grid_to_timeline_bars(frames[0], duration=duration, max_bars=max_bars)
            cfg["bars"] = bars
            cfg["truncated"] = truncated
        else:
            cfg["frames"] = frames

        jsx = _fill(JSX_TIMELINE_PIXEL_ART, CFG=js_val(cfg))
        return run_extendscript(jsx, undo_name="Create Isolated Pixel Art Comp", label="ae_timeline_pixel_art")

    return None
