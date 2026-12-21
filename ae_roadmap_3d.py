#!/usr/bin/env python3
"""
Roadmap Batch 4: 3D tools for the Adobe After Effects MCP Server.

- ae_3d_parallax_scene   (Roadmap #8)
- ae_3d_spatial_layout   (Roadmap #9)
- ae_3d_shape_builder    (Roadmap #10)

Geometry is computed in Python (unit-testable); ExtendScript only applies it.
Tilted faces use AE's own lookAt() so there is no rotation-sign guesswork.
Pure Python + ES3 ExtendScript, zero external dependencies.
"""

import json
import math
from typing import Any, Callable, Dict, List, Optional


def js_val(v: Any) -> str:
    return json.dumps(v)


def _r(v: float) -> float:
    return round(float(v), 4)


def _norm(v: List[float]) -> List[float]:
    length = math.sqrt(sum(c * c for c in v)) or 1.0
    return [c / length for c in v]


def _offset(pos: List[float], direction: List[float], dist: float = 100.0) -> List[float]:
    n = _norm(direction)
    return [_r(pos[i] + n[i] * dist) for i in range(3)]


# ---------------------------------------------------------------------------
# Geometry (pure Python)
# ---------------------------------------------------------------------------

SHAPE_TYPES = ["cube", "box", "pyramid", "triangular_prism", "cylinder", "room", "corridor"]
LAYOUT_TYPES = ["ring", "helix", "tunnel", "sphere"]


def _rect(name, size, pos, rot=(0, 0, 0), shade=1.0, look_at=None):
    return {
        "name": name,
        "kind": "rect",
        "size": [_r(size[0]), _r(size[1])],
        "position": [_r(c) for c in pos],
        "rotation": [_r(c) for c in rot],
        "lookAt": look_at,
        "shade": shade,
    }


def _tri(name, verts, pos, shade=1.0, look_at=None, rot=(0, 0, 0)):
    return {
        "name": name,
        "kind": "tri",
        "vertices": [[_r(x), _r(y)] for x, y in verts],
        "position": [_r(c) for c in pos],
        "rotation": [_r(c) for c in rot],
        "lookAt": look_at,
        "shade": shade,
    }


def build_3d_shape_faces(shape: str, w: float, h: float, d: float, segments: int = 12) -> List[Dict[str, Any]]:
    """Return face specs for a 3D object centered on the origin (AE axes: +x right, +y down, +z away)."""
    shape = shape.lower()
    faces: List[Dict[str, Any]] = []

    if shape in ("cube", "box", "room", "corridor"):
        all_faces = {
            "Front": _rect("Front", (w, h), (0, 0, -d / 2), (0, 0, 0), 1.0),
            "Back": _rect("Back", (w, h), (0, 0, d / 2), (0, 180, 0), 0.7),
            "Left": _rect("Left", (d, h), (-w / 2, 0, 0), (0, 90, 0), 0.85),
            "Right": _rect("Right", (d, h), (w / 2, 0, 0), (0, 90, 0), 0.8),
            "Top": _rect("Top", (w, d), (0, -h / 2, 0), (90, 0, 0), 1.1),
            "Bottom": _rect("Bottom", (w, d), (0, h / 2, 0), (90, 0, 0), 0.6),
        }
        if shape == "room":
            keys = ["Back", "Left", "Right", "Top", "Bottom"]  # open front so the camera can look inside
        elif shape == "corridor":
            keys = ["Left", "Right", "Top", "Bottom"]  # open on both ends along Z
        else:
            keys = ["Front", "Back", "Left", "Right", "Top", "Bottom"]
        return [all_faces[k] for k in keys]

    if shape == "pyramid":
        faces.append(_rect("Base", (w, d), (0, h / 2, 0), (90, 0, 0), 0.6))
        sides = [
            # name, base-edge midpoint, base length, slant height, inward normal, shade
            ("Front", (0, h / 2, -d / 2), w, math.hypot(h, d / 2), (0, d / 2, h), 1.0),
            ("Back", (0, h / 2, d / 2), w, math.hypot(h, d / 2), (0, d / 2, -h), 0.7),
            ("Left", (-w / 2, h / 2, 0), d, math.hypot(h, w / 2), (h, w / 2, 0), 0.85),
            ("Right", (w / 2, h / 2, 0), d, math.hypot(h, w / 2), (-h, w / 2, 0), 0.8),
        ]
        for name, mid, base_len, slant, inward, shade in sides:
            verts = [(-base_len / 2, 0), (base_len / 2, 0), (0, -slant)]
            faces.append(_tri(name, verts, mid, shade, _offset(list(mid), list(inward))))
        return faces

    if shape == "triangular_prism":
        cap = [(-w / 2, h / 2), (w / 2, h / 2), (0, -h / 2)]
        faces.append(_tri("Front Cap", cap, (0, 0, -d / 2), 1.0))
        faces.append(_tri("Back Cap", cap, (0, 0, d / 2), 0.7, rot=(0, 180, 0)))
        faces.append(_rect("Bottom", (w, d), (0, h / 2, 0), (90, 0, 0), 0.6))
        slope = math.hypot(w / 2, h)
        left_c = (-w / 4, 0, 0)
        right_c = (w / 4, 0, 0)
        faces.append(_rect("Left Slope", (d, slope), left_c, shade=0.9, look_at=_offset(list(left_c), [h, w / 2, 0])))
        faces.append(_rect("Right Slope", (d, slope), right_c, shade=0.8, look_at=_offset(list(right_c), [-h, w / 2, 0])))
        return faces

    if shape == "cylinder":
        n = max(4, min(64, int(segments)))
        if n % 2:
            n += 1  # even segment counts keep the polygon caps aligned to the side faces
        apothem = w / 2
        face_w = 2 * apothem * math.tan(math.pi / n)
        for i in range(n):
            theta = 2 * math.pi * i / n
            pos = (apothem * math.sin(theta), 0, -apothem * math.cos(theta))
            shade = 0.7 + 0.3 * (0.5 + 0.5 * math.cos(theta + math.pi / 4))
            faces.append(_rect(f"Side {i + 1:02d}", (face_w, h), pos, shade=round(shade, 3), look_at=[0, 0, 0]))
        cap_radius = apothem / math.cos(math.pi / n)
        for name, y, shade in (("Top Cap", -h / 2, 1.1), ("Bottom Cap", h / 2, 0.6)):
            faces.append({
                "name": name,
                "kind": "poly",
                "points": n,
                "radius": _r(cap_radius),
                "polyRotation": _r(180.0 / n),
                "position": [0, _r(y), 0],
                "rotation": [90, 0, 0],
                "lookAt": None,
                "shade": shade,
            })
        return faces

    raise ValueError(f"Unknown shape '{shape}'. Supported: {', '.join(SHAPE_TYPES)}")


