#!/usr/bin/env python3
"""
Advanced Tooling, Storyboard Capture, MCP Resources, and MCP Prompts
for the Adobe After Effects 2023 MCP Server.
"""

import base64
import io
import json
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PILLOW = True
except Exception:
    HAS_PILLOW = False


def js_val(v: Any) -> str:
    return json.dumps(v)


# ---------------------------------------------------------------------------
# Extended Tool Schemas (16 New Pro-Grade Tools)
# ---------------------------------------------------------------------------

EXTRA_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "ae_center_anchor_point",
        "description": "Reposition a layer's Anchor Point to any of the 9 bounding-box points (center, top_left, bottom_center, etc.) WITHOUT moving the layer visually in the composition. Works on text, shape, solid, footage, and precomp layers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Single layer name or 1-based index."},
                "layers": {
                    "type": "array",
                    "description": "Optional list of layer names or 1-based indices to center in batch.",
                },
                "anchor": {
                    "type": "string",
                    "enum": [
                        "center",
                        "top_left",
                        "top_center",
                        "top_right",
                        "middle_left",
                        "middle_right",
                        "bottom_left",
                        "bottom_center",
                        "bottom_right",
                    ],
                    "description": "Target anchor position within the layer's bounding box (default: 'center').",
                },
                "time": {
                    "type": "number",
                    "description": "Time in seconds at which to measure sourceRectAtTime (defaults to comp current time).",
                },
            },
        },
    },
    {
        "name": "ae_align_and_distribute",
        "description": "Align layers (left, center_x, right, top, center_y, bottom, center_comp) and/or distribute layers evenly horizontally, vertically, or in a clean multi-column grid.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layers": {
                    "type": "array",
                    "description": "List of layer names or 1-based indices. Omit to use selected layers (or all layers if none selected).",
                },
                "align": {
                    "type": "string",
                    "enum": ["none", "left", "center_x", "right", "top", "center_y", "bottom", "center_comp"],
                    "description": "Alignment mode relative to comp (or selection).",
                },
                "alignTo": {
                    "type": "string",
                    "enum": ["comp", "selection"],
                    "description": "Reference frame for alignment (default: 'comp').",
                },
                "distribute": {
                    "type": "string",
                    "enum": ["none", "horizontal", "vertical", "grid"],
                    "description": "Distribution layout mode.",
                },
                "columns": {"type": "integer", "description": "Number of columns when distribute='grid' (default: 3)."},
                "gapX": {"type": "number", "description": "Horizontal spacing in pixels for grid distribution (default: 40)."},
                "gapY": {"type": "number", "description": "Vertical spacing in pixels for grid distribution (default: 40)."},
                "margin": {"type": "number", "description": "Edge margin in pixels when aligning to comp edges (default: 80)."},
            },
        },
    },
    {
        "name": "ae_set_text_style",
        "description": "Edit an existing Text Layer's content and typography (font, size, fill/stroke, tracking, leading, alignment, faux bold/italic, allCaps) and optionally attach a responsive auto-sizing background box/pill linked with sourceRectAtTime() expressions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Target text layer name or 1-based index."},
                "text": {"type": "string", "description": "New text string."},
                "font": {"type": "string", "description": "PostScript font name."},
                "fontSize": {"type": "number", "description": "Font size in pixels."},
                "fillColor": {"description": "Fill color as [r,g,b] or '#RRGGBB'."},
                "strokeColor": {"description": "Stroke color as [r,g,b] or '#RRGGBB'. Pass null to disable stroke."},
                "strokeWidth": {"type": "number", "description": "Stroke width in pixels."},
                "strokeOverFill": {"type": "boolean", "description": "Render stroke over fill."},
                "justification": {"type": "string", "enum": ["LEFT", "CENTER", "RIGHT"]},
                "tracking": {"type": "number", "description": "Tracking value."},
                "leading": {"type": "number", "description": "Explicit line leading in px."},
                "baselineShift": {"type": "number", "description": "Baseline shift in px."},
                "fauxBold": {"type": "boolean"},
                "fauxItalic": {"type": "boolean"},
                "allCaps": {"type": "boolean"},
                "addAutoBackgroundBox": {
                    "type": "boolean",
                    "description": "Create an expression-driven auto-sizing shape box behind the text layer (great for captions, badges, and lower thirds).",
                },
                "boxColor": {"description": "Auto background box fill color (default: '#111118')."},
                "boxOpacity": {"type": "number", "description": "Auto background box opacity 0..100 (default: 90)."},
                "boxPadding": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "[padX, padY] padding in pixels (default: [36, 20]).",
                },
                "boxRoundness": {"type": "number", "description": "Corner roundness in px for auto box (default: 14)."},
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_add_text_animator",
        "description": "Add a native After Effects Text Animator (Range Selector) to a Text Layer for kinetic typography—animating position, scale, rotation, opacity, tracking, blur, or fill color per character/word/line with smooth ramp & easing.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Target Text Layer name or 1-based index."},
                "animatorName": {"type": "string", "description": "Name for the Text Animator (default: 'Kinetic Animator')."},
                "basedOn": {
                    "type": "string",
                    "enum": ["characters", "characters_excluding_spaces", "words", "lines"],
                    "description": "Unit to animate (default: 'characters').",
                },
                "shape": {
                    "type": "string",
                    "enum": ["square", "ramp_up", "ramp_down", "triangle", "round", "smooth"],
                    "description": "Range selector shape (default: 'ramp_up').",
                },
                "startTime": {"type": "number", "description": "Animation start time in seconds (default: 0)."},
                "duration": {"type": "number", "description": "Animation duration in seconds (default: 1.0)."},
                "easeHigh": {"type": "number", "description": "Range selector Ease High -100..100 (default: 50)."},
                "easeLow": {"type": "number", "description": "Range selector Ease Low -100..100 (default: 50)."},
                "enablePerChar3D": {"type": "boolean", "description": "Enable per-character 3D (default: false)."},
                "positionOffset": {"type": "array", "items": {"type": "number"}, "description": "Animator Position offset [x, y] or [x, y, z] (e.g. [0, 60])."},
                "scale": {"type": "array", "items": {"type": "number"}, "description": "Animator Scale [sx, sy] (e.g. [0, 0] or [120, 120])."},
                "rotation": {"type": "number", "description": "Animator Rotation in degrees."},
                "opacity": {"type": "number", "description": "Animator Opacity 0..100 (e.g. 0 to fade in)."},
                "tracking": {"type": "number", "description": "Animator Tracking amount."},
                "blur": {"type": "array", "items": {"type": "number"}, "description": "Animator Blur [bx, by] (e.g. [0, 20])."},
                "fillColor": {"description": "Animator Fill Color RGB or '#RRGGBB'."},
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_apply_motion_preset",
        "description": "Apply a ready-to-use professional motion design animation preset to a layer with smooth speed-graph curves or procedural expressions (pop_in, pop_out, fade_in, fade_out, slide_in_left/right/up/down, zoom_in_blur, spin_in, bounce_drop, float_idle, pulse_idle, glitch_flicker, typewriter, trim_draw_on).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Target layer name or 1-based index."},
                "preset": {
                    "type": "string",
                    "enum": [
                        "pop_in",
                        "pop_out",
                        "fade_in",
                        "fade_out",
                        "slide_in_left",
                        "slide_in_right",
                        "slide_in_up",
                        "slide_in_down",
                        "zoom_in_blur",
                        "spin_in",
                        "bounce_drop",
                        "float_idle",
                        "pulse_idle",
                        "glitch_flicker",
                        "typewriter",
                        "trim_draw_on",
                    ],
                    "description": "Motion preset name.",
                },
                "startTime": {"type": "number", "description": "Start time in seconds (defaults to layer inPoint)."},
                "duration": {"type": "number", "description": "Animation duration in seconds (default: 0.7)."},
                "intensity": {"type": "number", "description": "Strength/distance multiplier (default: 1.0)."},
                "enableMotionBlur": {"type": "boolean", "description": "Enable motion blur on layer and comp (default: true)."},
            },
            "required": ["layer", "preset"],
        },
    },
    {
        "name": "ae_apply_bezier_curve",
        "description": "Apply Flow-style cubic-bezier speed-graph easing to keyframes on any layer property using named studio curves (easeOutExpo, easeInOutExpo, easeOutQuint, easeInOutQuint, easeOutCubic, snappy, smooth, dramatic, linear) or custom [x1, y1, x2, y2] Bezier handles.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based index."},
                "propertyPath": {"type": "string", "description": "Property path (e.g. 'Position', 'Scale', 'Rotation', 'Opacity')."},
                "curve": {
                    "type": "string",
                    "enum": [
                        "easeOutExpo",
                        "easeInExpo",
                        "easeInOutExpo",
                        "easeOutQuint",
                        "easeInOutQuint",
                        "easeOutCubic",
                        "easeInOutCubic",
                        "snappy",
                        "smooth",
                        "dramatic",
                        "linear",
                    ],
                    "description": "Named Bezier curve preset.",
                },
                "bezier": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Custom CSS cubic-bezier [x1, y1, x2, y2] (overrides `curve`), e.g. [0.16, 1, 0.3, 1].",
                },
                "keyIndices": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "Optional 1-based keyframe indices to affect (omit to apply to all keyframes on the property).",
                },
            },
            "required": ["layer", "propertyPath"],
        },
    },
    {
        "name": "ae_add_custom_shape_path",
        "description": "Create a custom vector Shape Layer from explicit Bezier vertices/tangents, an SVG path string (`svgPath`), an `.svg` file (`svgFilePath`), or a traced image silhouette (`imagePath`), with solid or gradient fill, dashed/round strokes, Trim Paths, Wiggle Paths, Merge Paths, Offset Paths, Round Corners, and Repeater.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "name": {"type": "string", "description": "Layer name (default: 'Vector Path')."},
                "vertices": {
                    "type": "array",
                    "description": "List of [x, y] path vertices relative to layer center, e.g. [[-300, 0], [0, -120], [300, 0]]. Omit if providing svgPath/svgFilePath/imagePath.",
                },
                "inTangents": {"type": "array", "description": "Optional list of [ix, iy] incoming Bezier tangents per vertex."},
                "outTangents": {"type": "array", "description": "Optional list of [ox, oy] outgoing Bezier tangents per vertex."},
                "svgPath": {"type": "string", "description": "Optional SVG path `d` string (supports M/L/H/V/C/S/Q/T/A/Z)."},
                "svgFilePath": {"type": "string", "description": "Optional path to an `.svg` file."},
                "imagePath": {"type": "string", "description": "Optional path to a PNG/JPG/WebP silhouette to trace into smooth cubic-Bezier vector paths."},
                "targetSize": {"type": "array", "items": {"type": "number"}, "description": "Optional [width, height] to fit svgPath/imagePath into (centered at [0,0])."},
                "simplifyTolerance": {"type": "number", "description": "Contour simplification tolerance in px for imagePath (default: 2.0)."},
                "smoothness": {"type": "number", "description": "Bezier curve smoothing 0..1 for imagePath (default: 0.35)."},
                "closed": {"type": "boolean", "description": "Close the vector path (default: false)."},
                "fillColor": {"description": "Optional solid fill color [r,g,b] or '#RRGGBB'. Omit or null for no fill."},
                "fillOpacity": {"type": "number", "description": "Fill opacity 0..100 (default: 100)."},
                "strokeColor": {"description": "Stroke color [r,g,b] or '#RRGGBB' (default: '#FFFFFF'). Pass null to disable stroke."},
                "strokeWidth": {"type": "number", "description": "Stroke width in px (default: 6)."},
                "lineCap": {"type": "string", "enum": ["butt", "round", "projecting"], "description": "Stroke cap style (default: 'round')."},
                "lineJoin": {"type": "string", "enum": ["miter", "round", "bevel"], "description": "Stroke join style (default: 'round')."},
                "dash": {"type": "number", "description": "Optional dash length in px (adds stroke dashes)."},
                "dashGap": {"type": "number", "description": "Optional gap length between dashes in px."},
                "addTrimPaths": {"type": "boolean", "description": "Add Trim Paths operator (default: false)."},
                "addWigglePaths": {"type": "boolean", "description": "Add Wiggle Paths operator for organic hand-drawn wobble (default: false)."},
                "mergePaths": {"type": "string", "enum": ["merge", "add", "subtract", "intersect", "exclude"], "description": "Optional Merge Paths boolean mode."},
                "offsetPaths": {"type": "number", "description": "Optional Offset Paths amount in pixels (+ expands, - shrinks)."},
                "roundCorners": {"type": "number", "description": "Optional Round Corners modifier radius in pixels."},
                "gradientColors": {"type": "array", "description": "Optional 2-4 hex/RGB colors for scriptable Gradient Ramp (2) or 4-Color Gradient (3-4)."},
                "gradientType": {"type": "string", "enum": ["linear", "radial"], "description": "Gradient ramp type for 2-color gradient (default: 'linear')."},
                "repeater": {
                    "type": "object",
                    "description": "Optional Repeater config: { copies: int, position?: [x,y], rotation?: deg, scale?: [sx,sy], startOpacity?: 100, endOpacity?: 100 }.",
                },
                "position": {"type": "array", "items": {"type": "number"}, "description": "Layer position [x, y] (defaults to comp center)."},
            },
        },
    },
    {
        "name": "ae_manage_markers",
        "description": "List, add, batch-add, clear, or auto-generate BPM beat-grid markers on a Composition or a specific Layer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Optional layer name/index. Omit to target Composition markers."},
                "action": {
                    "type": "string",
                    "enum": ["list", "add", "add_batch", "add_bpm_grid", "clear"],
                    "description": "Marker operation (default: 'list').",
                },
                "time": {"type": "number", "description": "Marker time in seconds (for 'add')."},
                "comment": {"type": "string", "description": "Marker comment label (for 'add')."},
                "duration": {"type": "number", "description": "Marker duration in seconds (default: 0)."},
                "label": {"type": "integer", "description": "AE marker label color index 0..16."},
                "markers": {
                    "type": "array",
                    "description": "For 'add_batch': list of { time, comment?, duration?, label? }.",
                },
                "bpm": {"type": "number", "description": "For 'add_bpm_grid': Beats per minute (e.g. 128)."},
                "startTime": {"type": "number", "description": "For 'add_bpm_grid': start time in sec (default: 0)."},
                "endTime": {"type": "number", "description": "For 'add_bpm_grid': end time in sec (defaults to comp duration)."},
                "beatsPerBar": {"type": "integer", "description": "For 'add_bpm_grid': beats per bar for labeling (default: 4)."},
            },
        },
    },
    {
        "name": "ae_set_time_and_playback",
        "description": "Control timeline CTI (`time`), work area, motion blur, frame blending, shutter angle, collapse transformations, time remapping, or split a layer cleanly at a timestamp.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "time": {"type": "number", "description": "Move playhead (CTI) to this time in seconds."},
                "workAreaStart": {"type": "number"},
                "workAreaDuration": {"type": "number"},
                "compMotionBlur": {"type": "boolean", "description": "Toggle comp-level Motion Blur switch."},
                "compFrameBlending": {"type": "boolean", "description": "Toggle comp-level Frame Blending switch."},
                "shutterAngle": {"type": "number", "description": "Comp shutter angle in degrees (e.g. 180 or 360)."},
                "layer": {"description": "Optional target layer for layer-level switches or splitting."},
                "layerMotionBlur": {"type": "boolean", "description": "Toggle Motion Blur on the layer."},
                "collapseTransformation": {"type": "boolean", "description": "Toggle Continuously Rasterize / Collapse Transformations on the layer."},
                "guideLayer": {"type": "boolean", "description": "Toggle Guide Layer switch."},
                "timeRemapEnabled": {"type": "boolean", "description": "Enable/disable Time Remapping on an AV/Precomp layer."},
                "splitAtTime": {"type": "number", "description": "Split the target layer into two layers at this timestamp (seconds)."},
            },
        },
    },
    {
        "name": "ae_manage_audio",
        "description": "Control layer audio: mute/unmute, set audio levels in dB, add smooth audio fade-in / fade-out keyframes, or convert audio to keyframes for audio-reactive animations.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Audio or AV layer name or 1-based index."},
                "audioEnabled": {"type": "boolean", "description": "Enable or mute the layer's audio."},
                "levelDb": {"type": "number", "description": "Target audio level in dB (e.g. 0, -6, -12)."},
                "fadeInDuration": {"type": "number", "description": "Fade-in duration in seconds from -48 dB to levelDb starting at layer inPoint."},
                "fadeOutDuration": {"type": "number", "description": "Fade-out duration in seconds from levelDb to -48 dB ending at layer outPoint."},
                "convertToKeyframes": {
                    "type": "boolean",
                    "description": "Run After Effects 'Convert Audio to Keyframes' on this layer to create an 'Audio Amplitude' null layer.",
                },
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_setup_camera_rig",
        "description": "Create a cinematic 3D Camera + 3D Controller Null rig with Depth of Field settings and optional smooth dolly/orbit/pan animation keyframes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "cameraName": {"type": "string", "description": "Camera name (default: 'Main Camera')."},
                "nullName": {"type": "string", "description": "Controller null name (default: 'Camera Rig Null')."},
                "focalLengthMm": {"type": "number", "description": "Equivalent lens focal length in mm (default: 50)."},
                "dofEnabled": {"type": "boolean", "description": "Enable Depth of Field (default: false)."},
                "focusDistance": {"type": "number", "description": "Focus distance in pixels (defaults to camera zoom)."},
                "aperture": {"type": "number", "description": "Aperture in pixels (default: 100)."},
                "blurLevel": {"type": "number", "description": "Blur level percentage (default: 100)."},
                "startTime": {"type": "number", "description": "Animation start time in seconds (default: 0)."},
                "duration": {"type": "number", "description": "Animation duration in seconds (default: 3.0)."},
                "dollyZ": {"type": "number", "description": "Z-axis push/pull delta on the rig null (positive pushes in, negative pulls out)."},
                "orbitY": {"type": "number", "description": "Y-axis orbit rotation delta in degrees."},
                "orbitX": {"type": "number", "description": "X-axis tilt rotation delta in degrees."},
                "panX": {"type": "number", "description": "X-axis pan delta in pixels."},
                "panY": {"type": "number", "description": "Y-axis pan delta in pixels."},
                "enable3DOnAllLayers": {"type": "boolean", "description": "Automatically enable 3D switch on existing non-camera/light layers (default: false)."},
            },
        },
    },
    {
        "name": "ae_manage_effects",
        "description": "Inspect, update parameters, toggle enabled/disabled, reorder, copy, or remove existing effects on a layer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Target layer name or 1-based index."},
                "action": {
                    "type": "string",
                    "enum": ["list", "update", "remove", "reorder", "copy_to"],
                    "description": "Effect action (default: 'list').",
                },
                "effect": {"description": "Effect display name or 1-based index in Effect Controls."},
                "enabled": {"type": "boolean", "description": "For 'update': enable or bypass the effect."},
                "newName": {"type": "string", "description": "For 'update': rename the effect instance."},
                "params": {"type": "object", "description": "For 'update': dictionary of parameter names/indices to values."},
                "newIndex": {"type": "integer", "description": "For 'reorder': target 1-based index in the Effect Parade."},
                "targetLayer": {"description": "For 'copy_to': destination layer name or 1-based index."},
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_organize_project",
        "description": "Organize and clean up the After Effects project panel: auto-sort items into numbered folders (01_Comps, 02_Precomps, 03_Footage, 04_Audio, 05_Solids), create folders, move items, check for missing footage, or remove unused footage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["auto_sort", "create_folder", "move_item", "remove_unused_footage", "check_missing_footage"],
                    "description": "Organization action (default: 'auto_sort').",
                },
                "folderName": {"type": "string", "description": "Folder name (for 'create_folder' or 'move_item')."},
                "itemNameOrId": {"type": "string", "description": "Project item name or ID (for 'move_item')."},
            },
        },
    },
    {
        "name": "ae_render_queue_manage",
        "description": "Manage After Effects' Render Queue: list queued items, list installed Render Settings & Output Module templates (including AfterCodecs, H.264, ProRes, PNG Sequence), queue a comp with specific templates, clear queue, or start rendering.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["list", "list_templates", "add", "clear", "start"],
                    "description": "Render queue action (default: 'list').",
                },
                "compName": {"type": "string", "description": "Composition name (for 'add')."},
                "outputPath": {"type": "string", "description": "Absolute output file path (for 'add')."},
                "renderSettingsTemplate": {"type": "string", "description": "Optional Render Settings template name (e.g. 'Best Settings')."},
                "outputModuleTemplate": {"type": "string", "description": "Optional Output Module template name (e.g. 'High Quality', 'Lossless', 'AfterCodecs')."},
            },
        },
    },
    {
        "name": "ae_capture_storyboard",
        "description": "Capture multiple frames across a composition's timeline and stitch them into a single timestamp-labeled storyboard contact sheet PNG (using Pillow), optionally returning it as an inline image so you can inspect an entire animation in one call.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "times": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Explicit list of timestamps in seconds (e.g. [0.0, 0.5, 1.0, 2.0]).",
                },
                "numFrames": {
                    "type": "integer",
                    "description": "If `times` is omitted, number of evenly spaced frames to capture across the work area (default: 4, max: 9).",
                },
                "columns": {"type": "integer", "description": "Columns in the stitched contact sheet grid (default: 2)."},
                "outputPath": {"type": "string", "description": "Optional absolute path for the stitched storyboard PNG."},
                "returnInlineImage": {
                    "type": "boolean",
                    "description": "Include base64 PNG image directly in the MCP tool response for immediate visual inspection (default: true).",
                },
            },
        },
    },
    {
        "name": "ae_undo_redo_and_cache",
        "description": "Trigger native Undo or Redo in After Effects, or purge memory/disk/image caches to keep After Effects 2023 fast.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["undo", "redo", "purge_all", "purge_image_cache", "purge_snapshot_cache"],
                    "description": "Action to perform.",
                },
                "steps": {
                    "type": "integer",
                    "description": "Number of undo/redo steps to perform (default: 1, max: 10).",
                },
            },
            "required": ["action"],
        },
    },
]


