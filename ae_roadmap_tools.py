#!/usr/bin/env python3
"""
Roadmap Feature Tools (Batch 1+) for the Adobe After Effects MCP Server.
Pure Python + ES3 ExtendScript, zero external dependencies.
"""

import json
from typing import Any, Callable, Dict, List, Optional

from ae_roadmap_3d import ROADMAP_3D_TOOLS, handle_3d_tool
from ae_roadmap_fx import ROADMAP_FX_TOOLS, handle_fx_tool
from ae_roadmap_paths import ROADMAP_PATH_TOOLS, handle_path_tool


def js_val(v: Any) -> str:
    return json.dumps(v)


# ---------------------------------------------------------------------------
# Tool Schemas (Batch 1: Keyframes, Sequencing & Safe Versioning)
# ---------------------------------------------------------------------------

ROADMAP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "ae_version_up_project",
        "description": "Save an incremental version of the current After Effects project (e.g., MyEdit.aep -> MyEdit_v001.aep -> MyEdit_v002.aep) without ever overwriting an existing version file on disk.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "basePath": {
                    "type": "string",
                    "description": "Optional absolute .aep path to use if the current project has never been saved yet.",
                },
                "digits": {
                    "type": "integer",
                    "description": "Minimum zero-padding digits for version numbers (default: 3, e.g. _v001).",
                },
            },
        },
    },
    {
        "name": "ae_get_keyframes",
        "description": "Read and inspect existing keyframes on a layer property (including separated Position X/Y/Z dimensions, or all keyframed Transform properties if propertyPath is omitted), returning exact times, values, interpolation types (LINEAR/BEZIER/HOLD), temporal ease speed/influence handles, and any active expression.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based index."},
                "propertyPath": {
                    "type": "string",
                    "description": "Optional property path (e.g. 'Position', 'Scale', 'Rotation', 'Opacity', 'Effects.Gaussian Blur.Blurriness'). Omit to inspect all keyframed Transform properties.",
                },
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_retime_keyframes",
        "description": "Shift, reverse, or time-scale existing keyframes on a layer property (including separated Position X/Y/Z dimensions) while preserving Bezier ease handles (properly swapping in/out ease and respecting spatial speed sign rules on reverse) and existing expressions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based index."},
                "propertyPath": {
                    "type": "string",
                    "description": "Target property path (e.g. 'Position', 'Scale', 'Rotation', 'Opacity').",
                },
                "offsetSeconds": {
                    "type": "number",
                    "description": "Time shift in seconds (positive moves later, negative moves earlier).",
                },
                "timeScale": {
                    "type": "number",
                    "description": "Duration multiplier (e.g. 0.5 = 2x faster, 2.0 = 2x slower). Must be > 0.",
                },
                "anchor": {
                    "type": "string",
                    "enum": ["first", "center", "last"],
                    "description": "Reference point when scaling duration with timeScale (default: 'first').",
                },
                "reverse": {
                    "type": "boolean",
                    "description": "Reverse keyframe order and properly swap in/out interpolation & ease handles (default: false).",
                },
                "keyIndices": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "Optional subset of 1-based keyframe indices to retime (omit to affect all keyframes on the property).",
                },
            },
            "required": ["layer", "propertyPath"],
        },
    },
    {
        "name": "ae_sequence_layers",
        "description": "Sequence multiple layers back-to-back along the timeline with optional overlap (or gap), uniform clip duration, and automatic smooth opacity crossfade transitions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layers": {
                    "type": "array",
                    "description": "Ordered list of layer names or 1-based indices to sequence. Omit to use selected layers (or all layers top-to-bottom).",
                },
                "startTime": {
                    "type": "number",
                    "description": "Start time in seconds for the first layer (defaults to first layer's current inPoint).",
                },
                "clipDuration": {
                    "type": "number",
                    "description": "Optional uniform duration in seconds to trim each layer to before sequencing.",
                },
                "overlapSeconds": {
                    "type": "number",
                    "description": "Seconds of overlap between consecutive layers (positive = overlap, negative = gap; default: 0).",
                },
                "crossfade": {
                    "type": "boolean",
                    "description": "When overlapSeconds > 0, automatically add smooth opacity crossfade keyframes across each overlap (default: false).",
                },
                "fadeOutOutgoing": {
                    "type": "boolean",
                    "description": "When crossfade is true, also fade the outgoing layer from 100 to 0 during overlap (default: true, works regardless of layer stack order).",
                },
            },
        },
    },
    {
        "name": "ae_audit_comp_layout",
        "description": "Programmatically audit a composition without rendering: detects text/shape clipping outside comp or title-safe margins, unintended layer overlaps, uncentered anchor points, mismatched footage/precomp frame rates, missing footage, expression errors, and empty adjustment layers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "time": {
                    "type": "number",
                    "description": "Timestamp in seconds to evaluate layout bounds (defaults to current comp time).",
                },
                "titleSafePercent": {
                    "type": "number",
                    "description": "Title-safe margin percentage from each edge (default: 10).",
                },
                "anchorTolerancePx": {
                    "type": "number",
                    "description": "Pixels of deviation from bounding-box center before flagging an uncentered anchor point (default: 15).",
                },
                "checkOverlaps": {
                    "type": "boolean",
                    "description": "Detect unintended bounding-box overlaps among non-background visible layers (default: true).",
                },
            },
        },
    },
    {
        "name": "ae_name_my_mess",
        "description": "Inspect unnamed or generic layers (e.g., 'Shape Layer 14', 'Null 3', 'Adjustment Layer 2', 'White Solid 1') by their contents, text, size, and applied effects, then rename them descriptively and assign consistent After Effects label colors—while safely protecting or updating expression references across the comp.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "renameAll": {
                    "type": "boolean",
                    "description": "If true, renames all unlocked layers; if false (default), only renames layers with generic/default AE names.",
                },
                "applyLabelColors": {
                    "type": "boolean",
                    "description": "Assign consistent After Effects label colors by layer role (default: true).",
                },
                "expressionSafety": {
                    "type": "string",
                    "enum": ["update_references", "skip_referenced"],
                    "description": "'update_references' (default) rewrites matching layer('oldName') references inside expressions across the comp; 'skip_referenced' skips renaming any layer referenced by an expression.",
                },
                "dryRun": {
                    "type": "boolean",
                    "description": "Preview proposed renames and label colors without modifying the composition (default: false).",
                },
            },
        },
    },
    {
        "name": "ae_setup_proximity_effector",
        "description": "Build a Center Null + Controller Null distance-falloff focus rig (like macOS Dock / Apple-style UI card picker) where target shapes, cards, or layers automatically scale, fade, pop in Z-depth, or blur based on their distance to Center Null, driven by live Slider & Checkbox Controls.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layers": {
                    "type": "array",
                    "description": "List of layer names or 1-based indices to react to Center Null. Omit to use selected layers (or all non-null/camera/light layers).",
                },
                "centerNullName": {"type": "string", "description": "Name for the focal reference null (default: 'Center Null')."},
                "controllerNullName": {"type": "string", "description": "Name for the scroll/drag parent null (default: 'Controller Null')."},
                "parentToController": {
                    "type": "boolean",
                    "description": "Parent all target layers to Controller Null so moving it drives the effect (default: true).",
                },
                "layoutAxis": {
                    "type": "string",
                    "enum": ["none", "vertical", "horizontal"],
                    "description": "Optionally auto-space target layers evenly along an axis centered on Controller Null (default: 'none').",
                },
                "spacingPx": {
                    "type": "number",
                    "description": "Center-to-center spacing in pixels when layoutAxis is 'vertical' or 'horizontal' (default: 260).",
                },
                "maxDistance": {
                    "type": "number",
                    "description": "Falloff radius in pixels (auto-scales to comp width: ~350 for 1080p, ~700 for 4K if omitted).",
                },
                "minScale": {"type": "number", "description": "Scale % at edge/far distance (default: 70)."},
                "maxScale": {"type": "number", "description": "Scale % when centered on Center Null (default: 100)."},
                "minOpacity": {"type": "number", "description": "Opacity % at edge/far distance (default: 20)."},
                "maxOpacity": {"type": "number", "description": "Opacity % when centered on Center Null (default: 100)."},
                "smoothEase": {
                    "type": "boolean",
                    "description": "Use smooth ease() falloff instead of linear() (default: true; also exposed as a live Checkbox Control on Center Null).",
                },
                "zPopDistance": {
                    "type": "number",
                    "description": "Optional 3D Z-axis pop offset in pixels when focused (e.g. -120 pulls focused 3D card toward camera; default: 0).",
                },
                "maxBlur": {
                    "type": "number",
                    "description": "Optional Gaussian Blur amount at edge/far distance (0 = disabled; e.g. 18 blurs unfocused cards).",
                },
            },
        },
    },
    {
        "name": "ae_create_master_controller",
        "description": "Create (or update) a Master Controller Null with Slider, Color, Checkbox, Angle, or Point Controls and wire target layer properties to them via expressions—either explicitly via `links` or automatically by scanning the comp for matching colors (`autoLinkColors`) or matching effect parameters (`autoLinkEffectParam`).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "controllerName": {"type": "string", "description": "Name for the controller null (default: 'Master Controller')."},
                "controls": {
                    "type": "array",
                    "description": "Controls to create on the null: [{ name: string, type: 'slider'|'color'|'checkbox'|'angle'|'point', value: any }].",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "type": {"type": "string", "enum": ["slider", "color", "checkbox", "angle", "point"]},
                            "value": {},
                        },
                        "required": ["name", "type"],
                    },
                },
                "links": {
                    "type": "array",
                    "description": "Explicit wiring list: [{ layer: nameOrIndex, propertyPath: string, controlName: string, expressionTemplate?: string }]. In expressionTemplate, use CTRL as placeholder (e.g. 'value * (CTRL / 100)').",
                },
                "autoLinkColors": {
                    "type": "array",
                    "description": "Auto-scan all unlocked Shape Fill/Stroke & Effect color properties matching `matchColor` and wire them to `controlName`: [{ controlName: string, matchColor: '#RRGGBB'|[r,g,b], tolerance?: number (default 0.08) }].",
                },
                "autoLinkEffectParam": {
                    "type": "object",
                    "description": "Auto-scan all layers for a matching effect & parameter and wire them to a control: { effectName: string, paramName: string, controlName: string, controlType?: 'slider'|'color'|'checkbox', defaultValue?: any }.",
                },
            },
        },
    },
    {
        "name": "ae_create_pie_chart",
        "description": "Build a 100% native, self-balancing Pie or Donut Chart using Shape Layers, Trim Paths, and a Master Controller Null with per-slice Slider & Color Controls, live Completion %, Radius, Donut Thickness % (100 = solid pie, <100 = donut), Slice Gap, and optional auto-updating percentage labels.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "chartName": {"type": "string", "description": "Base name for the chart & controller (default: 'Pie Chart')."},
                "slices": {
                    "type": "array",
                    "description": "List of slices: [{ label: string, value: number, color?: '#RRGGBB'|[r,g,b] }].",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "value": {"type": "number"},
                            "color": {},
                        },
                        "required": ["label", "value"],
                    },
                },
                "radius": {"type": "number", "description": "Outer chart radius in pixels (default: 220)."},
                "donutThicknessPercent": {
                    "type": "number",
                    "description": "Ring thickness 1..100% (100 = full solid pie chart, 35-45 = modern donut chart; default: 100).",
                },
                "sliceGap": {"type": "number", "description": "Gap percentage between slices 0..5 (default: 0)."},
                "startAngle": {"type": "number", "description": "Starting angle offset in degrees (default: 0, 12 o'clock)."},
                "position": {"type": "array", "items": {"type": "number"}, "description": "Chart center [x, y] (defaults to comp center)."},
                "animateDrawOn": {"type": "boolean", "description": "Animate Completion % slider from 0 to 100 with Easy Ease (default: true)."},
                "drawOnDuration": {"type": "number", "description": "Draw-on duration in seconds (default: 1.2)."},
                "addLabels": {"type": "boolean", "description": "Create live auto-updating percentage text labels (default: true)."},
                "labelMode": {
                    "type": "string",
                    "enum": ["radial", "legend"],
                    "description": "'radial' places labels around each slice's live midpoint; 'legend' stacks them cleanly on the right (default: 'radial').",
                },
            },
        },
    },
    {
        "name": "ae_setup_orbit_rig",
        "description": "Orbit a set of images, cards, or layers around a center object (or Orbit Center Null) while keeping every orbiting layer upright and facing the camera—supports both 2D Ferris-Wheel (circle or ellipse) and 3D Billboard Carousel (tilted 3D ring passing in front of and behind the center object).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layers": {
                    "type": "array",
                    "description": "Layers to orbit around the center. Omit to use selected layers (or all non-rig/non-center visual layers).",
                },
                "mode": {
                    "type": "string",
                    "enum": ["2d", "3d"],
                    "description": "'2d' = Ferris-Wheel circle/ellipse orbit staying upright; '3d' = tilted 3D ring with Orient Towards Camera billboarding (default: '3d').",
                },
                "centerLayer": {
                    "description": "Optional existing layer name or index to orbit around (centers Orbit Center Null on it and excludes it from orbiting).",
                },
                "orbitNullName": {"type": "string", "description": "Name for the orbit controller null (default: 'Orbit Center Null')."},
                "radiusX": {"type": "number", "description": "Horizontal orbit radius in pixels (default: 420)."},
                "radiusY": {
                    "type": "number",
                    "description": "Vertical radius in 2D mode (default: 260 for ellipse) or Z-depth radius in 3D mode (default: 420).",
                },
                "orbitTiltX": {"type": "number", "description": "3D mode only: X-axis tilt of the orbit ring in degrees (default: 15)."},
                "orbitSpeedDegPerSec": {
                    "type": "number",
                    "description": "Continuous rotation speed in degrees/sec (default: 30; set 0 to keyframe Orbit Angle slider manually).",
                },
                "keepUpright": {
                    "type": "boolean",
                    "description": "Keep orbiting images upright / facing the camera (billboard mode, default: true).",
                },
                "depthOpacityMin": {
                    "type": "number",
                    "description": "3D mode only: minimum opacity % when a card swings to the back of the orbit (default: 100 = no dimming; e.g. 45 dims rear cards).",
                },
                "ensureCamera": {
                    "type": "boolean",
                    "description": "3D mode only: automatically create a 50mm Camera if the comp does not already have one (default: true).",
                },
            },
        },
    },
] + ROADMAP_3D_TOOLS + ROADMAP_FX_TOOLS + ROADMAP_PATH_TOOLS

