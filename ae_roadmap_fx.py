#!/usr/bin/env python3
"""
Roadmap Batch 5: Shape Modifiers (Gradients, Merge Paths, Offset Paths, Round Corners)
and Procedural Text "Magnetic Repel" Field Effector for Adobe After Effects MCP Server.

Pure Python + ES3 ExtendScript, zero external dependencies.
"""

import json
from typing import Any, Callable, Dict, List, Optional


def js_val(v: Any) -> str:
    return json.dumps(v)


MERGE_MODES = ["merge", "add", "subtract", "intersect", "exclude"]
LINE_JOINS = ["miter", "round", "bevel"]


# ---------------------------------------------------------------------------
# Tool Schemas (Batch 5)
# ---------------------------------------------------------------------------

ROADMAP_FX_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "ae_add_shape_modifiers",
        "description": "Add and configure vector modifiers and gradients on any existing Shape Layer: Gradient Fill / Gradient Stroke (exact hex colors via Gradient Ramp / 4-Color Gradient OR native vector G-Fill / G-Stroke), Merge Paths (merge, add, subtract, intersect, exclude), Offset Paths (expand/contract with copies), and Round Corners.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Target Shape Layer name or 1-based index."},
                "groupName": {
                    "type": "string",
                    "description": "Optional shape group name inside Contents to target (omit to add modifiers at Root Vectors level or first group).",
                },
                "mergePaths": {
                    "type": "string",
                    "enum": MERGE_MODES,
                    "description": "Add a Merge Paths boolean operator ('merge', 'add', 'subtract', 'intersect', 'exclude').",
                },
                "offsetPaths": {
                    "type": "object",
                    "description": "Add Offset Paths: { amount: number (px, + expands / - shrinks), lineJoin?: 'miter'|'round'|'bevel', miterLimit?: number, copies?: int, copyOffset?: number }.",
                },
                "roundCorners": {
                    "type": "number",
                    "description": "Add Round Corners modifier with this radius in pixels.",
                },
                "gradientFill": {
                    "type": "object",
                    "description": "Apply a gradient fill: { type?: 'linear'|'radial', colors?: ['#hex1','#hex2',...] (2 colors -> Gradient Ramp, 3-4 colors -> 4-Color Gradient for exact scriptable colors), startPoint?: [x,y], endPoint?: [x,y], opacity?: 0..100, useNativeVectorGradient?: boolean }.",
                },
                "gradientStroke": {
                    "type": "object",
                    "description": "Add a native Vector Gradient Stroke: { type?: 'linear'|'radial', width?: number, startPoint?: [x,y], endPoint?: [x,y], opacity?: 0..100 }.",
                },
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_text_field_effector",
        "description": "Build a Procedural Text 'Magnetic Repel' Field Effector: creates an Effector Null with live Falloff Radius, Push Strength, Scale Boost, Max Rotation, Attract/Repel toggle, and Smooth Ease sliders. Moving or animating the Effector Null pushes, scales, and rotates individual letters radially—supports both non-destructive single-layer Expression Selector mode and pixel-accurate `decomposePerCharacter: true` mode.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Target Text Layer name or 1-based index."},
                "effectorNullName": {"type": "string", "description": "Name for the magnetic effector null (default: 'Text Effector Null')."},
                "falloffRadius": {"type": "number", "description": "Influence radius in pixels (default: 240)."},
                "pushStrength": {"type": "number", "description": "Maximum push/pull displacement in pixels (default: 95)."},
                "scaleBoost": {"type": "number", "description": "Scale percentage delta when fully influenced (e.g. 25 grows to 125%, -40 shrinks to 60%; default: 25)."},
                "maxRotation": {"type": "number", "description": "Maximum tilt rotation in degrees when influenced (default: 22)."},
                "attract": {"type": "boolean", "description": "False (default) = Repel letters away from Null; True = Attract letters toward Null."},
                "smoothEase": {"type": "boolean", "description": "Use smooth ease() falloff instead of linear() (default: true)."},
                "decomposePerCharacter": {
                    "type": "boolean",
                    "description": "False (default) = non-destructive single Text Layer using native Expression Selectors; True = splits into per-character layers measured with exact font kerning for 100% pixel-accurate multi-line physics.",
                },
                "shySubLayers": {
                    "type": "boolean",
                    "description": "When decomposePerCharacter is true, mark generated character layers shy (default: false).",
                },
            },
            "required": ["layer"],
        },
    },
]