# ---------------------------------------------------------------------------
# MCP Resources & Prompts
# ---------------------------------------------------------------------------

MCP_RESOURCES: List[Dict[str, Any]] = [
    {
        "uri": "ae://project/summary",
        "name": "Active After Effects Project Summary",
        "description": "Live JSON summary of the open After Effects 2023 project, compositions, folders, and footage.",
        "mimeType": "application/json",
    },
    {
        "uri": "ae://comp/active",
        "name": "Active Composition Details",
        "description": "Live JSON breakdown of the active composition and every layer's transform, timing, and effects.",
        "mimeType": "application/json",
    },
    {
        "uri": "ae://installed/inventory",
        "name": "Installed Scripts, Panels, Presets & Plugins",
        "description": "Inventory of installed ScriptUI panels, Ease & Wizz curves, CEP extensions, and third-party plugins on this PC.",
        "mimeType": "application/json",
    },
]

MCP_PROMPTS: List[Dict[str, Any]] = [
    {
        "name": "create_kinetic_title",
        "description": "Design and animate a modern kinetic typography title sequence in After Effects 2023.",
        "arguments": [
            {"name": "title", "description": "Main headline text", "required": True},
            {"name": "subtitle", "description": "Optional subtitle text", "required": False},
            {"name": "style", "description": "Visual vibe (e.g. 'cyberpunk neon', 'clean minimal', 'anime hype')", "required": False},
        ],
    },
    {
        "name": "create_lower_third",
        "description": "Create a sleek auto-sizing lower third with accent bar, slide-in reveal, and Ease & Wizz or cubic-bezier motion.",
        "arguments": [
            {"name": "name", "description": "Person or main label", "required": True},
            {"name": "role", "description": "Subtitle or role", "required": False},
            {"name": "accentColor", "description": "Hex accent color (e.g. '#6366F1')", "required": False},
        ],
    },
    {
        "name": "create_social_reel",
        "description": "Set up a 1080x1920 (9:16) 60fps vertical social reel / Shorts / TikTok composition with BPM beat markers and dynamic motion.",
        "arguments": [
            {"name": "topic", "description": "Topic or hook for the reel", "required": True},
            {"name": "bpm", "description": "Optional music tempo in BPM for beat-synced markers", "required": False},
        ],
    },
    {
        "name": "polish_comp_with_plugins",
        "description": "Add a cinematic polish adjustment layer stack to the active comp using your installed plugins (Deep Glow 2, RSMB, Magic Bullet Looks, Sapphire).",
        "arguments": [
            {"name": "look", "description": "Desired look (e.g. 'anime glow + RSMB', 'cinematic filmic', 'glitch edit')", "required": False},
        ],
    },
    {
        "name": "audit_and_organize_project",
        "description": "Inspect the active After Effects project for missing footage, auto-sort items into clean folders, and summarize composition health.",
        "arguments": [],
    },
]