def build_3d_layout_points(
    layout: str,
    count: int,
    radius: float = 500,
    facing: str = "outward",
    helix_height: float = 600,
    helix_turns: float = 2,
    tunnel_spacing: float = 220,
    tunnel_turns: float = 3,
    start_angle: float = 0,
) -> List[Dict[str, Any]]:
    """Return per-item local positions (relative to the controller null) and lookAt targets."""
    layout = layout.lower()
    pts: List[Dict[str, Any]] = []
    start = math.radians(start_angle)

    for i in range(count):
        if layout == "ring":
            theta = start + 2 * math.pi * i / count
            pos = [radius * math.sin(theta), 0.0, -radius * math.cos(theta)]
            center = [0.0, 0.0, 0.0]
        elif layout == "helix":
            frac = (i / (count - 1)) if count > 1 else 0.5
            theta = start + 2 * math.pi * helix_turns * frac
            y = -helix_height / 2 + helix_height * frac
            pos = [radius * math.sin(theta), y, -radius * math.cos(theta)]
            center = [0.0, y, 0.0]
        elif layout == "tunnel":
            theta = start + 2 * math.pi * tunnel_turns * i / max(1, count)
            pos = [radius * math.cos(theta), radius * math.sin(theta), i * tunnel_spacing]
            center = [0.0, 0.0, pos[2]]
        elif layout == "sphere":
            y_unit = 1 - 2 * (i + 0.5) / count
            ring_r = math.sqrt(max(0.0, 1 - y_unit * y_unit))
            phi = start + i * math.pi * (3 - math.sqrt(5))  # golden angle
            pos = [radius * math.cos(phi) * ring_r, radius * y_unit, radius * math.sin(phi) * ring_r]
            center = [0.0, 0.0, 0.0]
        else:
            raise ValueError(f"Unknown layout '{layout}'. Supported: {', '.join(LAYOUT_TYPES)}")

        pos = [_r(c) for c in pos]
        if facing == "camera":
            target = None
        elif facing == "inward":
            target = [_r(2 * pos[k] - center[k]) for k in range(3)]  # +Z away from center => front faces center
        else:
            target = [_r(c) for c in center]  # +Z toward center => front faces outward
        pts.append({"position": pos, "lookAt": target})
    return pts


# ---------------------------------------------------------------------------
# Shared ExtendScript helpers
# ---------------------------------------------------------------------------