# ---------------------------------------------------------------------------
# ExtendScript Templates (raw strings — zero Python escape issues)
# ---------------------------------------------------------------------------

JSX_SHAPE_MODIFIERS = r"""
var args = __ARGS__;
var comp = __agyFindComp(args.compName);
var lyr = __agyFindLayer(comp, args.layer);
if (!(lyr instanceof ShapeLayer)) {
    throw new Error("Layer '" + lyr.name + "' is not a ShapeLayer.");
}
if (lyr.locked) throw new Error("Layer '" + lyr.name + "' is locked.");

var rootV = lyr.property("ADBE Root Vectors Group");
var targetGrp = rootV;
if (args.groupName) {
    var found = rootV.property(String(args.groupName));
    if (!found) {
        for (var g = 1; g <= rootV.numProperties; g++) {
            if (rootV.property(g).name.toLowerCase() === String(args.groupName).toLowerCase()) {
                found = rootV.property(g);
                break;
            }
        }
    }
    if (!found) throw new Error("Shape group '" + args.groupName + "' not found on layer '" + lyr.name + "'.");
    var innerV = found.property("ADBE Vectors Group");
    targetGrp = innerV ? innerV : found;
}

var applied = [];
var notes = [];

if (args.mergePaths) {
    var modeMap = { "merge": 1, "add": 2, "subtract": 3, "intersect": 4, "exclude": 5 };
    var modeKey = String(args.mergePaths).toLowerCase();
    var mp = targetGrp.addProperty("ADBE Vector Filter - Merge");
    mp.property("ADBE Vector Merge Type").setValue(modeMap[modeKey] || 1);
    applied.push("Merge Paths (" + modeKey + ")");
}

if (args.offsetPaths) {
    var opCfg = args.offsetPaths;
    var op = targetGrp.addProperty("ADBE Vector Filter - Offset");
    if (opCfg.amount !== undefined && opCfg.amount !== null) {
        op.property("ADBE Vector Offset Amount").setValue(Number(opCfg.amount));
    }
    if (opCfg.lineJoin) {
        var joinMap = { "miter": 1, "round": 2, "bevel": 3 };
        var jk = String(opCfg.lineJoin).toLowerCase();
        op.property("ADBE Vector Offset Line Join").setValue(joinMap[jk] || 1);
    }
    if (opCfg.miterLimit !== undefined && opCfg.miterLimit !== null) {
        try { op.property("ADBE Vector Offset Miter Limit").setValue(Number(opCfg.miterLimit)); } catch (_) {}
    }
    if (opCfg.copies !== undefined && opCfg.copies !== null) {
        try { op.property("ADBE Vector Offset Copies").setValue(Math.max(1, Number(opCfg.copies))); } catch (_) {}
    }
    if (opCfg.copyOffset !== undefined && opCfg.copyOffset !== null) {
        try { op.property("ADBE Vector Offset Copy Offset").setValue(Number(opCfg.copyOffset)); } catch (_) {}
    }
    applied.push("Offset Paths");
}

if (args.roundCorners !== undefined && args.roundCorners !== null) {
    var rc = targetGrp.addProperty("ADBE Vector Filter - RC");
    rc.property("ADBE Vector RoundCorner Radius").setValue(Number(args.roundCorners));
    applied.push("Round Corners (" + Number(args.roundCorners) + "px)");
}

if (args.gradientFill) {
    var gf = args.gradientFill;
    var gType = String(gf.type || "linear").toLowerCase();
    var colors = gf.colors || [];
    var useNative = Boolean(gf.useNativeVectorGradient) || (colors.length === 0);

    if (useNative) {
        var gFill = targetGrp.addProperty("ADBE Vector Graphic - G-Fill");
        gFill.property("ADBE Vector Grad Type").setValue(gType === "radial" ? 2 : 1);
        if (gf.startPoint) gFill.property("ADBE Vector Grad Start Pt").setValue(gf.startPoint);
        if (gf.endPoint) gFill.property("ADBE Vector Grad End Pt").setValue(gf.endPoint);
        if (gf.opacity !== undefined && gf.opacity !== null) {
            gFill.property("ADBE Vector Fill Opacity").setValue(Number(gf.opacity));
        }
        applied.push("Native Vector Gradient Fill (" + gType + ")");
        if (colors.length > 0) {
            notes.push("AE ExtendScript does not expose native G-Fill color stops; omit useNativeVectorGradient to apply exact hex colors via Gradient Ramp / 4-Color Gradient.");
        }
    }

    if (colors.length >= 2 && !Boolean(gf.useNativeVectorGradient)) {
        // Use scriptable Gradient Ramp (2 colors) or 4-Color Gradient (3-4 colors) for exact hex color stops.
        // Effect point controls on a Shape Layer live in layer-buffer space (origin at [comp.width/2, comp.height/2]).
        var fxParade = lyr.property("ADBE Effect Parade");
        var rect = lyr.sourceRectAtTime(comp.time, false);
        var minX = (comp.width / 2.0) + rect.left;
        var maxX = minX + rect.width;
        var minY = (comp.height / 2.0) + rect.top;
        var maxY = minY + rect.height;
        if (rect.width <= 0 || rect.height <= 0) {
            minX = comp.width * 0.25; maxX = comp.width * 0.75;
            minY = comp.height * 0.25; maxY = comp.height * 0.75;
        }
        if (colors.length === 2) {
            var ramp = fxParade.addProperty("ADBE Ramp");
            ramp.name = "Shape Gradient Fill";
            var c1 = __agyNormalizeColor(colors[0], [0.2, 0.4, 1.0]);
            var c2 = __agyNormalizeColor(colors[1], [0.9, 0.2, 0.6]);
            var sPt = gf.startPoint || (gType === "radial" ? [(minX + maxX) / 2, (minY + maxY) / 2] : [minX, minY]);
            var ePt = gf.endPoint || [maxX, maxY];
            ramp.property("ADBE Ramp-0001").setValue(sPt);
            ramp.property("ADBE Ramp-0002").setValue(c1);
            ramp.property("ADBE Ramp-0003").setValue(ePt);
            ramp.property("ADBE Ramp-0004").setValue(c2);
            ramp.property("ADBE Ramp-0005").setValue(gType === "radial" ? 2 : 1);
            if (gf.opacity !== undefined && gf.opacity !== null) {
                try { ramp.property("ADBE Ramp-0007").setValue(Math.max(0, Math.min(100, 100 - Number(gf.opacity)))); } catch (_) {}
            }
            applied.push("Gradient Ramp Fill (2 colors, " + gType + ")");
        } else {
            var g4 = fxParade.addProperty("ADBE 4ColorGradient");
            g4.name = "Shape 4-Color Gradient";
            var colArr = [
                __agyNormalizeColor(colors[0], [0.4, 0.4, 1.0]),
                __agyNormalizeColor(colors[1], [0.9, 0.3, 0.6]),
                __agyNormalizeColor(colors[2], [0.1, 0.8, 0.6]),
                __agyNormalizeColor(colors[Math.min(3, colors.length - 1)], [1.0, 0.7, 0.2])
            ];
            g4.property("ADBE 4ColorGradient-0001").setValue([minX, minY]);
            g4.property("ADBE 4ColorGradient-0002").setValue(colArr[0]);
            g4.property("ADBE 4ColorGradient-0003").setValue([maxX, minY]);
            g4.property("ADBE 4ColorGradient-0004").setValue(colArr[1]);
            g4.property("ADBE 4ColorGradient-0005").setValue([minX, maxY]);
            g4.property("ADBE 4ColorGradient-0006").setValue(colArr[2]);
            g4.property("ADBE 4ColorGradient-0007").setValue([maxX, maxY]);
            g4.property("ADBE 4ColorGradient-0008").setValue(colArr[3]);
            if (gf.opacity !== undefined && gf.opacity !== null) {
                try { g4.property("ADBE 4ColorGradient-0011").setValue(Math.max(0, Math.min(100, Number(gf.opacity)))); } catch (_) {}
            }
            applied.push("4-Color Gradient Fill (" + colors.length + " colors)");
        }
    }
}

if (args.gradientStroke) {
    var gs = args.gradientStroke;
    var gsType = String(gs.type || "linear").toLowerCase();
    var gStroke = targetGrp.addProperty("ADBE Vector Graphic - G-Stroke");
    gStroke.property("ADBE Vector Grad Type").setValue(gsType === "radial" ? 2 : 1);
    if (gs.width !== undefined && gs.width !== null) {
        gStroke.property("ADBE Vector Stroke Width").setValue(Number(gs.width));
    }
    if (gs.startPoint) gStroke.property("ADBE Vector Grad Start Pt").setValue(gs.startPoint);
    if (gs.endPoint) gStroke.property("ADBE Vector Grad End Pt").setValue(gs.endPoint);
    if (gs.opacity !== undefined && gs.opacity !== null) {
        gStroke.property("ADBE Vector Stroke Opacity").setValue(Number(gs.opacity));
    }
    applied.push("Native Vector Gradient Stroke (" + gsType + ")");
}

return {
    layer: lyr.name,
    applied: applied,
    notes: notes
};
"""