def get_prompt_messages(prompt_name: str, arguments: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if prompt_name == "create_kinetic_title":
        title = arguments.get("title", "MAIN TITLE")
        subtitle = arguments.get("subtitle", "")
        style = arguments.get("style", "modern sleek dark motion design")
        text = (
            f"Create a polished 1920x1080 60fps kinetic title composition in After Effects 2023.\n"
            f"- Headline: \"{title}\"\n"
            + (f"- Subtitle: \"{subtitle}\"\n" if subtitle else "")
            + f"- Style: {style}\n\n"
            "Workflow:\n"
            "1. Create the comp with `ae_create_comp` and add a subtle gradient background solid.\n"
            "2. Add the headline (and subtitle if provided) with `ae_add_text_layer`, center anchor points with `ae_center_anchor_point`, and align cleanly with `ae_align_and_distribute`.\n"
            "3. Animate with `ae_add_text_animator` and/or `ae_apply_motion_preset` + `ae_apply_bezier_curve` (`easeOutExpo`).\n"
            "4. Enable motion blur (`ae_set_time_and_playback`) and add tasteful visual polish (e.g. Deep Glow 2 or Glow).\n"
            "5. Visually verify the animation across timestamps using `ae_capture_storyboard`."
        )
        return {"description": "Kinetic title sequence workflow", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}

    if prompt_name == "create_lower_third":
        person = arguments.get("name", "Alex Rivera")
        role = arguments.get("role", "Motion Designer")
        accent = arguments.get("accentColor", "#6366F1")
        text = (
            f"Build a crisp, broadcast-ready lower third in After Effects 2023:\n"
            f"- Name: \"{person}\"\n"
            f"- Role: \"{role}\"\n"
            f"- Accent Color: {accent}\n\n"
            "Use `ae_add_text_layer`, `ae_set_text_style` with `addAutoBackgroundBox: true` for responsive sizing, "
            "an accent vector bar with `ae_add_custom_shape_path` + Trim Paths, smooth `easeOutExpo` curves via `ae_apply_bezier_curve`, "
            "and verify the reveal with `ae_capture_storyboard`."
        )
        return {"description": "Auto-sizing lower third workflow", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}

    if prompt_name == "create_social_reel":
        topic = arguments.get("topic", "Dynamic Hook")
        bpm = arguments.get("bpm", "")
        text = (
            f"Create a 1080x1920 60fps vertical social reel composition in After Effects 2023 for: \"{topic}\".\n"
            + (f"Generate beat-synced comp markers at {bpm} BPM using `ae_manage_markers` (`action: 'add_bpm_grid'`).\n" if bpm else "")
            + "Keep key visuals inside the 9:16 safe area, use punchy `snappy` or `easeOutExpo` timing, enable motion blur, and preview with `ae_capture_storyboard`."
        )
        return {"description": "9:16 vertical social reel workflow", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}

    if prompt_name == "polish_comp_with_plugins":
        look = arguments.get("look", "cinematic glow + smooth RSMB motion blur")
        text = (
            f"Inspect the active composition (`ae_get_comp_details`) and add a tasteful Adjustment Layer polish stack for a \"{look}\" look.\n"
            "Use `ae_list_installed_scripts_and_plugins` (`query_live_effects: true`) if needed to confirm exact effect names, "
            "apply effects via `ae_apply_effect` (e.g. Deep Glow 2, RSMB, Magic Bullet Looks, Sapphire, or native Glow/Curves/Noise), "
            "and capture before/after frames with `ae_capture_frame`."
        )
        return {"description": "Plugin polish stack workflow", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}

    if prompt_name == "audit_and_organize_project":
        text = (
            "Audit and organize the currently open After Effects 2023 project:\n"
            "1. Run `ae_get_project_info` and `ae_organize_project` with `action: 'check_missing_footage'`.\n"
            "2. Run `ae_organize_project` with `action: 'auto_sort'` to group comps, precomps, footage, audio, and solids cleanly.\n"
            "3. Report the organized structure and any warnings (missing footage, unused items, mismatched frame rates)."
        )
        return {"description": "Project audit and organization workflow", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}

    return None


# ---------------------------------------------------------------------------
# Image Helpers (Inline Base64 + Storyboard Stitching via Pillow)
# ---------------------------------------------------------------------------

def encode_image_for_mcp(image_path: Path, max_width: int = 1280) -> Optional[Dict[str, str]]:
    """Read a PNG file, optionally downscale for snappy MCP transport, and return MCP image block."""
    if not image_path.exists() or image_path.stat().st_size == 0:
        return None
    try:
        if HAS_PILLOW:
            with Image.open(image_path) as im:
                im = im.convert("RGB")
                if im.width > max_width:
                    ratio = max_width / float(im.width)
                    new_h = max(1, int(im.height * ratio))
                    im = im.resize((max_width, new_h), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, format="PNG", optimize=True)
                raw = buf.getvalue()
        else:
            raw = image_path.read_bytes()
        return {
            "type": "image",
            "data": base64.b64encode(raw).decode("ascii"),
            "mimeType": "image/png",
        }
    except Exception:
        return None


def stitch_storyboard(
    frame_entries: List[Tuple[float, Path]],
    output_path: Path,
    columns: int = 2,
    tile_width: int = 640,
) -> Optional[Path]:
    """Stitch captured frames into a clean dark-themed contact sheet with timestamp labels."""
    if not HAS_PILLOW or not frame_entries:
        return None
    loaded: List[Tuple[float, Any]] = []
    for t_val, fpath in frame_entries:
        if fpath.exists() and fpath.stat().st_size > 0:
            try:
                im = Image.open(fpath).convert("RGB")
                ratio = tile_width / float(im.width)
                tile_h = max(1, int(im.height * ratio))
                im = im.resize((tile_width, tile_h), Image.Resampling.LANCZOS)
                loaded.append((t_val, im))
            except Exception:
                pass
    if not loaded:
        return None

    cols = max(1, min(columns, len(loaded)))
    rows = (len(loaded) + cols - 1) // cols
    tw, th = loaded[0][1].size
    pad = 16
    header_h = 28
    canvas_w = cols * tw + (cols + 1) * pad
    canvas_h = rows * (th + header_h) + (rows + 1) * pad

    sheet = Image.new("RGB", (canvas_w, canvas_h), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("segoeui.ttf", 15)
    except Exception:
        font = ImageFont.load_default()

    for idx, (t_val, im) in enumerate(loaded):
        r = idx // cols
        c = idx % cols
        x = pad + c * (tw + pad)
        y = pad + r * (th + header_h + pad)
        # Header bar
        draw.rectangle([x, y, x + tw, y + header_h], fill=(32, 32, 40))
        label = f"Frame {idx + 1}  |  t = {t_val:.2f}s"
        draw.text((x + 10, y + 5), label, fill=(235, 235, 245), font=font)
        sheet.paste(im, (x, y + header_h))
        # Subtle border
        draw.rectangle([x, y, x + tw, y + header_h + th], outline=(62, 62, 74), width=1)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, format="PNG", optimize=True)
    return output_path


# ---------------------------------------------------------------------------
# Handlers for the 16 Extended Tools
# ---------------------------------------------------------------------------

def handle_extra_tool(
    name: str,
    args: Dict[str, Any],
    run_extendscript: Callable[..., Dict[str, Any]],
    ipc_temp_dir: Path,
) -> Optional[Dict[str, Any]]:
    """Execute one of the extended tools, or return None if `name` is not handled here."""

    if name == "ae_center_anchor_point":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var anchorMode = String(args.anchor || "center").toLowerCase();
        var t = (args.time !== undefined && args.time !== null) ? Number(args.time) : comp.time;

        var targets = [];
        if (args.layers && args.layers.length > 0) {{
            for (var i = 0; i < args.layers.length; i++) {{
                targets.push(__agyFindLayer(comp, args.layers[i]));
            }}
        }} else if (args.layer !== undefined && args.layer !== null && args.layer !== "") {{
            targets.push(__agyFindLayer(comp, args.layer));
        }} else if (comp.selectedLayers && comp.selectedLayers.length > 0) {{
            for (var s = 0; s < comp.selectedLayers.length; s++) {{
                targets.push(comp.selectedLayers[s]);
            }}
        }} else {{
            throw new Error("Specify `layer`, `layers`, or select layers in After Effects.");
        }}

        var fx = 0.5, fy = 0.5;
        if (anchorMode.indexOf("left") !== -1) fx = 0.0;
        else if (anchorMode.indexOf("right") !== -1) fx = 1.0;
        if (anchorMode.indexOf("top") !== -1) fy = 0.0;
        else if (anchorMode.indexOf("bottom") !== -1) fy = 1.0;

        var updated = [];
        for (var k = 0; k < targets.length; k++) {{
            var lyr = targets[k];
            if (typeof lyr.sourceRectAtTime !== "function") continue;
            var rect = lyr.sourceRectAtTime(t, false);
            var tr = lyr.property("ADBE Transform Group");
            var aProp = tr.property("ADBE Anchor Point");
            var pProp = tr.property("ADBE Position");
            var sProp = tr.property("ADBE Scale");
            var rProp = tr.property("ADBE Rotate Z");

            var oldA = aProp.valueAtTime(t, false);
            var newAx = rect.left + rect.width * fx;
            var newAy = rect.top + rect.height * fy;
            var newA = (oldA.length > 2) ? [newAx, newAy, oldA[2]] : [newAx, newAy];

            var dx = newAx - oldA[0];
            var dy = newAy - oldA[1];
            var sc = sProp ? sProp.valueAtTime(t, false) : [100, 100];
            var sx = sc[0] / 100.0;
            var sy = sc[1] / 100.0;
            var rot = rProp ? (rProp.valueAtTime(t, false) * Math.PI / 180.0) : 0;
            var sdx = dx * sx;
            var sdy = dy * sy;
            var rdx = sdx * Math.cos(rot) - sdy * Math.sin(rot);
            var rdy = sdx * Math.sin(rot) + sdy * Math.cos(rot);

            if (aProp.numKeys > 0) aProp.setValueAtTime(t, newA);
            else aProp.setValue(newA);

            if (!pProp.dimensionsSeparated) {{
                if (pProp.numKeys > 0) {{
                    for (var ki = 1; ki <= pProp.numKeys; ki++) {{
                        var kv = pProp.keyValue(ki);
                        var nkv = (kv.length > 2) ? [kv[0] + rdx, kv[1] + rdy, kv[2]] : [kv[0] + rdx, kv[1] + rdy];
                        pProp.setValueAtKey(ki, nkv);
                    }}
                }} else {{
                    var pv = pProp.value;
                    var npv = (pv.length > 2) ? [pv[0] + rdx, pv[1] + rdy, pv[2]] : [pv[0] + rdx, pv[1] + rdy];
                    pProp.setValue(npv);
                }}
            }} else {{
                var px = tr.property("ADBE Position_0");
                var py = tr.property("ADBE Position_1");
                if (px.numKeys > 0) {{
                    for (var kx = 1; kx <= px.numKeys; kx++) px.setValueAtKey(kx, px.keyValue(kx) + rdx);
                }} else {{
                    px.setValue(px.value + rdx);
                }}
                if (py.numKeys > 0) {{
                    for (var ky = 1; ky <= py.numKeys; ky++) py.setValueAtKey(ky, py.keyValue(ky) + rdy);
                }} else {{
                    py.setValue(py.value + rdy);
                }}
            }}
            updated.push(__agySerializeLayerSummary(lyr));
        }}
        return {{ anchor: anchorMode, updatedCount: updated.length, layers: updated }};
        """
        return run_extendscript(jsx, undo_name="Center Anchor Point", label="ae_center_anchor_point")

    if name == "ae_align_and_distribute":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var t = comp.time;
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
        if (targets.length === 0) throw new Error("No layers to align or distribute.");

        function getLayerBounds(lyr) {{
            var tr = lyr.property("ADBE Transform Group");
            var pos = tr.property("ADBE Position").value;
            var anc = tr.property("ADBE Anchor Point").value;
            var sc = tr.property("ADBE Scale").value;
            var sx = sc[0] / 100.0, sy = sc[1] / 100.0;
            var w = 0, h = 0, left = 0, top = 0;
            if (typeof lyr.sourceRectAtTime === "function") {{
                var r = lyr.sourceRectAtTime(t, false);
                w = r.width * Math.abs(sx);
                h = r.height * Math.abs(sy);
                left = pos[0] + (r.left - anc[0]) * sx;
                top = pos[1] + (r.top - anc[1]) * sy;
            }} else {{
                left = pos[0];
                top = pos[1];
            }}
            return {{
                layer: lyr,
                pos: pos,
                left: left,
                right: left + w,
                top: top,
                bottom: top + h,
                cx: left + w / 2.0,
                cy: top + h / 2.0,
                w: w,
                h: h
            }};
        }}

        function moveBy(lyr, dx, dy) {{
            var p = lyr.property("ADBE Transform Group").property("ADBE Position");
            var v = p.value;
            var nv = (v.length > 2) ? [v[0] + dx, v[1] + dy, v[2]] : [v[0] + dx, v[1] + dy];
            p.setValue(nv);
        }}

        var bounds = [];
        for (var b = 0; b < targets.length; b++) bounds.push(getLayerBounds(targets[b]));

        var alignMode = String(args.align || "none").toLowerCase();
        var alignTo = String(args.alignTo || "comp").toLowerCase();
        var margin = (args.margin !== undefined) ? Number(args.margin) : 80;

        if (alignMode !== "none") {{
            var refLeft = margin, refRight = comp.width - margin, refTop = margin, refBottom = comp.height - margin;
            var refCx = comp.width / 2.0, refCy = comp.height / 2.0;
            if (alignTo === "selection" && bounds.length > 1) {{
                refLeft = bounds[0].left; refRight = bounds[0].right;
                refTop = bounds[0].top; refBottom = bounds[0].bottom;
                for (var u = 1; u < bounds.length; u++) {{
                    if (bounds[u].left < refLeft) refLeft = bounds[u].left;
                    if (bounds[u].right > refRight) refRight = bounds[u].right;
                    if (bounds[u].top < refTop) refTop = bounds[u].top;
                    if (bounds[u].bottom > refBottom) refBottom = bounds[u].bottom;
                }}
                refCx = (refLeft + refRight) / 2.0;
                refCy = (refTop + refBottom) / 2.0;
            }}
            for (var m = 0; m < bounds.length; m++) {{
                var bb = bounds[m];
                if (alignMode === "left") moveBy(bb.layer, refLeft - bb.left, 0);
                else if (alignMode === "right") moveBy(bb.layer, refRight - bb.right, 0);
                else if (alignMode === "center_x") moveBy(bb.layer, refCx - bb.cx, 0);
                else if (alignMode === "top") moveBy(bb.layer, 0, refTop - bb.top);
                else if (alignMode === "bottom") moveBy(bb.layer, 0, refBottom - bb.bottom);
                else if (alignMode === "center_y") moveBy(bb.layer, 0, refCy - bb.cy);
                else if (alignMode === "center_comp") moveBy(bb.layer, (comp.width / 2.0) - bb.cx, (comp.height / 2.0) - bb.cy);
            }}
        }}

        var distMode = String(args.distribute || "none").toLowerCase();
        if (distMode === "horizontal" && targets.length >= 2) {{
            bounds = [];
            for (var h1 = 0; h1 < targets.length; h1++) bounds.push(getLayerBounds(targets[h1]));
            var usableW = comp.width - margin * 2;
            var stepX = (bounds.length > 1) ? (usableW / (bounds.length - 1)) : 0;
            for (var h2 = 0; h2 < bounds.length; h2++) {{
                var targetCx = margin + h2 * stepX;
                moveBy(bounds[h2].layer, targetCx - bounds[h2].cx, 0);
            }}
        }} else if (distMode === "vertical" && targets.length >= 2) {{
            bounds = [];
            for (var v1 = 0; v1 < targets.length; v1++) bounds.push(getLayerBounds(targets[v1]));
            var usableH = comp.height - margin * 2;
            var stepY = (bounds.length > 1) ? (usableH / (bounds.length - 1)) : 0;
            for (var v2 = 0; v2 < bounds.length; v2++) {{
                var targetCy = margin + v2 * stepY;
                moveBy(bounds[v2].layer, 0, targetCy - bounds[v2].cy);
            }}
        }} else if (distMode === "grid" && targets.length >= 1) {{
            bounds = [];
            var maxW = 100, maxH = 100;
            for (var g1 = 0; g1 < targets.length; g1++) {{
                var gb = getLayerBounds(targets[g1]);
                bounds.push(gb);
                if (gb.w > maxW) maxW = gb.w;
                if (gb.h > maxH) maxH = gb.h;
            }}
            var cols = args.columns ? parseInt(args.columns, 10) : 3;
            var gapX = (args.gapX !== undefined) ? Number(args.gapX) : 40;
            var gapY = (args.gapY !== undefined) ? Number(args.gapY) : 40;
            var rows = Math.ceil(bounds.length / cols);
            var totalW = cols * maxW + (cols - 1) * gapX;
            var totalH = rows * maxH + (rows - 1) * gapY;
            var startX = (comp.width - totalW) / 2.0 + maxW / 2.0;
            var startY = (comp.height - totalH) / 2.0 + maxH / 2.0;
            for (var g2 = 0; g2 < bounds.length; g2++) {{
                var rowIdx = Math.floor(g2 / cols);
                var colIdx = g2 % cols;
                var tx = startX + colIdx * (maxW + gapX);
                var ty = startY + rowIdx * (maxH + gapY);
                moveBy(bounds[g2].layer, tx - bounds[g2].cx, ty - bounds[g2].cy);
            }}
        }}

        var summary = [];
        for (var out = 0; out < targets.length; out++) summary.push(__agySerializeLayerSummary(targets[out]));
        return {{ align: alignMode, distribute: distMode, layers: summary }};
        """
        return run_extendscript(jsx, undo_name="Align & Distribute Layers", label="ae_align_and_distribute")

    if name == "ae_set_text_style":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        if (!(lyr instanceof TextLayer)) throw new Error("Layer '" + lyr.name + "' is not a TextLayer.");

        var textProp = lyr.property("ADBE Text Properties").property("ADBE Text Document");
        var doc = textProp.value;
        if (args.text !== undefined) doc.text = String(args.text);
        if (args.font !== undefined) {{ try {{ doc.font = String(args.font); }} catch (_) {{}} }}
        if (args.fontSize !== undefined) doc.fontSize = Number(args.fontSize);
        if (args.fillColor !== undefined) {{
            if (args.fillColor === null) doc.applyFill = false;
            else {{ doc.applyFill = true; doc.fillColor = __agyNormalizeColor(args.fillColor, [1, 1, 1]); }}
        }}
        if (args.strokeColor !== undefined) {{
            if (args.strokeColor === null) doc.applyStroke = false;
            else {{ doc.applyStroke = true; doc.strokeColor = __agyNormalizeColor(args.strokeColor, [0, 0, 0]); }}
        }}
        if (args.strokeWidth !== undefined) {{
            doc.strokeWidth = Number(args.strokeWidth);
            if (Number(args.strokeWidth) > 0) doc.applyStroke = true;
        }}
        if (args.strokeOverFill !== undefined) doc.strokeOverFill = Boolean(args.strokeOverFill);
        if (args.justification !== undefined) {{
            var j = String(args.justification).toUpperCase();
            if (j === "LEFT") doc.justification = ParagraphJustification.LEFT_JUSTIFY;
            else if (j === "RIGHT") doc.justification = ParagraphJustification.RIGHT_JUSTIFY;
            else doc.justification = ParagraphJustification.CENTER_JUSTIFY;
        }}
        if (args.tracking !== undefined) doc.tracking = Number(args.tracking);
        if (args.leading !== undefined) {{ doc.autoLeading = false; doc.leading = Number(args.leading); }}
        if (args.baselineShift !== undefined) doc.baselineShift = Number(args.baselineShift);
        if (args.fauxBold !== undefined) doc.fauxBold = Boolean(args.fauxBold);
        if (args.fauxItalic !== undefined) doc.fauxItalic = Boolean(args.fauxItalic);
        if (args.allCaps !== undefined) doc.allCaps = Boolean(args.allCaps);
        textProp.setValue(doc);

        var boxInfo = null;
        if (args.addAutoBackgroundBox) {{
            var pad = args.boxPadding || [36, 20];
            var padX = Number(pad[0]) * 2;
            var padY = Number(pad[1]) * 2;
            var roundness = (args.boxRoundness !== undefined) ? Number(args.boxRoundness) : 14;
            var boxCol = __agyNormalizeColor(args.boxColor, [0.07, 0.07, 0.1]);
            var boxOp = (args.boxOpacity !== undefined) ? Number(args.boxOpacity) : 90;

            var box = comp.layers.addShape();
            box.name = lyr.name + " [Auto Box]";
            box.moveAfter(lyr);
            box.parent = lyr;
            box.property("ADBE Transform Group").property("ADBE Position").setValue([0, 0]);
            box.property("ADBE Transform Group").property("ADBE Anchor Point").setValue([0, 0]);

            var grp = box.property("ADBE Root Vectors Group").addProperty("ADBE Vector Group");
            grp.name = "Auto Box";
            var rect = grp.property("ADBE Vectors Group").addProperty("ADBE Vector Shape - Rect");
            var safeName = lyr.name.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\r|\n/g, " ");
            // Smart static-text cache: evaluates sourceRectAtTime(0) when text isn't keyframed (10x lighter AE MFR render!)
            rect.property("ADBE Vector Rect Size").expression =
                'var L = thisComp.layer("' + safeName + '"); var t = (L.text.sourceText.numKeys > 0) ? time : 0; var s = L.sourceRectAtTime(t, false); [s.width + ' + padX + ', s.height + ' + padY + '];';
            rect.property("ADBE Vector Rect Position").expression =
                'var L = thisComp.layer("' + safeName + '"); var t = (L.text.sourceText.numKeys > 0) ? time : 0; var s = L.sourceRectAtTime(t, false); [s.left + s.width/2, s.top + s.height/2];';
            rect.property("ADBE Vector Rect Roundness").setValue(roundness);

            var fill = grp.property("ADBE Vectors Group").addProperty("ADBE Vector Graphic - Fill");
            fill.property("ADBE Vector Fill Color").setValue(boxCol);
            fill.property("ADBE Vector Fill Opacity").setValue(boxOp);
            boxInfo = __agySerializeLayerSummary(box);
        }}

        return {{
            layer: __agySerializeLayerSummary(lyr),
            autoBackgroundBox: boxInfo
        }};
        """
        return run_extendscript(jsx, undo_name="Set Text Style", label="ae_set_text_style")

    if name == "ae_add_text_animator":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        if (!(lyr instanceof TextLayer)) throw new Error("Layer '" + lyr.name + "' is not a TextLayer.");

        var textProps = lyr.property("ADBE Text Properties");
        var animators = textProps.property("ADBE Text Animators");
        var anim = animators.addProperty("ADBE Text Animator");
        anim.name = args.animatorName || "Kinetic Animator";

        if (args.enablePerChar3D) {{
            try {{ lyr.threeDLayer = true; }} catch (_) {{}}
            try {{
                var moreOpts = textProps.property("ADBE Text More Options");
                if (moreOpts) moreOpts.property("ADBE Text Anchor Point Option").setValue(1);
            }} catch (_) {{}}
        }}

        var propsGrp = anim.property("ADBE Text Animator Properties");
        if (args.positionOffset !== undefined) {{
            var p = propsGrp.addProperty("ADBE Text Position 3D");
            p.setValue(args.positionOffset);
        }}
        if (args.scale !== undefined) {{
            var sc = propsGrp.addProperty("ADBE Text Scale 3D");
            var scVal = (typeof args.scale === "number") ? [args.scale, args.scale] : args.scale;
            sc.setValue(scVal);
        }}
        if (args.rotation !== undefined) {{
            var rot = propsGrp.addProperty("ADBE Text Rotation");
            rot.setValue(Number(args.rotation));
        }}
        if (args.opacity !== undefined) {{
            var op = propsGrp.addProperty("ADBE Text Opacity");
            op.setValue(Number(args.opacity));
        }}
        if (args.tracking !== undefined) {{
            var trk = propsGrp.addProperty("ADBE Text Tracking Amount");
            trk.setValue(Number(args.tracking));
        }}
        if (args.blur !== undefined) {{
            var blr = propsGrp.addProperty("ADBE Text Blur");
            blr.setValue(args.blur);
        }}
        if (args.fillColor !== undefined) {{
            var fc = propsGrp.addProperty("ADBE Text Fill Color");
            fc.setValue(__agyNormalizeColor(args.fillColor, [1, 1, 1]));
        }}

        var sel = anim.property("ADBE Text Selectors").addProperty("ADBE Text Selector");
        var adv = sel.property("ADBE Text Range Advanced");
        var basedMap = {{ "characters": 1, "characters_excluding_spaces": 2, "words": 3, "lines": 4 }};
        var shapeMap = {{ "square": 1, "ramp_up": 2, "ramp_down": 3, "triangle": 4, "round": 5, "smooth": 6 }};
        var basedKey = String(args.basedOn || "characters").toLowerCase();
        var shapeKey = String(args.shape || "ramp_up").toLowerCase();
        adv.property("ADBE Text Range Type2").setValue(basedMap[basedKey] || 1);
        adv.property("ADBE Text Range Shape").setValue(shapeMap[shapeKey] || 2);
        adv.property("ADBE Text Levels Max Ease").setValue(args.easeHigh !== undefined ? Number(args.easeHigh) : 50);
        adv.property("ADBE Text Levels Min Ease").setValue(args.easeLow !== undefined ? Number(args.easeLow) : 50);

        var t0 = (args.startTime !== undefined) ? Number(args.startTime) : lyr.inPoint;
        var dur = (args.duration !== undefined) ? Number(args.duration) : 1.0;
        var offsetProp = sel.property("ADBE Text Percent Offset");
        if (shapeKey === "ramp_up") {{
            offsetProp.setValueAtTime(t0, -100);
            offsetProp.setValueAtTime(t0 + dur, 100);
        }} else {{
            var startProp = sel.property("ADBE Text Percent Start");
            startProp.setValueAtTime(t0, 0);
            startProp.setValueAtTime(t0 + dur, 100);
        }}

        return {{
            layer: lyr.name,
            animatorName: anim.name,
            basedOn: basedKey,
            shape: shapeKey,
            startTime: t0,
            duration: dur
        }};
        """
        return run_extendscript(jsx, undo_name="Add Text Animator", label="ae_add_text_animator")

    if name == "ae_apply_motion_preset":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var preset = String(args.preset).toLowerCase();
        var t0 = (args.startTime !== undefined && args.startTime !== null) ? Number(args.startTime) : lyr.inPoint;
        var dur = (args.duration !== undefined) ? Number(args.duration) : 0.7;
        var intensity = (args.intensity !== undefined) ? Number(args.intensity) : 1.0;
        var mBlur = (args.enableMotionBlur === undefined) ? true : Boolean(args.enableMotionBlur);

        if (mBlur) {{
            try {{ comp.motionBlur = true; }} catch (_) {{}}
            try {{ lyr.motionBlur = true; }} catch (_) {{}}
        }}

        var tr = lyr.property("ADBE Transform Group");
        var posProp = tr.property("ADBE Position");
        var scProp = tr.property("ADBE Scale");
        var rotProp = tr.property("ADBE Rotate Z");
        var opProp = tr.property("ADBE Opacity");

        function applySmoothEase(prop, kIdx, inInf, outInf) {{
            var pvt = prop.propertyValueType;
            var dim = 1;
            if (pvt === PropertyValueType.TwoD) dim = 2;
            else if (pvt === PropertyValueType.ThreeD) dim = 3;
            var inArr = [], outArr = [];
            for (var d = 0; d < dim; d++) {{
                inArr.push(new KeyframeEase(0, inInf));
                outArr.push(new KeyframeEase(0, outInf));
            }}
            try {{
                prop.setInterpolationTypeAtKey(kIdx, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
                prop.setTemporalEaseAtKey(kIdx, inArr, outArr);
            }} catch (_) {{}}
        }}

        var overshootExpr =
            "var amp = " + (0.06 * intensity) + "; var freq = 2.6; var decay = 5.5;\\n" +
            "var n = 0; if (numKeys > 0) {{ n = nearestKey(time).index; if (key(n).time > time) n--; }}\\n" +
            "if (n === 0) {{ value; }} else {{ var t = time - key(n).time; if (t > 0 && t < 1.5) {{ var v = velocityAtTime(key(n).time - thisComp.frameDuration/10); value + v * amp * Math.sin(freq * t * 2 * Math.PI) / Math.exp(decay * t); }} else {{ value; }} }}";

        if (preset === "pop_in") {{
            var baseSc = scProp.value;
            scProp.setValueAtTime(t0, [0, 0, baseSc.length > 2 ? baseSc[2] : 100]);
            scProp.setValueAtTime(t0 + dur * 0.55, baseSc);
            applySmoothEase(scProp, scProp.nearestKeyIndex(t0), 33, 75);
            applySmoothEase(scProp, scProp.nearestKeyIndex(t0 + dur * 0.55), 85, 33);
            scProp.expression = overshootExpr;
            opProp.setValueAtTime(t0, 0);
            opProp.setValueAtTime(t0 + dur * 0.25, 100);
        }} else if (preset === "pop_out") {{
            var curSc = scProp.value;
            var peakSc = [curSc[0] * (1 + 0.12 * intensity), curSc[1] * (1 + 0.12 * intensity), curSc.length > 2 ? curSc[2] : 100];
            scProp.setValueAtTime(t0, curSc);
            scProp.setValueAtTime(t0 + dur * 0.3, peakSc);
            scProp.setValueAtTime(t0 + dur, [0, 0, curSc.length > 2 ? curSc[2] : 100]);
            applySmoothEase(scProp, scProp.nearestKeyIndex(t0), 33, 60);
            applySmoothEase(scProp, scProp.nearestKeyIndex(t0 + dur * 0.3), 50, 50);
            applySmoothEase(scProp, scProp.nearestKeyIndex(t0 + dur), 85, 33);
            opProp.setValueAtTime(t0 + dur * 0.7, 100);
            opProp.setValueAtTime(t0 + dur, 0);
        }} else if (preset === "fade_in") {{
            opProp.setValueAtTime(t0, 0);
            opProp.setValueAtTime(t0 + dur, 100);
            applySmoothEase(opProp, opProp.nearestKeyIndex(t0), 33, 65);
            applySmoothEase(opProp, opProp.nearestKeyIndex(t0 + dur), 75, 33);
        }} else if (preset === "fade_out") {{
            opProp.setValueAtTime(t0, 100);
            opProp.setValueAtTime(t0 + dur, 0);
            applySmoothEase(opProp, opProp.nearestKeyIndex(t0), 33, 65);
            applySmoothEase(opProp, opProp.nearestKeyIndex(t0 + dur), 75, 33);
        }} else if (preset.indexOf("slide_in_") === 0) {{
            if (posProp.dimensionsSeparated) posProp.dimensionsSeparated = false;
            var targetPos = posProp.value;
            var offsetPx = 280 * intensity;
            var startPos = [targetPos[0], targetPos[1]];
            if (targetPos.length > 2) startPos.push(targetPos[2]);
            if (preset === "slide_in_left") startPos[0] -= offsetPx;
            else if (preset === "slide_in_right") startPos[0] += offsetPx;
            else if (preset === "slide_in_up") startPos[1] += offsetPx;
            else if (preset === "slide_in_down") startPos[1] -= offsetPx;
            posProp.setValueAtTime(t0, startPos);
            posProp.setValueAtTime(t0 + dur, targetPos);
            applySmoothEase(posProp, posProp.nearestKeyIndex(t0), 33, 25);
            applySmoothEase(posProp, posProp.nearestKeyIndex(t0 + dur), 90, 33);
            opProp.setValueAtTime(t0, 0);
            opProp.setValueAtTime(t0 + dur * 0.45, 100);
        }} else if (preset === "zoom_in_blur") {{
            var zSc = scProp.value;
            var bigSc = [zSc[0] * (1.5 + 0.4 * intensity), zSc[1] * (1.5 + 0.4 * intensity), zSc.length > 2 ? zSc[2] : 100];
            scProp.setValueAtTime(t0, bigSc);
            scProp.setValueAtTime(t0 + dur, zSc);
            applySmoothEase(scProp, scProp.nearestKeyIndex(t0), 33, 20);
            applySmoothEase(scProp, scProp.nearestKeyIndex(t0 + dur), 92, 33);
            opProp.setValueAtTime(t0, 0);
            opProp.setValueAtTime(t0 + dur * 0.4, 100);
            try {{
                var blurFx = null;
                var bProp = null;
                try {{
                    blurFx = lyr.property("ADBE Effect Parade").addProperty("ADBE Box Blur2");
                    bProp = blurFx.property("Blur Radius");
                    try {{ blurFx.property("Iterations").setValue(2); }} catch (_i) {{}}
                    try {{ blurFx.property("Repeat Edge Pixels").setValue(1); }} catch (_r) {{}}
                }} catch (_fb) {{
                    blurFx = lyr.property("ADBE Effect Parade").addProperty("ADBE Gaussian Blur 2");
                    bProp = blurFx.property("Blurriness");
                }}
                bProp.setValueAtTime(t0, 42 * intensity);
                bProp.setValueAtTime(t0 + dur * 0.85, 0);
                applySmoothEase(bProp, bProp.nearestKeyIndex(t0 + dur * 0.85), 85, 33);
            }} catch (_) {{}}
        }} else if (preset === "spin_in") {{
            var sSc = scProp.value;
            var sRot = rotProp.value;
            scProp.setValueAtTime(t0, [0, 0, sSc.length > 2 ? sSc[2] : 100]);
            scProp.setValueAtTime(t0 + dur, sSc);
            rotProp.setValueAtTime(t0, sRot - 180 * intensity);
            rotProp.setValueAtTime(t0 + dur, sRot);
            applySmoothEase(scProp, scProp.nearestKeyIndex(t0 + dur), 88, 33);
            applySmoothEase(rotProp, rotProp.nearestKeyIndex(t0 + dur), 88, 33);
            opProp.setValueAtTime(t0, 0);
            opProp.setValueAtTime(t0 + dur * 0.35, 100);
        }} else if (preset === "bounce_drop") {{
            if (posProp.dimensionsSeparated) posProp.dimensionsSeparated = false;
            var endP = posProp.value;
            var dropStart = [endP[0], endP[1] - 420 * intensity];
            if (endP.length > 2) dropStart.push(endP[2]);
            posProp.setValueAtTime(t0, dropStart);
            posProp.setValueAtTime(t0 + dur * 0.55, endP);
            posProp.expression =
                "var e = " + (0.62 * Math.min(1.4, intensity)) + "; var g = 3200; var nMax = 6;\\n" +
                "var n = 0; if (numKeys > 0) {{ n = nearestKey(time).index; if (key(n).time > time) n--; }}\\n" +
                "if (n > 0) {{ var t = time - key(n).time; var v = -velocityAtTime(key(n).time - .001) * e; var vl = length(v);\\n" +
                "if (value instanceof Array) {{ var vu = (vl > 0) ? normalize(v) : [0,0,0]; }} else {{ var vu = (v < 0) ? -1 : 1; }}\\n" +
                "var tCur = 0; var segDur = 2 * vl / g; var tNext = segDur; var nb = 1;\\n" +
                "while (tNext < t && nb <= nMax) {{ vl *= e; segDur *= e; tCur = tNext; tNext += segDur; nb++; }}\\n" +
                "if (nb <= nMax) {{ var delta = t - tCur; value + vu * delta * (vl - g * delta / 2); }} else {{ value; }} }} else {{ value; }}";
        }} else if (preset === "float_idle") {{
            if (posProp.dimensionsSeparated) posProp.dimensionsSeparated = false;
            posProp.expression = "var amp = " + (18 * intensity) + "; var spd = 1.4; var dy = Math.sin(time * spd * Math.PI) * amp; value.length > 2 ? [value[0], value[1] + dy, value[2]] : [value[0], value[1] + dy];";
            rotProp.expression = "value + Math.sin(time * 0.9 * Math.PI) * " + (2.5 * intensity) + ";";
        }} else if (preset === "pulse_idle") {{
            scProp.expression = "var s = Math.sin(time * 2.2 * Math.PI) * " + (5 * intensity) + "; value.length > 2 ? [value[0] + s, value[1] + s, value[2]] : [value[0] + s, value[1] + s];";
        }} else if (preset === "glitch_flicker") {{
            if (posProp.dimensionsSeparated) posProp.dimensionsSeparated = false;
            opProp.expression = "posterizeTime(24); var r = random(0, 100); (time >= " + t0 + " && time <= " + (t0 + dur) + ") ? (r > 38 ? 100 : 0) : 100;";
            posProp.expression = "posterizeTime(24); if (time >= " + t0 + " && time <= " + (t0 + dur) + ") {{ var rx = random(-" + (22 * intensity) + ", " + (22 * intensity) + "); var ry = random(-" + (6 * intensity) + ", " + (6 * intensity) + "); value.length > 2 ? [value[0] + rx, value[1] + ry, value[2]] : [value[0] + rx, value[1] + ry]; }} else {{ value; }}";
        }} else if (preset === "typewriter") {{
            if (!(lyr instanceof TextLayer)) throw new Error("'typewriter' preset requires a TextLayer.");
            var anim = lyr.property("ADBE Text Properties").property("ADBE Text Animators").addProperty("ADBE Text Animator");
            anim.name = "Typewriter";
            anim.property("ADBE Text Animator Properties").addProperty("ADBE Text Opacity").setValue(0);
            var sel = anim.property("ADBE Text Selectors").addProperty("ADBE Text Selector");
            sel.property("ADBE Text Range Advanced").property("ADBE Text Range Smoothness").setValue(0);
            var stP = sel.property("ADBE Text Percent Start");
            stP.setValueAtTime(t0, 0);
            stP.setValueAtTime(t0 + dur, 100);
        }} else if (preset === "trim_draw_on") {{
            if (!(lyr instanceof ShapeLayer)) throw new Error("'trim_draw_on' preset requires a ShapeLayer.");
            var rv = lyr.property("ADBE Root Vectors Group");
            var trim = rv.property("ADBE Vector Filter - Trim");
            if (!trim) trim = rv.addProperty("ADBE Vector Filter - Trim");
            var endP = trim.property("ADBE Vector Trim End");
            endP.setValueAtTime(t0, 0);
            endP.setValueAtTime(t0 + dur, 100);
            applySmoothEase(endP, endP.nearestKeyIndex(t0), 33, 60);
            applySmoothEase(endP, endP.nearestKeyIndex(t0 + dur), 85, 33);
        }} else {{
            throw new Error("Unknown motion preset: " + preset);
        }}

        return {{
            layer: lyr.name,
            preset: preset,
            startTime: t0,
            duration: dur,
            intensity: intensity
        }};
        """
        return run_extendscript(jsx, undo_name="Apply Motion Preset", label="ae_apply_motion_preset")

    if name == "ae_apply_bezier_curve":
        # Map named Flow/CSS cubic-bezier curves to [x1, y1, x2, y2]
        bezier_presets = {
            "easeoutexpo": [0.16, 1.0, 0.30, 1.0],
            "easeinexpo": [0.70, 0.0, 0.84, 0.0],
            "easeinoutexpo": [0.87, 0.0, 0.13, 1.0],
            "easeoutquint": [0.22, 1.0, 0.36, 1.0],
            "easeinoutquint": [0.83, 0.0, 0.17, 1.0],
            "easeoutcubic": [0.33, 1.0, 0.68, 1.0],
            "easeinoutcubic": [0.65, 0.0, 0.35, 1.0],
            "snappy": [0.19, 1.0, 0.22, 1.0],
            "smooth": [0.45, 0.0, 0.55, 1.0],
            "dramatic": [0.90, 0.0, 0.10, 1.0],
            "linear": [0.0, 0.0, 1.0, 1.0],
        }
        custom_bez = args.get("bezier")
        if custom_bez and isinstance(custom_bez, list) and len(custom_bez) == 4:
            x1, y1, x2, y2 = [float(v) for v in custom_bez]
            curve_label = f"cubic-bezier({x1}, {y1}, {x2}, {y2})"
        else:
            cname = str(args.get("curve", "easeOutExpo")).lower()
            x1, y1, x2, y2 = bezier_presets.get(cname, [0.16, 1.0, 0.30, 1.0])
            curve_label = args.get("curve", "easeOutExpo")

        # Convert CSS cubic-bezier(x1,y1,x2,y2) into AE temporal ease influences (0.1..100)
        out_inf = max(0.1, min(100.0, x1 * 100.0))
        in_inf = max(0.1, min(100.0, (1.0 - x2) * 100.0))
        is_linear = (x1 == 0.0 and y1 == 0.0 and x2 == 1.0 and y2 == 1.0)

        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var prop = __agyResolveProperty(lyr, args.propertyPath);
        if (prop.numKeys < 2) throw new Error("Property '" + prop.name + "' needs at least 2 keyframes to apply a Bezier curve.");

        var indices = args.keyIndices;
        if (!indices || indices.length === 0) {{
            indices = [];
            for (var k = 1; k <= prop.numKeys; k++) indices.push(k);
        }}

        var isLinear = {js_val(is_linear)};
        var outInf = {js_val(out_inf)};
        var inInf = {js_val(in_inf)};
        var pvt = prop.propertyValueType;
        var dim = 1;
        if (pvt === PropertyValueType.TwoD) dim = 2;
        else if (pvt === PropertyValueType.ThreeD) dim = 3;

        for (var i = 0; i < indices.length; i++) {{
            var ki = parseInt(indices[i], 10);
            if (ki < 1 || ki > prop.numKeys) continue;
            if (isLinear) {{
                prop.setInterpolationTypeAtKey(ki, KeyframeInterpolationType.LINEAR, KeyframeInterpolationType.LINEAR);
            }} else {{
                var inArr = [], outArr = [];
                for (var d = 0; d < dim; d++) {{
                    inArr.push(new KeyframeEase(0, inInf));
                    outArr.push(new KeyframeEase(0, outInf));
                }}
                prop.setInterpolationTypeAtKey(ki, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
                prop.setTemporalEaseAtKey(ki, inArr, outArr);
            }}
        }}
        return {{
            layer: lyr.name,
            property: prop.name,
            curve: {js_val(curve_label)},
            outInfluence: outInf,
            inInfluence: inInf,
            affectedKeyframes: indices.length
        }};
        """
        return run_extendscript(jsx, undo_name="Apply Bezier Curve", label="ae_apply_bezier_curve")

    if name == "ae_add_custom_shape_path":
        resolved_shapes = None
        if args.get("svgPath") or args.get("svgFilePath") or args.get("imagePath"):
            try:
                from ae_roadmap_paths import resolve_paths_input
                resolved_shapes = resolve_paths_input(args, default_center_at_origin=True)["shapes"]
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        elif not args.get("vertices"):
            return {"ok": False, "error": "Provide 'vertices', 'svgPath', 'svgFilePath', or 'imagePath'."}

        jsx = f"""
        var args = {js_val(args)};
        var tracedShapes = {js_val(resolved_shapes)};
        var comp = __agyFindComp(args.compName);
        var lyr = comp.layers.addShape();
        lyr.name = args.name || "Vector Path";

        var rootV = lyr.property("ADBE Root Vectors Group");
        var grp = rootV.addProperty("ADBE Vector Group");
        grp.name = "Path Group";
        var contents = grp.property("ADBE Vectors Group");

        var hasTracedHoles = false;
        if (tracedShapes && tracedShapes.length > 0) {{
            for (var ti = 0; ti < tracedShapes.length; ti++) {{
                var sd = tracedShapes[ti];
                if (sd.isHole) hasTracedHoles = true;
                var pp = contents.addProperty("ADBE Vector Shape - Group");
                pp.name = (sd.isHole ? "Hole " : "Path ") + (ti + 1);
                var sObj = new Shape();
                sObj.vertices = sd.vertices;
                sObj.inTangents = sd.inTangents;
                sObj.outTangents = sd.outTangents;
                sObj.closed = Boolean(sd.closed);
                pp.property("ADBE Vector Shape").setValue(sObj);
            }}
        }} else {{
            var pathProp = contents.addProperty("ADBE Vector Shape - Group");
            var shp = new Shape();
            shp.vertices = args.vertices;
            if (args.inTangents) shp.inTangents = args.inTangents;
            if (args.outTangents) shp.outTangents = args.outTangents;
            shp.closed = Boolean(args.closed);
            pathProp.property("ADBE Vector Shape").setValue(shp);
        }}

        if (hasTracedHoles && !args.mergePaths && tracedShapes.length > 1) {{
            var autoMp = contents.addProperty("ADBE Vector Filter - Merge");
            autoMp.property("ADBE Vector Merge Type").setValue(5); // Exclude Intersections for vector holes
        }}

        if (args.strokeColor !== null) {{
            var stroke = contents.addProperty("ADBE Vector Graphic - Stroke");
            stroke.property("ADBE Vector Stroke Color").setValue(__agyNormalizeColor(args.strokeColor, [1, 1, 1]));
            stroke.property("ADBE Vector Stroke Width").setValue(args.strokeWidth !== undefined ? Number(args.strokeWidth) : 6);
            var capMap = {{ "butt": 1, "round": 2, "projecting": 3 }};
            var joinMap = {{ "miter": 1, "round": 2, "bevel": 3 }};
            stroke.property("ADBE Vector Stroke Line Cap").setValue(capMap[String(args.lineCap || "round").toLowerCase()] || 2);
            stroke.property("ADBE Vector Stroke Line Join").setValue(joinMap[String(args.lineJoin || "round").toLowerCase()] || 2);
            if (args.dash !== undefined && Number(args.dash) > 0) {{
                var dashes = stroke.property("ADBE Vector Stroke Dashes");
                var d1 = dashes.addProperty("ADBE Vector Stroke Dash 1");
                d1.setValue(Number(args.dash));
                if (args.dashGap !== undefined) {{
                    var g1 = dashes.addProperty("ADBE Vector Stroke Gap 1");
                    g1.setValue(Number(args.dashGap));
                }}
            }}
        }}

        var wantsGrad = Boolean(args.gradientColors && args.gradientColors.length >= 2);
        if ((args.fillColor !== undefined && args.fillColor !== null) || (wantsGrad && args.strokeColor === null)) {{
            var fill = contents.addProperty("ADBE Vector Graphic - Fill");
            fill.property("ADBE Vector Fill Color").setValue(__agyNormalizeColor(args.fillColor, wantsGrad ? [1, 1, 1] : [0.3, 0.6, 1.0]));
            if (args.fillOpacity !== undefined) fill.property("ADBE Vector Fill Opacity").setValue(Number(args.fillOpacity));
            if (hasTracedHoles) {{ try {{ fill.property("ADBE Vector Fill Rule").setValue(2); }} catch (_) {{}} }}
        }}

        if (args.addTrimPaths) {{
            contents.addProperty("ADBE Vector Filter - Trim");
        }}
        if (args.addWigglePaths) {{
            contents.addProperty("ADBE Vector Filter - Roughen");
        }}
        if (args.mergePaths) {{
            var mMap = {{ "merge": 1, "add": 2, "subtract": 3, "intersect": 4, "exclude": 5 }};
            var mp = contents.addProperty("ADBE Vector Filter - Merge");
            mp.property("ADBE Vector Merge Type").setValue(mMap[String(args.mergePaths).toLowerCase()] || 1);
        }}
        if (args.offsetPaths !== undefined && args.offsetPaths !== null) {{
            var op = contents.addProperty("ADBE Vector Filter - Offset");
            op.property("ADBE Vector Offset Amount").setValue(Number(args.offsetPaths));
        }}
        if (args.roundCorners !== undefined && args.roundCorners !== null) {{
            var rc = contents.addProperty("ADBE Vector Filter - RC");
            rc.property("ADBE Vector RoundCorner Radius").setValue(Number(args.roundCorners));
        }}
        if (args.repeater) {{
            var rep = contents.addProperty("ADBE Vector Filter - Repeater");
            if (args.repeater.copies !== undefined) rep.property("ADBE Vector Repeater Copies").setValue(Number(args.repeater.copies));
            var rTr = rep.property("ADBE Vector Repeater Transform");
            if (args.repeater.position) rTr.property("ADBE Vector Repeater Position").setValue(args.repeater.position);
            if (args.repeater.rotation !== undefined) rTr.property("ADBE Vector Repeater Rotation").setValue(Number(args.repeater.rotation));
            if (args.repeater.scale) rTr.property("ADBE Vector Repeater Scale").setValue(args.repeater.scale);
            if (args.repeater.startOpacity !== undefined) rTr.property("ADBE Vector Repeater Opacity 1").setValue(Number(args.repeater.startOpacity));
            if (args.repeater.endOpacity !== undefined) rTr.property("ADBE Vector Repeater Opacity 2").setValue(Number(args.repeater.endOpacity));
        }}

        var pos = args.position || [comp.width / 2, comp.height / 2];
        lyr.property("ADBE Transform Group").property("ADBE Position").setValue(pos);
        if (args.gradientColors && args.gradientColors.length >= 2) {{
            var gCols = args.gradientColors;
            var gType = String(args.gradientType || "linear").toLowerCase();
            var rectB = lyr.sourceRectAtTime(comp.time, false);
            var x0 = (comp.width / 2.0) + rectB.left, x1 = x0 + rectB.width;
            var y0 = (comp.height / 2.0) + rectB.top, y1 = y0 + rectB.height;
            if (rectB.width <= 0 || rectB.height <= 0) {{ x0 = comp.width * 0.25; x1 = comp.width * 0.75; y0 = comp.height * 0.25; y1 = comp.height * 0.75; }}
            var fxP = lyr.property("ADBE Effect Parade");
            if (gCols.length === 2) {{
                var rmp = fxP.addProperty("ADBE Ramp");
                rmp.name = "Shape Gradient";
                rmp.property("ADBE Ramp-0001").setValue(gType === "radial" ? [(x0 + x1) / 2, (y0 + y1) / 2] : [x0, y0]);
                rmp.property("ADBE Ramp-0002").setValue(__agyNormalizeColor(gCols[0], [0.2, 0.4, 1.0]));
                rmp.property("ADBE Ramp-0003").setValue([x1, y1]);
                rmp.property("ADBE Ramp-0004").setValue(__agyNormalizeColor(gCols[1], [0.9, 0.2, 0.6]));
                rmp.property("ADBE Ramp-0005").setValue(gType === "radial" ? 2 : 1);
            }} else {{
                var g4 = fxP.addProperty("ADBE 4ColorGradient");
                g4.name = "Shape 4-Color Gradient";
                g4.property("ADBE 4ColorGradient-0001").setValue([x0, y0]);
                g4.property("ADBE 4ColorGradient-0002").setValue(__agyNormalizeColor(gCols[0], [0.4, 0.4, 1.0]));
                g4.property("ADBE 4ColorGradient-0003").setValue([x1, y0]);
                g4.property("ADBE 4ColorGradient-0004").setValue(__agyNormalizeColor(gCols[1], [0.9, 0.3, 0.6]));
                g4.property("ADBE 4ColorGradient-0005").setValue([x0, y1]);
                g4.property("ADBE 4ColorGradient-0006").setValue(__agyNormalizeColor(gCols[2], [0.1, 0.8, 0.6]));
                g4.property("ADBE 4ColorGradient-0007").setValue([x1, y1]);
                g4.property("ADBE 4ColorGradient-0008").setValue(__agyNormalizeColor(gCols[Math.min(3, gCols.length - 1)], [1.0, 0.7, 0.2]));
            }}
        }}
        return __agySerializeLayerSummary(lyr);
        """
        return run_extendscript(jsx, undo_name="Add Custom Shape Path", label="ae_add_custom_shape_path")

    if name == "ae_manage_markers":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var targetName = comp.name;
        var markerProp = comp.markerProperty;
        if (args.layer !== undefined && args.layer !== null && args.layer !== "") {{
            var lyr = __agyFindLayer(comp, args.layer);
            targetName = lyr.name;
            markerProp = lyr.property("ADBE Marker");
        }}
        var action = String(args.action || "list").toLowerCase();

        function listMarkers() {{
            var out = [];
            for (var i = 1; i <= markerProp.numKeys; i++) {{
                var mv = markerProp.keyValue(i);
                out.push({{
                    index: i,
                    time: Number(markerProp.keyTime(i).toFixed(4)),
                    comment: mv.comment,
                    duration: Number(mv.duration.toFixed(4)),
                    label: mv.label
                }});
            }}
            return out;
        }}

        if (action === "clear") {{
            for (var k = markerProp.numKeys; k >= 1; k--) markerProp.removeKey(k);
            return {{ target: targetName, cleared: true, count: 0 }};
        }} else if (action === "add") {{
            var mv = new MarkerValue(String(args.comment || ""));
            if (args.duration !== undefined) mv.duration = Number(args.duration);
            if (args.label !== undefined) mv.label = parseInt(args.label, 10);
            var t = (args.time !== undefined) ? Number(args.time) : comp.time;
            markerProp.setValueAtTime(t, mv);
        }} else if (action === "add_batch") {{
            var arr = args.markers || [];
            var mTimes = [], mVals = [];
            for (var b = 0; b < arr.length; b++) {{
                var item = arr[b];
                var mvb = new MarkerValue(String(item.comment || ""));
                if (item.duration !== undefined) mvb.duration = Number(item.duration);
                if (item.label !== undefined) mvb.label = parseInt(item.label, 10);
                mTimes.push(Number(item.time));
                mVals.push(mvb);
            }}
            if (mTimes.length > 0) markerProp.setValuesAtTimes(mTimes, mVals);
        }} else if (action === "add_bpm_grid") {{
            var bpm = Number(args.bpm || 120);
            if (bpm <= 0) throw new Error("BPM must be positive.");
            var step = 60.0 / bpm;
            var tStart = (args.startTime !== undefined) ? Number(args.startTime) : 0;
            var tEnd = (args.endTime !== undefined) ? Number(args.endTime) : comp.duration;
            var bpb = parseInt(args.beatsPerBar || 4, 10);
            var beatNum = 0;
            var bTimes = [], bVals = [];
            for (var cur = tStart; cur <= tEnd + 0.0001 && beatNum < 500; cur += step) {{
                var bar = Math.floor(beatNum / bpb) + 1;
                var beatInBar = (beatNum % bpb) + 1;
                var mBeat = new MarkerValue("Bar " + bar + "." + beatInBar);
                mBeat.label = (beatInBar === 1) ? 1 : 9;
                bTimes.push(cur);
                bVals.push(mBeat);
                beatNum++;
            }}
            if (bTimes.length > 0) markerProp.setValuesAtTimes(bTimes, bVals);
        }}

        return {{ target: targetName, count: markerProp.numKeys, markers: listMarkers() }};
        """
        return run_extendscript(jsx, undo_name="Manage Markers", label="ae_manage_markers")

    if name == "ae_set_time_and_playback":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        if (args.time !== undefined) comp.time = Number(args.time);
        if (args.workAreaStart !== undefined) comp.workAreaStart = Number(args.workAreaStart);
        if (args.workAreaDuration !== undefined) comp.workAreaDuration = Number(args.workAreaDuration);
        if (args.compMotionBlur !== undefined) comp.motionBlur = Boolean(args.compMotionBlur);
        if (args.compFrameBlending !== undefined) comp.frameBlending = Boolean(args.compFrameBlending);
        if (args.shutterAngle !== undefined) comp.shutterAngle = Number(args.shutterAngle);

        var layerOut = null;
        var splitSecondLayer = null;
        if (args.layer !== undefined && args.layer !== null && args.layer !== "") {{
            var lyr = __agyFindLayer(comp, args.layer);
            if (args.layerMotionBlur !== undefined) {{ try {{ lyr.motionBlur = Boolean(args.layerMotionBlur); }} catch (_) {{}} }}
            if (args.collapseTransformation !== undefined) {{ try {{ lyr.collapseTransformation = Boolean(args.collapseTransformation); }} catch (_) {{}} }}
            if (args.guideLayer !== undefined) {{ try {{ lyr.guideLayer = Boolean(args.guideLayer); }} catch (_) {{}} }}
            if (args.timeRemapEnabled !== undefined) {{ try {{ lyr.timeRemapEnabled = Boolean(args.timeRemapEnabled); }} catch (_) {{}} }}
            if (args.splitAtTime !== undefined) {{
                var st = Number(args.splitAtTime);
                if (st <= lyr.inPoint || st >= lyr.outPoint) {{
                    throw new Error("splitAtTime (" + st + ") must lie strictly between layer inPoint (" + lyr.inPoint + ") and outPoint (" + lyr.outPoint + ").");
                }}
                var origOut = lyr.outPoint;
                var dup = lyr.duplicate();
                dup.moveBefore(lyr);
                lyr.outPoint = st;
                dup.inPoint = st;
                dup.outPoint = origOut;
                splitSecondLayer = __agySerializeLayerSummary(dup);
            }}
            layerOut = __agySerializeLayerSummary(lyr);
        }}

        return {{
            comp: __agySerializeCompSummary(comp),
            time: Number(comp.time.toFixed(4)),
            compMotionBlur: comp.motionBlur,
            shutterAngle: comp.shutterAngle,
            layer: layerOut,
            splitSecondLayer: splitSecondLayer
        }};
        """
        return run_extendscript(jsx, undo_name="Time & Playback Control", label="ae_set_time_and_playback")

    if name == "ae_manage_audio":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        if (args.audioEnabled !== undefined) {{
            try {{ lyr.audioEnabled = Boolean(args.audioEnabled); }} catch (_) {{}}
        }}
        var audioGrp = lyr.property("ADBE Audio Group");
        var levelProp = audioGrp ? audioGrp.property("ADBE Audio Levels") : null;
        var targetDb = (args.levelDb !== undefined) ? Number(args.levelDb) : 0;

        if (levelProp) {{
            if (args.levelDb !== undefined && !args.fadeInDuration && !args.fadeOutDuration) {{
                levelProp.setValue([targetDb, targetDb]);
            }}
            if (args.fadeInDuration && Number(args.fadeInDuration) > 0) {{
                var fi = Number(args.fadeInDuration);
                levelProp.setValueAtTime(lyr.inPoint, [-48, -48]);
                levelProp.setValueAtTime(lyr.inPoint + fi, [targetDb, targetDb]);
            }}
            if (args.fadeOutDuration && Number(args.fadeOutDuration) > 0) {{
                var fo = Number(args.fadeOutDuration);
                levelProp.setValueAtTime(Math.max(lyr.inPoint, lyr.outPoint - fo), [targetDb, targetDb]);
                levelProp.setValueAtTime(lyr.outPoint, [-48, -48]);
            }}
        }}

        var converted = false;
        if (args.convertToKeyframes) {{
            try {{ comp.openInViewer(); }} catch (_) {{}}
            for (var i = 1; i <= comp.numLayers; i++) comp.layer(i).selected = false;
            lyr.selected = true;
            var cmdId = app.findMenuCommandId("Convert Audio to Keyframes");
            if (cmdId) {{
                app.executeCommand(cmdId);
                converted = true;
            }}
        }}

        return {{
            layer: lyr.name,
            audioEnabled: lyr.audioEnabled,
            audioLevels: levelProp ? levelProp.value : null,
            convertedToKeyframes: converted
        }};
        """
        return run_extendscript(jsx, undo_name="Manage Audio", label="ae_manage_audio")

    if name == "ae_setup_camera_rig":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        if (args.enable3DOnAllLayers) {{
            for (var i = 1; i <= comp.numLayers; i++) {{
                var l = comp.layer(i);
                if (!(l instanceof CameraLayer) && !(l instanceof LightLayer)) {{
                    try {{ l.threeDLayer = true; }} catch (_) {{}}
                }}
            }}
        }}

        var rigNull = comp.layers.addNull(comp.duration);
        rigNull.name = args.nullName || "Camera Rig Null";
        rigNull.threeDLayer = true;
        var center3D = [comp.width / 2, comp.height / 2, 0];
        rigNull.property("ADBE Transform Group").property("ADBE Position").setValue(center3D);

        var cam = comp.layers.addCamera(args.cameraName || "Main Camera", [comp.width / 2, comp.height / 2]);
        var camOpts = cam.property("ADBE Camera Options Group");
        var focalMm = (args.focalLengthMm !== undefined) ? Number(args.focalLengthMm) : 50;
        var zoomPx = (focalMm / 36.0) * comp.width;
        camOpts.property("ADBE Camera Zoom").setValue(zoomPx);
        cam.property("ADBE Transform Group").property("ADBE Position").setValue([comp.width / 2, comp.height / 2, -zoomPx]);

        if (args.dofEnabled) {{
            camOpts.property("ADBE Camera Depth of Field").setValue(1);
            camOpts.property("ADBE Camera Focus Distance").setValue(args.focusDistance !== undefined ? Number(args.focusDistance) : zoomPx);
            if (args.aperture !== undefined) camOpts.property("ADBE Camera Aperture").setValue(Number(args.aperture));
            if (args.blurLevel !== undefined) camOpts.property("ADBE Camera Blur Level").setValue(Number(args.blurLevel));
        }}

        cam.parent = rigNull;

        var t0 = (args.startTime !== undefined) ? Number(args.startTime) : 0;
        var dur = (args.duration !== undefined) ? Number(args.duration) : 3.0;
        var rTr = rigNull.property("ADBE Transform Group");

        function easeProp(prop) {{
            var pvt = prop.propertyValueType;
            var dim = (pvt === PropertyValueType.ThreeD) ? 3 : (pvt === PropertyValueType.TwoD ? 2 : 1);
            var inE = [], outE = [];
            for (var d = 0; d < dim; d++) {{
                inE.push(new KeyframeEase(0, 75));
                outE.push(new KeyframeEase(0, 75));
            }}
            for (var k = 1; k <= prop.numKeys; k++) {{
                try {{ prop.setTemporalEaseAtKey(k, inE, outE); }} catch (_) {{}}
            }}
        }}

        var dz = Number(args.dollyZ || 0);
        var px = Number(args.panX || 0);
        var py = Number(args.panY || 0);
        if (dz !== 0 || px !== 0 || py !== 0) {{
            var pProp = rTr.property("ADBE Position");
            pProp.setValueAtTime(t0, center3D);
            pProp.setValueAtTime(t0 + dur, [center3D[0] + px, center3D[1] + py, center3D[2] + dz]);
            easeProp(pProp);
        }}
        if (args.orbitY !== undefined && Number(args.orbitY) !== 0) {{
            var ry = rTr.property("ADBE Rotate Y");
            ry.setValueAtTime(t0, 0);
            ry.setValueAtTime(t0 + dur, Number(args.orbitY));
            easeProp(ry);
        }}
        if (args.orbitX !== undefined && Number(args.orbitX) !== 0) {{
            var rx = rTr.property("ADBE Rotate X");
            rx.setValueAtTime(t0, 0);
            rx.setValueAtTime(t0 + dur, Number(args.orbitX));
            easeProp(rx);
        }}

        return {{
            camera: __agySerializeLayerSummary(cam),
            rigNull: __agySerializeLayerSummary(rigNull),
            zoomPx: Number(zoomPx.toFixed(2)),
            dofEnabled: Boolean(args.dofEnabled)
        }};
        """
        return run_extendscript(jsx, undo_name="Setup 3D Camera Rig", label="ae_setup_camera_rig")

    if name == "ae_manage_effects":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var fxParade = lyr.property("ADBE Effect Parade");
        if (!fxParade) throw new Error("Layer '" + lyr.name + "' has no Effect Parade.");
        var action = String(args.action || "list").toLowerCase();

        function findEffect(id) {{
            if (id === undefined || id === null || id === "") throw new Error("Specify `effect` name or 1-based index.");
            if (typeof id === "number" || (/^[0-9]+$/.test(String(id)))) {{
                var idx = parseInt(id, 10);
                if (idx >= 1 && idx <= fxParade.numProperties) return fxParade.property(idx);
            }}
            var direct = fxParade.property(String(id));
            if (direct) return direct;
            for (var i = 1; i <= fxParade.numProperties; i++) {{
                var e = fxParade.property(i);
                if (e.name.toLowerCase() === String(id).toLowerCase() || e.matchName.toLowerCase() === String(id).toLowerCase()) {{
                    return e;
                }}
            }}
            throw new Error("Effect '" + id + "' not found on layer '" + lyr.name + "'.");
        }}

        function serializeEffect(fx) {{
            var props = [];
            for (var p = 1; p <= fx.numProperties; p++) {{
                var sub = fx.property(p);
                var val = null;
                try {{ val = sub.value; }} catch (_) {{}}
                props.push({{ index: p, name: sub.name, matchName: sub.matchName, value: val }});
            }}
            return {{ index: fx.propertyIndex, name: fx.name, matchName: fx.matchName, enabled: fx.enabled, properties: props }};
        }}

        if (action === "list") {{
            var list = [];
            for (var i = 1; i <= fxParade.numProperties; i++) list.push(serializeEffect(fxParade.property(i)));
            return {{ layer: lyr.name, count: list.length, effects: list }};
        }}

        var fx = findEffect(args.effect);
        if (action === "remove") {{
            var removedName = fx.name;
            fx.remove();
            return {{ layer: lyr.name, removed: removedName }};
        }} else if (action === "reorder") {{
            var targetIdx = parseInt(args.newIndex || 1, 10);
            fx.moveTo(targetIdx);
            return {{ layer: lyr.name, effect: fx.name, newIndex: fx.propertyIndex }};
        }} else if (action === "update") {{
            if (args.enabled !== undefined) fx.enabled = Boolean(args.enabled);
            if (args.newName !== undefined) fx.name = String(args.newName);
            if (args.params) {{
                for (var k in args.params) {{
                    if (args.params.hasOwnProperty(k)) {{
                        var sp = fx.property(k);
                        if (!sp && (/^[0-9]+$/.test(k))) sp = fx.property(parseInt(k, 10));
                        if (!sp) {{
                            for (var j = 1; j <= fx.numProperties; j++) {{
                                if (fx.property(j).name.toLowerCase() === k.toLowerCase()) {{ sp = fx.property(j); break; }}
                            }}
                        }}
                        if (sp) {{
                            var pv = args.params[k];
                            if (sp.propertyValueType === PropertyValueType.COLOR) pv = __agyNormalizeColor(pv, [1, 1, 1]);
                            sp.setValue(pv);
                        }}
                    }}
                }}
            }}
            return serializeEffect(fx);
        }} else if (action === "copy_to") {{
            var dst = __agyFindLayer(comp, args.targetLayer);
            var dstParade = dst.property("ADBE Effect Parade");
            var newFx = dstParade.addProperty(fx.matchName);
            newFx.name = fx.name;
            newFx.enabled = fx.enabled;
            for (var c = 1; c <= fx.numProperties; c++) {{
                try {{
                    var srcP = fx.property(c);
                    var dstP = newFx.property(c);
                    if (dstP && srcP.propertyValueType !== PropertyValueType.NO_VALUE && srcP.propertyValueType !== PropertyValueType.CUSTOM_VALUE) {{
                        dstP.setValue(srcP.value);
                    }}
                }} catch (_) {{}}
            }}
            return {{ copiedFrom: lyr.name, copiedTo: dst.name, effect: newFx.name }};
        }}
        throw new Error("Unsupported action: " + action);
        """
        return run_extendscript(jsx, undo_name="Manage Effects", label="ae_manage_effects")

    if name == "ae_organize_project":
        jsx = f"""
        var args = {js_val(args)};
        if (!app.project) app.newProject();
        var action = String(args.action || "auto_sort").toLowerCase();

        function getOrCreateFolder(fname) {{
            for (var i = 1; i <= app.project.numItems; i++) {{
                var it = app.project.item(i);
                if (it instanceof FolderItem && it.name === fname) return it;
            }}
            return app.project.items.addFolder(fname);
        }}

        if (action === "create_folder") {{
            var f = getOrCreateFolder(String(args.folderName || "New Folder"));
            return {{ created: true, id: f.id, name: f.name }};
        }} else if (action === "remove_unused_footage") {{
            var removed = app.project.removeUnusedFootage();
            return {{ removedUnusedCount: removed }};
        }} else if (action === "check_missing_footage") {{
            var missing = [];
            for (var i = 1; i <= app.project.numItems; i++) {{
                var it = app.project.item(i);
                if (it instanceof FootageItem && it.footageMissing) {{
                    missing.push({{ id: it.id, name: it.name, file: (it.file ? it.file.fsName : null) }});
                }}
            }}
            return {{ missingCount: missing.length, missingItems: missing }};
        }} else if (action === "move_item") {{
            var targetFolder = getOrCreateFolder(String(args.folderName));
            var target = args.itemNameOrId;
            var numId = Number(target);
            var moved = null;
            for (var m = 1; m <= app.project.numItems; m++) {{
                var itm = app.project.item(m);
                if (itm.name === String(target) || (!isNaN(numId) && itm.id === numId)) {{
                    itm.parentFolder = targetFolder;
                    moved = {{ id: itm.id, name: itm.name, folder: targetFolder.name }};
                    break;
                }}
            }}
            if (!moved) throw new Error("Project item not found: " + target);
            return moved;
        }} else if (action === "auto_sort") {{
            var fComps = getOrCreateFolder("01_Comps");
            var fPrecomps = getOrCreateFolder("02_Precomps");
            var fFootage = getOrCreateFolder("03_Footage");
            var fAudio = getOrCreateFolder("04_Audio");
            var fSolids = getOrCreateFolder("05_Solids");

            // Identify precomps (comps used inside another comp)
            var precompIds = {{}};
            for (var c1 = 1; c1 <= app.project.numItems; c1++) {{
                var ci = app.project.item(c1);
                if (ci instanceof CompItem) {{
                    for (var l = 1; l <= ci.numLayers; l++) {{
                        var src = ci.layer(l).source;
                        if (src && (src instanceof CompItem)) precompIds[src.id] = true;
                    }}
                }}
            }}

            var counts = {{ comps: 0, precomps: 0, footage: 0, audio: 0, solids: 0 }};
            var itemsSnapshot = [];
            for (var k = 1; k <= app.project.numItems; k++) itemsSnapshot.push(app.project.item(k));

            for (var idx = 0; idx < itemsSnapshot.length; idx++) {{
                var item = itemsSnapshot[idx];
                if (item instanceof FolderItem) continue;
                if (item instanceof CompItem) {{
                    if (precompIds[item.id]) {{ item.parentFolder = fPrecomps; counts.precomps++; }}
                    else {{ item.parentFolder = fComps; counts.comps++; }}
                }} else if (item instanceof FootageItem) {{
                    if (item.mainSource instanceof SolidSource) {{
                        item.parentFolder = fSolids; counts.solids++;
                    }} else if (item.hasAudio && !item.hasVideo) {{
                        item.parentFolder = fAudio; counts.audio++;
                    }} else {{
                        item.parentFolder = fFootage; counts.footage++;
                    }}
                }}
            }}
            return {{ sorted: true, counts: counts }};
        }}
        throw new Error("Unsupported organize action: " + action);
        """
        return run_extendscript(jsx, undo_name="Organize Project", label="ae_organize_project")

    if name == "ae_render_queue_manage":
        jsx = f"""
        var args = {js_val(args)};
        if (!app.project) app.newProject();
        var rq = app.project.renderQueue;
        var action = String(args.action || "list").toLowerCase();

        function serializeQueue() {{
            var items = [];
            for (var i = 1; i <= rq.numItems; i++) {{
                var rqi = rq.item(i);
                var om = rqi.numOutputModules > 0 ? rqi.outputModule(1) : null;
                items.push({{
                    index: i,
                    compName: rqi.comp ? rqi.comp.name : null,
                    status: String(rqi.status),
                    outputPath: (om && om.file) ? om.file.fsName : null
                }});
            }}
            return items;
        }}

        if (action === "list") {{
            return {{ count: rq.numItems, items: serializeQueue() }};
        }} else if (action === "list_templates") {{
            var tempComp = null;
            var createdTemp = false;
            for (var i = 1; i <= app.project.numItems; i++) {{
                if (app.project.item(i) instanceof CompItem) {{ tempComp = app.project.item(i); break; }}
            }}
            if (!tempComp) {{
                tempComp = app.project.items.addComp("__tmp_tpl_probe", 128, 128, 1, 1, 30);
                createdTemp = true;
            }}
            var probeItem = rq.items.add(tempComp);
            var rsTemplates = probeItem.templates;
            var omTemplates = probeItem.outputModule(1).templates;
            probeItem.remove();
            if (createdTemp) tempComp.remove();
            return {{
                renderSettingsTemplates: rsTemplates,
                outputModuleTemplates: omTemplates
            }};
        }} else if (action === "clear") {{
            for (var k = rq.numItems; k >= 1; k--) rq.item(k).remove();
            return {{ cleared: true, count: 0 }};
        }} else if (action === "add") {{
            var comp = __agyFindComp(args.compName);
            var rqi = rq.items.add(comp);
            if (args.renderSettingsTemplate) {{
                try {{ rqi.applyTemplate(String(args.renderSettingsTemplate)); }} catch (_) {{}}
            }}
            var om = rqi.outputModule(1);
            if (args.outputModuleTemplate) {{
                try {{ om.applyTemplate(String(args.outputModuleTemplate)); }} catch (_) {{}}
            }}
            if (args.outputPath) {{
                var outFile = new File(String(args.outputPath));
                if (outFile.parent && !outFile.parent.exists) outFile.parent.create();
                om.file = outFile;
            }}
            return {{ queued: true, count: rq.numItems, items: serializeQueue() }};
        }} else if (action === "start") {{
            rq.render();
            return {{ rendered: true, items: serializeQueue() }};
        }}
        throw new Error("Unsupported render queue action: " + action);
        """
        return run_extendscript(jsx, label="ae_render_queue_manage", timeout=180.0 if args.get("action") == "start" else 35.0)

    if name == "ae_capture_storyboard":
        times_arg = args.get("times")
        num_frames = max(1, min(9, int(args.get("numFrames", 4))))
        columns = max(1, min(4, int(args.get("columns", 2))))
        return_inline = bool(args.get("returnInlineImage", True))
        ts = f"{int(time.time())}_{uuid.uuid4().hex[:6]}"
        out_path = Path(args.get("outputPath") or (ipc_temp_dir / f"storyboard_{ts}.png")).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        frame_dir = ipc_temp_dir / f"sb_frames_{ts}"
        frame_dir.mkdir(parents=True, exist_ok=True)

        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var times = args.times;
        if (!times || times.length === 0) {{
            times = [];
            var n = {js_val(num_frames)};
            var maxT = Math.max(0, comp.duration - comp.frameDuration);
            var start = (args.startTime !== undefined && args.startTime !== null)
                ? Math.max(0, Math.min(maxT, Number(args.startTime)))
                : comp.workAreaStart;
            var end = (args.endTime !== undefined && args.endTime !== null)
                ? Math.max(start, Math.min(maxT, Number(args.endTime)))
                : Math.min(maxT, comp.workAreaStart + comp.workAreaDuration - comp.frameDuration);
            var span = Math.max(0.0, end - start);
            for (var i = 0; i < n; i++) {{
                var frac = (n === 1) ? 0.5 : (i / (n - 1));
                times.push(Number((start + span * frac).toFixed(4)));
            }}
        }}
        var frameDir = {js_val(str(frame_dir).replace("\\", "/"))};
        var captured = [];
        // Render storyboard thumbnails at Half/Quarter resolution (4x-16x faster in AE) and restore cleanly
        var origRes = comp.resolutionFactor;
        var draftDiv = (comp.width >= 3840) ? 4 : ((comp.width >= 1280) ? 2 : 1);
        try {{
            if (args.draftResolution !== false && draftDiv > 1) {{
                try {{ comp.resolutionFactor = [draftDiv, draftDiv]; }} catch (_) {{}}
            }}
            for (var j = 0; j < times.length; j++) {{
                var t = Math.max(0, Math.min(comp.duration - comp.frameDuration, Number(times[j])));
                var f = new File(frameDir + "/frame_" + j + ".png");
                if (f.exists) f.remove();
                comp.saveFrameToPng(t, f);
                // Brief yield so AE's async PNG writer does not drop rapid back-to-back tiles
                if (j + 1 < times.length) {{
                    try {{ $.sleep(60); }} catch (_) {{}}
                }}
                captured.push({{ time: t, path: f.fsName }});
            }}
        }} finally {{
            try {{ comp.resolutionFactor = origRes; }} catch (_) {{}}
        }}
        return {{ compName: comp.name, width: comp.width, height: comp.height, frames: captured }};
        """
        res = run_extendscript(jsx, label="ae_capture_storyboard", timeout=60.0)
        if not res.get("ok"):
            return res

        frames_meta = res.get("result", {}).get("frames", [])
        # Wait cleanly for all async PNG writes to flush completely (verify PNG IEND trailer)
        frame_pairs: List[Tuple[float, Path]] = []
        deadline_all = time.time() + max(6.0, len(frames_meta) * 1.5)
        for entry in frames_meta:
            fp = Path(entry["path"])
            while time.time() < deadline_all:
                try:
                    if fp.exists():
                        sz = fp.stat().st_size
                        if sz > 32:
                            with open(fp, "rb") as _pf:
                                _pf.seek(max(0, sz - 24))
                                if b"IEND" in _pf.read(24):
                                    break
                except OSError:
                    pass
                time.sleep(0.1)
            frame_pairs.append((float(entry["time"]), fp))

        stitched = stitch_storyboard(frame_pairs, out_path, columns=columns)
        res["result"]["storyboardPath"] = str(stitched) if stitched else None
        res["result"]["pillowAvailable"] = HAS_PILLOW

        if return_inline and stitched and stitched.exists():
            img_block = encode_image_for_mcp(stitched, max_width=1400)
            if img_block:
                res["_mcp_images"] = [img_block]

        # Clean up individual temp frames if stitched succeeded
        if stitched and stitched.exists():
            for _, fp in frame_pairs:
                try:
                    fp.unlink()
                except Exception:
                    pass
            try:
                frame_dir.rmdir()
            except Exception:
                pass

        return res

    if name == "ae_undo_redo_and_cache":
        action = str(args.get("action", "undo")).lower()
        steps = max(1, min(10, int(args.get("steps", 1))))
        jsx = f"""
        var action = {js_val(action)};
        var steps = {js_val(steps)};
        if (action === "undo") {{
            for (var i = 0; i < steps; i++) app.executeCommand(16);
            return {{ action: "undo", steps: steps }};
        }} else if (action === "redo") {{
            for (var j = 0; j < steps; j++) app.executeCommand(2035);
            return {{ action: "redo", steps: steps }};
        }} else if (action === "purge_all") {{
            app.purge(PurgeTarget.ALL_CACHES);
            return {{ action: "purge_all", purged: true }};
        }} else if (action === "purge_image_cache") {{
            app.purge(PurgeTarget.IMAGE_CACHES);
            return {{ action: "purge_image_cache", purged: true }};
        }} else if (action === "purge_snapshot_cache") {{
            app.purge(PurgeTarget.SNAPSHOT_CACHES);
            return {{ action: "purge_snapshot_cache", purged: true }};
        }}
        throw new Error("Unknown action: " + action);
        """
        return run_extendscript(jsx, label="ae_undo_redo_and_cache")

    return None