JSX_3D_HELPERS = r"""
function __agyUniqueLayerName(comp, base) {
    var n = base;
    var k = 2;
    while (comp.layer(n)) { n = base + " " + k; k++; }
    return n;
}
function __agyMakeRigNull(comp, name, pos3) {
    var n = comp.layers.addNull(comp.duration);
    n.name = __agyUniqueLayerName(comp, name);
    n.threeDLayer = true;
    n.label = 1;
    var tr = n.property("ADBE Transform Group");
    // Null objects default to anchor [50,50]; zero it so child local [0,0,0] sits exactly on the null position
    tr.property("ADBE Anchor Point").setValue([0, 0, 0]);
    tr.property("ADBE Position").setValue(pos3);
    return n;
}
function __agyAddSlider(lyr, name, val) {
    var fxP = lyr.property("ADBE Effect Parade");
    var fx = fxP.property(name);
    if (!fx) { fx = fxP.addProperty("ADBE Slider Control"); fx.name = name; }
    fx.property(1).setValue(val);
    return fx;
}
function __agyEaseKeys(prop, times) {
    for (var i = 0; i < times.length; i++) {
        try {
            var ki = prop.nearestKeyIndex(times[i]);
            var dim = 1;
            if (prop.propertyValueType === PropertyValueType.TwoD) dim = 2;
            else if (prop.propertyValueType === PropertyValueType.ThreeD) dim = 3;
            var e = [];
            for (var d = 0; d < dim; d++) e.push(new KeyframeEase(0, 75));
            prop.setInterpolationTypeAtKey(ki, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
            prop.setTemporalEaseAtKey(ki, e, e);
        } catch (_) {}
    }
}
function __agyEnsureCamera(comp, focalMm) {
    var cam = null;
    try { cam = comp.activeCamera; } catch (_) {}
    if (!cam) {
        for (var ci = 1; ci <= comp.numLayers; ci++) {
            if (comp.layer(ci) instanceof CameraLayer) { cam = comp.layer(ci); break; }
        }
    }
    if (cam) return { camera: cam, created: false };
    var zoomPx = (focalMm / 36.0) * comp.width;
    cam = comp.layers.addCamera(__agyUniqueLayerName(comp, "3D Camera"), [comp.width / 2.0, comp.height / 2.0]);
    try { cam.autoOrient = AutoOrientType.NO_AUTO_ORIENT; } catch (_) {}
    cam.property("ADBE Camera Options Group").property("ADBE Camera Zoom").setValue(zoomPx);
    cam.property("ADBE Transform Group").property("ADBE Position").setValue([comp.width / 2.0, comp.height / 2.0, -zoomPx]);
    return { camera: cam, created: true };
}
function __agyArr(a) {
    var out = [];
    for (var i = 0; i < a.length; i++) out.push(Number(a[i]));
    return "[" + out.join(", ") + "]";
}
function __agyResetRotation(tr) {
    var names = ["ADBE Rotate X", "ADBE Rotate Y", "ADBE Rotate Z"];
    for (var i = 0; i < names.length; i++) {
        var p = tr.property(names[i]);
        if (p && p.numKeys === 0) { try { p.setValue(0); } catch (_) {} }
    }
    var o = tr.property("ADBE Orientation");
    if (o && o.numKeys === 0) { try { o.setValue([0, 0, 0]); } catch (_) {} }
}
function __agyFinalizeRig(comp, ctrl, children, doPrecomp, doShy, precompName, pivotPos) {
    var info = { precomposed: false, precompLayer: null, shy: false };
    if (doShy) {
        for (var i = 0; i < children.length; i++) { try { children[i].shy = true; } catch (_) {} }
        try { comp.hideShyLayers = true; } catch (_) {}
        info.shy = true;
    }
    if (doPrecomp) {
        var idx = [ctrl.index];
        for (var j = 0; j < children.length; j++) idx.push(children[j].index);
        idx.sort(function (a, b) { return a - b; });
        var newComp = comp.layers.precompose(idx, precompName, true);
        for (var L = 1; L <= comp.numLayers; L++) {
            var cl = comp.layer(L);
            if (cl.source && cl.source === newComp) {
                try { cl.threeDLayer = true; } catch (_) {}
                try { cl.collapseTransformation = true; } catch (_) {}
                if (pivotPos) {
                    try {
                        var clTr = cl.property("ADBE Transform Group");
                        clTr.property("ADBE Anchor Point").setValue(pivotPos);
                        clTr.property("ADBE Position").setValue(pivotPos);
                    } catch (_) {}
                }
                info.precompLayer = cl.name;
                break;
            }
        }
        info.precomposed = true;
    }
    return info;
}
"""


# ---------------------------------------------------------------------------
# Tool Schemas
# ---------------------------------------------------------------------------

