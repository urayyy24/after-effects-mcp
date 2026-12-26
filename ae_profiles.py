#!/usr/bin/env python3
"""
Profile-Based Merged Tool Layer for After Effects MCP Server (v2.1)
===================================================================
Provides 3 token-optimized profiles from a single unified codebase:
  - lightweight : Minimal core basics (~10 tools, ~1.5k tokens)
  - normal      : Full 2D/motion-design suite + basic 3D (~16 tools, ~3.5k tokens)
  - full        : 100% of all 66 capabilities merged cleanly (~18 tools, ~4.5k tokens)

Every merged tool routes directly to the battle-tested internal handlers in
server.py / ae_extensions.py / ae_roadmap_tools.py with zero duplicated JSX.
"""

import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

VALID_PROFILES = ("lightweight", "normal", "full")
REPO_DIR = Path(__file__).resolve().parent
ANIME_MASK_ADDON_FILE = REPO_DIR / "addons" / "anime-mask" / "ae_roto_mask.py"


def _disabled_addons() -> Set[str]:
    raw = os.environ.get("AE_MCP_DISABLE_ADDONS", "")
    return {tok.strip().lower() for tok in raw.split(",") if tok.strip()}


def is_anime_mask_addon_available() -> bool:
    """Return True when the optional addons/anime-mask add-on is present and not disabled."""
    if "anime-mask" in _disabled_addons():
        return False
    return ANIME_MASK_ADDON_FILE.is_file()

# Legacy individual tool allowlists per profile (for backward-compatible direct calls)
LIGHTWEIGHT_LEGACY_TOOLS: Set[str] = {
    "ae_status", "ae_launch", "ae_get_project_info", "ae_create_project",
    "ae_open_project", "ae_save_project", "ae_import_footage",
    "ae_list_comps", "ae_create_comp", "ae_get_comp_details", "ae_modify_comp",
    "ae_add_solid_layer", "ae_add_text_layer", "ae_add_shape_layer", "ae_add_null_camera_light",
    "ae_modify_layer", "ae_precompose_layers", "ae_center_anchor_point", "ae_get_layer_properties",
    "ae_set_transform", "ae_set_keyframes", "ae_get_keyframes", "ae_set_expression",
    "ae_apply_effect", "ae_manage_effects", "ae_set_layer_mask",
    "ae_capture_frame", "ae_render_comp", "ae_execute_jsx", "ae_batch",
}

NORMAL_EXTRA_LEGACY_TOOLS: Set[str] = {
    "ae_version_up_project", "ae_organize_project", "ae_undo_redo_and_cache",
    "ae_set_time_and_playback", "ae_manage_markers", "ae_audit_comp_layout", "ae_optimize_comp_render",
    "ae_add_custom_shape_path", "ae_add_item_to_comp",
    "ae_batch_set_layer_properties", "ae_align_and_distribute", "ae_sequence_layers", "ae_name_my_mess",
    "ae_retime_keyframes", "ae_apply_motion_preset", "ae_apply_bezier_curve", "ae_apply_ease_and_wizz", "ae_bake_expressions",
    "ae_apply_preset", "ae_list_installed_scripts_and_plugins", "ae_run_installed_script",
    "ae_set_text_style", "ae_add_text_animator", "ae_decompose_text", "ae_text_field_effector",
    "ae_add_shape_modifiers", "ae_trace_to_paths", "ae_manage_audio",
    "ae_create_master_controller", "ae_create_pie_chart", "ae_setup_proximity_effector", "ae_setup_orbit_rig",
    "ae_setup_camera_rig", "ae_capture_storyboard", "ae_render_queue_manage",
}

FULL_ONLY_LEGACY_TOOLS: Set[str] = {
    "ae_3d_parallax_scene", "ae_3d_spatial_layout", "ae_3d_shape_builder", "ae_timeline_pixel_art",
}


def normalize_profile(profile: Optional[str]) -> str:
    p = str(profile or "full").strip().lower()
    if p in ("lite", "light", "min", "minimal"):
        return "lightweight"
    if p in ("std", "standard", "medium"):
        return "normal"
    if p in VALID_PROFILES:
        return p
    return "full"


def is_legacy_tool_allowed(tool_name: str, profile: str) -> bool:
    p = normalize_profile(profile)
    if p == "full":
        return True
    if p == "normal":
        return tool_name in LIGHTWEIGHT_LEGACY_TOOLS or tool_name in NORMAL_EXTRA_LEGACY_TOOLS
    return tool_name in LIGHTWEIGHT_LEGACY_TOOLS


# ---------------------------------------------------------------------------
# Compact Schema Helpers
# ---------------------------------------------------------------------------

def _tool(name: str, desc: str, props: Dict[str, Any], required: Optional[List[str]] = None) -> Dict[str, Any]:
    schema: Dict[str, Any] = {"type": "object", "properties": props}
    if required:
        schema["required"] = required
    return {"name": name, "description": desc, "inputSchema": schema}