JSX_TEXT_FIELD_EFFECTOR = r"""
var args = __ARGS__;
var comp = __agyFindComp(args.compName);
var lyr = __agyFindLayer(comp, args.layer);
if (!(lyr instanceof TextLayer)) {
    throw new Error("Layer '" + lyr.name + "' is not a TextLayer.");
}
if (lyr.locked) throw new Error("Layer '" + lyr.name + "' is locked.");

var effName = String(args.effectorNullName || "Text Effector Null");
var radiusVal = (args.falloffRadius !== undefined && args.falloffRadius !== null) ? Number(args.falloffRadius) : 240;
var pushVal = (args.pushStrength !== undefined && args.pushStrength !== null) ? Number(args.pushStrength) : 95;
var scaleVal = (args.scaleBoost !== undefined && args.scaleBoost !== null) ? Number(args.scaleBoost) : 25;
var rotVal = (args.maxRotation !== undefined && args.maxRotation !== null) ? Number(args.maxRotation) : 22;
var attractMode = Boolean(args.attract);
var smoothEase = (args.smoothEase === undefined) ? true : Boolean(args.smoothEase);
var decompose = Boolean(args.decomposePerCharacter);
var shySubs = Boolean(args.shySubLayers);

// Create or reuse Effector Null
var existingEff = comp.layer(effName);
var effNull;
if (existingEff && existingEff.nullLayer) {
    effNull = existingEff;
} else {
    var finalEffName = existingEff ? (effName + " (Field)") : effName;
    effNull = comp.layers.addNull(comp.duration);
    effNull.name = finalEffName;
    effNull.label = 1;
    var effTr = effNull.property("ADBE Transform Group");
    effTr.property("ADBE Anchor Point").setValue([0, 0]);
    var lyrPos = lyr.property("ADBE Transform Group").property("ADBE Position");
    var startPos = [comp.width / 2.0, comp.height / 2.0];
    if (lyrPos.dimensionsSeparated) {
        startPos = [
            lyr.property("ADBE Transform Group").property("ADBE Position_0").value,
            lyr.property("ADBE Transform Group").property("ADBE Position_1").value
        ];
    } else {
        var pv = lyrPos.value;
        startPos = [pv[0], pv[1]];
    }
    effTr.property("ADBE Position").setValue(startPos);
}

var fxP = effNull.property("ADBE Effect Parade");
function upsertFieldCtrl(mn, cLabel, val) {
    var fx = fxP.property(cLabel);
    if (!fx) { fx = fxP.addProperty(mn); fx.name = cLabel; }
    fx.property(1).setValue(val);
    return fx;
}
upsertFieldCtrl("ADBE Slider Control", "Falloff Radius", Math.max(1, radiusVal));
upsertFieldCtrl("ADBE Slider Control", "Push Strength", pushVal);
upsertFieldCtrl("ADBE Slider Control", "Scale Boost %", scaleVal);
upsertFieldCtrl("ADBE Slider Control", "Max Rotation", rotVal);
upsertFieldCtrl("ADBE Checkbox Control", "Attract Mode", attractMode ? 1 : 0);
upsertFieldCtrl("ADBE Checkbox Control", "Smooth Ease", smoothEase ? 1 : 0);

var safeEff = effNull.name.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/[\r\n]+/g, " ");

if (!decompose) {
    // Mode A: Non-destructive single Text Layer with 2 Expression Selectors
    // (1) Radial 2D Push Animator — Animator Position = [Push, Push], Amount = [dirX * falloff * 100, dirY * falloff * 100]
    // (2) Scale & Rotation Animator — scalar Amount = falloff * 100
    var textProps = lyr.property("ADBE Text Properties");
    var animators = textProps.property("ADBE Text Animators");

    // Shared char-position estimator expression block:
    // O(1) fast path for single-line text (0 loops, 0 regexes) + cached sourceRectAtTime(0) for static text!
    var charPosEstimator =
        'var eff = thisComp.layer("' + safeEff + '");\n' +
        'var rad = Math.max(1, eff.effect("Falloff Radius")("Slider"));\n' +
        'var useEase = eff.effect("Smooth Ease")("Checkbox") == 1;\n' +
        'var raw = String(text.sourceText.value);\n' +
        'var tRef = (text.sourceText.numKeys > 0) ? time : 0;\n' +
        'var r = sourceRectAtTime(tRef, false);\n' +
        'var fx = 0.5, fy = 0.5;\n' +
        'if (raw.indexOf("\\r") === -1 && raw.indexOf("\\n") === -1) {\n' +
        '  fx = (textTotal > 1) ? ((textIndex - 0.5) / textTotal) : 0.5;\n' +
        '} else {\n' +
        '  var lines = raw.replace(/\\r\\n/g, "\\r").replace(/\\n/g, "\\r").split("\\r");\n' +
        '  var lineCount = Math.max(1, lines.length);\n' +
        '  var idx = textIndex - 1;\n' +
        '  var acc = 0, myLine = 0, myCol = 0, myLineLen = 1;\n' +
        '  for (var li = 0; li < lines.length; li++) {\n' +
        '    var nChars = lines[li].replace(/\\s+/g, "").length;\n' +
        '    if (idx < acc + nChars) { myLine = li; myCol = idx - acc; myLineLen = Math.max(1, nChars); break; }\n' +
        '    acc += nChars;\n' +
        '  }\n' +
        '  fx = (myLineLen > 1) ? ((myCol + 0.5) / myLineLen) : 0.5;\n' +
        '  fy = (lineCount > 1) ? ((myLine + 0.5) / lineCount) : 0.5;\n' +
        '}\n' +
        'var charLocal = [r.left + r.width * fx, r.top + r.height * fy];\n' +
        'var charComp = thisLayer.toComp(charLocal);\n' +
        'var effComp = eff.toComp(eff.anchorPoint);\n' +
        'var dx = charComp[0] - effComp[0];\n' +
        'var dy = charComp[1] - effComp[1];\n' +
        'var d = Math.sqrt(dx * dx + dy * dy);\n' +
        'var falloff = useEase ? ease(d, 0, rad, 1, 0) : linear(d, 0, rad, 1, 0);\n';

    var createdAnims = [];

    // Animator 1: Radial Push (with Attract overshoot clamp so pulled letters stop cleanly at the Null)
    var pushAnim = animators.addProperty("ADBE Text Animator");
    pushAnim.name = "Magnetic Push";
    var pushPosProp = pushAnim.property("ADBE Text Animator Properties").addProperty("ADBE Text Position 3D");
    pushPosProp.expression =
        'var s = thisComp.layer("' + safeEff + '").effect("Push Strength")("Slider"); [s, s, 0];';
    var pushSel = pushAnim.property("ADBE Text Selectors").addProperty("ADBE Text Expressible Selector");
    pushSel.property("ADBE Text Range Type2").setValue(2); // Characters Excluding Spaces
    pushSel.property("ADBE Text Expressible Amount").expression =
        charPosEstimator +
        'var pushS = eff.effect("Push Strength")("Slider");\n' +
        'var sign = (eff.effect("Attract Mode")("Checkbox") == 1) ? -1 : 1;\n' +
        'var nx = (d > 0.001) ? (dx / d) : 0;\n' +
        'var ny = (d > 0.001) ? (dy / d) : -1;\n' +
        'var pulling = (sign * pushS < 0);\n' +
        'var effFalloff = (pulling && Math.abs(pushS) > 0.001) ? Math.min(falloff, d / Math.abs(pushS)) : falloff;\n' +
        '[nx * sign * effFalloff * 100, ny * sign * effFalloff * 100, 0];';
    createdAnims.push(pushAnim.name);

    // Animator 2: Scale Boost (skipped if scaleBoost === 0 for lighter AE render!)
    if (scaleVal !== 0) {
        var srAnim = animators.addProperty("ADBE Text Animator");
        srAnim.name = "Magnetic Scale";
        var srProps = srAnim.property("ADBE Text Animator Properties");
        var srScale = srProps.addProperty("ADBE Text Scale 3D");
        srScale.expression =
            'var b = thisComp.layer("' + safeEff + '").effect("Scale Boost %")("Slider"); [100 + b, 100 + b, 100];';
        var srSel = srAnim.property("ADBE Text Selectors").addProperty("ADBE Text Expressible Selector");
        srSel.property("ADBE Text Range Type2").setValue(2); // Characters Excluding Spaces
        srSel.property("ADBE Text Expressible Amount").expression =
            charPosEstimator +
            'falloff * 100;';
        createdAnims.push(srAnim.name);
    }

    // Animator 3: Directional Tilt (skipped if maxRotation === 0 for lighter AE render!)
    if (rotVal !== 0) {
        var rotAnim = animators.addProperty("ADBE Text Animator");
        rotAnim.name = "Magnetic Tilt";
        var rotP = rotAnim.property("ADBE Text Animator Properties").addProperty("ADBE Text Rotation");
        rotP.expression = 'thisComp.layer("' + safeEff + '").effect("Max Rotation")("Slider");';
        var rotSel = rotAnim.property("ADBE Text Selectors").addProperty("ADBE Text Expressible Selector");
        rotSel.property("ADBE Text Range Type2").setValue(2);
        rotSel.property("ADBE Text Expressible Amount").expression =
            charPosEstimator +
            'var side = (dx >= 0) ? 1 : -1;\n' +
            'side * falloff * 100;';
        createdAnims.push(rotAnim.name);
    }

    return {
        mode: "expression_selector",
        textLayer: lyr.name,
        effectorNull: effNull.name,
        animatorsCreated: createdAnims
    };
}

// Mode B: decomposePerCharacter = true (exact kerning measurement via temporary probe text layer)
var origDoc = lyr.property("ADBE Text Properties").property("ADBE Text Document").value;
if (origDoc.boxText) {
    throw new Error("decomposePerCharacter does not support Paragraph (Box) Text; use point text or set decomposePerCharacter=false.");
}
var rawText = String(origDoc.text).replace(/\r\n/g, "\r").replace(/\n/g, "\r");
var lines = rawText.split("\r");
var origRect = lyr.sourceRectAtTime(comp.time, false);
var origTr = lyr.property("ADBE Transform Group");
var origAnc = origTr.property("ADBE Anchor Point").value;
var origPosProp = origTr.property("ADBE Position");
var origPos = origPosProp.dimensionsSeparated
    ? [origTr.property("ADBE Position_0").value, origTr.property("ADBE Position_1").value]
    : origPosProp.value;
var origSc = origTr.property("ADBE Scale").value;
var sx = origSc[0] / 100.0;
var sy = origSc[1] / 100.0;
var origRotDeg = origTr.property("ADBE Rotate Z").value;
var origRotRad = origRotDeg * Math.PI / 180.0;
var cosR = Math.cos(origRotRad);
var sinR = Math.sin(origRotRad);

// Measure line-by-line exact character centers using a temporary clone layer
var probe = lyr.duplicate();
probe.name = "__agy_kern_probe";
probe.enabled = false;
var probeDocProp = probe.property("ADBE Text Properties").property("ADBE Text Document");

var leadingPx = origDoc.autoLeading ? (origDoc.fontSize * 1.2) : origDoc.leading;
var charLayers = [];

try {
    for (var li = 0; li < lines.length; li++) {
        var lineStr = lines[li];
        if (!lineStr || lineStr.replace(/\s+/g, "").length === 0) continue;

        var pDocLine = probeDocProp.value;
        pDocLine.text = lineStr;
        pDocLine.justification = ParagraphJustification.LEFT_JUSTIFY;
        probeDocProp.setValue(pDocLine);
        var fullLineRect = probe.sourceRectAtTime(comp.time, false);

        // Compute horizontal offset of this line inside the original layer's local space
        var lineOriginX = origRect.left;
        if (origDoc.justification === ParagraphJustification.CENTER_JUSTIFY) {
            lineOriginX = origRect.left + (origRect.width - fullLineRect.width) / 2.0;
        } else if (origDoc.justification === ParagraphJustification.RIGHT_JUSTIFY) {
            lineOriginX = origRect.left + (origRect.width - fullLineRect.width);
        }
        var lineBaseY = origRect.top + fullLineRect.height * 0.5 + li * leadingPx;

        var prevW = fullLineRect.left;
        for (var ci = 0; ci < lineStr.length; ci++) {
            var ch = lineStr.charAt(ci);
            var prefix = lineStr.substring(0, ci + 1);
            var pDocPref = probeDocProp.value;
            pDocPref.text = prefix;
            probeDocProp.setValue(pDocPref);
            var prefRect = probe.sourceRectAtTime(comp.time, false);
            var curW = prefRect.left + prefRect.width;

            if (/\s/.test(ch)) {
                // Advance cursor across spaces using a sentinel sandwich
                var pDocSent = probeDocProp.value;
                pDocSent.text = prefix + "|";
                probeDocProp.setValue(pDocSent);
                var sentRect = probe.sourceRectAtTime(comp.time, false);
                var sentRight = sentRect.left + sentRect.width;
                pDocSent.text = "|";
                probeDocProp.setValue(pDocSent);
                var barW = probe.sourceRectAtTime(comp.time, false).width;
                prevW = Math.max(prevW, sentRight - barW);
                continue;
            }

            var chLayer = lyr.duplicate();
            chLayer.name = lyr.name + " [" + ch + "]";
            var chDocProp = chLayer.property("ADBE Text Properties").property("ADBE Text Document");
            var cDoc = chDocProp.value;
            cDoc.text = ch;
            cDoc.justification = ParagraphJustification.CENTER_JUSTIFY;
            chDocProp.setValue(cDoc);

            var chRect = chLayer.sourceRectAtTime(comp.time, false);
            var chTr = chLayer.property("ADBE Transform Group");
            chTr.property("ADBE Anchor Point").setValue([chRect.left + chRect.width / 2.0, chRect.top + chRect.height / 2.0]);

            var charMidXLocal = lineOriginX + (prevW - fullLineRect.left) + (curW - prevW) / 2.0;
            var lx = (charMidXLocal - origAnc[0]) * sx;
            var ly = (lineBaseY - origAnc[1]) * sy;
            var worldX = origPos[0] + lx * cosR - ly * sinR;
            var worldY = origPos[1] + lx * sinR + ly * cosR;
            var worldZ = origPos.length > 2 ? origPos[2] : 0;
            var chPosProp = chTr.property("ADBE Position");
            if (chPosProp.dimensionsSeparated) chPosProp.dimensionsSeparated = false;
            chPosProp.setValue(chLayer.threeDLayer ? [worldX, worldY, worldZ] : [worldX, worldY]);

            var basePosLiteral = chLayer.threeDLayer
                ? ("[" + worldX.toFixed(3) + ", " + worldY.toFixed(3) + ", " + worldZ.toFixed(3) + "]")
                : ("[" + worldX.toFixed(3) + ", " + worldY.toFixed(3) + "]");

            // Pre-expression world XY via parent.toComp(value) avoids circular dependency inside Position;
            // Attract overshoot is clamped so pulled glyphs stop cleanly at the Effector Null.
            chPosProp.expression =
                'var eff = thisComp.layer("' + safeEff + '");\n' +
                'var rad = Math.max(1, eff.effect("Falloff Radius")("Slider"));\n' +
                'var push = eff.effect("Push Strength")("Slider");\n' +
                'var sign = (eff.effect("Attract Mode")("Checkbox") == 1) ? -1 : 1;\n' +
                'var useEase = eff.effect("Smooth Ease")("Checkbox") == 1;\n' +
                'var myComp = hasParent ? parent.toComp(value) : value;\n' +
                'var effComp = eff.toComp(eff.anchorPoint);\n' +
                'var dx = myComp[0] - effComp[0];\n' +
                'var dy = myComp[1] - effComp[1];\n' +
                'var d = Math.sqrt(dx * dx + dy * dy);\n' +
                'var f = useEase ? ease(d, 0, rad, 1, 0) : linear(d, 0, rad, 1, 0);\n' +
                'var nx = (d > 0.001) ? (dx / d) : 0;\n' +
                'var ny = (d > 0.001) ? (dy / d) : -1;\n' +
                'var effDir = sign * (push < 0 ? -1 : 1);\n' +
                'var mag = Math.abs(push) * f;\n' +
                'if (effDir < 0) mag = Math.min(mag, d);\n' +
                'var ox = nx * effDir * mag;\n' +
                'var oy = ny * effDir * mag;\n' +
                'value.length > 2 ? [value[0] + ox, value[1] + oy, value[2]] : [value[0] + ox, value[1] + oy];';

            // Use pre-push rest position literal so Scale & Rotation measure undisturbed distance (no feedback drift)
            chTr.property("ADBE Scale").expression =
                'var eff = thisComp.layer("' + safeEff + '");\n' +
                'var rad = Math.max(1, eff.effect("Falloff Radius")("Slider"));\n' +
                'var boost = eff.effect("Scale Boost %")("Slider");\n' +
                'var useEase = eff.effect("Smooth Ease")("Checkbox") == 1;\n' +
                'var baseP = ' + basePosLiteral + ';\n' +
                'var myComp = hasParent ? parent.toComp(baseP) : baseP;\n' +
                'var effComp = eff.toComp(eff.anchorPoint);\n' +
                'var d = length([myComp[0], myComp[1]], [effComp[0], effComp[1]]);\n' +
                'var f = useEase ? ease(d, 0, rad, 1, 0) : linear(d, 0, rad, 1, 0);\n' +
                'var mult = (100 + boost * f) / 100;\n' +
                'value.length > 2 ? [value[0] * mult, value[1] * mult, value[2]] : [value[0] * mult, value[1] * mult];';

            chTr.property("ADBE Rotate Z").expression =
                'var eff = thisComp.layer("' + safeEff + '");\n' +
                'var rad = Math.max(1, eff.effect("Falloff Radius")("Slider"));\n' +
                'var maxR = eff.effect("Max Rotation")("Slider");\n' +
                'var useEase = eff.effect("Smooth Ease")("Checkbox") == 1;\n' +
                'var baseP = ' + basePosLiteral + ';\n' +
                'var myComp = hasParent ? parent.toComp(baseP) : baseP;\n' +
                'var effComp = eff.toComp(eff.anchorPoint);\n' +
                'var dx = myComp[0] - effComp[0];\n' +
                'var dy = myComp[1] - effComp[1];\n' +
                'var d = Math.sqrt(dx * dx + dy * dy);\n' +
                'var f = useEase ? ease(d, 0, rad, 1, 0) : linear(d, 0, rad, 1, 0);\n' +
                'value + (dx >= 0 ? 1 : -1) * maxR * f;';

            if (shySubs) chLayer.shy = true;
            charLayers.push(chLayer.name);
            prevW = curW;
        }
    }
} finally {
    try { probe.remove(); } catch (_) {}
}

lyr.enabled = false;
if (shySubs) { try { comp.hideShyLayers = true; } catch (_) {} }
effNull.moveToBeginning();

return {
    mode: "decompose_per_character",
    originalLayer: lyr.name,
    effectorNull: effNull.name,
    characterLayerCount: charLayers.length,
    characterLayers: charLayers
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

def handle_fx_tool(
    name: str,
    args: Dict[str, Any],
    run_extendscript: Callable[..., Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Execute a Batch 5 shape-modifier or text-field-effector tool."""

    if name == "ae_add_shape_modifiers":
        if not any(args.get(k) is not None for k in ("mergePaths", "offsetPaths", "roundCorners", "gradientFill", "gradientStroke")):
            return {
                "ok": False,
                "error": "Provide at least one modifier: mergePaths, offsetPaths, roundCorners, gradientFill, or gradientStroke.",
            }
        mp = args.get("mergePaths")
        if mp is not None and str(mp).lower() not in MERGE_MODES:
            return {"ok": False, "error": f"mergePaths must be one of {MERGE_MODES}."}
        op_cfg = args.get("offsetPaths")
        if isinstance(op_cfg, dict) and op_cfg.get("lineJoin") is not None:
            if str(op_cfg["lineJoin"]).lower() not in LINE_JOINS:
                return {"ok": False, "error": f"offsetPaths.lineJoin must be one of {LINE_JOINS}."}
        gf_cfg = args.get("gradientFill")
        if isinstance(gf_cfg, dict) and not gf_cfg.get("useNativeVectorGradient"):
            cols = gf_cfg.get("colors")
            if cols is not None and len(cols) == 1:
                return {"ok": False, "error": "gradientFill.colors requires at least 2 colors (2 for Gradient Ramp, 3-4 for 4-Color Gradient)."}
        jsx = _fill(JSX_SHAPE_MODIFIERS, ARGS=js_val(args))
        return run_extendscript(jsx, undo_name="Add Shape Modifiers", label="ae_add_shape_modifiers")

    if name == "ae_text_field_effector":
        rad = args.get("falloffRadius")
        if rad is not None and float(rad) <= 0:
            return {"ok": False, "error": "falloffRadius must be positive."}
        jsx = _fill(JSX_TEXT_FIELD_EFFECTOR, ARGS=js_val(args))
        return run_extendscript(jsx, undo_name="Text Magnetic Field Effector", label="ae_text_field_effector")

    return None