ROADMAP_3D_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "ae_3d_parallax_scene",
        "description": "Turn flat layers into a 2.5D parallax scene: pushes each layer to a Z depth and mathematically compensates its Scale and X/Y offset (relative to the active camera) so the starting frame looks identical, with optional Depth of Field. IMPORTANT: before calling, ASK THE USER whether they want to keyframe the camera themselves (cameraMode='self') or have the AI animate a camera move (cameraMode='ai').",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "cameraMode": {
                    "type": "string",
                    "enum": ["self", "ai"],
                    "description": "REQUIRED after asking the user: 'self' = set up the scene and camera only, user keyframes the camera; 'ai' = also animate a smooth camera dolly/pan.",
                },
                "layers": {
                    "type": "array",
                    "description": "Either [{ layer: nameOrIndex, z: depthPx }] (larger z = further away) or a plain ordered list of layers (front-most first) auto-spaced by depthStep.",
                },
                "depthStep": {"type": "number", "description": "Z spacing in pixels when `layers` is a plain list (default: 400)."},
                "focalLengthMm": {"type": "number", "description": "Lens for a newly created camera if the comp has none (default: 50)."},
                "depthOfField": {"type": "boolean", "description": "Enable camera Depth of Field (default: false)."},
                "focusDistance": {"type": "number", "description": "DOF focus distance in px (default: camera distance to Z=0 plane)."},
                "aperture": {"type": "number", "description": "DOF aperture in px."},
                "blurLevel": {"type": "number", "description": "DOF blur level % (default AE: 100)."},
                "dollyDistance": {"type": "number", "description": "cameraMode 'ai': Z push-in distance in px (default: 300; negative pulls out)."},
                "panX": {"type": "number", "description": "cameraMode 'ai': horizontal camera drift in px (default: 0)."},
                "panY": {"type": "number", "description": "cameraMode 'ai': vertical camera drift in px (default: 0)."},
                "startTime": {"type": "number", "description": "cameraMode 'ai': move start time in seconds (default: work area start)."},
                "duration": {"type": "number", "description": "cameraMode 'ai': move duration in seconds (default: up to 5s)."},
            },
            "required": ["cameraMode", "layers"],
        },
    },
    {
        "name": "ae_3d_spatial_layout",
        "description": "Arrange layers into a 3D Ring/Carousel, Helix/Spiral, Fly-Through Tunnel, or Sphere around a 3D controller null. Works with a list of existing layers OR one single `sourceLayer` that is automatically duplicated `count` times. Includes live Spin (and Tunnel Fly) speed sliders, and optional precompose (Collapse Transformations) or shy sub-layers for a clean timeline.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layout": {"type": "string", "enum": LAYOUT_TYPES, "description": "3D formation (default: 'ring')."},
                "layers": {"type": "array", "description": "Existing layers to arrange (names or 1-based indices)."},
                "sourceLayer": {"description": "Single layer to duplicate into the formation (use with `count`)."},
                "count": {"type": "integer", "description": "Total items when using sourceLayer (2..120, default: 8)."},
                "radius": {"type": "number", "description": "Formation radius in px (default: 500)."},
                "facing": {
                    "type": "string",
                    "enum": ["outward", "inward", "camera"],
                    "description": "Item orientation (default: 'camera' for tunnel, 'outward' otherwise).",
                },
                "helixHeight": {"type": "number", "description": "Helix total height in px (default: 600)."},
                "helixTurns": {"type": "number", "description": "Helix revolutions (default: 2)."},
                "tunnelSpacing": {"type": "number", "description": "Tunnel Z spacing between items in px (default: 220)."},
                "tunnelTurns": {"type": "number", "description": "Tunnel spiral revolutions (default: 3)."},
                "startAngle": {"type": "number", "description": "Starting angle offset in degrees (default: 0)."},
                "center": {"type": "array", "items": {"type": "number"}, "description": "Controller null position [x, y, z] (default: comp center, z 0)."},
                "controllerName": {"type": "string", "description": "Controller null name (default: '3D Layout Controller')."},
                "spinSpeed": {"type": "number", "description": "Initial spin speed in deg/sec (default: 0, live slider)."},
                "flySpeed": {"type": "number", "description": "Tunnel only: initial fly-through speed in px/sec toward camera (default: 0, live slider)."},
                "ensureCamera": {"type": "boolean", "description": "Create a camera if none exists (default: true)."},
                "precompose": {"type": "boolean", "description": "Precompose the formation with Collapse Transformations ON (default: false)."},
                "shySubLayers": {"type": "boolean", "description": "Mark the arranged layers shy and hide shy layers (default: false)."},
            },
        },
    },
    {
        "name": "ae_3d_shape_builder",
        "description": "Build a clean 3D object (cube, box, pyramid, triangular prism, cylinder, open room, or corridor) purely from Classic 3D shape layers parented to a 3D control null—no Cinema 4D renderer, no extrusion, no neon/glow. Includes subtle optional auto-shading so depth reads without lights, live Spin slider, and optional precompose/shy cleanup.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "shape": {"type": "string", "enum": SHAPE_TYPES, "description": "3D object to build (default: 'cube')."},
                "size": {"type": "number", "description": "Uniform edge length in px for cube (default: 300)."},
                "width": {"type": "number", "description": "X size in px (overrides size)."},
                "height": {"type": "number", "description": "Y size in px (overrides size)."},
                "depth": {"type": "number", "description": "Z size in px (overrides size; corridor length)."},
                "segments": {"type": "integer", "description": "Cylinder side count (4..64, rounded up to even; default: 12)."},
                "color": {"description": "Base face color [r,g,b] or '#RRGGBB' (default: neutral '#C8CDD6')."},
                "autoShade": {"type": "boolean", "description": "Subtly darken/lighten faces so 3D depth reads without lights (default: true)."},
                "edgeColor": {"description": "Optional face outline color (default: none)."},
                "edgeWidth": {"type": "number", "description": "Outline width in px when edgeColor is set (default: 2)."},
                "position": {"type": "array", "items": {"type": "number"}, "description": "Object center [x, y, z] (default: comp center)."},
                "viewRotation": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Initial [xRotation, yRotation] of the control null so the object reads as 3D immediately (default: [-20, 35]).",
                },
                "name": {"type": "string", "description": "Base name for layers (default: capitalized shape name)."},
                "spinSpeed": {"type": "number", "description": "Initial Y spin speed in deg/sec (default: 0, live slider)."},
                "precompose": {"type": "boolean", "description": "Precompose the object with Collapse Transformations ON (default: false)."},
                "shySubLayers": {"type": "boolean", "description": "Mark face layers shy and hide shy layers (default: false)."},
            },
        },
    },
]


# ---------------------------------------------------------------------------
# ExtendScript templates (raw strings; tokens replaced, no f-string brace escaping)
# ---------------------------------------------------------------------------