def get_profile_tools(profile: str) -> List[Dict[str, Any]]:
    """Build ultra-concise, merged MCP tool schemas for the requested profile."""
    p = normalize_profile(profile)
    is_lite = p == "lightweight"
    is_full = p == "full"

    tools: List[Dict[str, Any]] = []

    # 1. ae_project
    proj_actions = ["status", "launch", "info", "create", "open", "save", "import_footage"]
    proj_props: Dict[str, Any] = {
        "action": {"type": "string", "enum": proj_actions + ([] if is_lite else ["version_up", "organize", "undo_cache"])},
        "path": {"type": "string", "description": "File path (.aep for open/save/version_up, media file for import_footage)."},
        "addToComp": {"type": "string", "description": "import_footage: target comp name."},
    }
    if not is_lite:
        proj_props.update({
            "digits": {"type": "integer", "description": "version_up: zero-pad digits (default 3)."},
            "subAction": {"type": "string", "description": "organize: auto_sort|create_folder|move_to_folder|remove_unused_footage|check_missing_footage; undo_cache: undo|redo|purge_all|purge_image_cache|purge_snapshot."},
            "folderName": {"type": "string", "description": "organize: folder name."},
            "itemNames": {"type": "array", "items": {"type": "string"}, "description": "organize: items to move."},
        })
    tools.append(_tool(
        "ae_project",
        "Manage AE process & project: status, launch, info, create, open, save, import_footage" + ("" if is_lite else ", version_up, organize, undo_cache") + ".",
        proj_props,
        ["action"],
    ))

    # 2. ae_comp
    comp_actions = ["list", "create", "details", "modify"] + ([] if is_lite else ["time_playback", "markers", "audit", "optimize_render"])
    comp_props: Dict[str, Any] = {
        "action": {"type": "string", "enum": comp_actions},
        "compName": {"type": "string"},
        "name": {"type": "string", "description": "create/modify: comp name."},
        "width": {"type": "integer"},
        "height": {"type": "integer"},
        "duration": {"type": "number"},
        "frameRate": {"type": "number"},
        "bgColor": {"description": "#hex or [r,g,b]."},
    }
    if not is_lite:
        comp_props.update({
            "time": {"type": "number"},
            "workAreaStart": {"type": "number"},
            "workAreaDuration": {"type": "number"},
            "compMotionBlur": {"type": "boolean"},
            "shutterAngle": {"type": "number"},
            "layer": {"description": "splitAtTime/markers layer."},
            "splitAtTime": {"type": "number"},
            "subAction": {"type": "string", "description": "markers: list|add|add_batch|add_bpm_grid|clear."},
            "comment": {"type": "string"},
            "bpm": {"type": "number"},
            "markers": {"type": "array", "description": "[{time,comment?,duration?,label?}]."},
            "titleSafePercent": {"type": "number"},
            "checkOverlaps": {"type": "boolean"},
            "resolution": {"type": "string", "enum": ["full", "half", "third", "quarter"], "description": "optimize_render."},
            "draft3d": {"type": "boolean"},
            "replaceGaussianWithFastBoxBlur": {"type": "boolean"},
            "muteHeavyEffectsForPreview": {"type": "boolean"},
            "toggleProxies": {"type": "string", "enum": ["enable", "disable"]},
            "bitsPerChannel": {"type": "integer", "enum": [8, 16, 32]},
            "switchToClassic3D": {"type": "boolean"},
        })
    tools.append(_tool(
        "ae_comp",
        "Manage compositions: list, create, details, modify" + ("" if is_lite else ", time_playback, markers/BPM grid, audit, optimize_render") + ".",
        comp_props,
        ["action"],
    ))

    # 3. ae_add_layer
    add_types = ["solid", "text", "shape", "null"] + ([] if is_lite else ["camera", "light", "custom_path", "item"])
    add_props: Dict[str, Any] = {
        "layerType": {"type": "string", "enum": add_types},
        "compName": {"type": "string"},
        "name": {"type": "string"},
        "position": {"type": "array", "items": {"type": "number"}},
        "color": {"description": "solid/light: #hex or [r,g,b]."},
        "width": {"type": "integer"},
        "height": {"type": "integer"},
        "isAdjustment": {"type": "boolean", "description": "solid: make adjustment layer."},
        "text": {"type": "string", "description": "text: content."},
        "fontSize": {"type": "number"},
        "font": {"type": "string"},
        "fillColor": {"description": "text/shape/custom_path: #hex or [r,g,b] (null=none)."},
        "strokeColor": {"description": "text/shape/custom_path: #hex or [r,g,b]."},
        "strokeWidth": {"type": "number"},
        "justification": {"type": "string", "enum": ["LEFT", "CENTER", "RIGHT"]},
        "shapeType": {"type": "string", "enum": ["rectangle", "ellipse", "polygon", "star"]},
        "size": {"type": "array", "items": {"type": "number"}, "description": "shape: [w,h]."},
        "roundness": {"type": "number"},
        "points": {"type": "integer"},
        "outerRadius": {"type": "number"},
        "innerRadius": {"type": "number"},
        "addTrimPaths": {"type": "boolean"},
    }
    if not is_lite:
        add_props.update({
            "threeD": {"type": "boolean", "description": "null: enable 3D."},
            "cameraZoom": {"type": "number", "description": "camera: zoom px."},
            "lightType": {"type": "string", "enum": ["POINT", "SPOT", "PARALLEL", "AMBIENT"]},
            "lightIntensity": {"type": "number"},
            "vertices": {"type": "array", "description": "custom_path: [[x,y],...]."},
            "inTangents": {"type": "array"},
            "outTangents": {"type": "array"},
            "svgPath": {"type": "string", "description": "custom_path: SVG d string."},
            "imagePath": {"type": "string", "description": "custom_path: raster image to trace."},
            "closed": {"type": "boolean"},
            "dash": {"type": "number"},
            "mergePaths": {"type": "string", "enum": ["merge", "add", "subtract", "intersect", "exclude"]},
            "offsetPaths": {"type": "number"},
            "roundCorners": {"type": "number"},
            "gradientColors": {"type": "array", "description": "shape/custom_path: 2-4 #hex colors."},
            "gradientType": {"type": "string", "enum": ["linear", "radial"]},
            "repeater": {"type": "object"},
            "itemNameOrId": {"description": "item: project item name or id."},
            "startTime": {"type": "number"},
        })
    tools.append(_tool(
        "ae_add_layer",
        "Add a layer: solid, text, shape, null" + ("" if is_lite else ", camera, light, custom_path (Bezier/SVG/image), or project item") + ".",
        add_props,
        ["layerType"],
    ))

    # 4. ae_layer
    lyr_actions = ["modify", "delete", "duplicate", "moveToBeginning", "moveToEnd", "precompose", "center_anchor", "properties"]
    if not is_lite:
        lyr_actions += ["batch", "align", "sequence", "name_my_mess"]
    lyr_props: Dict[str, Any] = {
        "action": {"type": "string", "enum": lyr_actions},
        "compName": {"type": "string"},
        "layer": {"description": "Target layer name or 1-based index."},
        "layers": {"type": "array", "description": "List of layer names/indices (precompose uses layerIndices or layers)."},
        "newName": {"type": "string"},
        "startTime": {"type": "number"},
        "inPoint": {"type": "number"},
        "outPoint": {"type": "number"},
        "enabled": {"type": "boolean"},
        "solo": {"type": "boolean"},
        "shy": {"type": "boolean"},
        "locked": {"type": "boolean"},
        "parentLayer": {"description": "Parent name/index (null to unparent)."},
        "blendingMode": {"type": "string"},
        "trackMatteType": {"type": "string"},
        "newCompName": {"type": "string", "description": "precompose: name."},
        "moveAllAttributes": {"type": "boolean"},
        "anchor": {"type": "string", "enum": ["center", "top_left", "top_center", "top_right", "middle_left", "middle_right", "bottom_left", "bottom_center", "bottom_right"]},
        "groupPath": {"type": "string", "description": "properties: e.g. 'Effects','Contents','Transform'."},
        "maxDepth": {"type": "integer"},
    }
    if not is_lite:
        lyr_props.update({
            "threeDLayer": {"type": "boolean"},
            "position": {"type": "array", "items": {"type": "number"}},
            "scale": {"description": "batch: number or [sx,sy]."},
            "rotation": {"type": "number"},
            "opacity": {"type": "number"},
            "staggerStartTime": {"type": "number", "description": "batch: cascade offset sec."},
            "align": {"type": "string", "enum": ["left", "center_h", "right", "top", "center_v", "bottom", "center_comp"]},
            "distribute": {"type": "string", "enum": ["horizontal", "vertical", "grid"]},
            "columns": {"type": "integer"},
            "spacing": {"type": "number"},
            "clipDuration": {"type": "number", "description": "sequence: uniform clip sec."},
            "overlapSeconds": {"type": "number", "description": "sequence: overlap (+) or gap (-)."},
            "crossfade": {"type": "boolean", "description": "sequence: opacity crossfade."},
            "renameAll": {"type": "boolean", "description": "name_my_mess: include already-named layers."},
            "expressionSafety": {"type": "string", "enum": ["update_references", "skip_referenced", "none"]},
            "dryRun": {"type": "boolean", "description": "name_my_mess: preview only."},
        })
    tools.append(_tool(
        "ae_layer",
        "Manage layers: modify, delete, duplicate, reorder, precompose, center_anchor, properties" + ("" if is_lite else ", batch, align/distribute, sequence, name_my_mess") + ".",
        lyr_props,
        ["action"],
    ))

    # 5. ae_transform
    tr_props: Dict[str, Any] = {
        "compName": {"type": "string"},
        "layer": {"description": "Layer name or 1-based index."},
        "anchorPoint": {"type": "array", "items": {"type": "number"}},
        "position": {"type": "array", "items": {"type": "number"}},
        "scale": {"description": "Number or [sx,sy] / [sx,sy,sz] %."},
        "rotation": {"type": "number"},
        "opacity": {"type": "number"},
    }
    if not is_lite:
        tr_props.update({
            "rotationX": {"type": "number", "description": "3D X rotation deg."},
            "rotationY": {"type": "number", "description": "3D Y rotation deg."},
            "orientation": {"type": "array", "items": {"type": "number"}, "description": "3D orientation [x,y,z]."},
        })
    tools.append(_tool(
        "ae_transform",
        "Set static transform properties" + (" (2D)." if is_lite else " (2D & basic 3D)."),
        tr_props,
        ["layer"],
    ))

    # 6. ae_animate
    anim_actions = ["set_keyframes", "get_keyframes", "set_expression"] + ([] if is_lite else ["retime", "motion_preset", "bezier", "ease_and_wizz", "bake_expressions"])
    anim_props: Dict[str, Any] = {
        "action": {"type": "string", "enum": anim_actions},
        "compName": {"type": "string"},
        "layer": {"description": "Layer name or 1-based index."},
        "propertyPath": {"type": "string", "description": "e.g. 'Position','Scale','Rotation','Opacity','Effects.Glow.Glow Intensity'."},
        "keyframes": {"type": "array", "description": "set_keyframes: [{time,value,easing?,influence?,speed?}]."},
        "clearExisting": {"type": "boolean"},
        "expression": {"type": "string", "description": "set_expression: expression code ('' clears)."},
    }
    if not is_lite:
        anim_props.update({
            "offsetSeconds": {"type": "number"},
            "timeScale": {"type": "number"},
            "anchor": {"type": "string", "enum": ["first", "center", "last"]},
            "reverse": {"type": "boolean"},
            "keyIndices": {"type": "array", "items": {"type": "integer"}},
            "preset": {"type": "string", "description": "pop_in|pop_out|fade_in|fade_out|slide_in_left|slide_in_right|slide_in_up|slide_in_down|zoom_in_blur|spin_in|bounce_drop|float_idle|pulse_idle|glitch_flicker|typewriter|trim_draw_on."},
            "startTime": {"type": "number"},
            "endTime": {"type": "number"},
            "duration": {"type": "number"},
            "intensity": {"type": "number"},
            "curve": {"type": "string", "description": "easeOutExpo|expo|elastic|bounce|back."},
            "bezier": {"type": "array", "items": {"type": "number"}},
            "direction": {"type": "string", "enum": ["in", "out", "inout"]},
            "keys": {"type": "string", "enum": ["all", "start-and-end", "start-only", "end-only"]},
            "curvaceous": {"type": "boolean"},
            "sampleStep": {"type": "integer", "description": "bake_expressions: frame step."},
            "clearExpression": {"type": "boolean"},
        })
    tools.append(_tool(
        "ae_animate",
        "Animate: set_keyframes, get_keyframes, set_expression" + ("" if is_lite else ", retime, motion_preset, bezier, ease_and_wizz, bake_expressions") + ".",
        anim_props,
        ["action"],
    ))

    # 7. ae_effect
    fx_actions = ["apply", "list", "set", "toggle", "remove", "reorder", "copy_to"] + ([] if is_lite else ["preset"])
    fx_props: Dict[str, Any] = {
        "action": {"type": "string", "enum": fx_actions},
        "compName": {"type": "string"},
        "layer": {"description": "Target layer name or 1-based index."},
        "effectName": {"type": "string", "description": "apply: effect name/matchName."},
        "effect": {"description": "set/toggle/remove/reorder/copy_to: effect name or 1-based index."},
        "customName": {"type": "string"},
        "params": {"type": "object", "description": "Effect parameter key/value map."},
        "enabled": {"type": "boolean"},
        "newIndex": {"type": "integer", "description": "reorder: 1-based index."},
        "targetLayer": {"description": "copy_to: destination layer."},
    }
    if not is_lite:
        fx_props["presetNameOrPath"] = {"type": "string", "description": "preset: .ffx name or path."}
    tools.append(_tool(
        "ae_effect",
        "Apply or manage effects (apply, list, set, toggle, remove, reorder, copy_to" + ("" if is_lite else ", .ffx preset") + ").",
        fx_props,
        ["action", "layer"],
    ))

    # 8. ae_mask (auto-expands ONLY when optional addons/anime-mask add-on is installed)
    has_anime_addon = (not is_lite) and is_anime_mask_addon_available()
    mask_props: Dict[str, Any] = {
        "compName": {"type": "string"},
        "layer": {"description": "Target layer."},
        "maskName": {"type": "string"},
        "shapeType": {"type": "string", "enum": ["rectangle", "ellipse", "custom"] + ([] if is_lite else ["svg", "image"])},
        "rect": {"type": "array", "items": {"type": "number"}, "description": "[x,y,w,h]."},
        "vertices": {"type": "array"},
        "maskMode": {"type": "string", "enum": ["NONE", "ADD", "SUBTRACT", "INTERSECT", "LIGHTEN", "DARKEN", "DIFFERENCE"]},
        "inverted": {"type": "boolean"},
        "feather": {"description": "px or [fx,fy]."},
        "opacity": {"type": "number"},
        "expansion": {"type": "number"},
    }
    if not is_lite:
        mask_props.update({
            "inTangents": {"type": "array"},
            "outTangents": {"type": "array"},
            "svgPath": {"type": "string"},
            "svgFilePath": {"type": "string"},
            "imagePath": {"type": "string"},
            "simplifyTolerance": {"type": "number"},
            "smoothness": {"type": "number"},
        })
    if has_anime_addon:
        mask_props.update({
            "action": {"type": "string", "enum": ["set", "list", "delete", "clear", "keyframe", "track_subject", "propagate"]},
            "keyframes": {"type": "array"},
            "fgPoints": {"type": "array", "description": "[[x,y],...] keep"},
            "bgPoints": {"type": "array", "description": "[[x,y],...] erase"},
            "seedTime": {"type": "number"},
            "startTime": {"type": "number"},
            "endTime": {"type": "number"},
            "propagate": {"type": "string", "enum": ["forward", "backward", "both"]},
            "outputMode": {"type": "string", "enum": ["ae_mask", "luma_matte", "both"]},
            "keyframeMode": {"type": "string", "enum": ["hold", "smooth_aligned"]},
            "resampleVertices": {"type": "integer"},
            "temporalSmooth": {"type": "number"},
            "engine": {"type": "string", "enum": ["auto", "onnx", "grabcut_flow"]},
            "style": {"type": "string", "enum": ["auto", "anime", "general"]},
            "quality": {"type": "string", "enum": ["high", "fast"]},
            "modelPath": {"type": "string"},
            "afterCutBehavior": {"type": "string", "enum": ["unmask", "collapse"]},
            "maxFrames": {"type": "integer"},
            "previewOnly": {"type": "boolean"},
        })
    mask_desc = "Masks: rect/ellipse/custom"
    if not is_lite:
        mask_desc += ", SVG/image trace"
    if has_anime_addon:
        mask_desc += ", list/delete/clear/keyframe, track_subject/propagate every frame"
    tools.append(_tool("ae_mask", mask_desc + ".", mask_props, ["layer"]))

    # 9. ae_preview_render
    pr_actions = ["capture_frame", "render"] + ([] if is_lite else ["storyboard", "render_queue"])
    pr_props: Dict[str, Any] = {
        "action": {"type": "string", "enum": pr_actions},
        "compName": {"type": "string"},
        "time": {"type": "number", "description": "capture_frame: seconds."},
        "outputPath": {"type": "string"},
        "returnInlineImage": {"type": "boolean"},
        "useAerender": {"type": "boolean", "description": "render: headless aerender.exe."},
        "outputModule": {"type": "string"},
        "renderSettings": {"type": "string"},
    }
    if not is_lite:
        pr_props.update({
            "numFrames": {"type": "integer", "description": "storyboard: frame count (default 6)."},
            "columns": {"type": "integer", "description": "storyboard: grid columns."},
            "startTime": {"type": "number"},
            "endTime": {"type": "number"},
            "subAction": {"type": "string", "description": "render_queue: list|list_templates|add|clear|start."},
        })
    tools.append(_tool(
        "ae_preview_render",
        "Preview & render: capture_frame, render" + ("" if is_lite else ", storyboard contact sheet, render_queue") + ".",
        pr_props,
        ["action"],
    ))

    # 10. ae_execute_jsx (all profiles — raw ES3 ExtendScript OR multi-step fused batch runner)
    tools.append(_tool(
        "ae_execute_jsx",
        "Run ES3 ExtendScript ('code', auto undo-wrapped) or fused 'steps' batch [{tool,args}].",
        {
            "code": {"type": "string", "description": "ES3 body (no begin/endUndoGroup)."},
            "steps": {"type": "array", "description": "Batch [{tool,args}]."},
            "stopOnError": {"type": "boolean"},
            "pauseViewer": {"type": "boolean"},
            "undoName": {"type": "string"},
        },
    ))

    if is_lite:
        return tools

    # ---------------- NORMAL & FULL TOOLS ----------------

    # 11. ae_text
    tools.append(_tool(
        "ae_text",
        "Advanced text: style (+auto bg box), animator (range selector), decompose (chars/words/lines), or field_effector (magnetic repel/attract null).",
        {
            "action": {"type": "string", "enum": ["style", "animator", "decompose", "field_effector"]},
            "compName": {"type": "string"},
            "layer": {"description": "Target text layer."},
            "text": {"type": "string"},
            "font": {"type": "string"},
            "fontSize": {"type": "number"},
            "fillColor": {},
            "strokeColor": {},
            "strokeWidth": {"type": "number"},
            "tracking": {"type": "number"},
            "leading": {"type": "number"},
            "allCaps": {"type": "boolean"},
            "justification": {"type": "string", "enum": ["LEFT", "CENTER", "RIGHT"]},
            "addAutoBackgroundBox": {"type": "boolean", "description": "style: responsive sourceRectAtTime box."},
            "boxColor": {},
            "boxPadding": {"type": "array", "items": {"type": "number"}},
            "boxRoundness": {"type": "number"},
            "animatorName": {"type": "string"},
            "basedOn": {"type": "string", "enum": ["characters", "characters_no_spaces", "words", "lines"]},
            "positionOffset": {"type": "array", "items": {"type": "number"}},
            "scale": {},
            "rotation": {"type": "number"},
            "opacity": {"type": "number"},
            "blur": {"type": "number"},
            "startTime": {"type": "number"},
            "duration": {"type": "number"},
            "splitInto": {"type": "string", "enum": ["characters", "words", "lines"], "description": "decompose."},
            "effectorNullName": {"type": "string", "description": "field_effector."},
            "falloffRadius": {"type": "number", "description": "field_effector."},
            "pushStrength": {"type": "number", "description": "field_effector."},
            "scaleBoost": {"type": "number", "description": "field_effector."},
            "maxRotation": {"type": "number", "description": "field_effector."},
            "attract": {"type": "boolean", "description": "field_effector: true=attract, false=repel."},
            "decomposePerCharacter": {"type": "boolean", "description": "field_effector: exact kerning per-char layers."},
            "shySubLayers": {"type": "boolean"},
        },
        ["action", "layer"],
    ))

    # 12. ae_shape
    tools.append(_tool(
        "ae_shape",
        "Shape modifiers (gradients, Merge/Offset Paths, Round Corners) & SVG/image Bezier tracer (shape or ordered ADD/SUBTRACT masks).",
        {
            "action": {"type": "string", "enum": ["modifiers", "trace_to_paths"]},
            "compName": {"type": "string"},
            "layer": {"description": "Target layer (required for modifiers or outputType='mask')."},
            "groupName": {"type": "string"},
            "mergePaths": {"type": "string", "enum": ["merge", "add", "subtract", "intersect", "exclude"]},
            "offsetPaths": {"type": "object", "description": "{amount,lineJoin?,miterLimit?,copies?,copyOffset?}."},
            "roundCorners": {"type": "number"},
            "gradientFill": {"type": "object", "description": "{type?,colors?,startPoint?,endPoint?,opacity?,useNativeVectorGradient?}."},
            "gradientStroke": {"type": "object", "description": "{type?,width?,startPoint?,endPoint?,opacity?}."},
            "outputType": {"type": "string", "enum": ["shape", "mask"], "description": "trace_to_paths."},
            "name": {"type": "string"},
            "svgPath": {"type": "string"},
            "svgFilePath": {"type": "string"},
            "imagePath": {"type": "string"},
            "traceMode": {"type": "string", "enum": ["auto", "alpha", "luminance", "dark"]},
            "threshold": {"type": "integer"},
            "invert": {"type": "boolean"},
            "simplifyTolerance": {"type": "number"},
            "smoothness": {"type": "number"},
            "targetRect": {"type": "array", "items": {"type": "number"}},
            "targetSize": {"type": "array", "items": {"type": "number"}},
            "fillColor": {},
            "strokeColor": {},
            "strokeWidth": {"type": "number"},
            "addTrimPaths": {"type": "boolean"},
            "feather": {"type": "number"},
            "clearExistingMasks": {"type": "boolean"},
        },
        ["action"],
    ))

    # 13. ae_scripts
    tools.append(_tool(
        "ae_scripts",
        "List installed scripts/plugins/effects or run an installed ScriptUI panel (.jsx/.jsxbin).",
        {
            "action": {"type": "string", "enum": ["list_installed", "run"]},
            "query_live_effects": {"type": "boolean", "description": "list_installed: query live app.effects."},
            "effectSearch": {"type": "string"},
            "scriptName": {"type": "string", "description": "run: script name or path (.jsx/.jsxbin)."},
            "mode": {"type": "string", "enum": ["auto", "menu_command", "eval_file"]},
            "compName": {"type": "string"},
            "selectLayers": {"type": "array"},
        },
        ["action"],
    ))

    # 14. ae_audio
    tools.append(_tool(
        "ae_audio",
        "Control layer audio: set dB level, fade-in/fade-out, mute/unmute, or Convert Audio to Keyframes.",
        {
            "compName": {"type": "string"},
            "layer": {"description": "Target audio/video layer."},
            "levelDb": {"type": "number"},
            "fadeInDuration": {"type": "number"},
            "fadeOutDuration": {"type": "number"},
            "audioEnabled": {"type": "boolean"},
            "convertToKeyframes": {"type": "boolean"},
        },
        ["layer"],
    ))

    # 15. ae_rigs
    orbit_desc = "orbit: 2D Ferris-Wheel orbit (keep upright)." if not is_full else "orbit: 2D Ferris-Wheel or 3D tilted Billboard orbit."
    rig_props: Dict[str, Any] = {
        "action": {"type": "string", "enum": ["master_controller", "pie_chart", "proximity_effector", "orbit"]},
        "compName": {"type": "string"},
        "controllerName": {"type": "string"},
        "controls": {"type": "array", "description": "master_controller: [{name,type,value?}]."},
        "links": {"type": "array", "description": "master_controller: [{layer,propertyPath,controlName,expressionTemplate?}]."},
        "autoLinkColors": {"type": "array", "description": "master_controller: [{controlName,matchColor,tolerance?}]."},
        "autoLinkEffectParam": {"type": "object", "description": "master_controller: {effectName,paramName,controlName}."},
        "chartName": {"type": "string", "description": "pie_chart."},
        "slices": {"type": "array", "description": "pie_chart: [{label,value,color?}]."},
        "radius": {"type": "number", "description": "pie_chart."},
        "donutThicknessPercent": {"type": "number", "description": "pie_chart (100=pie, 35=donut)."},
        "sliceGap": {"type": "number"},
        "labelMode": {"type": "string", "enum": ["none", "radial", "legend"]},
        "animateDrawOn": {"type": "boolean"},
        "layers": {"type": "array", "description": "proximity_effector/orbit: target layers."},
        "centerNullName": {"type": "string"},
        "controllerNullName": {"type": "string"},
        "maxDistance": {"type": "number"},
        "minScale": {"type": "number"},
        "maxScale": {"type": "number"},
        "minOpacity": {"type": "number"},
        "maxOpacity": {"type": "number"},
        "layoutAxis": {"type": "string", "enum": ["none", "vertical", "horizontal"]},
        "spacingPx": {"type": "number"},
        "zPopDistance": {"type": "number"},
        "maxBlur": {"type": "number"},
        "smoothEase": {"type": "boolean"},
        "mode": {"type": "string", "enum": ["2d"] + (["3d"] if is_full else []), "description": orbit_desc},
        "centerLayer": {"description": "orbit: layer to orbit around."},
        "orbitNullName": {"type": "string"},
        "radiusX": {"type": "number"},
        "radiusY": {"type": "number"},
        "orbitSpeedDegPerSec": {"type": "number"},
        "keepUpright": {"type": "boolean"},
    }
    if is_full:
        rig_props.update({
            "orbitTiltX": {"type": "number", "description": "orbit(3d): ring tilt deg."},
            "depthOpacityMin": {"type": "number", "description": "orbit(3d): rear opacity %."},
            "ensureCamera": {"type": "boolean"},
        })
    tools.append(_tool(
        "ae_rigs",
        "Procedural rigs: master_controller, pie_chart (slider donut/pie), proximity_effector (scroll focus), or " + orbit_desc,
        rig_props,
        ["action"],
    ))

    # 16. ae_camera_rig (basic 3D — included in both Normal and Full!)
    tools.append(_tool(
        "ae_camera_rig",
        "Basic 3D Camera + 3D Orbit Null rig with focal length, Depth of Field, and optional smooth dolly/orbit animation.",
        {
            "compName": {"type": "string"},
            "cameraName": {"type": "string"},
            "nullName": {"type": "string"},
            "focalLengthMm": {"type": "number"},
            "dofEnabled": {"type": "boolean"},
            "aperture": {"type": "number"},
            "dollyZ": {"type": "number"},
            "orbitYDeg": {"type": "number"},
            "orbitXDeg": {"type": "number"},
            "startTime": {"type": "number"},
            "duration": {"type": "number"},
        },
    ))

    if not is_full:
        return tools

    # ---------------- FULL-ONLY TOOLS (Complex 3D + On-Demand Pixel Art) ----------------

    # 17. ae_3d_scene (merges parallax_scene + spatial_layout + shape_builder)
    tools.append(_tool(
        "ae_3d_scene",
        "Complex Classic-3D builders (NO C4D renderer): parallax_scene (ALWAYS ask user first whether cameraMode='self' or 'ai'), spatial_layout (ring/helix/tunnel/sphere from multiple layers or 1 sourceLayer duplicated N times), or shape_builder (clean Classic-3D cube/box/pyramid/triangular_prism/cylinder/room/corridor, no unsolicited glow).",
        {
            "action": {"type": "string", "enum": ["parallax_scene", "spatial_layout", "shape_builder"]},
            "compName": {"type": "string"},
            "cameraMode": {"type": "string", "enum": ["self", "ai"], "description": "parallax_scene (REQUIRED): 'self'=user keyframes camera; 'ai'=AI animates move."},
            "layers": {"type": "array", "description": "parallax_scene/spatial_layout: target layers (or [{layer,z}])."},
            "zSpacing": {"type": "number", "description": "parallax_scene."},
            "zStart": {"type": "number"},
            "focalLengthMm": {"type": "number"},
            "depthOfField": {"type": "boolean"},
            "aiCameraMove": {"type": "string", "enum": ["dolly_in", "dolly_out", "pan_right", "pan_left", "orbit", "drift"]},
            "moveDuration": {"type": "number"},
            "moveIntensity": {"type": "number"},
            "layout": {"type": "string", "enum": ["ring", "helix", "tunnel", "sphere"], "description": "spatial_layout."},
            "sourceLayer": {"description": "spatial_layout: single layer to duplicate `count` times."},
            "count": {"type": "integer", "description": "spatial_layout: duplicate count (2..60)."},
            "radius": {"type": "number"},
            "height": {"type": "number"},
            "turns": {"type": "number"},
            "zDepth": {"type": "number"},
            "facing": {"type": "string", "enum": ["outward", "inward", "camera", "forward"]},
            "controllerName": {"type": "string"},
            "shape": {"type": "string", "enum": ["cube", "box", "pyramid", "triangular_prism", "cylinder", "room", "corridor"], "description": "shape_builder."},
            "name": {"type": "string"},
            "size": {"description": "shape_builder: number or [w,h,d]."},
            "sides": {"type": "integer", "description": "shape_builder(cylinder): 6..24."},
            "color": {"description": "shape_builder: base #hex or [r,g,b]."},
            "faceColors": {"type": "array"},
            "strokeColor": {},
            "strokeWidth": {"type": "number"},
            "autoShade": {"type": "boolean"},
            "viewRotation": {"type": "array", "items": {"type": "number"}},
            "precompose": {"type": "boolean"},
            "shySubLayers": {"type": "boolean"},
        },
        ["action"],
    ))

    # 18. ae_timeline_pixel_art (strictly on-demand, isolated comp)
    tools.append(_tool(
        "ae_timeline_pixel_art",
        "ON-DEMAND ONLY ('Bad Apple!!'): call ONLY when explicitly requested. ALWAYS creates a brand-new isolated comp without disturbing existing comps.",
        {
            "compName": {"type": "string"},
            "mode": {"type": "string", "enum": ["timeline_bars", "comp_grid"]},
            "imagePath": {"type": "string"},
            "preset": {"type": "string", "enum": ["bad_apple", "heart", "star", "smile", "wave"]},
            "cols": {"type": "integer"},
            "rows": {"type": "integer"},
            "fps": {"type": "number"},
            "durationSeconds": {"type": "number"},
            "threshold": {"type": "integer"},
            "invert": {"type": "boolean"},
            "maxFrames": {"type": "integer"},
            "maxBars": {"type": "integer"},
            "onColor": {},
            "offColor": {},
        },
    ))

    return tools