def handle_roadmap_tool(
    name: str,
    args: Dict[str, Any],
    run_extendscript: Callable[..., Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Execute a roadmap tool, or return None if `name` is not handled here."""

    if name == "ae_version_up_project":
        digits = max(1, min(6, int(args.get("digits", 3))))
        base_path = args.get("basePath")
        if base_path is not None and not str(base_path).strip():
            return {"ok": False, "error": "basePath cannot be empty whitespace."}

        jsx = f"""
        var args = {js_val(args)};
        var minDigits = {js_val(digits)};
        if (!app.project) throw new Error("No open project to version up.");

        var curFile = app.project.file;
        var prevPath = curFile ? curFile.fsName : null;
        var targetFile = curFile;
        if (!targetFile) {{
            if (!args.basePath) {{
                throw new Error("Current project has never been saved. Provide `basePath` (e.g. 'C:/projects/MyEdit.aep') or save it once first.");
            }}
            targetFile = new File(String(args.basePath));
        }}

        function padNum(n, width) {{
            var s = String(n);
            while (s.length < width) s = "0" + s;
            return s;
        }}

        var folder = targetFile.parent;
        if (folder && !folder.exists) folder.create();
        var fullName = decodeURI(targetFile.name);
        var ext = ".aep";
        var stem = fullName;
        var extMatch = fullName.match(/^(.*?)(\\.aepx?)$/i);
        if (extMatch) {{
            stem = extMatch[1];
            ext = extMatch[2];
        }}

        var sep = "_v";
        var baseStem = stem;
        var nextVer = 1;
        var padWidth = minDigits;
        // Require delimiter before 'v' (e.g. MyEdit_v001, MyEdit-v2, MyEdit v3) so names like 'MyMov1' aren't misread
        var match = stem.match(/^(.+?)([_\\s-]+v)(\\d+)$/i);
        if (match) {{
            baseStem = match[1];
            sep = match[2];
            nextVer = parseInt(match[3], 10) + 1;
            if (match[3].length > padWidth) padWidth = match[3].length;
        }} else {{
            var bareMatch = stem.match(/^(v)(\\d+)$/i);
            if (bareMatch) {{
                baseStem = "";
                sep = bareMatch[1];
                nextVer = parseInt(bareMatch[2], 10) + 1;
                if (bareMatch[2].length > padWidth) padWidth = bareMatch[2].length;
            }}
        }}

        var candidate = null;
        var guard = 0;
        while (guard < 9999) {{
            var candName = baseStem + sep + padNum(nextVer, padWidth) + ext;
            candidate = new File(folder.fsName + "/" + candName);
            if (!candidate.exists) break;
            nextVer++;
            guard++;
        }}

        app.project.save(candidate);
        return {{
            previousFile: prevPath,
            newFile: app.project.file ? app.project.file.fsName : candidate.fsName,
            versionNumber: nextVer
        }};
        """
        return run_extendscript(jsx, label="ae_version_up_project")

    if name == "ae_get_keyframes":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);

        function interpName(code) {{
            if (code === KeyframeInterpolationType.LINEAR) return "LINEAR";
            if (code === KeyframeInterpolationType.BEZIER) return "BEZIER";
            if (code === KeyframeInterpolationType.HOLD) return "HOLD";
            return String(code);
        }}

        function readPropKeys(prop) {{
            var keys = [];
            for (var k = 1; k <= prop.numKeys; k++) {{
                var entry = {{
                    index: k,
                    time: Number(prop.keyTime(k).toFixed(4)),
                    value: prop.keyValue(k),
                    inInterpolation: interpName(prop.keyInInterpolationType(k)),
                    outInterpolation: interpName(prop.keyOutInterpolationType(k))
                }};
                try {{
                    var inE = prop.keyInTemporalEase(k);
                    var outE = prop.keyOutTemporalEase(k);
                    var inList = [], outList = [];
                    for (var i = 0; i < inE.length; i++) {{
                        inList.push({{ speed: Number(inE[i].speed.toFixed(4)), influence: Number(inE[i].influence.toFixed(4)) }});
                    }}
                    for (var j = 0; j < outE.length; j++) {{
                        outList.push({{ speed: Number(outE[j].speed.toFixed(4)), influence: Number(outE[j].influence.toFixed(4)) }});
                    }}
                    entry.inTemporalEase = inList;
                    entry.outTemporalEase = outList;
                }} catch (_) {{}}
                try {{
                    entry.roving = Boolean(prop.keyRoving(k));
                }} catch (_) {{}}
                keys.push(entry);
            }}
            return {{
                property: prop.name,
                matchName: prop.matchName,
                numKeys: prop.numKeys,
                expression: prop.expression || "",
                expressionEnabled: Boolean(prop.expressionEnabled),
                keyframes: keys
            }};
        }}

        if (args.propertyPath) {{
            var prop = __agyResolveProperty(lyr, args.propertyPath);
            if (prop.dimensionsSeparated) {{
                var sepProps = [];
                var trGrp = lyr.property("ADBE Transform Group");
                var dimMatchNames = ["ADBE Position_0", "ADBE Position_1", "ADBE Position_2"];
                for (var dm = 0; dm < dimMatchNames.length; dm++) {{
                    try {{
                        var dp = trGrp.property(dimMatchNames[dm]);
                        if (dp && (dm < 2 || lyr.threeDLayer)) {{
                            sepProps.push(readPropKeys(dp));
                        }}
                    }} catch (_) {{}}
                }}
                return {{
                    layer: lyr.name,
                    property: prop.name,
                    dimensionsSeparated: true,
                    dimensions: sepProps
                }};
            }}
            var out = readPropKeys(prop);
            out.layer = lyr.name;
            return out;
        }}

        var tr = lyr.property("ADBE Transform Group");
        var animated = [];
        if (tr) {{
            for (var p = 1; p <= tr.numProperties; p++) {{
                var sub = tr.property(p);
                try {{
                    if (!sub.dimensionsSeparated && sub.numKeys && sub.numKeys > 0) {{
                        animated.push(readPropKeys(sub));
                    }}
                }} catch (_) {{}}
            }}
        }}
        return {{
            layer: lyr.name,
            animatedTransformCount: animated.length,
            properties: animated
        }};
        """
        return run_extendscript(jsx, label="ae_get_keyframes")

    if name == "ae_retime_keyframes":
        time_scale = args.get("timeScale")
        if time_scale is not None and float(time_scale) <= 0:
            return {"ok": False, "error": "timeScale must be strictly greater than 0."}

        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var rootProp = __agyResolveProperty(lyr, args.propertyPath);

        function clampInf(v) {{
            return Math.max(0.1, Math.min(100.0, Number(v)));
        }}

        function retimeSingleProp(prop) {{
            if (!prop.canVaryOverTime || prop.numKeys === 0) {{
                return null;
            }}
            var targetSet = {{}};
            var targetIndices = [];
            if (args.keyIndices && args.keyIndices.length > 0) {{
                for (var i = 0; i < args.keyIndices.length; i++) {{
                    var ki = parseInt(args.keyIndices[i], 10);
                    if (ki >= 1 && ki <= prop.numKeys && !targetSet[ki]) {{
                        targetSet[ki] = true;
                        targetIndices.push(ki);
                    }}
                }}
                targetIndices.sort(function(a, b) {{ return a - b; }});
            }} else {{
                for (var k = 1; k <= prop.numKeys; k++) {{
                    targetSet[k] = true;
                    targetIndices.push(k);
                }}
            }}
            if (targetIndices.length === 0) return null;

            var isSpatial = (
                prop.propertyValueType === PropertyValueType.TwoD_SPATIAL ||
                prop.propertyValueType === PropertyValueType.ThreeD_SPATIAL
            );
            var savedExpr = prop.expression || "";
            var savedExprEnabled = Boolean(prop.expressionEnabled);

            var snap = [];
            for (var s = 0; s < targetIndices.length; s++) {{
                var idx = targetIndices[s];
                var item = {{
                    origIndex: idx,
                    time: prop.keyTime(idx),
                    value: prop.keyValue(idx),
                    inInterp: prop.keyInInterpolationType(idx),
                    outInterp: prop.keyOutInterpolationType(idx),
                    inEase: null,
                    outEase: null,
                    inSpatial: null,
                    outSpatial: null,
                    roving: false
                }};
                try {{ item.inEase = prop.keyInTemporalEase(idx); }} catch (_) {{}}
                try {{ item.outEase = prop.keyOutTemporalEase(idx); }} catch (_) {{}}
                if (isSpatial) {{
                    try {{
                        item.inSpatial = prop.keyInSpatialTangent(idx);
                        item.outSpatial = prop.keyOutSpatialTangent(idx);
                        item.roving = prop.keyRoving(idx);
                    }} catch (_) {{}}
                }}
                snap.push(item);
            }}

            var tFirst = snap[0].time;
            var tLast = snap[snap.length - 1].time;
            var tCenter = (tFirst + tLast) / 2.0;
            var anchorMode = String(args.anchor || "first").toLowerCase();
            var tAnchor = (anchorMode === "last") ? tLast : (anchorMode === "center" ? tCenter : tFirst);
            var scaleVal = (args.timeScale !== undefined && args.timeScale !== null) ? Number(args.timeScale) : 1.0;
            var offsetVal = (args.offsetSeconds !== undefined && args.offsetSeconds !== null) ? Number(args.offsetSeconds) : 0.0;
            var doReverse = Boolean(args.reverse);

            var transformed = [];
            for (var m = 0; m < snap.length; m++) {{
                var src = snap[m];
                var newTime = src.time;
                if (doReverse) {{
                    newTime = tFirst + (tLast - src.time);
                }}
                newTime = tAnchor + (newTime - tAnchor) * scaleVal + offsetVal;

                var newInInterp = src.inInterp;
                var newOutInterp = src.outInterp;
                var newInEase = src.inEase;
                var newOutEase = src.outEase;
                var newInSpatial = src.inSpatial;
                var newOutSpatial = src.outSpatial;

                if (doReverse) {{
                    newInInterp = src.outInterp;
                    newOutInterp = src.inInterp;
                    // For spatial properties, AE temporal ease speed is always non-negative scalar magnitude;
                    // for non-spatial properties, negate speed when reversing direction.
                    if (src.outEase) {{
                        newInEase = [];
                        for (var a = 0; a < src.outEase.length; a++) {{
                            var spdIn = isSpatial ? (Math.abs(src.outEase[a].speed) / scaleVal) : (-src.outEase[a].speed / scaleVal);
                            newInEase.push(new KeyframeEase(spdIn, clampInf(src.outEase[a].influence)));
                        }}
                    }}
                    if (src.inEase) {{
                        newOutEase = [];
                        for (var b = 0; b < src.inEase.length; b++) {{
                            var spdOut = isSpatial ? (Math.abs(src.inEase[b].speed) / scaleVal) : (-src.inEase[b].speed / scaleVal);
                            newOutEase.push(new KeyframeEase(spdOut, clampInf(src.inEase[b].influence)));
                        }}
                    }}
                    newInSpatial = src.outSpatial;
                    newOutSpatial = src.inSpatial;
                }} else if (scaleVal !== 1.0) {{
                    if (src.inEase) {{
                        newInEase = [];
                        for (var c = 0; c < src.inEase.length; c++) {{
                            var sIn = isSpatial ? (Math.abs(src.inEase[c].speed) / scaleVal) : (src.inEase[c].speed / scaleVal);
                            newInEase.push(new KeyframeEase(sIn, clampInf(src.inEase[c].influence)));
                        }}
                    }}
                    if (src.outEase) {{
                        newOutEase = [];
                        for (var d = 0; d < src.outEase.length; d++) {{
                            var sOut = isSpatial ? (Math.abs(src.outEase[d].speed) / scaleVal) : (src.outEase[d].speed / scaleVal);
                            newOutEase.push(new KeyframeEase(sOut, clampInf(src.outEase[d].influence)));
                        }}
                    }}
                }}

                transformed.push({{
                    time: newTime,
                    value: src.value,
                    inInterp: newInInterp,
                    outInterp: newOutInterp,
                    inEase: newInEase,
                    outEase: newOutEase,
                    inSpatial: newInSpatial,
                    outSpatial: newOutSpatial,
                    roving: src.roving
                }});
            }}

            for (var r = targetIndices.length - 1; r >= 0; r--) {{
                prop.removeKey(targetIndices[r]);
            }}
            var rTimes = [], rVals = [];
            for (var w = 0; w < transformed.length; w++) {{
                rTimes.push(transformed[w].time);
                rVals.push(transformed[w].value);
            }}
            if (rTimes.length > 1) {{
                prop.setValuesAtTimes(rTimes, rVals);
            }} else if (rTimes.length === 1) {{
                prop.setValueAtTime(rTimes[0], rVals[0]);
            }}
            for (var u = 0; u < transformed.length; u++) {{
                var kf = transformed[u];
                var kIdx = prop.nearestKeyIndex(kf.time);
                try {{
                    prop.setInterpolationTypeAtKey(kIdx, kf.inInterp, kf.outInterp);
                }} catch (_) {{}}
                if (kf.inEase && kf.outEase && (kf.inInterp === KeyframeInterpolationType.BEZIER || kf.outInterp === KeyframeInterpolationType.BEZIER)) {{
                    try {{
                        prop.setTemporalEaseAtKey(kIdx, kf.inEase, kf.outEase);
                    }} catch (_) {{}}
                }}
                if (isSpatial && kf.inSpatial && kf.outSpatial) {{
                    try {{ prop.setSpatialTangentsAtKey(kIdx, kf.inSpatial, kf.outSpatial); }} catch (_) {{}}
                }}
                if (isSpatial && kf.roving && kIdx > 1 && kIdx < prop.numKeys) {{
                    try {{ prop.setRovingAtKey(kIdx, true); }} catch (_) {{}}
                }}
            }}

            if (savedExpr) {{
                try {{
                    prop.expression = savedExpr;
                    prop.expressionEnabled = savedExprEnabled;
                }} catch (_) {{}}
            }}

            var newTimes = [];
            for (var outI = 1; outI <= prop.numKeys; outI++) {{
                newTimes.push(Number(prop.keyTime(outI).toFixed(4)));
            }}
            return {{
                property: prop.name,
                affectedCount: transformed.length,
                keyframeTimes: newTimes
            }};
        }}

        if (rootProp.dimensionsSeparated) {{
            var trGrp = lyr.property("ADBE Transform Group");
            var dimNames = ["ADBE Position_0", "ADBE Position_1", "ADBE Position_2"];
            var dimResults = [];
            for (var dn = 0; dn < dimNames.length; dn++) {{
                try {{
                    var dp = trGrp.property(dimNames[dn]);
                    if (dp && (dn < 2 || lyr.threeDLayer) && dp.numKeys > 0) {{
                        var dr = retimeSingleProp(dp);
                        if (dr) dimResults.push(dr);
                    }}
                }} catch (_) {{}}
            }}
            if (dimResults.length === 0) {{
                throw new Error("Separated dimensions on '" + rootProp.name + "' have no keyframes to retime.");
            }}
            return {{
                layer: lyr.name,
                property: rootProp.name,
                dimensionsSeparated: true,
                reversed: Boolean(args.reverse),
                timeScale: (args.timeScale !== undefined && args.timeScale !== null) ? Number(args.timeScale) : 1.0,
                offsetSeconds: (args.offsetSeconds !== undefined && args.offsetSeconds !== null) ? Number(args.offsetSeconds) : 0.0,
                dimensions: dimResults
            }};
        }}

        var singleRes = retimeSingleProp(rootProp);
        if (!singleRes) {{
            throw new Error("Property '" + rootProp.name + "' has no keyframes to retime.");
        }}
        singleRes.layer = lyr.name;
        singleRes.reversed = Boolean(args.reverse);
        singleRes.timeScale = (args.timeScale !== undefined && args.timeScale !== null) ? Number(args.timeScale) : 1.0;
        singleRes.offsetSeconds = (args.offsetSeconds !== undefined && args.offsetSeconds !== null) ? Number(args.offsetSeconds) : 0.0;
        return singleRes;
        """
        return run_extendscript(jsx, undo_name="Retime Keyframes", label="ae_retime_keyframes")

    if name == "ae_sequence_layers":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var targets = [];
        if (args.layers && args.layers.length > 0) {{
            for (var i = 0; i < args.layers.length; i++) {{
                targets.push(__agyFindLayer(comp, args.layers[i]));
            }}
        }} else if (comp.selectedLayers && comp.selectedLayers.length > 0) {{
            for (var s = 0; s < comp.selectedLayers.length; s++) targets.push(comp.selectedLayers[s]);
        }} else {{
            for (var j = 1; j <= comp.numLayers; j++) targets.push(comp.layer(j));
        }}

        var unlockedTargets = [];
        var skippedLocked = [];
        for (var tIdx = 0; tIdx < targets.length; tIdx++) {{
            if (targets[tIdx].locked) {{
                skippedLocked.push(targets[tIdx].name);
            }} else {{
                unlockedTargets.push(targets[tIdx]);
            }}
        }}
        if (unlockedTargets.length === 0) throw new Error("No unlocked layers found to sequence.");

        var overlap = (args.overlapSeconds !== undefined && args.overlapSeconds !== null) ? Number(args.overlapSeconds) : 0.0;
        var clipDur = (args.clipDuration !== undefined && args.clipDuration !== null && Number(args.clipDuration) > 0) ? Number(args.clipDuration) : null;
        var doCrossfade = Boolean(args.crossfade) && overlap > 0;
        // Default fadeOutOutgoing to true so crossfades always work regardless of top-to-bottom vs bottom-to-top layer order
        var fadeOutPrev = (args.fadeOutOutgoing === undefined || args.fadeOutOutgoing === null) ? true : Boolean(args.fadeOutOutgoing);
        var cursor = (args.startTime !== undefined && args.startTime !== null) ? Number(args.startTime) : unlockedTargets[0].inPoint;

        function setEaseKey(prop, t) {{
            try {{
                var ki = prop.nearestKeyIndex(t);
                var e = [new KeyframeEase(0, 65)];
                prop.setInterpolationTypeAtKey(ki, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
                prop.setTemporalEaseAtKey(ki, e, e);
            }} catch (_) {{}}
        }}

        var sequenced = [];
        for (var k = 0; k < unlockedTargets.length; k++) {{
            var lyr = unlockedTargets[k];
            var curDur = clipDur ? clipDur : Math.max(comp.frameDuration, lyr.outPoint - lyr.inPoint);
            var delta = cursor - lyr.inPoint;
            lyr.startTime = lyr.startTime + delta;
            if (clipDur) {{
                lyr.outPoint = lyr.inPoint + curDur;
            }}

            // Clamp positive overlap so cursor never moves backwards past this layer's inPoint
            var effectiveOverlap = (overlap > 0) ? Math.min(overlap, Math.max(0, curDur - comp.frameDuration)) : overlap;

            if (doCrossfade && k > 0 && effectiveOverlap > 0) {{
                var prevLyr = unlockedTargets[k - 1];
                var actualOverlap = Math.max(0, Math.min(effectiveOverlap, prevLyr.outPoint - lyr.inPoint, curDur * 0.5));
                if (actualOverlap > 0) {{
                    try {{
                        var op = lyr.property("ADBE Transform Group").property("ADBE Opacity");
                        op.setValueAtTime(lyr.inPoint, 0);
                        op.setValueAtTime(lyr.inPoint + actualOverlap, 100);
                        setEaseKey(op, lyr.inPoint);
                        setEaseKey(op, lyr.inPoint + actualOverlap);
                    }} catch (_) {{}}
                    if (fadeOutPrev) {{
                        try {{
                            var prevOp = prevLyr.property("ADBE Transform Group").property("ADBE Opacity");
                            var fadeStart = Math.max(prevLyr.inPoint, prevLyr.outPoint - actualOverlap);
                            prevOp.setValueAtTime(fadeStart, 100);
                            prevOp.setValueAtTime(prevLyr.outPoint, 0);
                            setEaseKey(prevOp, fadeStart);
                            setEaseKey(prevOp, prevLyr.outPoint);
                        }} catch (_) {{}}
                    }}
                }}
            }}

            sequenced.push({{
                index: lyr.index,
                name: lyr.name,
                inPoint: Number(lyr.inPoint.toFixed(4)),
                outPoint: Number(lyr.outPoint.toFixed(4))
            }});
            cursor = lyr.outPoint - effectiveOverlap;
        }}

        return {{
            sequencedCount: sequenced.length,
            skippedLocked: skippedLocked,
            overlapSeconds: overlap,
            crossfade: doCrossfade,
            fadeOutOutgoing: fadeOutPrev,
            totalEndTime: sequenced.length > 0 ? sequenced[sequenced.length - 1].outPoint : 0,
            layers: sequenced
        }};
        """
        return run_extendscript(jsx, undo_name="Sequence Layers", label="ae_sequence_layers")

    if name == "ae_audit_comp_layout":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var t = (args.time !== undefined && args.time !== null) ? Number(args.time) : comp.time;
        var safePct = (args.titleSafePercent !== undefined && args.titleSafePercent !== null) ? Number(args.titleSafePercent) : 10.0;
        var ancTol = (args.anchorTolerancePx !== undefined && args.anchorTolerancePx !== null) ? Number(args.anchorTolerancePx) : 15.0;
        var doOverlaps = (args.checkOverlaps === undefined) ? true : Boolean(args.checkOverlaps);

        var safeX = comp.width * (safePct / 100.0);
        var safeY = comp.height * (safePct / 100.0);
        var issues = [];
        var activeBounds = [];

        function walkExprErrors(propOrGrp, layerName, depth) {{
            if (depth > 5) return;
            if (propOrGrp.numProperties !== undefined && propOrGrp.numProperties > 0) {{
                for (var i = 1; i <= propOrGrp.numProperties; i++) {{
                    try {{ walkExprErrors(propOrGrp.property(i), layerName, depth + 1); }} catch (_) {{}}
                }}
            }} else {{
                try {{
                    if (propOrGrp.expressionError && propOrGrp.expressionError.length > 0) {{
                        issues.push({{
                            severity: "error",
                            type: "expression_error",
                            layer: layerName,
                            property: propOrGrp.name,
                            message: String(propOrGrp.expressionError)
                        }});
                    }}
                }} catch (_) {{}}
            }}
        }}

        function getCompPos2D(lyr, evalTime) {{
            var cur = lyr;
            var px = 0, py = 0;
            var guard = 0;
            var chain = [];
            while (cur && guard < 16) {{
                chain.push(cur);
                cur = cur.parent;
                guard++;
            }}
            // Compute world-space 2D transform from root parent down to layer
            var x = 0, y = 0, sx = 1, sy = 1, rotRad = 0;
            for (var c = chain.length - 1; c >= 0; c--) {{
                var node = chain[c];
                var tr = node.property("ADBE Transform Group");
                if (!tr) continue;
                var pProp = tr.property("ADBE Position");
                var posVal;
                if (pProp.dimensionsSeparated) {{
                    posVal = [
                        tr.property("ADBE Position_0").valueAtTime(evalTime, false),
                        tr.property("ADBE Position_1").valueAtTime(evalTime, false)
                    ];
                }} else {{
                    posVal = pProp.valueAtTime(evalTime, false);
                }}
                var ancVal = tr.property("ADBE Anchor Point").valueAtTime(evalTime, false);
                var scVal = tr.property("ADBE Scale").valueAtTime(evalTime, false);
                var rVal = tr.property("ADBE Rotate Z") ? (tr.property("ADBE Rotate Z").valueAtTime(evalTime, false) * Math.PI / 180.0) : 0;

                if (c === chain.length - 1) {{
                    x = posVal[0];
                    y = posVal[1];
                }} else {{
                    var lx = posVal[0];
                    var ly = posVal[1];
                    var sdx = lx * sx;
                    var sdy = ly * sy;
                    x += sdx * Math.cos(rotRad) - sdy * Math.sin(rotRad);
                    y += sdx * Math.sin(rotRad) + sdy * Math.cos(rotRad);
                }}
                sx *= (scVal[0] / 100.0);
                sy *= (scVal[1] / 100.0);
                rotRad += rVal;
                if (c > 0) {{
                    // Shift origin by parent's anchor point in scaled/rotated parent space
                    var ax = -ancVal[0] * sx;
                    var ay = -ancVal[1] * sy;
                    x += ax * Math.cos(rotRad) - ay * Math.sin(rotRad);
                    y += ax * Math.sin(rotRad) + ay * Math.cos(rotRad);
                }}
            }}
            return {{ x: x, y: y, sx: sx, sy: sy, rotRad: rotRad }};
        }}

        for (var i = 1; i <= comp.numLayers; i++) {{
            var lyr = comp.layer(i);
            walkExprErrors(lyr, lyr.name, 0);

            // Check missing footage or FPS mismatch
            if (lyr instanceof AVLayer && lyr.source) {{
                if (lyr.source instanceof FootageItem) {{
                    if (lyr.source.footageMissing) {{
                        issues.push({{
                            severity: "error",
                            type: "missing_footage",
                            layer: lyr.name,
                            message: "Footage source is missing on disk."
                        }});
                    }} else if (lyr.source.hasVideo && lyr.source.frameRate > 0 && Math.abs(lyr.source.frameRate - comp.frameRate) > 0.1) {{
                        issues.push({{
                            severity: "warning",
                            type: "fps_mismatch",
                            layer: lyr.name,
                            message: "Footage FPS (" + Number(lyr.source.frameRate.toFixed(2)) + ") differs from comp FPS (" + Number(comp.frameRate.toFixed(2)) + ")."
                        }});
                    }}
                }} else if (lyr.source instanceof CompItem) {{
                    if (Math.abs(lyr.source.frameRate - comp.frameRate) > 0.1) {{
                        issues.push({{
                            severity: "warning",
                            type: "fps_mismatch",
                            layer: lyr.name,
                            message: "Precomp FPS (" + Number(lyr.source.frameRate.toFixed(2)) + ") differs from comp FPS (" + Number(comp.frameRate.toFixed(2)) + ")."
                        }});
                    }}
                }}
            }}

            // Check empty adjustment layer
            if (lyr.adjustmentLayer && lyr.enabled) {{
                var fxGrp = lyr.property("ADBE Effect Parade");
                if (!fxGrp || fxGrp.numProperties === 0) {{
                    issues.push({{
                        severity: "info",
                        type: "empty_adjustment_layer",
                        layer: lyr.name,
                        message: "Adjustment layer has no effects applied."
                    }});
                }}
            }}

            // Skip non-visual, hidden, out-of-range (outPoint is exclusive in AE), adjustment, or null layers for spatial checks
            var isVisual = (lyr instanceof TextLayer) || (lyr instanceof ShapeLayer) || (lyr instanceof AVLayer && !lyr.nullLayer && !lyr.adjustmentLayer);
            if (!isVisual || !lyr.enabled || t < lyr.inPoint || t >= lyr.outPoint) continue;
            if (typeof lyr.sourceRectAtTime !== "function") continue;

            var rect = lyr.sourceRectAtTime(t, false);
            if (!rect || rect.width <= 0 || rect.height <= 0) continue;

            var tr = lyr.property("ADBE Transform Group");
            var anc = tr.property("ADBE Anchor Point").valueAtTime(t, false);
            var rectCx = rect.left + rect.width / 2.0;
            var rectCy = rect.top + rect.height / 2.0;
            var ancDist = Math.sqrt(Math.pow(anc[0] - rectCx, 2) + Math.pow(anc[1] - rectCy, 2));

            // Check uncentered anchor point on text & shape layers
            if ((lyr instanceof TextLayer || lyr instanceof ShapeLayer) && ancDist > ancTol) {{
                issues.push({{
                    severity: "info",
                    type: "uncentered_anchor",
                    layer: lyr.name,
                    deviationPx: Number(ancDist.toFixed(1)),
                    message: "Anchor point is " + Number(ancDist.toFixed(1)) + "px away from visual center (run ae_center_anchor_point)."
                }});
            }}

            // Transform all 4 corners through full scale + rotation so rotated/flipped/parented layers report accurate bounds
            var xf = getCompPos2D(lyr, t);
            var cosR = Math.cos(xf.rotRad);
            var sinR = Math.sin(xf.rotRad);
            var corners = [
                [rect.left - anc[0], rect.top - anc[1]],
                [rect.left + rect.width - anc[0], rect.top - anc[1]],
                [rect.left + rect.width - anc[0], rect.top + rect.height - anc[1]],
                [rect.left - anc[0], rect.top + rect.height - anc[1]]
            ];
            var left = 1e9, top = 1e9, right = -1e9, bottom = -1e9;
            for (var ci = 0; ci < 4; ci++) {{
                var sxp = corners[ci][0] * xf.sx;
                var syp = corners[ci][1] * xf.sy;
                var wx = xf.x + (sxp * cosR - syp * sinR);
                var wy = xf.y + (sxp * sinR + syp * cosR);
                if (wx < left) left = wx;
                if (wx > right) right = wx;
                if (wy < top) top = wy;
                if (wy > bottom) bottom = wy;
            }}
            var w = right - left;
            var h = bottom - top;

            var isFullFrameBg = (w >= comp.width * 0.9 && h >= comp.height * 0.9);
            if (!isFullFrameBg) {{
                if (left < 0 || top < 0 || right > comp.width || bottom > comp.height) {{
                    issues.push({{
                        severity: "warning",
                        type: "out_of_bounds",
                        layer: lyr.name,
                        bounds: [Number(left.toFixed(1)), Number(top.toFixed(1)), Number(right.toFixed(1)), Number(bottom.toFixed(1))],
                        message: "Layer extends outside the composition frame."
                    }});
                }} else if ((lyr instanceof TextLayer) && (left < safeX || top < safeY || right > (comp.width - safeX) || bottom > (comp.height - safeY))) {{
                    issues.push({{
                        severity: "info",
                        type: "outside_title_safe",
                        layer: lyr.name,
                        bounds: [Number(left.toFixed(1)), Number(top.toFixed(1)), Number(right.toFixed(1)), Number(bottom.toFixed(1))],
                        message: "Text layer crosses the " + safePct + "% title-safe margin."
                    }});
                }}

                if (doOverlaps) {{
                    activeBounds.push({{
                        index: lyr.index,
                        name: lyr.name,
                        parentIdx: lyr.parent ? lyr.parent.index : null,
                        left: left,
                        top: top,
                        right: right,
                        bottom: bottom,
                        area: w * h
                    }});
                }}
            }}
        }}

        if (doOverlaps && activeBounds.length > 1) {{
            for (var a = 0; a < activeBounds.length; a++) {{
                for (var b = a + 1; b < activeBounds.length; b++) {{
                    var A = activeBounds[a];
                    var B = activeBounds[b];
                    // Skip parent-child pairs (e.g. text + auto-background box)
                    if (A.parentIdx === B.index || B.parentIdx === A.index) continue;
                    var ix = Math.max(0, Math.min(A.right, B.right) - Math.max(A.left, B.left));
                    var iy = Math.max(0, Math.min(A.bottom, B.bottom) - Math.max(A.top, B.top));
                    var interArea = ix * iy;
                    if (interArea > 0) {{
                        var minArea = Math.min(A.area, B.area);
                        var pct = (minArea > 0) ? (interArea / minArea) * 100.0 : 0;
                        if (pct >= 15.0) {{
                            issues.push({{
                                severity: "warning",
                                type: "layer_overlap",
                                layers: [A.name, B.name],
                                overlapPercent: Number(pct.toFixed(1)),
                                message: "Layers '" + A.name + "' and '" + B.name + "' overlap by " + Number(pct.toFixed(1)) + "%."
                            }});
                        }}
                    }}
                }}
            }}
        }}

        var penalty = 0;
        for (var q = 0; q < issues.length; q++) {{
            if (issues[q].severity === "error") penalty += 20;
            else if (issues[q].severity === "warning") penalty += 8;
            else penalty += 3;
        }}
        var score = Math.max(0, 100 - penalty);
        return {{
            compName: comp.name,
            evaluatedTime: Number(t.toFixed(4)),
            numLayers: comp.numLayers,
            healthScore: score,
            issueCount: issues.length,
            issues: issues
        }};
        """
        return run_extendscript(jsx, label="ae_audit_comp_layout")

    if name == "ae_name_my_mess":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var renameAll = Boolean(args.renameAll);
        var applyColors = (args.applyLabelColors === undefined) ? true : Boolean(args.applyLabelColors);
        var exprSafety = String(args.expressionSafety || "update_references").toLowerCase();
        var dryRun = Boolean(args.dryRun);

        // 1. Collect all expressions across the comp to find referenced layer names
        var exprProps = [];
        var referencedNames = {{}};
        function collectExprs(propOrGrp, depth) {{
            if (depth > 6) return;
            if (propOrGrp.numProperties !== undefined && propOrGrp.numProperties > 0) {{
                for (var i = 1; i <= propOrGrp.numProperties; i++) {{
                    try {{ collectExprs(propOrGrp.property(i), depth + 1); }} catch (_) {{}}
                }}
            }} else {{
                try {{
                    if (propOrGrp.expression && propOrGrp.expression.length > 0) {{
                        exprProps.push(propOrGrp);
                        var ex = propOrGrp.expression;
                        var re = /layer\\s*\\(\\s*["']([^"']+)["']\\s*\\)/g;
                        var m;
                        while ((m = re.exec(ex)) !== null) {{
                            referencedNames[m[1]] = true;
                        }}
                    }}
                }} catch (_) {{}}
            }}
        }}
        for (var eIdx = 1; eIdx <= comp.numLayers; eIdx++) {{
            collectExprs(comp.layer(eIdx), 0);
        }}

        function isGenericName(nm) {{
            return /^(Shape Layer|Adjustment Layer|Null|Camera|Light|Text Layer|Solid|Black Solid|White Solid|Gray Solid|Red Solid|Blue Solid|Dark Gray Solid|Medium Gray Solid|Light Gray Solid|Deep Red Solid|Layer)(\\s+\\d+)?(\\s+copy(\\s+\\d+)?)?$/i.test(nm.replace(/^\\s+|\\s+$/g, ""));
        }}

        function cleanToken(str, maxLen) {{
            var cleaned = String(str || "")
                .replace(/[\\r\\n\\t]+/g, " ")
                .replace(/[^A-Za-z0-9\\s_-]/g, "")
                .replace(/^\\s+|\\s+$/g, "")
                .replace(/\\s+/g, "_");
            if (cleaned.length > maxLen) cleaned = cleaned.substring(0, maxLen);
            return cleaned;
        }}

        function inferRoleAndName(lyr) {{
            // AE standard label indices: 1=Red, 2=Yellow, 3=Aqua, 5=Lavender, 8=Blue, 9=Green, 10=Purple, 11=Orange, 13=Fuchsia
            if (lyr instanceof CameraLayer) return {{ base: "CAM_Main", label: 13 }};
            if (lyr instanceof LightLayer) return {{ base: "LIGHT_Scene", label: 2 }};
            if (lyr.nullLayer) return {{ base: "CTRL_Null", label: 1 }};
            if (lyr.adjustmentLayer) {{
                var fxG = lyr.property("ADBE Effect Parade");
                if (fxG && fxG.numProperties > 0) {{
                    var fxTok = cleanToken(fxG.property(1).name, 18);
                    return {{ base: "ADJ_" + (fxTok || "FX"), label: 5 }};
                }}
                return {{ base: "ADJ_Grade", label: 5 }};
            }}
            if (lyr instanceof TextLayer) {{
                var rawTxt = "";
                try {{ rawTxt = lyr.property("ADBE Text Properties").property("ADBE Text Document").value.text; }} catch (_) {{}}
                var txtTok = cleanToken(rawTxt, 20);
                return {{ base: "TXT_" + (txtTok || "Title"), label: 11 }};
            }}
            if (lyr instanceof ShapeLayer) {{
                var shapeKind = "Shape";
                try {{
                    var rv = lyr.property("ADBE Root Vectors Group");
                    if (rv && rv.numProperties > 0) {{
                        var first = rv.property(1);
                        var mn = first.matchName || "";
                        if (mn.indexOf("Ellipse") !== -1) shapeKind = "Circle";
                        else if (mn.indexOf("Rect") !== -1) shapeKind = "Box";
                        else if (mn.indexOf("Star") !== -1) shapeKind = "Star";
                        else if (mn.indexOf("Group") !== -1 && first.numProperties > 0) {{
                            var inner = first.property("ADBE Vectors Group");
                            if (inner && inner.numProperties > 0) {{
                                var imn = inner.property(1).matchName || "";
                                if (imn.indexOf("Ellipse") !== -1) shapeKind = "Circle";
                                else if (imn.indexOf("Rect") !== -1) shapeKind = "Box";
                                else if (imn.indexOf("Star") !== -1) shapeKind = "Star";
                                else if (imn.indexOf("Shape - Group") !== -1) shapeKind = "Path";
                            }}
                        }}
                    }}
                }} catch (_) {{}}
                return {{ base: "SHP_" + shapeKind, label: 8 }};
            }}
            if (lyr instanceof AVLayer) {{
                if (lyr.source && (lyr.source instanceof CompItem)) {{
                    return {{ base: "PRE_" + (cleanToken(lyr.source.name, 20) || "Comp"), label: 10 }};
                }}
                if (lyr.source && lyr.source.mainSource && (lyr.source.mainSource instanceof SolidSource)) {{
                    var isFull = (lyr.width >= comp.width * 0.9 && lyr.height >= comp.height * 0.9);
                    var fxS = lyr.property("ADBE Effect Parade");
                    if (fxS && fxS.numProperties > 0) {{
                        var sfx = cleanToken(fxS.property(1).name, 16);
                        return {{ base: (isFull ? "BG_" : "SLD_") + (sfx || "Solid"), label: 3 }};
                    }}
                    return {{ base: isFull ? "BG_Solid" : "SLD_Card", label: 3 }};
                }}
                if (lyr.hasAudio && !lyr.hasVideo) {{
                    return {{ base: "AUD_" + (cleanToken(lyr.name, 18) || "Track"), label: 9 }};
                }}
                return {{ base: "FTG_" + (cleanToken(lyr.source ? lyr.source.name : lyr.name, 18) || "Clip"), label: 3 }};
            }}
            return {{ base: "LYR_Item", label: 8 }};
        }}

        var usedNames = {{}};
        for (var u = 1; u <= comp.numLayers; u++) usedNames[comp.layer(u).name] = true;

        function makeUnique(base) {{
            if (!usedNames[base]) {{
                usedNames[base] = true;
                return base;
            }}
            for (var n = 1; n <= 999; n++) {{
                var suffix = (n < 10 ? "_0" : "_") + n;
                var cand = base + suffix;
                if (!usedNames[cand]) {{
                    usedNames[cand] = true;
                    return cand;
                }}
            }}
            return base + "_" + Math.floor(Math.random() * 9999);
        }}

        var changes = [];
        var skippedLocked = [];
        var skippedReferenced = [];
        var renameMap = {{}};

        for (var i = 1; i <= comp.numLayers; i++) {{
            var lyr = comp.layer(i);
            if (lyr.locked) {{
                skippedLocked.push(lyr.name);
                continue;
            }}
            var info = inferRoleAndName(lyr);
            var shouldRename = renameAll || isGenericName(lyr.name);
            var oldName = lyr.name;
            var newName = oldName;

            if (shouldRename) {{
                if (referencedNames[oldName] && exprSafety === "skip_referenced") {{
                    skippedReferenced.push(oldName);
                }} else {{
                    delete usedNames[oldName];
                    newName = makeUnique(info.base);
                    if (newName !== oldName) {{
                        renameMap[oldName] = newName;
                        if (!dryRun) lyr.name = newName;
                    }}
                }}
            }}
            var labelChanged = false;
            if (applyColors && lyr.label !== info.label) {{
                labelChanged = true;
                if (!dryRun) lyr.label = info.label;
            }}
            if (newName !== oldName || labelChanged) {{
                changes.push({{
                    index: lyr.index,
                    oldName: oldName,
                    newName: newName,
                    label: info.label
                }});
            }}
        }}

        // 2. Single-pass atomic replacement of expression references (prevents chained rename collisions)
        var updatedExprCount = 0;
        if (!dryRun && exprSafety === "update_references") {{
            var layerRefRe = /layer\\s*\\(\\s*(["'])([^"']+)\\1\\s*\\)/g;
            for (var ep = 0; ep < exprProps.length; ep++) {{
                var pr = exprProps[ep];
                var origExpr = pr.expression;
                var nextExpr = origExpr.replace(layerRefRe, function(full, quote, refName) {{
                    if (renameMap.hasOwnProperty(refName)) {{
                        var mapped = renameMap[refName].replace(/\\\\/g, "\\\\\\\\");
                        mapped = (quote === '"') ? mapped.replace(/"/g, '\\\\"') : mapped.replace(/'/g, "\\\\'");
                        return "layer(" + quote + mapped + quote + ")";
                    }}
                    return full;
                }});
                if (nextExpr !== origExpr) {{
                    try {{
                        pr.expression = nextExpr;
                        updatedExprCount++;
                    }} catch (_) {{}}
                }}
            }}
        }}

        return {{
            compName: comp.name,
            dryRun: dryRun,
            changedCount: changes.length,
            updatedExpressionsCount: updatedExprCount,
            skippedLocked: skippedLocked,
            skippedReferenced: skippedReferenced,
            changes: changes
        }};
        """
        return run_extendscript(jsx, undo_name="AI Layer Namer & Color Coder", label="ae_name_my_mess")

    if name == "ae_setup_proximity_effector":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);

        var targets = [];
        if (args.layers && args.layers.length > 0) {{
            for (var i = 0; i < args.layers.length; i++) {{
                var tl = __agyFindLayer(comp, args.layers[i]);
                if (!tl.locked) targets.push(tl);
            }}
        }} else if (comp.selectedLayers && comp.selectedLayers.length > 0) {{
            for (var s = 0; s < comp.selectedLayers.length; s++) {{
                if (!comp.selectedLayers[s].locked) targets.push(comp.selectedLayers[s]);
            }}
        }} else {{
            for (var j = 1; j <= comp.numLayers; j++) {{
                var cand = comp.layer(j);
                if (!cand.locked && !cand.nullLayer && !cand.adjustmentLayer && !(cand instanceof CameraLayer) && !(cand instanceof LightLayer)) {{
                    targets.push(cand);
                }}
            }}
        }}
        if (targets.length === 0) throw new Error("No target layers found for proximity effector.");

        var any3D = false;
        for (var td = 0; td < targets.length; td++) {{
            if (targets[td].threeDLayer) {{ any3D = true; break; }}
        }}
        var zPop = (args.zPopDistance !== undefined && args.zPopDistance !== null) ? Number(args.zPopDistance) : 0;
        if (zPop !== 0) any3D = true;

        var centerName = String(args.centerNullName || "Center Null");
        var ctrlName = String(args.controllerNullName || "Controller Null");
        var defaultDist = Math.round((comp.width / 1920.0) * 350.0);
        var maxDist = (args.maxDistance !== undefined && args.maxDistance !== null) ? Number(args.maxDistance) : defaultDist;
        var minScale = (args.minScale !== undefined && args.minScale !== null) ? Number(args.minScale) : 70;
        var maxScale = (args.maxScale !== undefined && args.maxScale !== null) ? Number(args.maxScale) : 100;
        var minOp = (args.minOpacity !== undefined && args.minOpacity !== null) ? Number(args.minOpacity) : 20;
        var maxOp = (args.maxOpacity !== undefined && args.maxOpacity !== null) ? Number(args.maxOpacity) : 100;
        var smoothEase = (args.smoothEase === undefined) ? true : Boolean(args.smoothEase);
        var maxBlur = (args.maxBlur !== undefined && args.maxBlur !== null) ? Number(args.maxBlur) : 0;
        var parentToCtrl = (args.parentToController === undefined) ? true : Boolean(args.parentToController);
        var layoutAxis = String(args.layoutAxis || "none").toLowerCase();
        var spacingPx = (args.spacingPx !== undefined && args.spacingPx !== null) ? Number(args.spacingPx) : 260;

        function getOrCreateNull(nName) {{
            var existing = comp.layer(nName);
            if (existing && existing.nullLayer) return existing;
            var finalName = existing ? (nName + " (Rig)") : nName;
            var n = comp.layers.addNull(comp.duration);
            n.name = finalName;
            n.property("ADBE Transform Group").property("ADBE Position").setValue([comp.width / 2.0, comp.height / 2.0]);
            return n;
        }}

        var centerNull = getOrCreateNull(centerName);
        var ctrlNull = getOrCreateNull(ctrlName);
        // Filter out the rig nulls if user passed them in `layers`
        var filteredTargets = [];
        for (var ft = 0; ft < targets.length; ft++) {{
            if (targets[ft] !== centerNull && targets[ft] !== ctrlNull) {{
                filteredTargets.push(targets[ft]);
            }}
        }}
        targets = filteredTargets;
        if (targets.length === 0) throw new Error("No non-rig target layers found for proximity effector.");
        if (any3D) {{
            centerNull.threeDLayer = true;
            ctrlNull.threeDLayer = true;
        }}

        function upsertControl(lyr, matchName, ctrlLabel, val) {{
            var fxP = lyr.property("ADBE Effect Parade");
            var existing = fxP.property(ctrlLabel);
            var ctrl = existing ? existing : fxP.addProperty(matchName);
            ctrl.name = ctrlLabel;
            ctrl.property(1).setValue(val);
            return ctrl;
        }}

        upsertControl(centerNull, "ADBE Slider Control", "Max Distance", maxDist);
        upsertControl(centerNull, "ADBE Slider Control", "Min Scale", minScale);
        upsertControl(centerNull, "ADBE Slider Control", "Max Scale", maxScale);
        upsertControl(centerNull, "ADBE Slider Control", "Min Opacity", minOp);
        upsertControl(centerNull, "ADBE Slider Control", "Max Opacity", maxOp);
        upsertControl(centerNull, "ADBE Checkbox Control", "Smooth Ease", smoothEase ? 1 : 0);
        if (zPop !== 0) {{
            upsertControl(centerNull, "ADBE Slider Control", "Z Pop Distance", zPop);
        }}
        if (maxBlur > 0) {{
            upsertControl(centerNull, "ADBE Slider Control", "Max Blur", maxBlur);
        }}

        var safeCenter = centerNull.name.replace(/\\\\/g, "\\\\\\\\").replace(/"/g, '\\\\"').replace(/[\\r\\n]+/g, " ");
        var ctrlPos = ctrlNull.property("ADBE Transform Group").property("ADBE Position").value;

        var wired = [];
        for (var k = 0; k < targets.length; k++) {{
            var lyr = targets[k];
            if (zPop !== 0 && !lyr.threeDLayer) lyr.threeDLayer = true;

            if (layoutAxis === "vertical" || layoutAxis === "horizontal") {{
                var prevParent = lyr.parent;
                lyr.parent = null;
                var offset = (k - (targets.length - 1) / 2.0) * spacingPx;
                var tx = ctrlPos[0] + (layoutAxis === "horizontal" ? offset : 0);
                var ty = ctrlPos[1] + (layoutAxis === "vertical" ? offset : 0);
                var pProp = lyr.property("ADBE Transform Group").property("ADBE Position");
                if (pProp.dimensionsSeparated) pProp.dimensionsSeparated = false;
                pProp.setValue(lyr.threeDLayer ? [tx, ty, 0] : [tx, ty]);
                if (!parentToCtrl) lyr.parent = prevParent;
            }}

            if (parentToCtrl && lyr !== ctrlNull && lyr !== centerNull) {{
                lyr.parent = ctrlNull;
            }}

            // Compute distance + ease ONCE per frame on a single Proximity Weight slider (0..1) -> 4x lighter AE rendering!
            // Uses parent.toWorld(value) / parent.toComp(value) safely without circular feedback even when Z-pop is enabled.
            var fxParade = lyr.property("ADBE Effect Parade");
            var wFx = fxParade ? fxParade.property("Proximity Weight") : null;
            if (fxParade && !wFx) {{
                wFx = fxParade.addProperty("ADBE Slider Control");
                wFx.name = "Proximity Weight";
            }}
            var posCall = lyr.threeDLayer ? "thisLayer.toWorld(thisLayer.anchorPoint)" : "thisLayer.toComp(thisLayer.anchorPoint)";
            var centerCall = lyr.threeDLayer ? "cLyr.toWorld(cLyr.anchorPoint)" : "cLyr.toComp(cLyr.anchorPoint)";
            var weightExpr =
                'var cLyr = thisComp.layer("' + safeCenter + '");\\n' +
                'var maxD = Math.max(1, cLyr.effect("Max Distance")("Slider"));\\n' +
                'var useEase = cLyr.effect("Smooth Ease")("Checkbox") == 1;\\n' +
                'var pA = ' + (zPop !== 0 ? '(hasParent ? parent.toWorld(transform.position.valueAtTime(time)) : transform.position.valueAtTime(time))' : posCall) + ';\\n' +
                'var pB = ' + centerCall + ';\\n' +
                'var d = length([pA[0], pA[1]], [pB[0], pB[1]]);\\n' +
                'useEase ? ease(d, 0, maxD, 1, 0) : linear(d, 0, maxD, 1, 0);';
            if (wFx) wFx.property(1).expression = weightExpr;

            var scaleExpr =
                'var cLyr = thisComp.layer("' + safeCenter + '");\\n' +
                'var w = effect("Proximity Weight")("Slider");\\n' +
                'var s = linear(w, 0, 1, cLyr.effect("Min Scale")("Slider"), cLyr.effect("Max Scale")("Slider"));\\n' +
                'value.length > 2 ? [s, s, value[2]] : [s, s];';

            var opExpr =
                'var cLyr = thisComp.layer("' + safeCenter + '");\\n' +
                'var w = effect("Proximity Weight")("Slider");\\n' +
                'linear(w, 0, 1, cLyr.effect("Min Opacity")("Slider"), cLyr.effect("Max Opacity")("Slider"));';

            var tr = lyr.property("ADBE Transform Group");
            tr.property("ADBE Scale").expression = scaleExpr;
            tr.property("ADBE Opacity").expression = opExpr;

            if (zPop !== 0) {{
                var pTr = tr.property("ADBE Position");
                if (pTr.dimensionsSeparated) pTr.dimensionsSeparated = false;
                // Compute pre-expression world XY via parent.toWorld(value) to avoid circular toWorld() inside Position
                pTr.expression =
                    'var cLyr = thisComp.layer("' + safeCenter + '");\\n' +
                    'var maxD = Math.max(1, cLyr.effect("Max Distance")("Slider"));\\n' +
                    'var zAmt = cLyr.effect("Z Pop Distance")("Slider");\\n' +
                    'var useEase = cLyr.effect("Smooth Ease")("Checkbox") == 1;\\n' +
                    'var pA = hasParent ? parent.toWorld(value) : value;\\n' +
                    'var pB = cLyr.toWorld(cLyr.anchorPoint);\\n' +
                    'var d = length([pA[0], pA[1]], [pB[0], pB[1]]);\\n' +
                    'var dz = useEase ? ease(d, 0, maxD, zAmt, 0) : linear(d, 0, maxD, zAmt, 0);\\n' +
                    '[value[0], value[1], value[2] + dz];';
            }}

            if (maxBlur > 0) {{
                if (fxParade) {{
                    var blurFx = fxParade.property("Proximity Blur");
                    if (!blurFx) {{
                        // GPU-accelerated Fast Box Blur renders 3-5x lighter than Gaussian Blur in AE!
                        try {{
                            blurFx = fxParade.addProperty("ADBE Box Blur2");
                            try {{ blurFx.property("Iterations").setValue(2); }} catch (_) {{}}
                            try {{ blurFx.property("Repeat Edge Pixels").setValue(1); }} catch (_) {{}}
                        }} catch (_) {{
                            blurFx = fxParade.addProperty("ADBE Gaussian Blur 2");
                        }}
                        blurFx.name = "Proximity Blur";
                    }}
                    var blurRadiusProp = blurFx.property("Blur Radius") || blurFx.property("Blurriness") || blurFx.property(1);
                    blurRadiusProp.expression =
                        'var cLyr = thisComp.layer("' + safeCenter + '");\\n' +
                        'var w = effect("Proximity Weight")("Slider");\\n' +
                        '(w > 0.99) ? 0 : linear(w, 0, 1, cLyr.effect("Max Blur")("Slider"), 0);';
                }}
            }}

            wired.push(__agySerializeLayerSummary(lyr));
        }}

        return {{
            centerNull: centerNull.name,
            controllerNull: ctrlNull.name,
            maxDistance: maxDist,
            smoothEase: smoothEase,
            wiredCount: wired.length,
            layers: wired
        }};
        """
        return run_extendscript(jsx, undo_name="Setup Proximity Effector", label="ae_setup_proximity_effector")

    if name == "ae_create_master_controller":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var ctrlName = String(args.controllerName || "Master Controller");

        var existing = comp.layer(ctrlName);
        var ctrlNull;
        if (existing && existing.nullLayer) {{
            ctrlNull = existing;
        }} else {{
            var finalName = existing ? (ctrlName + " (Ctrl)") : ctrlName;
            ctrlNull = comp.layers.addNull(comp.duration);
            ctrlNull.name = finalName;
            ctrlNull.label = 1; // Red
            ctrlNull.property("ADBE Transform Group").property("ADBE Position").setValue([comp.width / 2.0, comp.height / 2.0]);
        }}

        var typeMap = {{
            "slider": {{ mn: "ADBE Slider Control", sub: "Slider" }},
            "color": {{ mn: "ADBE Color Control", sub: "Color" }},
            "checkbox": {{ mn: "ADBE Checkbox Control", sub: "Checkbox" }},
            "angle": {{ mn: "ADBE Angle Control", sub: "Angle" }},
            "point": {{ mn: "ADBE Point Control", sub: "Point" }}
        }};
        var ctrlSubNames = {{}};
        var fxParade = ctrlNull.property("ADBE Effect Parade");

        function upsertControl(cName, cType, cVal) {{
            var spec = typeMap[String(cType || "slider").toLowerCase()] || typeMap["slider"];
            var fx = fxParade.property(cName);
            if (!fx) {{
                fx = fxParade.addProperty(spec.mn);
                fx.name = cName;
            }}
            if (cVal !== undefined && cVal !== null) {{
                var v = cVal;
                if (spec.sub === "Color") v = __agyNormalizeColor(cVal, [1, 1, 1]);
                else if (spec.sub === "Checkbox") v = cVal ? 1 : 0;
                fx.property(1).setValue(v);
            }}
            ctrlSubNames[cName] = spec.sub;
            return fx;
        }}

        var controlsList = args.controls || [];
        var createdControls = [];
        for (var i = 0; i < controlsList.length; i++) {{
            var cDef = controlsList[i];
            upsertControl(String(cDef.name), cDef.type, cDef.value);
            createdControls.push({{ name: String(cDef.name), type: String(cDef.type) }});
        }}

        var safeCtrl = ctrlNull.name.replace(/\\\\/g, "\\\\\\\\").replace(/"/g, '\\\\"').replace(/[\\r\\n]+/g, " ");
        function makeRefExpr(cName, tpl) {{
            var sub = ctrlSubNames[cName];
            if (!sub) {{
                var foundFx = fxParade.property(cName);
                if (foundFx && foundFx.numProperties >= 1) sub = foundFx.property(1).name;
                else sub = "Slider";
            }}
            var safeC = String(cName).replace(/\\\\/g, "\\\\\\\\").replace(/"/g, '\\\\"');
            var baseRef = 'thisComp.layer("' + safeCtrl + '").effect("' + safeC + '")("' + sub + '")';
            if (tpl && String(tpl).length > 0) {{
                // Callback replacement avoids special '$' pattern expansion if a control name contains '$'
                return String(tpl).replace(/CTRL/g, function() {{ return baseRef; }});
            }}
            return baseRef;
        }}

        var linked = [];
        var links = args.links || [];
        for (var l = 0; l < links.length; l++) {{
            var lk = links[l];
            var tLyr = __agyFindLayer(comp, lk.layer);
            if (tLyr.locked) continue;
            var prop = __agyResolveProperty(tLyr, lk.propertyPath);
            if (prop.canSetExpression) {{
                prop.expression = makeRefExpr(lk.controlName, lk.expressionTemplate);
                linked.push({{ layer: tLyr.name, property: prop.name, control: lk.controlName }});
            }}
        }}

        // Auto-link matching colors across unlocked shape layers and effects
        var autoColors = args.autoLinkColors || [];
        function colorDist(c1, c2) {{
            var dr = c1[0] - c2[0];
            var dg = c1[1] - c2[1];
            var db = c1[2] - c2[2];
            return Math.sqrt(dr * dr + dg * dg + db * db);
        }}
        function walkAndLinkColors(propOrGrp, layerObj, targetRgb, tol, exprStr, cName, depth) {{
            if (depth > 8) return;
            if (propOrGrp.numProperties !== undefined && propOrGrp.numProperties > 0) {{
                for (var p = 1; p <= propOrGrp.numProperties; p++) {{
                    try {{ walkAndLinkColors(propOrGrp.property(p), layerObj, targetRgb, tol, exprStr, cName, depth + 1); }} catch (_) {{}}
                }}
            }} else {{
                try {{
                    if (propOrGrp.propertyValueType === PropertyValueType.COLOR && propOrGrp.canSetExpression) {{
                        var cur = propOrGrp.value;
                        if (cur && cur.length >= 3 && colorDist(cur, targetRgb) <= tol) {{
                            propOrGrp.expression = exprStr;
                            linked.push({{ layer: layerObj.name, property: propOrGrp.name, control: cName }});
                        }}
                    }}
                }} catch (_) {{}}
            }}
        }}
        for (var ac = 0; ac < autoColors.length; ac++) {{
            var specC = autoColors[ac];
            var rgb = __agyNormalizeColor(specC.matchColor, [1, 1, 1]);
            var tol = (specC.tolerance !== undefined) ? Number(specC.tolerance) : 0.08;
            var cname = String(specC.controlName);
            if (!fxParade.property(cname)) {{
                upsertControl(cname, "color", rgb);
                createdControls.push({{ name: cname, type: "color" }});
            }}
            var cExpr = makeRefExpr(cname, null);
            for (var li = 1; li <= comp.numLayers; li++) {{
                var lyrC = comp.layer(li);
                if (lyrC === ctrlNull || lyrC.locked) continue;
                var rv = lyrC.property("ADBE Root Vectors Group");
                if (rv) walkAndLinkColors(rv, lyrC, rgb, tol, cExpr, cname, 0);
                var fxG = lyrC.property("ADBE Effect Parade");
                if (fxG) walkAndLinkColors(fxG, lyrC, rgb, tol, cExpr, cname, 0);
            }}
        }}

        // Auto-link matching effect parameter across all layers
        if (args.autoLinkEffectParam) {{
            var epSpec = args.autoLinkEffectParam;
            var efTarget = String(epSpec.effectName || "").toLowerCase();
            var pmTarget = String(epSpec.paramName || "").toLowerCase();
            var epCtrlName = String(epSpec.controlName || (epSpec.effectName + " " + epSpec.paramName));
            var matchedProps = [];
            for (var el = 1; el <= comp.numLayers; el++) {{
                var lyrE = comp.layer(el);
                if (lyrE === ctrlNull || lyrE.locked) continue;
                var fxP = lyrE.property("ADBE Effect Parade");
                if (!fxP) continue;
                for (var fi = 1; fi <= fxP.numProperties; fi++) {{
                    var fxInst = fxP.property(fi);
                    if (fxInst.name.toLowerCase().indexOf(efTarget) !== -1 || fxInst.matchName.toLowerCase().indexOf(efTarget) !== -1) {{
                        for (var pi = 1; pi <= fxInst.numProperties; pi++) {{
                            var sp = fxInst.property(pi);
                            if (sp.name.toLowerCase() === pmTarget && sp.canSetExpression) {{
                                matchedProps.push({{ layer: lyrE, fx: fxInst, prop: sp }});
                            }}
                        }}
                    }}
                }}
            }}
            if (!fxParade.property(epCtrlName)) {{
                // Seed control with first matched parameter's live value when defaultValue is omitted so look stays intact
                var seedVal = epSpec.defaultValue;
                if ((seedVal === undefined || seedVal === null) && matchedProps.length > 0) {{
                    try {{ seedVal = matchedProps[0].prop.value; }} catch (_) {{}}
                }}
                upsertControl(epCtrlName, epSpec.controlType || "slider", seedVal);
                createdControls.push({{ name: epCtrlName, type: epSpec.controlType || "slider" }});
            }}
            var epExpr = makeRefExpr(epCtrlName, null);
            for (var mp = 0; mp < matchedProps.length; mp++) {{
                matchedProps[mp].prop.expression = epExpr;
                linked.push({{
                    layer: matchedProps[mp].layer.name,
                    property: matchedProps[mp].fx.name + "." + matchedProps[mp].prop.name,
                    control: epCtrlName
                }});
            }}
        }}

        return {{
            controllerNull: ctrlNull.name,
            controlsCount: createdControls.length,
            controls: createdControls,
            linkedCount: linked.length,
            links: linked
        }};
        """
        return run_extendscript(jsx, undo_name="Create Master Controller", label="ae_create_master_controller")

    if name == "ae_create_pie_chart":
        default_slices = [
            {"label": "Design", "value": 45, "color": "#6366F1"},
            {"label": "Motion", "value": 35, "color": "#EC4899"},
            {"label": "3D", "value": 20, "color": "#10B981"},
        ]
        slices = args.get("slices") or default_slices
        if not isinstance(slices, list) or len(slices) == 0:
            return {"ok": False, "error": "Provide at least 1 slice in `slices`."}
        if len(slices) > 24:
            return {"ok": False, "error": "Maximum 24 slices supported per pie chart."}

        palette = [
            "#6366F1", "#EC4899", "#10B981", "#F59E0B", "#3B82F6", "#8B5CF6",
            "#14B8A6", "#EF4444", "#84CC16", "#06B6D4", "#F97316", "#A855F7",
        ]
        normalized_slices = []
        for idx, s in enumerate(slices):
            normalized_slices.append({
                "label": str(s.get("label", f"Slice {idx + 1}")),
                "value": max(0.0, float(s.get("value", 10))),
                "color": s.get("color") or palette[idx % len(palette)],
            })

        jsx = f"""
        var args = {js_val(args)};
        var slices = {js_val(normalized_slices)};
        var comp = __agyFindComp(args.compName);
        var baseName = String(args.chartName || "Pie Chart");
        var radiusVal = (args.radius !== undefined && args.radius !== null) ? Number(args.radius) : 220;
        var thickPct = (args.donutThicknessPercent !== undefined && args.donutThicknessPercent !== null) ? Number(args.donutThicknessPercent) : 100;
        var gapVal = (args.sliceGap !== undefined && args.sliceGap !== null) ? Number(args.sliceGap) : 0;
        var startAng = (args.startAngle !== undefined && args.startAngle !== null) ? Number(args.startAngle) : 0;
        var doAnim = (args.animateDrawOn === undefined) ? true : Boolean(args.animateDrawOn);
        var drawDur = (args.drawOnDuration !== undefined && args.drawOnDuration !== null) ? Number(args.drawOnDuration) : 1.2;
        var doLabels = (args.addLabels === undefined) ? true : Boolean(args.addLabels);
        var labelMode = String(args.labelMode || "radial").toLowerCase();
        var centerPos = args.position || [comp.width / 2.0, comp.height / 2.0];

        // Ensure unique controller name so multiple pie charts in one comp never collide
        var ctrlBase = baseName + " Controller";
        var ctrlFinal = ctrlBase;
        var uniqN = 2;
        while (comp.layer(ctrlFinal)) {{
            ctrlFinal = ctrlBase + " " + uniqN;
            uniqN++;
        }}

        var ctrl = comp.layers.addNull(comp.duration);
        ctrl.name = ctrlFinal;
        ctrl.label = 1;
        // Null objects default to anchor [50,50]; zero it so parented chart/labels center exactly on the controller
        ctrl.property("ADBE Transform Group").property("ADBE Anchor Point").setValue([0, 0]);
        ctrl.property("ADBE Transform Group").property("ADBE Position").setValue(centerPos);

        var fxP = ctrl.property("ADBE Effect Parade");
        function addCtrl(mn, cLabel, val) {{
            var c = fxP.addProperty(mn);
            c.name = cLabel;
            c.property(1).setValue(val);
            return c;
        }}

        var compSlider = addCtrl("ADBE Slider Control", "Completion %", doAnim ? 0 : 100);
        addCtrl("ADBE Slider Control", "Radius", radiusVal);
        addCtrl("ADBE Slider Control", "Donut Thickness %", Math.max(1, Math.min(100, thickPct)));
        addCtrl("ADBE Slider Control", "Slice Gap", Math.max(0, Math.min(10, gapVal)));
        addCtrl("ADBE Angle Control", "Start Angle", startAng);

        if (doAnim) {{
            var cp = compSlider.property(1);
            var t0 = comp.time;
            var t1 = t0 + Math.max(0.1, drawDur);
            cp.setValueAtTime(t0, 0);
            cp.setValueAtTime(t1, 100);
            try {{
                var k1 = cp.nearestKeyIndex(t0);
                var k2 = cp.nearestKeyIndex(t1);
                var eIn = [new KeyframeEase(0, 80)];
                var eOut = [new KeyframeEase(0, 25)];
                cp.setInterpolationTypeAtKey(k1, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
                cp.setInterpolationTypeAtKey(k2, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
                cp.setTemporalEaseAtKey(k1, eOut, eOut);
                cp.setTemporalEaseAtKey(k2, eIn, eOut);
            }} catch (_) {{}}
        }}

        for (var s = 0; s < slices.length; s++) {{
            var nIdx = s + 1;
            addCtrl("ADBE Slider Control", "Slice " + nIdx + " Value", slices[s].value);
            addCtrl("ADBE Color Control", "Slice " + nIdx + " Color", __agyNormalizeColor(slices[s].color, [0.4, 0.4, 1.0]));
        }}

        var safeCtrl = ctrl.name.replace(/\\\\/g, "\\\\\\\\").replace(/"/g, '\\\\"').replace(/[\\r\\n]+/g, " ");
        // Centralize slice sum on ONE controller slider so N slices do O(1) total lookup instead of O(N^2)!
        var sumExpr = 'var t = 0;\\n';
        for (var ti = 1; ti <= slices.length; ti++) {{
            sumExpr += 't += Math.max(0, effect("Slice ' + ti + ' Value")("Slider"));\\n';
        }}
        sumExpr += 't > 0 ? t : 0.0001;';
        var totalCtrl = addCtrl("ADBE Slider Control", "Total Value (Auto)", 100);
        totalCtrl.property(1).expression = sumExpr;
        var totalLines = 'var c = thisComp.layer("' + safeCtrl + '");\\nvar total = Math.max(0.0001, c.effect("Total Value (Auto)")("Slider"));\\n';

        var chartLayer = comp.layers.addShape();
        chartLayer.name = baseName + " Shapes";
        chartLayer.parent = ctrl;
        chartLayer.property("ADBE Transform Group").property("ADBE Position").setValue([0, 0]);
        chartLayer.property("ADBE Transform Group").property("ADBE Anchor Point").setValue([0, 0]);

        var rootV = chartLayer.property("ADBE Root Vectors Group");
        var sizeExpr =
            'var c = thisComp.layer("' + safeCtrl + '");\\n' +
            'var R = Math.max(10, c.effect("Radius")("Slider"));\\n' +
            'var t = clamp(c.effect("Donut Thickness %")("Slider"), 1, 100) / 100;\\n' +
            'var W = R * t;\\n' +
            'var D = Math.max(0.1, 2 * R - W);\\n' +
            '[D, D];';
        var widthExpr =
            'var c = thisComp.layer("' + safeCtrl + '");\\n' +
            'var R = Math.max(10, c.effect("Radius")("Slider"));\\n' +
            'var t = clamp(c.effect("Donut Thickness %")("Slider"), 1, 100) / 100;\\n' +
            'R * t;';

        for (var i = 0; i < slices.length; i++) {{
            var sn = i + 1;
            var grp = rootV.addProperty("ADBE Vector Group");
            grp.name = "Slice " + sn + " - " + slices[i].label;
            var contents = grp.property("ADBE Vectors Group");

            var ell = contents.addProperty("ADBE Vector Shape - Ellipse");
            ell.property("ADBE Vector Ellipse Size").expression = sizeExpr;

            var strk = contents.addProperty("ADBE Vector Graphic - Stroke");
            strk.property("ADBE Vector Stroke Color").expression = 'thisComp.layer("' + safeCtrl + '").effect("Slice ' + sn + ' Color")("Color");';
            strk.property("ADBE Vector Stroke Width").expression = widthExpr;
            strk.property("ADBE Vector Stroke Line Cap").setValue(1); // Butt Cap

            var trim = contents.addProperty("ADBE Vector Filter - Trim");
            var cumBlock = totalLines + 'var cum = 0;\\n';
            for (var pi = 1; pi < sn; pi++) {{
                cumBlock += 'cum += Math.max(0, c.effect("Slice ' + pi + ' Value")("Slider"));\\n';
            }}
            cumBlock +=
                'var myV = Math.max(0, c.effect("Slice ' + sn + ' Value")("Slider"));\\n' +
                'var prog = clamp(c.effect("Completion %")("Slider"), 0, 100) / 100;\\n' +
                'var gap = Math.max(0, c.effect("Slice Gap")("Slider"));\\n' +
                'var sPct = (cum / total) * 100 * prog;\\n' +
                'var ePct = ((cum + myV) / total) * 100 * prog;\\n';

            trim.property("ADBE Vector Trim Start").expression =
                cumBlock + '(ePct - sPct > gap) ? (sPct + gap * 0.5) : sPct;';
            trim.property("ADBE Vector Trim End").expression =
                cumBlock + '(ePct - sPct > gap) ? (ePct - gap * 0.5) : ePct;';
            trim.property("ADBE Vector Trim Offset").expression =
                'thisComp.layer("' + safeCtrl + '").effect("Start Angle")("Angle");';
        }}

        var createdLabels = [];
        if (doLabels) {{
            for (var li = 0; li < slices.length; li++) {{
                var lsn = li + 1;
                var safeLbl = String(slices[li].label).replace(/\\\\/g, "\\\\\\\\").replace(/"/g, '\\\\"');
                var tLyr = comp.layers.addText(slices[li].label);
                tLyr.name = baseName + " Label " + lsn + " - " + slices[li].label;
                tLyr.parent = ctrl;

                var tProp = tLyr.property("ADBE Text Properties").property("ADBE Text Document");
                var doc = tProp.value;
                doc.fontSize = 26;
                doc.applyFill = true;
                doc.fillColor = [1, 1, 1];
                doc.justification = (labelMode === "legend") ? ParagraphJustification.LEFT_JUSTIFY : ParagraphJustification.CENTER_JUSTIFY;
                tProp.setValue(doc);

                tProp.expression =
                    totalLines +
                    'var myV = Math.max(0, c.effect("Slice ' + lsn + ' Value")("Slider"));\\n' +
                    'var pct = Math.round((myV / total) * 100);\\n' +
                    '"' + safeLbl + ': " + pct + "%";';

                var lTr = tLyr.property("ADBE Transform Group");
                if (labelMode === "legend") {{
                    lTr.property("ADBE Anchor Point").expression =
                        'var r = sourceRectAtTime(time, false); [r.left, r.top + r.height / 2];';
                    var startY = -((slices.length - 1) * 44) / 2.0;
                    lTr.property("ADBE Position").expression =
                        'var R = Math.max(10, thisComp.layer("' + safeCtrl + '").effect("Radius")("Slider")); [R + 70, ' + (startY + li * 44) + '];';
                }} else {{
                    lTr.property("ADBE Anchor Point").expression =
                        'var r = sourceRectAtTime(time, false); [r.left + r.width / 2, r.top + r.height / 2];';
                    var radCum = totalLines + 'var cum = 0;\\n';
                    for (var rpi = 1; rpi < lsn; rpi++) {{
                        radCum += 'cum += Math.max(0, c.effect("Slice ' + rpi + ' Value")("Slider"));\\n';
                    }}
                    lTr.property("ADBE Position").expression =
                        radCum +
                        'var myV = Math.max(0, c.effect("Slice ' + lsn + ' Value")("Slider"));\\n' +
                        'var R = Math.max(10, c.effect("Radius")("Slider"));\\n' +
                        'var startDeg = c.effect("Start Angle")("Angle");\\n' +
                        'var midFrac = (cum + myV * 0.5) / total;\\n' +
                        'var angRad = (midFrac * 360 + startDeg - 90) * Math.PI / 180;\\n' +
                        'var dist = R + 65;\\n' +
                        '[Math.cos(angRad) * dist, Math.sin(angRad) * dist];';
                }}
                createdLabels.push(tLyr.name);
            }}
        }}

        // Keep controller on top for easy selection
        ctrl.moveToBeginning();
        return {{
            controllerNull: ctrl.name,
            chartLayer: chartLayer.name,
            sliceCount: slices.length,
            labels: createdLabels
        }};
        """
        return run_extendscript(jsx, undo_name="Create Pie Chart", label="ae_create_pie_chart")

    if name == "ae_setup_orbit_rig":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var mode = String(args.mode || "3d").toLowerCase();
        var is3D = (mode === "3d");
        var orbitName = String(args.orbitNullName || "Orbit Center Null");
        var rxVal = (args.radiusX !== undefined && args.radiusX !== null) ? Number(args.radiusX) : 420;
        var ryVal = (args.radiusY !== undefined && args.radiusY !== null) ? Number(args.radiusY) : (is3D ? 420 : 260);
        var tiltX = (args.orbitTiltX !== undefined && args.orbitTiltX !== null) ? Number(args.orbitTiltX) : 15;
        var speedVal = (args.orbitSpeedDegPerSec !== undefined && args.orbitSpeedDegPerSec !== null) ? Number(args.orbitSpeedDegPerSec) : 30;
        var keepUpright = (args.keepUpright === undefined) ? true : Boolean(args.keepUpright);
        var depthOpMin = (args.depthOpacityMin !== undefined && args.depthOpacityMin !== null) ? Number(args.depthOpacityMin) : 100;
        var ensureCam = (args.ensureCamera === undefined) ? true : Boolean(args.ensureCamera);

        var centerTarget = null;
        if (args.centerLayer !== undefined && args.centerLayer !== null && args.centerLayer !== "") {{
            centerTarget = __agyFindLayer(comp, args.centerLayer);
        }}

        var targets = [];
        if (args.layers && args.layers.length > 0) {{
            for (var i = 0; i < args.layers.length; i++) {{
                var tl = __agyFindLayer(comp, args.layers[i]);
                if (!tl.locked && tl !== centerTarget) targets.push(tl);
            }}
        }} else if (comp.selectedLayers && comp.selectedLayers.length > 0) {{
            for (var s = 0; s < comp.selectedLayers.length; s++) {{
                var sl = comp.selectedLayers[s];
                if (!sl.locked && sl !== centerTarget) targets.push(sl);
            }}
        }} else {{
            for (var j = 1; j <= comp.numLayers; j++) {{
                var cand = comp.layer(j);
                if (!cand.locked && cand !== centerTarget && !cand.nullLayer && !cand.adjustmentLayer && !(cand instanceof CameraLayer) && !(cand instanceof LightLayer)) {{
                    targets.push(cand);
                }}
            }}
        }}

        var existingNull = comp.layer(orbitName);
        var orbitNull;
        if (existingNull && existingNull.nullLayer) {{
            orbitNull = existingNull;
        }} else {{
            var finalNullName = existingNull ? (orbitName + " (Orbit)") : orbitName;
            orbitNull = comp.layers.addNull(comp.duration);
            orbitNull.name = finalNullName;
            orbitNull.label = 1;
        }}

        // Filter out orbitNull if it was inside targets
        var cleanTargets = [];
        for (var ct = 0; ct < targets.length; ct++) {{
            if (targets[ct] !== orbitNull) cleanTargets.push(targets[ct]);
        }}
        targets = cleanTargets;
        if (targets.length === 0) throw new Error("No target layers found to orbit.");

        var centerPos = [comp.width / 2.0, comp.height / 2.0, 0];
        if (centerTarget) {{
            var cTr = centerTarget.property("ADBE Transform Group");
            var cpProp = cTr.property("ADBE Position");
            if (cpProp.dimensionsSeparated) {{
                centerPos = [
                    cTr.property("ADBE Position_0").value,
                    cTr.property("ADBE Position_1").value,
                    centerTarget.threeDLayer ? cTr.property("ADBE Position_2").value : 0
                ];
            }} else {{
                var cp = cpProp.value;
                centerPos = [cp[0], cp[1], cp.length > 2 ? cp[2] : 0];
            }}
            if (is3D && !centerTarget.threeDLayer) {{
                try {{ centerTarget.threeDLayer = true; }} catch (_) {{}}
            }}
        }}

        var oTr = orbitNull.property("ADBE Transform Group");
        if (is3D) {{
            orbitNull.threeDLayer = true;
            oTr.property("ADBE Position").setValue(centerPos);
        }} else {{
            oTr.property("ADBE Position").setValue([centerPos[0], centerPos[1]]);
        }}

        var fxP = orbitNull.property("ADBE Effect Parade");
        function upsertOrbitCtrl(mn, cLabel, val) {{
            var fx = fxP.property(cLabel);
            if (!fx) {{
                fx = fxP.addProperty(mn);
                fx.name = cLabel;
            }}
            fx.property(1).setValue(val);
            return fx;
        }}

        upsertOrbitCtrl("ADBE Angle Control", "Orbit Angle", 0);
        upsertOrbitCtrl("ADBE Slider Control", "Orbit Speed (deg/s)", speedVal);
        upsertOrbitCtrl("ADBE Slider Control", "Radius X", rxVal);
        upsertOrbitCtrl("ADBE Slider Control", is3D ? "Radius Z" : "Radius Y", ryVal);
        if (is3D) {{
            upsertOrbitCtrl("ADBE Angle Control", "Orbit Tilt X", tiltX);
            if (depthOpMin < 100) {{
                upsertOrbitCtrl("ADBE Slider Control", "Back Opacity %", Math.max(0, Math.min(100, depthOpMin)));
            }}
        }}
        upsertOrbitCtrl("ADBE Checkbox Control", "Keep Upright", keepUpright ? 1 : 0);

        var safeNull = orbitNull.name.replace(/\\\\/g, "\\\\\\\\").replace(/"/g, '\\\\"').replace(/[\\r\\n]+/g, " ");
        if (is3D) {{
            oTr.property("ADBE Rotate X").expression =
                'thisComp.layer("' + safeNull + '").effect("Orbit Tilt X")("Angle");';
        }}

        var hasCam = false;
        var createdCamera = null;
        if (is3D) {{
            for (var ci = 1; ci <= comp.numLayers; ci++) {{
                if (comp.layer(ci) instanceof CameraLayer) {{ hasCam = true; break; }}
            }}
            if (ensureCam && !hasCam) {{
                var cam = comp.layers.addCamera("Orbit Camera", [comp.width / 2.0, comp.height / 2.0]);
                var zoomPx = (50.0 / 36.0) * comp.width;
                cam.property("ADBE Camera Options Group").property("ADBE Camera Zoom").setValue(zoomPx);
                cam.property("ADBE Transform Group").property("ADBE Position").setValue([comp.width / 2.0, comp.height / 2.0, -zoomPx]);
                createdCamera = cam.name;
                hasCam = true;
            }}
        }}

        var wired = [];
        for (var k = 0; k < targets.length; k++) {{
            var lyr = targets[k];
            var baseDeg = Number(((360.0 / targets.length) * k).toFixed(4));
            var lTr = lyr.property("ADBE Transform Group");
            var pProp = lTr.property("ADBE Position");
            if (pProp.dimensionsSeparated) pProp.dimensionsSeparated = false;

            if (is3D) {{
                lyr.threeDLayer = true;
                lyr.parent = orbitNull;
                pProp.expression =
                    'var c = thisComp.layer("' + safeNull + '");\\n' +
                    'var ang = c.effect("Orbit Angle")("Angle") + time * c.effect("Orbit Speed (deg/s)")("Slider") + ' + baseDeg + ';\\n' +
                    'var rad = degreesToRadians(ang);\\n' +
                    'var rx = c.effect("Radius X")("Slider");\\n' +
                    'var rz = c.effect("Radius Z")("Slider");\\n' +
                    'var a = c.transform.anchorPoint;\\n' +
                    '[a[0] + Math.cos(rad) * rx, a[1], a[2] + Math.sin(rad) * rz];';

                if (keepUpright) {{
                    // True 3D billboard toward active camera; also wire X counter-tilt if comp has no camera
                    if (createdCamera || hasCam) {{
                        try {{ lyr.autoOrient = AutoOrientType.CAMERA_OR_POINT_OF_INTEREST; }} catch (_) {{}}
                    }} else {{
                        try {{ lyr.autoOrient = AutoOrientType.NO_AUTO_ORIENT; }} catch (_) {{}}
                        lTr.property("ADBE Rotate X").expression =
                            'var c = thisComp.layer("' + safeNull + '"); c.effect("Keep Upright")("Checkbox") == 1 ? -c.transform.xRotation : value;';
                    }}
                }} else {{
                    try {{ lyr.autoOrient = AutoOrientType.NO_AUTO_ORIENT; }} catch (_) {{}}
                }}

                if (depthOpMin < 100) {{
                    lTr.property("ADBE Opacity").expression =
                        'var c = thisComp.layer("' + safeNull + '");\\n' +
                        'var rz = Math.max(1, Math.abs(c.effect("Radius Z")("Slider")));\\n' +
                        'var backOp = c.effect("Back Opacity %")("Slider");\\n' +
                        'var zLocal = thisLayer.transform.position[2] - c.transform.anchorPoint[2];\\n' +
                        'linear(zLocal, -rz, rz, 100, backOp);';
                }}
            }} else {{
                // 2D Ferris-Wheel (supports both circles and ellipses cleanly)
                lyr.parent = null;
                pProp.expression =
                    'var c = thisComp.layer("' + safeNull + '");\\n' +
                    'var ang = c.effect("Orbit Angle")("Angle") + time * c.effect("Orbit Speed (deg/s)")("Slider") + ' + baseDeg + ';\\n' +
                    'var rad = degreesToRadians(ang);\\n' +
                    'var rx = c.effect("Radius X")("Slider");\\n' +
                    'var ry = c.effect("Radius Y")("Slider");\\n' +
                    'var cPos = c.toComp(c.anchorPoint);\\n' +
                    '[cPos[0] + Math.cos(rad) * rx, cPos[1] + Math.sin(rad) * ry];';
                lTr.property("ADBE Rotate Z").expression =
                    'var c = thisComp.layer("' + safeNull + '");\\n' +
                    'var upright = c.effect("Keep Upright")("Checkbox") == 1;\\n' +
                    'var ang = c.effect("Orbit Angle")("Angle") + time * c.effect("Orbit Speed (deg/s)")("Slider") + ' + baseDeg + ';\\n' +
                    'upright ? value : (value + ang + 90);';
            }}
            wired.push(__agySerializeLayerSummary(lyr));
        }}

        return {{
            mode: mode,
            orbitNull: orbitNull.name,
            centerLayer: centerTarget ? centerTarget.name : null,
            createdCamera: createdCamera,
            orbitingCount: wired.length,
            layers: wired
        }};
        """
        return run_extendscript(jsx, undo_name="Setup Orbit Rig", label="ae_setup_orbit_rig")

    if name == "ae_bake_expressions":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var fps = comp.frameRate || 24.0;
        var stepFrames = Math.max(1, parseInt(args.sampleStep || 1, 10));
        var tStart = (args.startTime !== undefined && args.startTime !== null) ? Number(args.startTime) : comp.workAreaStart;
        var tEnd = (args.endTime !== undefined && args.endTime !== null) ? Number(args.endTime) : (comp.workAreaStart + comp.workAreaDuration);
        if (tEnd <= tStart) tEnd = comp.duration;
        var dt = stepFrames / fps;
        var clearExpr = Boolean(args.clearExpression);

        var targetLayers = [];
        if (args.layers && args.layers.length > 0) {{
            for (var li = 0; li < args.layers.length; li++) {{
                targetLayers.push(__agyFindLayer(comp, args.layers[li]));
            }}
        }} else if (args.layer !== undefined && args.layer !== null && args.layer !== "") {{
            targetLayers.push(__agyFindLayer(comp, args.layer));
        }} else {{
            for (var ai = 1; ai <= comp.numLayers; ai++) {{
                if (!comp.layer(ai).locked) targetLayers.push(comp.layer(ai));
            }}
        }}

        function collectExprProps(grp, out, depth) {{
            if (!grp || depth > 8 || !grp.numProperties) return;
            for (var p = 1; p <= grp.numProperties; p++) {{
                var child = grp.property(p);
                if (!child) continue;
                if (child.propertyType === PropertyType.PROPERTY) {{
                    if (child.canSetExpression && child.expressionEnabled && child.expression) {{
                        out.push(child);
                    }}
                }} else if (child.numProperties > 0) {{
                    collectExprProps(child, out, depth + 1);
                }}
            }}
        }}

        function valsNearlyEqual(a, b) {{
            if (typeof a === "number" && typeof b === "number") return Math.abs(a - b) < 1e-4;
            if ((a instanceof Array) && (b instanceof Array) && a.length === b.length) {{
                for (var k = 0; k < a.length; k++) {{
                    if (Math.abs(Number(a[k]) - Number(b[k])) >= 1e-4) return false;
                }}
                return true;
            }}
            return String(a) === String(b);
        }}

        var times = [];
        for (var t = tStart; t <= tEnd + 1e-5; t += dt) {{
            times.push(Math.min(tEnd, t));
            if (times.length >= 3600) break;
        }}
        if (times.length === 0) times.push(tStart);

        var bakedProps = 0;
        var staticBaked = 0;
        var totalKeysWritten = 0;
        var details = [];
        var prevDraft = Boolean(comp.draft3d);
        try {{ comp.draft3d = true; }} catch (_) {{}}
        try {{
            for (var tl = 0; tl < targetLayers.length; tl++) {{
                var lyr = targetLayers[tl];
                if (lyr.locked) continue;
                var propsToBake = [];
                if (args.propertyPath) {{
                    var singleP = __agyResolveProperty(lyr, args.propertyPath);
                    if (singleP && singleP.canSetExpression && singleP.expressionEnabled && singleP.expression) {{
                        propsToBake.push(singleP);
                    }}
                }} else {{
                    collectExprProps(lyr, propsToBake, 0);
                }}
                for (var pi = 0; pi < propsToBake.length; pi++) {{
                    var prop = propsToBake[pi];
                    if (!prop.isTimeVarying) continue;
                    try {{
                        var sampled = [];
                        var isStatic = true;
                        var firstV = prop.valueAtTime(times[0], false);
                        sampled.push(firstV);
                        for (var si = 1; si < times.length; si++) {{
                            var sv = prop.valueAtTime(times[si], false);
                            sampled.push(sv);
                            if (isStatic && !valsNearlyEqual(firstV, sv)) isStatic = false;
                        }}
                        if (prop.numKeys > 0) {{
                            for (var rk = prop.numKeys; rk >= 1; rk--) {{
                                try {{ prop.removeKey(rk); }} catch (_) {{}}
                            }}
                        }}
                        if (isStatic) {{
                            prop.setValue(firstV);
                            staticBaked++;
                        }} else {{
                            prop.setValuesAtTimes(times, sampled);
                            totalKeysWritten += times.length;
                        }}
                        if (clearExpr) prop.expression = "";
                        else prop.expressionEnabled = false;
                        bakedProps++;
                        details.push({{ layer: lyr.name, property: prop.name, staticOnly: isStatic, keys: isStatic ? 0 : times.length }});
                    }} catch (_) {{}}
                }}
            }}
        }} finally {{
            try {{ comp.draft3d = prevDraft; }} catch (_) {{}}
        }}

        return {{
            compName: comp.name,
            bakedProperties: bakedProps,
            staticExpressionsCollapsed: staticBaked,
            totalKeyframesWritten: totalKeysWritten,
            sampleStepFrames: stepFrames,
            timeRange: [Number(tStart.toFixed(4)), Number(tEnd.toFixed(4))],
            details: details
        }};
        """
        return run_extendscript(jsx, undo_name="Bake Expressions to Keyframes", label="ae_bake_expressions")

    if name == "ae_optimize_comp_render":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var changes = [];
        var bottlenecks = [];

        if (args.resolution) {{
            var rMap = {{ "full": [1, 1], "half": [2, 2], "third": [3, 3], "quarter": [4, 4] }};
            var rKey = String(args.resolution).toLowerCase();
            if (rMap[rKey]) {{
                comp.resolutionFactor = rMap[rKey];
                changes.push("resolutionFactor -> " + rKey);
            }}
        }}
        if (args.draft3d !== undefined && args.draft3d !== null) {{
            try {{ comp.draft3d = Boolean(args.draft3d); changes.push("draft3d -> " + Boolean(args.draft3d)); }} catch (_) {{}}
        }}
        if (args.motionBlur !== undefined && args.motionBlur !== null) {{
            comp.motionBlur = Boolean(args.motionBlur);
            changes.push("comp.motionBlur -> " + Boolean(args.motionBlur));
        }}
        if (args.frameBlending !== undefined && args.frameBlending !== null) {{
            comp.frameBlending = Boolean(args.frameBlending);
            changes.push("comp.frameBlending -> " + Boolean(args.frameBlending));
        }}
        if (args.bitsPerChannel !== undefined && args.bitsPerChannel !== null) {{
            var bpc = parseInt(args.bitsPerChannel, 10);
            if (bpc === 8 || bpc === 16 || bpc === 32) {{
                try {{ app.project.bitsPerChannel = bpc; changes.push("project.bitsPerChannel -> " + bpc + "-bpc"); }} catch (_) {{}}
            }}
        }}
        if (args.switchToClassic3D) {{
            try {{ comp.renderer = "ADBE Advanced 3d"; changes.push("comp.renderer -> Classic 3D"); }} catch (_) {{}}
        }}
        if (args.toggleProxies) {{
            var pMode = String(args.toggleProxies).toLowerCase();
            var useP = (pMode === "enable" || pMode === "on" || pMode === "true");
            var toggledProxies = 0;
            for (var pi = 1; pi <= app.project.numItems; pi++) {{
                var it = app.project.item(pi);
                if (it && it.proxySource) {{
                    try {{ it.useProxy = useP; toggledProxies++; }} catch (_) {{}}
                }}
            }}
            changes.push("Proxies " + (useP ? "enabled" : "disabled") + " on " + toggledProxies + " item(s)");
        }}

        // Project & renderer-level bottlenecks
        var renderer = "";
        try {{ renderer = String(comp.renderer || ""); }} catch (_) {{}}
        if (renderer.indexOf("Ernst") !== -1) {{
            bottlenecks.push({{ layer: "[Comp]", issue: "heavy_3d_renderer", detail: "Cinema 4D 3D renderer is CPU-heavy; Classic 3D is much faster for 2.5D/cards." }});
        }}
        if (app.project && app.project.bitsPerChannel === 32) {{
            bottlenecks.push({{ layer: "[Project]", issue: "32bpc_overhead", detail: "32-bpc float uses 4x RAM/bandwidth; switch to 8 or 16-bpc if HDR glow is unnecessary." }});
        }}

        function countLayerExpressions(grp, depth) {{
            if (!grp || depth > 6 || !grp.numProperties) return 0;
            var cnt = 0;
            for (var p = 1; p <= grp.numProperties; p++) {{
                var ch = grp.property(p);
                if (!ch) continue;
                if (ch.propertyType === PropertyType.PROPERTY) {{
                    if (ch.expressionEnabled && ch.expression) cnt++;
                }} else if (ch.numProperties > 0) {{
                    cnt += countLayerExpressions(ch, depth + 1);
                }}
            }}
            return cnt;
        }}

        var swapBlur = Boolean(args.replaceGaussianWithFastBoxBlur);
        var heavyFx = [
            "Gaussian Blur", "Camera Lens Blur", "Optical Flares", "Deep Glow",
            "Motion Tile", "Particle", "Turbulent Displace", "Vector Blur",
            "Force Motion Blur", "Pixel Motion Blur", "RSMB", "Twixtor", "Sapphire", "Element"
        ];
        var swappedCount = 0;
        var mutedCount = 0;
        var totalActiveExpressions = 0;

        for (var i = 1; i <= comp.numLayers; i++) {{
            var lyr = comp.layer(i);
            if (!lyr.enabled) continue;
            totalActiveExpressions += countLayerExpressions(lyr, 0);
            // Detect oversized 4K+ footage scaled way down
            if (lyr instanceof AVLayer && lyr.source && lyr.source.width >= 3000) {{
                try {{
                    var sc = lyr.property("ADBE Transform Group").property("ADBE Scale").value;
                    if (Math.max(Math.abs(sc[0]), Math.abs(sc[1])) < 45) {{
                        bottlenecks.push({{ layer: lyr.name, issue: "oversized_footage", detail: lyr.source.width + "x" + lyr.source.height + " scaled to " + Math.round(sc[0]) + "%" }});
                    }}
                }} catch (_) {{}}
            }}
            var fxP = lyr.property("ADBE Effect Parade");
            if (fxP && fxP.numProperties > 0) {{
                for (var f = fxP.numProperties; f >= 1; f--) {{
                    var fx = fxP.property(f);
                    if (!fx.enabled) continue;
                    var mn = String(fx.matchName || "");
                    var dn = String(fx.name || "");
                    if (swapBlur && !lyr.locked && (mn === "ADBE Gaussian Blur 2" || mn === "ADBE Gaussian Blur")) {{
                        try {{
                            var blurP = fx.property("Blurriness") || fx.property(1);
                            var bv = blurP.value;
                            var bExpr = blurP.expression;
                            var hasK = blurP.numKeys > 0;
                            if (!hasK) {{
                                var box = fxP.addProperty("ADBE Box Blur2");
                                box.name = dn + " (Fast Box)";
                                box.property("Blur Radius").setValue(Number(bv) * 0.65);
                                if (bExpr) box.property("Blur Radius").expression = bExpr;
                                try {{ box.property("Iterations").setValue(2); }} catch (_) {{}}
                                try {{ box.property("Repeat Edge Pixels").setValue(1); }} catch (_) {{}}
                                fx.remove();
                                swappedCount++;
                                continue;
                            }}
                        }} catch (_) {{}}
                    }}
                    if (mn === "ADBE Tile") {{
                        try {{
                            var ow = Number(fx.property("Output Width").value || 100);
                            var oh = Number(fx.property("Output Height").value || 100);
                            if (ow > 200 || oh > 200) {{
                                bottlenecks.push({{ layer: lyr.name, issue: "extreme_motion_tile", detail: "Motion Tile " + Math.round(ow) + "%x" + Math.round(oh) + "% allocates huge VRAM buffer." }});
                            }}
                        }} catch (_) {{}}
                    }}
                    for (var h = 0; h < heavyFx.length; h++) {{
                        if (dn.indexOf(heavyFx[h]) !== -1 || mn.indexOf(heavyFx[h]) !== -1) {{
                            bottlenecks.push({{ layer: lyr.name, issue: "heavy_effect", detail: dn + " (" + mn + ")" }});
                            if (args.muteHeavyEffectsForPreview && !lyr.locked) {{
                                fx.enabled = false;
                                mutedCount++;
                            }}
                            break;
                        }}
                    }}
                }}
            }}
        }}
        if (totalActiveExpressions >= 10) {{
            bottlenecks.push({{ layer: "[Comp]", issue: "high_expression_count", detail: totalActiveExpressions + " live expressions; run ae_animate(action='bake_expressions') to bake to C++ keyframes." }});
        }}
        if (swappedCount > 0) changes.push("Swapped " + swappedCount + " Gaussian Blur(s) -> GPU Fast Box Blur");
        if (mutedCount > 0) changes.push("Muted " + mutedCount + " heavy effect(s) for preview");

        return {{
            compName: comp.name,
            renderer: renderer,
            bitsPerChannel: app.project ? app.project.bitsPerChannel : null,
            resolutionFactor: comp.resolutionFactor,
            draft3d: comp.draft3d,
            motionBlur: comp.motionBlur,
            activeExpressions: totalActiveExpressions,
            changesApplied: changes,
            bottleneckCount: bottlenecks.length,
            bottlenecks: bottlenecks
        }};
        """
        return run_extendscript(jsx, undo_name="Optimize Comp Render", label="ae_optimize_comp_render")

    res_3d = handle_3d_tool(name, args, run_extendscript)
    if res_3d is not None:
        return res_3d

    res_fx = handle_fx_tool(name, args, run_extendscript)
    if res_fx is not None:
        return res_fx

    res_path = handle_path_tool(name, args, run_extendscript)
    if res_path is not None:
        return res_path

    return None