JSX_PARALLAX = r"""
var args = __ARGS__;
var specs = __SPECS__;
var comp = __agyFindComp(args.compName);
var cameraMode = String(args.cameraMode);
var warnings = [];
var skipped = [];

var camInfo = __agyEnsureCamera(comp, (args.focalLengthMm !== undefined && args.focalLengthMm !== null) ? Number(args.focalLengthMm) : 50);
var cam = camInfo.camera;
var camTr = cam.property("ADBE Transform Group");
var tEval = comp.time;

function readPos3(tr, t, preExpr) {
    var p = tr.property("ADBE Position");
    if (p.dimensionsSeparated) {
        return [
            tr.property("ADBE Position_0").valueAtTime(t, preExpr),
            tr.property("ADBE Position_1").valueAtTime(t, preExpr),
            tr.property("ADBE Position_2").valueAtTime(t, preExpr)
        ];
    }
    var v = p.valueAtTime(t, preExpr);
    return [v[0], v[1], v.length > 2 ? v[2] : 0];
}

var camPos = readPos3(camTr, tEval, false);
var cx = camPos[0], cy = camPos[1], cz = camPos[2];
if (cam.parent) warnings.push("Camera is parented to another layer; compensation is approximate.");
var twoNode = false;
try { twoNode = (cam.autoOrient === AutoOrientType.CAMERA_OR_POINT_OF_INTEREST); } catch (_) {}
if (twoNode) {
    var poi = camTr.property("ADBE Anchor Point").valueAtTime(tEval, false);
    if (Math.abs(poi[0] - cx) > 1 || Math.abs(poi[1] - cy) > 1) {
        warnings.push("Two-node camera is not looking straight ahead; compensation is approximate.");
    }
} else {
    var ori = camTr.property("ADBE Orientation").valueAtTime(tEval, false);
    var rotSum = Math.abs(camTr.property("ADBE Rotate X").valueAtTime(tEval, false)) +
        Math.abs(camTr.property("ADBE Rotate Y").valueAtTime(tEval, false)) +
        Math.abs(ori[0]) + Math.abs(ori[1]);
    if (rotSum > 0.01) warnings.push("Camera is rotated; compensation is approximate.");
}

var adjusted = [];
var nearestZ = null;
for (var i = 0; i < specs.length; i++) {
    var sp = specs[i];
    var lyr = __agyFindLayer(comp, sp.layer);
    if (lyr === cam || (lyr instanceof CameraLayer) || (lyr instanceof LightLayer)) { skipped.push({ layer: lyr.name, reason: "camera/light" }); continue; }
    if (lyr.locked) { skipped.push({ layer: lyr.name, reason: "locked" }); continue; }
    if (lyr.parent) { skipped.push({ layer: lyr.name, reason: "parented (push its parent instead)" }); continue; }

    var tr = lyr.property("ADBE Transform Group");
    if (!lyr.threeDLayer) lyr.threeDLayer = true;
    var pProp = tr.property("ADBE Position");
    var zNew = Number(sp.z);
    var cur = readPos3(tr, tEval, true);
    var denomRef = cur[2] - cz;
    var numRef = zNew - cz;
    if (denomRef <= 1 || numRef <= 1) { skipped.push({ layer: lyr.name, reason: "behind or too close to the camera" }); continue; }
    var fRef = numRef / denomRef;

    if (pProp.dimensionsSeparated) {
        var p0 = tr.property("ADBE Position_0");
        var p1 = tr.property("ADBE Position_1");
        var p2 = tr.property("ADBE Position_2");
        if (p0.numKeys > 0 || p1.numKeys > 0 || p2.numKeys > 0) { skipped.push({ layer: lyr.name, reason: "separated Position dimensions are keyframed" }); continue; }
        p0.setValue(cx + (cur[0] - cx) * fRef);
        p1.setValue(cy + (cur[1] - cy) * fRef);
        p2.setValue(zNew);
    } else if (pProp.numKeys > 0) {
        var dzShift = zNew - cur[2];
        for (var k = 1; k <= pProp.numKeys; k++) {
            var kv = pProp.keyValue(k);
            var kz = kv.length > 2 ? kv[2] : 0;
            var den = kz - cz;
            var nz = kz + dzShift;
            var num = nz - cz;
            var fk = (den > 1 && num > 1) ? (num / den) : fRef;
            pProp.setValueAtKey(k, [cx + (kv[0] - cx) * fk, cy + (kv[1] - cy) * fk, nz]);
        }
    } else {
        pProp.setValue([cx + (cur[0] - cx) * fRef, cy + (cur[1] - cy) * fRef, zNew]);
    }

    var sProp = tr.property("ADBE Scale");
    if (sProp.numKeys > 0) {
        for (var sk = 1; sk <= sProp.numKeys; sk++) {
            var sv = sProp.keyValue(sk);
            sProp.setValueAtKey(sk, [sv[0] * fRef, sv[1] * fRef, (sv.length > 2 ? sv[2] : 100) * fRef]);
        }
    } else {
        var s0 = sProp.valueAtTime(tEval, true);
        sProp.setValue([s0[0] * fRef, s0[1] * fRef, (s0.length > 2 ? s0[2] : 100) * fRef]);
    }
    if (pProp.expression || sProp.expression) {
        warnings.push(lyr.name + ": has Position/Scale expressions; compensation was applied to the underlying values.");
    }
    if (nearestZ === null || zNew < nearestZ) nearestZ = zNew;
    adjusted.push({ layer: lyr.name, z: zNew, scaleFactor: Number(fRef.toFixed(4)) });
}

var camOpts = cam.property("ADBE Camera Options Group");
if (args.depthOfField) {
    camOpts.property("ADBE Camera Depth of Field").setValue(1);
    var fd = (args.focusDistance !== undefined && args.focusDistance !== null) ? Number(args.focusDistance) : Math.max(1, Math.abs(cz));
    camOpts.property("ADBE Camera Focus Distance").setValue(fd);
    if (args.aperture !== undefined && args.aperture !== null) camOpts.property("ADBE Camera Aperture").setValue(Number(args.aperture));
    if (args.blurLevel !== undefined && args.blurLevel !== null) camOpts.property("ADBE Camera Blur Level").setValue(Number(args.blurLevel));
}

var animated = false;
if (cameraMode === "ai") {
    var cpProp = camTr.property("ADBE Position");
    var camKeys = cpProp.dimensionsSeparated
        ? (camTr.property("ADBE Position_0").numKeys + camTr.property("ADBE Position_1").numKeys + camTr.property("ADBE Position_2").numKeys)
        : cpProp.numKeys;
    if (camKeys > 0 || cpProp.expression) {
        warnings.push("Camera Position is already animated; skipped the AI camera move so your keyframes are not overwritten.");
    } else {
        if (cpProp.dimensionsSeparated) cpProp.dimensionsSeparated = false;
        var t0 = (args.startTime !== undefined && args.startTime !== null) ? Number(args.startTime) : comp.workAreaStart;
        var dur = (args.duration !== undefined && args.duration !== null) ? Math.max(0.1, Number(args.duration)) : Math.max(0.5, Math.min(5.0, comp.duration - t0));
        var t1 = t0 + dur;
        var delta = [
            Number(args.panX || 0),
            Number(args.panY || 0),
            (args.dollyDistance !== undefined && args.dollyDistance !== null) ? Number(args.dollyDistance) : 300
        ];
        if (nearestZ !== null && cz + delta[2] >= nearestZ - 50) {
            warnings.push("Dolly distance would push the camera through the nearest layer; reduce dollyDistance.");
        }
        cpProp.setValueAtTime(t0, [cx, cy, cz]);
        cpProp.setValueAtTime(t1, [cx + delta[0], cy + delta[1], cz + delta[2]]);
        __agyEaseKeys(cpProp, [t0, t1]);
        if (twoNode) {
            var apProp = camTr.property("ADBE Anchor Point");
            if (apProp.numKeys === 0 && !apProp.expression) {
                var poiV = apProp.value;
                apProp.setValueAtTime(t0, poiV);
                apProp.setValueAtTime(t1, [poiV[0] + delta[0], poiV[1] + delta[1], poiV[2] + delta[2]]);
                __agyEaseKeys(apProp, [t0, t1]);
            }
        }
        animated = true;
    }
}

return {
    camera: cam.name,
    createdCamera: camInfo.created,
    cameraMode: cameraMode,
    cameraAnimated: animated,
    note: (cameraMode === "self") ? "Scene is ready; keyframe the camera yourself (e.g. Position Z push-in)." : null,
    adjustedCount: adjusted.length,
    adjusted: adjusted,
    skipped: skipped,
    warnings: warnings
};
"""