# ---------------------------------------------------------------------------
# Merged Tool -> Internal Handler Router (Zero Duplicated ExtendScript!)
# ---------------------------------------------------------------------------

def resolve_merged_tool_call(
    name: str,
    args: Dict[str, Any],
    profile: str,
) -> Tuple[Optional[str], Dict[str, Any], Optional[Dict[str, Any]]]:
    """
    Translate a merged tool call into (legacy_tool_name, forwarded_args, early_error_dict).
    Returns (None, args, None) if `name` is not a merged tool (e.g., direct legacy call).
    """
    p = normalize_profile(profile)
    a = dict(args or {})

    if name == "ae_project":
        act = str(a.pop("action", "")).lower()
        mapping = {
            "status": "ae_status",
            "launch": "ae_launch",
            "info": "ae_get_project_info",
            "create": "ae_create_project",
            "open": "ae_open_project",
            "save": "ae_save_project",
            "import_footage": "ae_import_footage",
            "version_up": "ae_version_up_project",
            "organize": "ae_organize_project",
            "undo_cache": "ae_undo_redo_and_cache",
        }
        target = mapping.get(act)
        if not target:
            return None, a, {"ok": False, "error": f"Unknown ae_project action '{act}'."}
        if p == "lightweight" and act in ("version_up", "organize", "undo_cache"):
            return None, a, {"ok": False, "error": f"ae_project action '{act}' requires 'normal' or 'full' profile."}
        if "path" in a:
            pval = a.pop("path")
            if act in ("open", "save", "import_footage"):
                a["filePath"] = pval
            elif act == "version_up":
                a["basePath"] = pval
        if act == "organize":
            a["action"] = a.pop("subAction", "auto_sort")
        elif act == "undo_cache":
            a["action"] = a.pop("subAction", "purge_all")
        return target, a, None

    if name == "ae_comp":
        act = str(a.pop("action", "")).lower()
        mapping = {
            "list": "ae_list_comps",
            "create": "ae_create_comp",
            "details": "ae_get_comp_details",
            "modify": "ae_modify_comp",
            "time_playback": "ae_set_time_and_playback",
            "markers": "ae_manage_markers",
            "audit": "ae_audit_comp_layout",
            "optimize_render": "ae_optimize_comp_render",
        }
        target = mapping.get(act)
        if not target:
            return None, a, {"ok": False, "error": f"Unknown ae_comp action '{act}'."}
        if p == "lightweight" and act in ("time_playback", "markers", "audit", "optimize_render"):
            return None, a, {"ok": False, "error": f"ae_comp action '{act}' requires 'normal' or 'full' profile."}
        if act == "modify" and "name" in a and "newName" not in a:
            a["newName"] = a.pop("name")
        if act == "markers" and "subAction" in a:
            a["action"] = a.pop("subAction")
        return target, a, None

    if name == "ae_add_layer":
        lt = str(a.get("layerType", "")).lower()
        if p == "lightweight" and lt in ("camera", "light", "custom_path", "item"):
            return None, a, {"ok": False, "error": f"layerType '{lt}' requires 'normal' or 'full' profile."}
        if lt == "solid":
            a.pop("layerType", None)
            return "ae_add_solid_layer", a, None
        if lt == "text":
            a.pop("layerType", None)
            return "ae_add_text_layer", a, None
        if lt == "shape":
            a.pop("layerType", None)
            return "ae_add_shape_layer", a, None
        if lt in ("null", "camera", "light"):
            if p == "lightweight":
                a.pop("threeD", None)
            if lt == "light" and "color" in a and "lightColor" not in a:
                a["lightColor"] = a.pop("color")
            return "ae_add_null_camera_light", a, None
        if lt == "custom_path":
            a.pop("layerType", None)
            return "ae_add_custom_shape_path", a, None
        if lt == "item":
            a.pop("layerType", None)
            return "ae_add_item_to_comp", a, None
        return None, a, {"ok": False, "error": f"Unknown ae_add_layer layerType '{lt}'."}

    if name == "ae_layer":
        act = str(a.pop("action", ""))
        act_l = act.lower()
        if act_l in ("modify", "delete", "duplicate", "movetobeginning", "movetoend"):
            canon = {
                "modify": "none",
                "delete": "delete",
                "duplicate": "duplicate",
                "movetobeginning": "moveToBeginning",
                "movetoend": "moveToEnd",
            }[act_l]
            a["action"] = canon
            if p == "lightweight":
                a.pop("threeDLayer", None)
            return "ae_modify_layer", a, None
        if act_l == "precompose":
            if "layers" in a and "layerIndices" not in a:
                a["layerIndices"] = a.pop("layers")
            return "ae_precompose_layers", a, None
        if act_l == "center_anchor":
            return "ae_center_anchor_point", a, None
        if act_l == "properties":
            return "ae_get_layer_properties", a, None
        if p == "lightweight":
            return None, a, {"ok": False, "error": f"ae_layer action '{act}' requires 'normal' or 'full' profile."}
        if act_l == "batch":
            return "ae_batch_set_layer_properties", a, None
        if act_l == "align":
            return "ae_align_and_distribute", a, None
        if act_l == "sequence":
            return "ae_sequence_layers", a, None
        if act_l == "name_my_mess":
            return "ae_name_my_mess", a, None
        return None, a, {"ok": False, "error": f"Unknown ae_layer action '{act}'."}

    if name == "ae_transform":
        if p == "lightweight":
            for k in ("rotationX", "rotationY", "orientation"):
                a.pop(k, None)
        return "ae_set_transform", a, None

    if name == "ae_animate":
        act = str(a.pop("action", "")).lower()
        mapping = {
            "set_keyframes": "ae_set_keyframes",
            "get_keyframes": "ae_get_keyframes",
            "set_expression": "ae_set_expression",
            "retime": "ae_retime_keyframes",
            "motion_preset": "ae_apply_motion_preset",
            "bezier": "ae_apply_bezier_curve",
            "ease_and_wizz": "ae_apply_ease_and_wizz",
            "bake_expressions": "ae_bake_expressions",
        }
        target = mapping.get(act)
        if not target:
            return None, a, {"ok": False, "error": f"Unknown ae_animate action '{act}'."}
        if p == "lightweight" and act in ("retime", "motion_preset", "bezier", "ease_and_wizz", "bake_expressions"):
            return None, a, {"ok": False, "error": f"ae_animate action '{act}' requires 'normal' or 'full' profile."}
        return target, a, None

    if name == "ae_effect":
        act = str(a.pop("action", "")).lower()
        if act == "apply":
            return "ae_apply_effect", a, None
        if act == "preset":
            if p == "lightweight":
                return None, a, {"ok": False, "error": "ae_effect action 'preset' requires 'normal' or 'full' profile."}
            return "ae_apply_preset", a, None
        if act in ("list", "set", "toggle", "remove", "reorder", "copy_to"):
            a["action"] = act
            return "ae_manage_effects", a, None
        return None, a, {"ok": False, "error": f"Unknown ae_effect action '{act}'."}

    if name == "ae_mask":
        m_act = str(a.get("action") or "set").lower()
        if p == "lightweight":
            if m_act != "set" or any(a.get(k) for k in ("svgPath", "svgFilePath", "imagePath", "fgPoints", "bgPoints")):
                return None, a, {"ok": False, "error": "Advanced masking, tracing, and subject tracking require 'normal' or 'full' profile."}
        elif m_act != "set" and not is_anime_mask_addon_available():
            return None, a, {
                "ok": False,
                "error": (
                    f"Mask action '{m_act}' requires the optional Anime Mask Tracking Add-on. "
                    "Install it via `python addons/anime-mask/install_addon.py` (or download from Releases into addons/anime-mask/)."
                ),
            }
        return "ae_set_layer_mask", a, None

    if name == "ae_preview_render":
        act = str(a.pop("action", "")).lower()
        if act == "capture_frame":
            return "ae_capture_frame", a, None
        if act == "render":
            return "ae_render_comp", a, None
        if p == "lightweight":
            return None, a, {"ok": False, "error": f"ae_preview_render action '{act}' requires 'normal' or 'full' profile."}
        if act == "storyboard":
            return "ae_capture_storyboard", a, None
        if act == "render_queue":
            a["action"] = a.pop("subAction", "list")
            return "ae_render_queue_manage", a, None
        return None, a, {"ok": False, "error": f"Unknown ae_preview_render action '{act}'."}

    if name == "ae_execute_jsx":
        if "script" in a and "code" not in a:
            a["code"] = a.pop("script")
        return "ae_execute_jsx", a, None

    if name == "ae_text":
        if p == "lightweight":
            return None, a, {"ok": False, "error": "ae_text requires 'normal' or 'full' profile."}
        act = str(a.pop("action", "")).lower()
        mapping = {
            "style": "ae_set_text_style",
            "animator": "ae_add_text_animator",
            "decompose": "ae_decompose_text",
            "field_effector": "ae_text_field_effector",
        }
        target = mapping.get(act)
        if not target:
            return None, a, {"ok": False, "error": f"Unknown ae_text action '{act}'."}
        if act == "decompose" and "mode" in a and "splitInto" not in a:
            a["splitInto"] = a.pop("mode")
        return target, a, None

    if name == "ae_shape":
        if p == "lightweight":
            return None, a, {"ok": False, "error": "ae_shape requires 'normal' or 'full' profile."}
        act = str(a.pop("action", "")).lower()
        if act == "modifiers":
            return "ae_add_shape_modifiers", a, None
        if act == "trace_to_paths":
            return "ae_trace_to_paths", a, None
        return None, a, {"ok": False, "error": f"Unknown ae_shape action '{act}'."}

    if name == "ae_scripts":
        if p == "lightweight":
            return None, a, {"ok": False, "error": "ae_scripts requires 'normal' or 'full' profile."}
        act = str(a.pop("action", "")).lower()
        if act == "list_installed":
            return "ae_list_installed_scripts_and_plugins", a, None
        if act == "run":
            return "ae_run_installed_script", a, None
        return None, a, {"ok": False, "error": f"Unknown ae_scripts action '{act}'."}

    if name == "ae_audio":
        if p == "lightweight":
            return None, a, {"ok": False, "error": "ae_audio requires 'normal' or 'full' profile."}
        return "ae_manage_audio", a, None

    if name == "ae_rigs":
        if p == "lightweight":
            return None, a, {"ok": False, "error": "ae_rigs requires 'normal' or 'full' profile."}
        act = str(a.pop("action", "")).lower()
        if act == "master_controller":
            return "ae_create_master_controller", a, None
        if act == "pie_chart":
            return "ae_create_pie_chart", a, None
        if act == "proximity_effector":
            return "ae_setup_proximity_effector", a, None
        if act == "orbit":
            if p == "normal":
                if str(a.get("mode", "2d")).lower() == "3d":
                    return None, a, {"ok": False, "error": "3D billboard orbit requires the 'full' profile; use mode='2d' in 'normal'."}
                a["mode"] = "2d"
            return "ae_setup_orbit_rig", a, None
        return None, a, {"ok": False, "error": f"Unknown ae_rigs action '{act}'."}

    if name == "ae_camera_rig":
        if p == "lightweight":
            return None, a, {"ok": False, "error": "ae_camera_rig requires 'normal' or 'full' profile."}
        return "ae_setup_camera_rig", a, None

    if name == "ae_3d_scene":
        if p != "full":
            return None, a, {"ok": False, "error": "Complex 3D scene builders (ae_3d_scene) require the 'full' profile."}
        act = str(a.pop("action", "")).lower()
        mapping = {
            "parallax_scene": "ae_3d_parallax_scene",
            "spatial_layout": "ae_3d_spatial_layout",
            "shape_builder": "ae_3d_shape_builder",
        }
        target = mapping.get(act)
        if not target:
            return None, a, {"ok": False, "error": f"Unknown ae_3d_scene action '{act}'."}
        return target, a, None

    if name == "ae_timeline_pixel_art":
        if p != "full":
            return None, a, {"ok": False, "error": "ae_timeline_pixel_art requires the 'full' profile."}
        return "ae_timeline_pixel_art", a, None

    return None, args, None