JSX_LAYOUT = r"""
var args = __ARGS__;
var pts = __POINTS__;
var facing = __FACING__;
var layoutType = __LAYOUT__;
var comp = __agyFindComp(args.compName);
var skipped = [];
var duplicated = [];
var targets = [];

function positionAnimated(lyr) {
    var tr = lyr.property("ADBE Transform Group");
    var p = tr.property("ADBE Position");
    if (p.dimensionsSeparated) {
        return (tr.property("ADBE Position_0").numKeys + tr.property("ADBE Position_1").numKeys + tr.property("ADBE Position_2").numKeys) > 0;
    }
    return p.numKeys > 0;
}

var __prevDraft3dLayout = Boolean(comp.draft3d);
try { comp.draft3d = true; } catch (_) {}
var arranged = [];
try {
if (args.sourceLayer !== undefined && args.sourceLayer !== null && args.sourceLayer !== "") {
    var src = __agyFindLayer(comp, args.sourceLayer);
    if (src.locked) throw new Error("Source layer '" + src.name + "' is locked.");
    if (src instanceof CameraLayer || src instanceof LightLayer) throw new Error("Source layer cannot be a camera or light.");
    if (positionAnimated(src)) throw new Error("Source layer '" + src.name + "' has Position keyframes; remove them (or precompose it) before building a layout.");
    targets.push(src);
    for (var d = 1; d < pts.length; d++) {
        var dup = src.duplicate();
        dup.selected = false;
        var num = d + 1;
        dup.name = __agyUniqueLayerName(comp, src.name + " " + (num < 10 ? "0" : "") + num);
        targets.push(dup);
        duplicated.push(dup.name);
    }
} else {
    for (var i = 0; i < args.layers.length; i++) {
        targets.push(__agyFindLayer(comp, args.layers[i]));
    }
}

var center = args.center ? args.center : [comp.width / 2.0, comp.height / 2.0, 0];
if (center.length < 3) center = [center[0], center[1], 0];
var ctrl = __agyMakeRigNull(comp, args.controllerName || "3D Layout Controller", center);
var ctrlTr = ctrl.property("ADBE Transform Group");
__agyAddSlider(ctrl, "Spin Speed (deg/s)", Number(args.spinSpeed || 0));
if (layoutType === "tunnel") {
    __agyAddSlider(ctrl, "Fly Speed (px/s)", Number(args.flySpeed || 0));
    ctrlTr.property("ADBE Rotate Z").expression = 'value + time * effect("Spin Speed (deg/s)")("Slider");';
    ctrlTr.property("ADBE Position").expression = 'var s = effect("Fly Speed (px/s)")("Slider");\n[value[0], value[1], value[2] - time * s];';
} else {
    ctrlTr.property("ADBE Rotate Y").expression = 'value + time * effect("Spin Speed (deg/s)")("Slider");';
}

var createdCamera = null;
if (facing === "camera" && args.ensureCamera !== false) {
    var ci = __agyEnsureCamera(comp, 50);
    if (ci.created) createdCamera = ci.camera.name;
}

for (var t = 0; t < targets.length && t < pts.length; t++) {
    var lyr = targets[t];
    if (lyr === ctrl) continue;
    if (lyr.locked) { skipped.push({ layer: lyr.name, reason: "locked" }); continue; }
    if (lyr instanceof CameraLayer || lyr instanceof LightLayer) { skipped.push({ layer: lyr.name, reason: "camera/light" }); continue; }
    if (positionAnimated(lyr)) { skipped.push({ layer: lyr.name, reason: "Position is keyframed" }); continue; }

    var tr = lyr.property("ADBE Transform Group");
    if (lyr.parent) lyr.parent = null;
    lyr.threeDLayer = true;
    lyr.parent = ctrl;
    var pProp = tr.property("ADBE Position");
    if (pProp.dimensionsSeparated) pProp.dimensionsSeparated = false;
    pProp.setValue(pts[t].position);
    __agyResetRotation(tr);
    if (facing === "camera") {
        try { lyr.autoOrient = AutoOrientType.CAMERA_OR_POINT_OF_INTEREST; } catch (_) {}
    } else {
        try { lyr.autoOrient = AutoOrientType.NO_AUTO_ORIENT; } catch (_) {}
        // Bake AE's exact lookAt() orientation statically so 0 expressions run per frame during render!
        var oriProp = tr.property("ADBE Orientation");
        oriProp.expression = "lookAt(" + __agyArr(pts[t].position) + ", " + __agyArr(pts[t].lookAt) + ");";
        try {
            var bakedOri = oriProp.value;
            oriProp.expression = "";
            oriProp.setValue(bakedOri);
        } catch (_) {}
    }
    arranged.push(lyr);
}
} finally {
    try { comp.draft3d = __prevDraft3dLayout; } catch (_) {}
}

var names = [];
for (var n = 0; n < arranged.length; n++) names.push(arranged[n].name);
var ctrlName = ctrl.name;
var fin = __agyFinalizeRig(comp, ctrl, arranged, Boolean(args.precompose), Boolean(args.shySubLayers), ctrlName + " Precomp", center);

return {
    layout: layoutType,
    facing: facing,
    controllerNull: ctrlName,
    createdCamera: createdCamera,
    arrangedCount: names.length,
    arranged: names,
    duplicated: duplicated,
    skipped: skipped,
    precomposed: fin.precomposed,
    precompLayer: fin.precompLayer,
    shy: fin.shy
};
"""

JSX_SHAPE = r"""
var args = __ARGS__;
var faces = __FACES__;
var baseName = __NAME__;
var comp = __agyFindComp(args.compName);
var baseCol = __agyNormalizeColor(args.color, [0.784, 0.804, 0.839]);
var doShade = (args.autoShade === undefined) ? true : Boolean(args.autoShade);
var edgeCol = (args.edgeColor !== undefined && args.edgeColor !== null) ? __agyNormalizeColor(args.edgeColor, [0, 0, 0]) : null;
var edgeW = (args.edgeWidth !== undefined && args.edgeWidth !== null) ? Number(args.edgeWidth) : 2;

var pos = args.position ? args.position : [comp.width / 2.0, comp.height / 2.0, 0];
if (pos.length < 3) pos = [pos[0], pos[1], 0];
var ctrl = __agyMakeRigNull(comp, baseName + " Controller", pos);
var ctrlTr = ctrl.property("ADBE Transform Group");
var shapeKind = __SHAPE__;
var defaultRot = (shapeKind === "room" || shapeKind === "corridor") ? [0, 0] : [-20, 35];
var viewRot = args.viewRotation || defaultRot;
ctrlTr.property("ADBE Rotate X").setValue(Number(viewRot[0] || 0));
ctrlTr.property("ADBE Rotate Y").setValue(Number(viewRot.length > 1 ? viewRot[1] : 0));
__agyAddSlider(ctrl, "Spin Speed (deg/s)", Number(args.spinSpeed || 0));
ctrlTr.property("ADBE Rotate Y").expression = 'value + time * effect("Spin Speed (deg/s)")("Slider");';

function shadeColor(c, f) {
    if (!doShade) return [c[0], c[1], c[2]];
    return [Math.min(1, c[0] * f), Math.min(1, c[1] * f), Math.min(1, c[2] * f)];
}

var renderer = "";
try { renderer = String(comp.renderer); } catch (_) {}

var __prevDraft3dShape = Boolean(comp.draft3d);
try { comp.draft3d = true; } catch (_) {}
var built = [];
try {
for (var i = 0; i < faces.length; i++) {
    var f = faces[i];
    var lyr = comp.layers.addShape();
    lyr.name = __agyUniqueLayerName(comp, baseName + " - " + f.name);
    lyr.threeDLayer = true;
    lyr.parent = ctrl;
    var tr = lyr.property("ADBE Transform Group");
    tr.property("ADBE Anchor Point").setValue([0, 0, 0]);
    tr.property("ADBE Position").setValue(f.position);

    var grp = lyr.property("ADBE Root Vectors Group").addProperty("ADBE Vector Group");
    grp.name = f.name;
    var inner = grp.property("ADBE Vectors Group");
    if (f.kind === "rect") {
        inner.addProperty("ADBE Vector Shape - Rect").property("ADBE Vector Rect Size").setValue(f.size);
    } else if (f.kind === "tri") {
        var pathProp = inner.addProperty("ADBE Vector Shape - Group");
        var shp = new Shape();
        shp.vertices = f.vertices;
        shp.closed = true;
        pathProp.property("ADBE Vector Shape").setValue(shp);
    } else if (f.kind === "poly") {
        var star = inner.addProperty("ADBE Vector Shape - Star");
        star.property("ADBE Vector Star Type").setValue(2);
        star.property("ADBE Vector Star Points").setValue(f.points);
        star.property("ADBE Vector Star Outer Radius").setValue(f.radius);
        star.property("ADBE Vector Star Rotation").setValue(f.polyRotation);
    }
    if (edgeCol) {
        var stroke = inner.addProperty("ADBE Vector Graphic - Stroke");
        stroke.property("ADBE Vector Stroke Color").setValue(edgeCol);
        stroke.property("ADBE Vector Stroke Width").setValue(edgeW);
        stroke.property("ADBE Vector Stroke Line Join").setValue(2);
    }
    var fill = inner.addProperty("ADBE Vector Graphic - Fill");
    fill.property("ADBE Vector Fill Color").setValue(shadeColor(baseCol, Number(f.shade)));

    if (f.lookAt) {
        var fOri = tr.property("ADBE Orientation");
        fOri.expression = "lookAt(" + __agyArr(f.position) + ", " + __agyArr(f.lookAt) + ");";
        try {
            var bakedFaceOri = fOri.value;
            fOri.expression = "";
            fOri.setValue(bakedFaceOri);
        } catch (_) {}
    } else {
        tr.property("ADBE Rotate X").setValue(f.rotation[0]);
        tr.property("ADBE Rotate Y").setValue(f.rotation[1]);
        tr.property("ADBE Rotate Z").setValue(f.rotation[2]);
    }
    built.push(lyr);
}
} finally {
    try { comp.draft3d = __prevDraft3dShape; } catch (_) {}
}

var names = [];
for (var n = 0; n < built.length; n++) names.push(built[n].name);
var ctrlName = ctrl.name;
var fin = __agyFinalizeRig(comp, ctrl, built, Boolean(args.precompose), Boolean(args.shySubLayers), baseName + " 3D Precomp", pos);

return {
    shape: __SHAPE__,
    controllerNull: ctrlName,
    faceCount: names.length,
    faces: names,
    renderer: renderer,
    note: (renderer.indexOf("Ernst") !== -1) ? "Comp uses the Cinema 4D renderer; faces still work, but Classic 3D is recommended." : null,
    precomposed: fin.precomposed,
    precompLayer: fin.precompLayer,
    shy: fin.shy
};
"""


def _fill(template: str, **tokens: str) -> str:
    out = JSX_3D_HELPERS + template
    for key, val in tokens.items():
        out = out.replace(f"__{key}__", val)
    return out


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------

def handle_3d_tool(
    name: str,
    args: Dict[str, Any],
    run_extendscript: Callable[..., Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Execute a Batch 4 3D tool, or return None if `name` is not handled here."""

    if name == "ae_3d_parallax_scene":
        mode = args.get("cameraMode")
        if mode not in ("self", "ai"):
            return {
                "ok": False,
                "needsUserInput": True,
                "error": "Ask the user first: do they want to keyframe the 3D camera themselves (cameraMode='self') or have the AI animate the camera move (cameraMode='ai')?",
            }
        raw = args.get("layers") or []
        if not isinstance(raw, list) or not raw:
            return {"ok": False, "error": "Provide `layers` as [{layer, z}] or a plain ordered list of layers."}
        step = float(args.get("depthStep", 400))
        specs = []
        for i, item in enumerate(raw):
            if isinstance(item, dict):
                if "layer" not in item:
                    return {"ok": False, "error": f"layers[{i}] is missing 'layer'."}
                specs.append({"layer": item["layer"], "z": float(item.get("z", i * step))})
            else:
                specs.append({"layer": item, "z": i * step})
        jsx = _fill(JSX_PARALLAX, ARGS=js_val(args), SPECS=js_val(specs))
        return run_extendscript(jsx, undo_name="3D Parallax Scene", label="ae_3d_parallax_scene")

    if name == "ae_3d_spatial_layout":
        layout = str(args.get("layout", "ring")).lower()
        if layout not in LAYOUT_TYPES:
            return {"ok": False, "error": f"layout must be one of {LAYOUT_TYPES}."}
        source = args.get("sourceLayer")
        layers = args.get("layers")
        if source not in (None, ""):
            count = int(args.get("count", 8))
            if count < 2 or count > 120:
                return {"ok": False, "error": "count must be between 2 and 120."}
        elif isinstance(layers, list) and layers:
            count = len(layers)
            if count > 120:
                return {"ok": False, "error": "Maximum 120 layers per layout."}
        else:
            return {"ok": False, "error": "Provide either `layers` (list) or a single `sourceLayer` with `count`."}
        facing = str(args.get("facing") or ("camera" if layout == "tunnel" else "outward")).lower()
        if facing not in ("outward", "inward", "camera"):
            return {"ok": False, "error": "facing must be 'outward', 'inward', or 'camera'."}
        radius_val = float(args.get("radius", 500))
        if radius_val <= 0:
            return {"ok": False, "error": "radius must be positive."}
        pts = build_3d_layout_points(
            layout,
            count,
            radius=radius_val,
            facing=facing,
            helix_height=float(args.get("helixHeight", 600)),
            helix_turns=float(args.get("helixTurns", 2)),
            tunnel_spacing=float(args.get("tunnelSpacing", 220)),
            tunnel_turns=float(args.get("tunnelTurns", 3)),
            start_angle=float(args.get("startAngle", 0)),
        )
        jsx = _fill(JSX_LAYOUT, ARGS=js_val(args), POINTS=js_val(pts), FACING=js_val(facing), LAYOUT=js_val(layout))
        return run_extendscript(jsx, undo_name="3D Spatial Layout", label="ae_3d_spatial_layout")

    if name == "ae_3d_shape_builder":
        shape = str(args.get("shape", "cube")).lower()
        if shape not in SHAPE_TYPES:
            return {"ok": False, "error": f"shape must be one of {SHAPE_TYPES}."}
        size = float(args.get("size", 300))
        w = float(args.get("width", size))
        h = float(args.get("height", size))
        default_depth = size * 3 if shape == "corridor" else size
        d = float(args.get("depth", default_depth))
        if min(w, h, d) <= 0:
            return {"ok": False, "error": "width, height, and depth must be positive."}
        faces = build_3d_shape_faces(shape, w, h, d, int(args.get("segments", 12)))
        base_name = str(args.get("name") or shape.replace("_", " ").title())
        jsx = _fill(JSX_SHAPE, ARGS=js_val(args), FACES=js_val(faces), NAME=js_val(base_name), SHAPE=js_val(shape))
        return run_extendscript(jsx, undo_name="3D Shape Builder", label="ae_3d_shape_builder")

    return None
