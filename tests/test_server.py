#!/usr/bin/env python3
"""Automated security, schema, protocol, and JSX generation tests for after-effects-mcp."""

import json
import re
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_DIR))

import ae_extensions  # noqa: E402
import ae_profiles  # noqa: E402
import ae_roadmap_3d  # noqa: E402
import ae_roadmap_fx  # noqa: E402
import ae_roadmap_paths  # noqa: E402
import ae_roadmap_tools  # noqa: E402
import server  # noqa: E402


class TestAfterEffectsMCP(unittest.TestCase):
    def setUp(self):
        server.set_active_profile("full")

    def tearDown(self):
        server.set_active_profile("full")

    def test_tool_registry_integrity(self):
        names = [t["name"] for t in server.TOOLS]
        self.assertEqual(len(names), len(set(names)), "Duplicate tool names found")
        self.assertEqual(len(names), 66)
        for tool in server.TOOLS:
            self.assertIn("description", tool)
            self.assertIn("inputSchema", tool)
            self.assertEqual(tool["inputSchema"].get("type"), "object")
        for prof in ae_profiles.VALID_PROFILES:
            ptools = ae_profiles.get_profile_tools(prof)
            pnames = [t["name"] for t in ptools]
            self.assertEqual(len(pnames), len(set(pnames)), f"Duplicate tool names in profile {prof}")
            for t in ptools:
                props = t["inputSchema"].get("properties", {})
                for req in t["inputSchema"].get("required", []):
                    self.assertIn(req, props, f"{prof}.{t['name']} requires missing prop {req}")

    def test_mcp_protocol_endpoints(self):
        init = server.handle_jsonrpc_request({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05"},
        })
        self.assertEqual(init["result"]["serverInfo"]["version"], "2.2.0")
        self.assertIn("resources", init["result"]["capabilities"])
        self.assertIn("prompts", init["result"]["capabilities"])

        tlist = server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(len(tlist["result"]["tools"]), 18)

        rlist = server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 3, "method": "resources/list"})
        self.assertEqual(len(rlist["result"]["resources"]), 3)

        rread = server.handle_jsonrpc_request({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "resources/read",
            "params": {"uri": "ae://installed/inventory"},
        })
        self.assertIn("contents", rread["result"])

        plist = server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 5, "method": "prompts/list"})
        self.assertEqual(len(plist["result"]["prompts"]), 5)

        pget = server.handle_jsonrpc_request({
            "jsonrpc": "2.0",
            "id": 6,
            "method": "prompts/get",
            "params": {"name": "create_kinetic_title", "arguments": {"title": "TEST"}},
        })
        self.assertIn("messages", pget["result"])

    def test_security_cep_bridge_hardening(self):
        html = (REPO_DIR / "cep-bridge" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("Access-Control-Allow-Origin", html, "Wildcard/CORS header must not be present")
        self.assertIn("timingSafeEqual", html, "Bridge must use constant-time token comparison")
        self.assertIn("x-ae-mcp-token", html, "Bridge must enforce X-AE-MCP-Token authentication")
        self.assertIn("req.headers.origin", html, "Bridge must reject cross-origin browser requests")
        self.assertIn("sec-fetch-site", html, "Bridge must reject browser cross-site Sec-Fetch-Site requests")
        self.assertIn("isValidHost", html, "Bridge must validate Host header against DNS rebinding")
        self.assertIn("MAX_BODY_BYTES", html, "Bridge must enforce request body size cap")
        self.assertIn("MAX_LOG_FILE_BYTES", html, "Bridge must cap rolling log file size")
        self.assertIn("enqueueExtendScript", html, "Bridge must serialize evalScript calls via FIFO queue")
        self.assertIn("/telemetry", html, "Bridge must expose live daemon telemetry for visible panel sync")
        self.assertIn("/control", html, "Bridge must expose pause/resume/undo/purge controls")
        self.assertNotIn("return JSON.stringify({ ver: app.version", html, "ExtendScript probe must be pure ES3 (no JSON.stringify)")
        self.assertTrue(hasattr(server, "AFTERFX_COM"), "Server must define AfterFX.com non-minimizing CLI fallback")
        self.assertTrue(server._is_loopback_bridge_url("http://127.0.0.1:8765"))
        self.assertTrue(server._is_loopback_bridge_url("http://localhost:8765"))
        self.assertFalse(server._is_loopback_bridge_url("http://evil.example.com:8765"))

    def test_security_script_and_preset_extension_validation(self):
        res_bad_script = server.handle_tool_call("ae_run_installed_script", {"scriptName": r"C:\Windows\System32\calc.exe"})
        self.assertFalse(res_bad_script["ok"])
        self.assertIn(".jsx", res_bad_script["error"])

        res_bad_preset = server.handle_tool_call("ae_apply_preset", {"layer": 1, "presetNameOrPath": r"C:\Windows\System32\calc.exe"})
        self.assertFalse(res_bad_preset["ok"])
        self.assertIn(".ffx", res_bad_preset["error"])

        res_traversal = server.handle_tool_call(
            "ae_apply_ease_and_wizz",
            {"layer": 1, "propertyPath": "Position", "curve": "../../secret"},
        )
        self.assertFalse(res_traversal["ok"])
        self.assertIn("Invalid", res_traversal["error"])

    def test_no_personal_paths_or_secrets(self):
        files_to_scan = [
            REPO_DIR / "server.py",
            REPO_DIR / "server_lightweight.py",
            REPO_DIR / "server_normal.py",
            REPO_DIR / "server_full.py",
            REPO_DIR / "ae_profiles.py",
            REPO_DIR / "ae_extensions.py",
            REPO_DIR / "ae_roadmap_tools.py",
            REPO_DIR / "ae_roadmap_3d.py",
            REPO_DIR / "ae_roadmap_fx.py",
            REPO_DIR / "ae_roadmap_paths.py",
            REPO_DIR / "addons" / "anime-mask" / "ae_roto_mask.py",
            REPO_DIR / "addons" / "anime-mask" / "install_addon.py",
            REPO_DIR / "addons" / "anime-mask" / "README.md",
            REPO_DIR / "install.py",
            REPO_DIR / "README.md",
            REPO_DIR / "INSTALL.md",
            REPO_DIR / "ROADMAP.md",
            REPO_DIR / "cep-bridge" / "index.html",
            REPO_DIR / "cep-bridge" / "CSXS" / "manifest.xml",
        ]
        pii_pattern = re.compile(r"C:[\\/]+Users[\\/]+[A-Za-z0-9._-]+|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}")
        for fp in files_to_scan:
            if not fp.exists():
                continue
            content = fp.read_text(encoding="utf-8")
            match = pii_pattern.search(content)
            self.assertIsNone(match, f"Potential personal path or secret in {fp.name}: {match.group(0) if match else ''}")

    def test_wrapped_jsx_escaping(self):
        tmp = Path(tempfile.gettempdir()) / 'weird "quote" path' / "res.json"
        wrapped = server.build_wrapped_jsx("return 42;", undo_name='Undo "Test" \\ Action', result_file=tmp)
        self.assertIn('app.beginUndoGroup("Undo \\"Test\\" \\\\ Action")', wrapped)
        self.assertIn("return 42;", wrapped)

    def test_all_extended_tools_jsx_generation(self):
        captured = {}

        def mock_run(jsx, **kw):
            lbl = kw.get("label", "unknown")
            captured[lbl] = jsx
            if lbl == "ae_capture_storyboard":
                return {"ok": True, "result": {"compName": "Test", "frames": []}}
            return {"ok": True, "result": {}}

        cases = [
            ("ae_center_anchor_point", {"layer": 1, "anchor": "center"}),
            ("ae_align_and_distribute", {"align": "center_comp", "distribute": "grid", "columns": 2}),
            ("ae_set_text_style", {"layer": 1, "text": 'Quote "Test" \\ Line', "addAutoBackgroundBox": True}),
            ("ae_add_text_animator", {"layer": 1, "basedOn": "characters", "scale": 0, "opacity": 0}),
            ("ae_apply_motion_preset", {"layer": 1, "preset": "float_idle"}),
            ("ae_apply_bezier_curve", {"layer": 1, "propertyPath": "Position", "curve": "easeOutExpo"}),
            ("ae_add_custom_shape_path", {"vertices": [[-100, 0], [100, 0]], "addTrimPaths": True}),
            ("ae_manage_markers", {"action": "add_bpm_grid", "bpm": 128}),
            ("ae_set_time_and_playback", {"time": 1.0, "compMotionBlur": True, "layer": 1, "splitAtTime": 2.0}),
            ("ae_manage_audio", {"layer": 1, "levelDb": -6, "fadeInDuration": 0.5}),
            ("ae_setup_camera_rig", {"focalLengthMm": 50, "dofEnabled": True, "dollyZ": 120}),
            ("ae_manage_effects", {"layer": 1, "action": "list"}),
            ("ae_organize_project", {"action": "auto_sort"}),
            ("ae_render_queue_manage", {"action": "list_templates"}),
            ("ae_capture_storyboard", {"numFrames": 4, "columns": 2}),
            ("ae_undo_redo_and_cache", {"action": "purge_all"}),
        ]
        with tempfile.TemporaryDirectory() as td:
            for name, args in cases:
                res = ae_extensions.handle_extra_tool(name, args, mock_run, Path(td))
                self.assertIsNotNone(res)
                self.assertTrue(res.get("ok"), f"Tool {name} failed: {res}")
        self.assertEqual(len(captured), 16)

    def test_roadmap_batch1_tools_jsx_and_validation(self):
        captured = {}

        def mock_run(jsx, **kw):
            captured[kw.get("label", "unknown")] = jsx
            return {"ok": True, "result": {}}

        bad_scale = ae_roadmap_tools.handle_roadmap_tool(
            "ae_retime_keyframes",
            {"layer": 1, "propertyPath": "Position", "timeScale": 0},
            mock_run,
        )
        self.assertFalse(bad_scale["ok"])
        self.assertIn("timeScale", bad_scale["error"])

        bad_base = ae_roadmap_tools.handle_roadmap_tool(
            "ae_version_up_project",
            {"basePath": "   "},
            mock_run,
        )
        self.assertFalse(bad_base["ok"])
        self.assertIn("basePath", bad_base["error"])

        cases = [
            ("ae_version_up_project", {"digits": 3}),
            ("ae_get_keyframes", {"layer": 1, "propertyPath": "Position"}),
            ("ae_retime_keyframes", {"layer": 1, "propertyPath": "Scale", "reverse": True, "timeScale": 0.5, "offsetSeconds": 1.0}),
            ("ae_sequence_layers", {"layers": [1, 2, 3], "overlapSeconds": 0.4, "crossfade": True, "fadeOutOutgoing": True}),
        ]
        for name, args in cases:
            res = ae_roadmap_tools.handle_roadmap_tool(name, args, mock_run)
            self.assertIsNotNone(res)
            self.assertTrue(res.get("ok"), f"Tool {name} failed: {res}")
        self.assertEqual(len(captured), 4)
        self.assertIn("dimensionsSeparated", captured["ae_get_keyframes"])
        self.assertIn("TwoD_SPATIAL", captured["ae_retime_keyframes"])
        self.assertIn("clampInf", captured["ae_retime_keyframes"])
        self.assertIn("effectiveOverlap", captured["ae_sequence_layers"])
        self.assertIn("skippedLocked", captured["ae_sequence_layers"])

    def test_roadmap_batch2_tools_jsx_and_edge_cases(self):
        captured = {}

        def mock_run(jsx, **kw):
            captured[kw.get("label", "unknown")] = jsx
            return {"ok": True, "result": {}}

        cases = [
            ("ae_audit_comp_layout", {"titleSafePercent": 10, "anchorTolerancePx": 15, "checkOverlaps": True}),
            ("ae_name_my_mess", {"renameAll": False, "expressionSafety": "update_references", "dryRun": True}),
            ("ae_setup_proximity_effector", {"layers": [1, 2, 3], "layoutAxis": "vertical", "spacingPx": 260, "zPopDistance": -100, "maxBlur": 12}),
        ]
        for name, args in cases:
            res = ae_roadmap_tools.handle_roadmap_tool(name, args, mock_run)
            self.assertIsNotNone(res)
            self.assertTrue(res.get("ok"), f"Tool {name} failed: {res}")
        self.assertEqual(len(captured), 3)
        # Verify our bugfixes are present in generated JSX
        self.assertIn("t >= lyr.outPoint", captured["ae_audit_comp_layout"])
        self.assertIn("var corners = [", captured["ae_audit_comp_layout"])
        self.assertIn("layerRefRe", captured["ae_name_my_mess"])
        self.assertIn("parent.toWorld(value)", captured["ae_setup_proximity_effector"])
        self.assertIn("length([pA[0], pA[1]], [pB[0], pB[1]])", captured["ae_setup_proximity_effector"])

    def test_roadmap_batch3_tools_jsx_and_validation(self):
        captured = {}

        def mock_run(jsx, **kw):
            captured[kw.get("label", "unknown")] = jsx
            return {"ok": True, "result": {}}

        too_many = ae_roadmap_tools.handle_roadmap_tool(
            "ae_create_pie_chart",
            {"slices": [{"label": f"S{i}", "value": 1} for i in range(25)]},
            mock_run,
        )
        self.assertFalse(too_many["ok"])
        self.assertIn("24", too_many["error"])

        cases = [
            ("ae_create_master_controller", {
                "controllerName": "Theme Ctrl",
                "controls": [{"name": "Accent", "type": "color", "value": "#6366F1"}],
                "autoLinkColors": [{"controlName": "Accent", "matchColor": "#6366F1"}],
                "autoLinkEffectParam": {"effectName": "Glow", "paramName": "Glow Intensity", "controlName": "Master Glow"},
            }),
            ("ae_create_pie_chart", {
                "chartName": "Stats",
                "slices": [{"label": "A", "value": 60, "color": "#6366F1"}, {"label": "B", "value": 40, "color": "#EC4899"}],
                "donutThicknessPercent": 40,
                "sliceGap": 1.5,
                "labelMode": "radial",
            }),
            ("ae_setup_orbit_rig", {
                "mode": "3d",
                "centerLayer": 1,
                "layers": [2, 3, 4],
                "radiusX": 450,
                "radiusY": 350,
                "orbitTiltX": 18,
                "depthOpacityMin": 45,
            }),
        ]
        for name, args in cases:
            res = ae_roadmap_tools.handle_roadmap_tool(name, args, mock_run)
            self.assertIsNotNone(res)
            self.assertTrue(res.get("ok"), f"Tool {name} failed: {res}")
        self.assertEqual(len(captured), 3)
        self.assertIn("seedVal", captured["ae_create_master_controller"])
        self.assertIn("sourceRectAtTime(time, false)", captured["ae_create_pie_chart"])
        self.assertIn("cpProp.dimensionsSeparated", captured["ae_setup_orbit_rig"])
        self.assertIn("CAMERA_OR_POINT_OF_INTEREST", captured["ae_setup_orbit_rig"])

    def test_roadmap_batch4_3d_tools_and_geometry(self):
        captured = {}

        def mock_run(jsx, **kw):
            captured[kw.get("label", "unknown")] = jsx
            return {"ok": True, "result": {}}

        # Parallax must require explicit cameraMode so agent asks the user first
        no_mode = ae_roadmap_tools.handle_roadmap_tool(
            "ae_3d_parallax_scene",
            {"layers": [1, 2, 3]},
            mock_run,
        )
        self.assertFalse(no_mode["ok"])
        self.assertTrue(no_mode.get("needsUserInput"))

        bad_radius = ae_roadmap_tools.handle_roadmap_tool(
            "ae_3d_spatial_layout",
            {"layout": "ring", "sourceLayer": 1, "count": 6, "radius": 0},
            mock_run,
        )
        self.assertFalse(bad_radius["ok"])
        self.assertIn("radius", bad_radius["error"])

        # Geometry face counts
        self.assertEqual(len(ae_roadmap_3d.build_3d_shape_faces("cube", 300, 300, 300)), 6)
        self.assertEqual(len(ae_roadmap_3d.build_3d_shape_faces("room", 800, 500, 800)), 5)
        self.assertEqual(len(ae_roadmap_3d.build_3d_shape_faces("corridor", 600, 400, 1200)), 4)
        self.assertEqual(len(ae_roadmap_3d.build_3d_shape_faces("pyramid", 300, 400, 300)), 5)
        self.assertEqual(len(ae_roadmap_3d.build_3d_shape_faces("triangular_prism", 300, 200, 400)), 5)
        self.assertEqual(len(ae_roadmap_3d.build_3d_shape_faces("cylinder", 300, 400, 300, 11)), 14)  # rounded to 12 sides + 2 caps

        # Layout point generation across all 4 layouts
        for ltype in ae_roadmap_3d.LAYOUT_TYPES:
            pts = ae_roadmap_3d.build_3d_layout_points(ltype, 8, radius=400, facing="outward")
            self.assertEqual(len(pts), 8)
            for p in pts:
                self.assertEqual(len(p["position"]), 3)
                self.assertNotEqual(p["position"], p["lookAt"])

        cases = [
            ("ae_3d_parallax_scene", {"cameraMode": "self", "layers": [{"layer": 1, "z": 0}, {"layer": 2, "z": 600}], "depthOfField": True}),
            ("ae_3d_spatial_layout", {"layout": "helix", "sourceLayer": 1, "count": 10, "radius": 450, "precompose": True}),
            ("ae_3d_shape_builder", {"shape": "pyramid", "size": 300, "autoShade": True, "shySubLayers": True}),
        ]
        for name, args in cases:
            res = ae_roadmap_tools.handle_roadmap_tool(name, args, mock_run)
            self.assertIsNotNone(res)
            self.assertTrue(res.get("ok"), f"Tool {name} failed: {res}")
        self.assertEqual(len(captured), 3)
        self.assertIn("pivotPos", captured["ae_3d_shape_builder"])
        self.assertIn('shapeKind === "room"', captured["ae_3d_shape_builder"])

    def test_roadmap_batch5_fx_tools_and_bugfixes(self):
        captured = {}

        def mock_run(jsx, **kw):
            captured[kw.get("label", "unknown")] = jsx
            return {"ok": True, "result": {}}

        # Validation checks
        no_mod = ae_roadmap_tools.handle_roadmap_tool("ae_add_shape_modifiers", {"layer": 1}, mock_run)
        self.assertFalse(no_mod["ok"])

        bad_merge = ae_roadmap_tools.handle_roadmap_tool(
            "ae_add_shape_modifiers", {"layer": 1, "mergePaths": "xor"}, mock_run
        )
        self.assertFalse(bad_merge["ok"])

        bad_join = ae_roadmap_tools.handle_roadmap_tool(
            "ae_add_shape_modifiers", {"layer": 1, "offsetPaths": {"amount": 10, "lineJoin": "sharp"}}, mock_run
        )
        self.assertFalse(bad_join["ok"])

        one_col = ae_roadmap_tools.handle_roadmap_tool(
            "ae_add_shape_modifiers", {"layer": 1, "gradientFill": {"colors": ["#FF0000"]}}, mock_run
        )
        self.assertFalse(one_col["ok"])

        bad_rad = ae_roadmap_tools.handle_roadmap_tool(
            "ae_text_field_effector", {"layer": 1, "falloffRadius": 0}, mock_run
        )
        self.assertFalse(bad_rad["ok"])

        # JSX generation for Batch 5 tools + upgraded shape tools
        cases = [
            ("ae_add_shape_modifiers", {
                "layer": 1,
                "mergePaths": "subtract",
                "offsetPaths": {"amount": 12, "lineJoin": "round", "copies": 3},
                "roundCorners": 18,
                "gradientFill": {"type": "linear", "colors": ["#6366F1", "#EC4899"]},
                "gradientStroke": {"type": "radial", "width": 6},
            }),
            ("ae_text_field_effector", {
                "layer": 1,
                "falloffRadius": 260,
                "pushStrength": 110,
                "attract": True,
                "decomposePerCharacter": False,
            }),
        ]
        for name, args in cases:
            res = ae_roadmap_tools.handle_roadmap_tool(name, args, mock_run)
            self.assertIsNotNone(res)
            self.assertTrue(res.get("ok"), f"Tool {name} failed: {res}")

        # Also test Mode B decomposePerCharacter
        res_b = ae_roadmap_tools.handle_roadmap_tool(
            "ae_text_field_effector",
            {"layer": 1, "decomposePerCharacter": True, "shySubLayers": True},
            mock_run,
        )
        self.assertTrue(res_b.get("ok"))

        # Verify critical Batch 5 bugfixes in generated JSX
        mod_jsx = captured["ae_add_shape_modifiers"]
        self.assertIn("(comp.width / 2.0) + rect.left", mod_jsx)
        self.assertIn("ADBE Vector Filter - Merge", mod_jsx)
        self.assertIn("ADBE Vector Filter - Offset", mod_jsx)
        self.assertIn("ADBE Vector Filter - RC", mod_jsx)

        eff_jsx = captured["ae_text_field_effector"]
        self.assertIn("String(text.sourceText.value)", eff_jsx)
        self.assertIn("Math.min(falloff, d / Math.abs(pushS))", eff_jsx)
        self.assertIn("Math.min(mag, d)", eff_jsx)
        self.assertIn("var basePosLiteral =", eff_jsx)
        self.assertIn("origRotRad", eff_jsx)
        self.assertNotIn("srRot.remove()", eff_jsx)

        # Verify upgraded ae_add_custom_shape_path uses layer-space gradient bounds
        with tempfile.TemporaryDirectory() as td:
            res_p = ae_extensions.handle_extra_tool(
                "ae_add_custom_shape_path",
                {"vertices": [[-100, -50], [100, -50], [100, 50]], "closed": True, "strokeColor": None, "gradientColors": ["#6366F1", "#EC4899"], "roundCorners": 12},
                mock_run,
                Path(td),
            )
            self.assertTrue(res_p.get("ok"))
            self.assertIn("(comp.width / 2.0) + rectB.left", captured["ae_add_custom_shape_path"])
            self.assertIn("wantsGrad && args.strokeColor === null", captured["ae_add_custom_shape_path"])

    def test_roadmap_batch6_paths_and_pixel_art(self):
        captured = {}

        def mock_run(jsx, **kw):
            captured[kw.get("label", "unknown")] = jsx
            return {"ok": True, "result": {}}

        # 1. Shared SVG parser: test M/L/H/V/C/S/Q/T/A(compact flags)/Z + outer/hole ordering
        donut_svg = (
            "M 20 20 H 80 V 80 H 20 Z "  # inner hole listed FIRST on purpose
            "M 0 0 L 100 0 L 100 100 L 0 100 Z"  # outer square listed SECOND
        )
        shapes = ae_roadmap_paths.svg_path_to_ae_shapes(donut_svg)
        self.assertEqual(len(shapes), 2)
        self.assertFalse(shapes[0]["isHole"], "Outer ADD contour must be sorted first")
        self.assertTrue(shapes[1]["isHole"], "Inner SUBTRACT hole must be sorted second")

        # Compact arc flags & quadratic/cubic curves
        arc_svg = "M 10 50 Q 50 0 90 50 T 170 50 A 20 20 0 01210 50 C 220 80 240 80 250 50 S 280 20 290 50 Z"
        arc_shapes = ae_roadmap_paths.svg_path_to_ae_shapes(arc_svg, target_size=[400, 200])
        self.assertEqual(len(arc_shapes), 1)
        self.assertGreaterEqual(len(arc_shapes[0]["vertices"]), 6)

        # 2. Image-to-Mask contour tracer on a real PNG donut (outer square + inner transparent hole)
        if ae_roadmap_paths.HAS_PILLOW:
            from PIL import Image, ImageDraw
            with tempfile.TemporaryDirectory() as td:
                png_path = Path(td) / "donut.png"
                img = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
                draw = ImageDraw.Draw(img)
                draw.rectangle([10, 10, 109, 109], fill=(255, 255, 255, 255))
                draw.rectangle([40, 40, 79, 79], fill=(0, 0, 0, 0))
                img.save(png_path)

                traced = ae_roadmap_paths.trace_image_to_ae_shapes(str(png_path), simplify_tolerance=1.5)
                self.assertEqual(traced["traceModeUsed"], "alpha")
                self.assertEqual(traced["contourCount"], 2)
                self.assertFalse(traced["shapes"][0]["isHole"])
                self.assertTrue(traced["shapes"][1]["isHole"])

                res_mask = ae_roadmap_tools.handle_roadmap_tool(
                    "ae_trace_to_paths",
                    {"outputType": "mask", "layer": 1, "imagePath": str(png_path), "targetRect": [0, 0, 600, 600]},
                    mock_run,
                )
                self.assertTrue(res_mask.get("ok"))
                self.assertIn("MaskMode.SUBTRACT", captured["ae_trace_to_paths"])

        # 3. Shared parser wired into ae_add_custom_shape_path
        with tempfile.TemporaryDirectory() as td:
            res_svg_shape = ae_extensions.handle_extra_tool(
                "ae_add_custom_shape_path",
                {"svgPath": donut_svg, "fillColor": "#6366F1", "strokeColor": None},
                mock_run,
                Path(td),
            )
            self.assertTrue(res_svg_shape.get("ok"))
            self.assertIn("ADBE Vector Filter - Merge", captured["ae_add_custom_shape_path"])

        # 4. Validation errors
        missing_layer = ae_roadmap_tools.handle_roadmap_tool(
            "ae_trace_to_paths", {"outputType": "mask", "svgPath": donut_svg}, mock_run
        )
        self.assertFalse(missing_layer["ok"])
        bad_ext = ae_roadmap_tools.handle_roadmap_tool(
            "ae_trace_to_paths", {"outputType": "shape", "imagePath": r"C:\Windows\System32\calc.exe"}, mock_run
        )
        self.assertFalse(bad_ext["ok"])

        # 5. Roadmap #7: On-demand isolated-comp ae_timeline_pixel_art (both modes)
        res_bars = ae_roadmap_tools.handle_roadmap_tool(
            "ae_timeline_pixel_art",
            {"mode": "timeline_bars", "preset": "bad_apple", "cols": 20, "rows": 14},
            mock_run,
        )
        self.assertTrue(res_bars.get("ok"))
        self.assertIn("uniqueCompName", captured["ae_timeline_pixel_art"])
        self.assertIn("newComp.layers.addShape()", captured["ae_timeline_pixel_art"])
        self.assertNotIn("app.project.activeItem", captured["ae_timeline_pixel_art"])

        res_grid = ae_roadmap_tools.handle_roadmap_tool(
            "ae_timeline_pixel_art",
            {"mode": "comp_grid", "preset": "heart", "cols": 16, "rows": 12, "maxFrames": 6},
            mock_run,
        )
        self.assertTrue(res_grid.get("ok"))
        self.assertIn("KeyframeInterpolationType.HOLD", captured["ae_timeline_pixel_art"])

    def test_three_mcp_profiles_and_merged_routing(self):
        # 1. Verify exact tool counts and massive token savings across all 3 tiers
        raw_chars = len(json.dumps(server.TOOLS))
        lite_tools = ae_profiles.get_profile_tools("lightweight")
        norm_tools = ae_profiles.get_profile_tools("normal")
        full_tools = ae_profiles.get_profile_tools("full")

        self.assertEqual(len(lite_tools), 10)
        self.assertEqual(len(norm_tools), 16)
        self.assertEqual(len(full_tools), 18)

        lite_chars = len(json.dumps(lite_tools, separators=(",", ":")))
        norm_chars = len(json.dumps(norm_tools, separators=(",", ":")))
        full_chars = len(json.dumps(full_tools, separators=(",", ":")))
        self.assertLess(lite_chars, 8000, "Lightweight schema should stay under ~2k tokens")
        self.assertLess(norm_chars, 21000, "Normal schema should stay under ~5.2k tokens")
        self.assertLess(full_chars, raw_chars * 0.35, "Full merged schema should save >65% vs 66 raw tools")

        # 2. Verify profile boundaries:
        # Lightweight blocks plugins, scripts, 3D cameras, complex rigs, and pixel art
        for bad_call in [
            ("ae_add_layer", {"layerType": "camera"}),
            ("ae_scripts", {"action": "list_installed"}),
            ("ae_rigs", {"action": "pie_chart"}),
            ("ae_camera_rig", {}),
            ("ae_3d_scene", {"action": "shape_builder", "shape": "cube"}),
            ("ae_timeline_pixel_art", {}),
            ("ae_mask", {"layer": 1, "svgPath": "M0 0 L10 10 Z"}),
        ]:
            _, _, err = ae_profiles.resolve_merged_tool_call(bad_call[0], bad_call[1], "lightweight")
            self.assertIsNotNone(err, f"Lightweight must block {bad_call}")
            self.assertFalse(err["ok"])

        # Normal allows basic 3D (camera, ae_camera_rig) & 2D orbit, but blocks complex 3D & 3D orbit & pixel art
        tgt, _, err = ae_profiles.resolve_merged_tool_call("ae_camera_rig", {"focalLengthMm": 50}, "normal")
        self.assertIsNone(err)
        self.assertEqual(tgt, "ae_setup_camera_rig")

        tgt, fwd, err = ae_profiles.resolve_merged_tool_call("ae_rigs", {"action": "orbit", "layers": [1, 2]}, "normal")
        self.assertIsNone(err)
        self.assertEqual(tgt, "ae_setup_orbit_rig")
        self.assertEqual(fwd["mode"], "2d")

        _, _, err_3d_orbit = ae_profiles.resolve_merged_tool_call("ae_rigs", {"action": "orbit", "mode": "3d"}, "normal")
        self.assertIsNotNone(err_3d_orbit)

        _, _, err_3d_scene = ae_profiles.resolve_merged_tool_call("ae_3d_scene", {"action": "shape_builder"}, "normal")
        self.assertIsNotNone(err_3d_scene)

        _, _, err_pixel = ae_profiles.resolve_merged_tool_call("ae_timeline_pixel_art", {}, "normal")
        self.assertIsNotNone(err_pixel)

        # Full allows everything including ae_3d_scene, 3D orbit, and ae_timeline_pixel_art
        for call_name, call_args, expected_legacy in [
            ("ae_project", {"action": "version_up", "path": "C:/test.aep"}, "ae_version_up_project"),
            ("ae_comp", {"action": "markers", "subAction": "add_bpm_grid", "bpm": 120}, "ae_manage_markers"),
            ("ae_add_layer", {"layerType": "custom_path", "svgPath": "M0 0 L10 10 Z"}, "ae_add_custom_shape_path"),
            ("ae_layer", {"action": "delete", "layer": 1}, "ae_modify_layer"),
            ("ae_effect", {"action": "toggle", "layer": 1, "effect": 1, "enabled": False}, "ae_manage_effects"),
            ("ae_text", {"action": "decompose", "layer": 1, "mode": "words"}, "ae_decompose_text"),
            ("ae_shape", {"action": "trace_to_paths", "svgPath": "M0 0 L10 0 L10 10 Z"}, "ae_trace_to_paths"),
            ("ae_rigs", {"action": "orbit", "mode": "3d"}, "ae_setup_orbit_rig"),
            ("ae_3d_scene", {"action": "parallax_scene", "cameraMode": "self"}, "ae_3d_parallax_scene"),
            ("ae_3d_scene", {"action": "spatial_layout", "layout": "ring"}, "ae_3d_spatial_layout"),
            ("ae_3d_scene", {"action": "shape_builder", "shape": "cube"}, "ae_3d_shape_builder"),
            ("ae_timeline_pixel_art", {"preset": "bad_apple"}, "ae_timeline_pixel_art"),
            ("ae_execute_jsx", {"script": "return 1;"}, "ae_execute_jsx"),
        ]:
            tgt, fwd, err = ae_profiles.resolve_merged_tool_call(call_name, call_args, "full")
            self.assertIsNone(err, f"Full profile unexpectedly blocked {call_name}: {err}")
            self.assertEqual(tgt, expected_legacy)

        # 3. Verify JSON-RPC switches cleanly by active profile
        server.set_active_profile("lightweight")
        self.assertEqual(len(server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 10, "method": "tools/list"})["result"]["tools"]), 10)
        self.assertEqual(len(server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 11, "method": "prompts/list"})["result"]["prompts"]), 0)
        self.assertEqual(len(server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 12, "method": "resources/list"})["result"]["resources"]), 2)

        server.set_active_profile("normal")
        self.assertEqual(len(server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 13, "method": "tools/list"})["result"]["tools"]), 16)
        self.assertEqual(len(server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 14, "method": "prompts/list"})["result"]["prompts"]), 5)
        self.assertEqual(len(server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 15, "method": "resources/list"})["result"]["resources"]), 3)

        # 4. Verify hyphenated Ease and Wizz keys ('start-and-end') pass validation (not falsely rejected as traversal)
        with unittest.mock.patch.object(server, "run_extendscript", return_value={"ok": True, "result": {"mocked": True}}):
            res_ew = server.handle_tool_call(
                "ae_apply_ease_and_wizz",
                {"layer": 1, "propertyPath": "Position", "curve": "expo", "direction": "inout", "keys": "start-and-end"},
                profile="normal",
            )
            if not res_ew["ok"]:
                self.assertNotIn("Invalid Ease and Wizz", res_ew["error"])

    def test_roto_mask_subject_tracking_and_guards(self):
        import os

        if not ae_profiles.is_anime_mask_addon_available():
            self.skipTest("Optional anime-mask add-on is not installed.")
        # 0. Verify add-on is auto-discovered and can be cleanly disabled via AE_MCP_DISABLE_ADDONS
        self.assertTrue(ae_profiles.is_anime_mask_addon_available())
        old_env = os.environ.get("AE_MCP_DISABLE_ADDONS")
        try:
            os.environ["AE_MCP_DISABLE_ADDONS"] = "anime-mask"
            self.assertFalse(ae_profiles.is_anime_mask_addon_available())
            norm_no_addon = ae_profiles.get_profile_tools("normal")
            mask_tool_off = [t for t in norm_no_addon if t["name"] == "ae_mask"][0]
            self.assertNotIn("fgPoints", mask_tool_off["inputSchema"]["properties"])
            self.assertNotIn("style", mask_tool_off["inputSchema"]["properties"])
            _, _, err_disabled = ae_profiles.resolve_merged_tool_call(
                "ae_mask", {"layer": 1, "action": "track_subject"}, "normal"
            )
            self.assertIsNotNone(err_disabled)
            self.assertIn("add-on", err_disabled["error"].lower())
        finally:
            if old_env is None:
                os.environ.pop("AE_MCP_DISABLE_ADDONS", None)
            else:
                os.environ["AE_MCP_DISABLE_ADDONS"] = old_env

        norm_with_addon = ae_profiles.get_profile_tools("normal")
        mask_tool_on = [t for t in norm_with_addon if t["name"] == "ae_mask"][0]
        self.assertIn("style", mask_tool_on["inputSchema"]["properties"])
        self.assertGreater(len(json.dumps(mask_tool_on)), len(json.dumps(mask_tool_off)))

        ae_roto_mask = server._load_anime_mask_addon()
        self.assertIsNotNone(ae_roto_mask)

        # 1. Lightweight profile must block advanced tracking/propagate actions
        _, _, err_lite = ae_profiles.resolve_merged_tool_call(
            "ae_mask", {"layer": 1, "action": "track_subject"}, "lightweight"
        )
        self.assertIsNotNone(err_lite)
        self.assertFalse(err_lite["ok"])

        # 2. Extension validation guard on sourcePath
        bad_src = ae_roto_mask.handle_roto_mask_action(
            {"layer": 1, "action": "track_subject", "sourcePath": r"C:\Windows\System32\calc.exe"},
            lambda jsx, **kw: {"ok": True, "result": {}},
        )
        self.assertFalse(bad_src["ok"])
        self.assertIn("extension", bad_src["error"].lower())

        # 3. Mask management actions (list / keyframe / delete / clear)
        captured = {}

        def mock_run(jsx, **kw):
            captured[kw.get("label", "unknown")] = jsx
            return {"ok": True, "result": {}}

        for act in ("list", "delete", "clear", "keyframe"):
            res = ae_roto_mask.handle_roto_mask_action(
                {"layer": 1, "action": act, "maskName": "M1", "keyframes": [{"time": 0, "vertices": [[0, 0], [10, 0], [10, 10]], "interpolation": "hold"}]},
                mock_run,
            )
            self.assertTrue(res["ok"], f"mask action {act} failed: {res}")
        self.assertIn("ADBE Mask Shape", captured["ae_mask_keyframe"])

        # 4. Real tracking end-to-end with mock AE runner (still image -> preview & full apply)
        if ae_roto_mask.HAS_CV2:
            import cv2, numpy as np
            with tempfile.TemporaryDirectory() as td:
                img_path = Path(td) / "subject.png"
                canvas = np.full((180, 240, 3), 35, dtype=np.uint8)
                cv2.ellipse(canvas, (120, 90), (40, 50), 0, 0, 360, (60, 80, 230), -1)
                cv2.imwrite(str(img_path), canvas)

                res_track = ae_roto_mask.handle_roto_mask_action(
                    {
                        "layer": 1,
                        "action": "track_subject",
                        "sourcePath": str(img_path),
                        "rect": [60, 25, 120, 130],
                        "fgPoints": [[120, 90]],
                        "bgPoints": [[10, 10]],
                        "outputMode": "ae_mask",
                        "keyframeMode": "smooth_aligned",
                        "resampleVertices": 24,
                        "returnInlinePreview": False,
                    },
                    mock_run,
                )
                self.assertTrue(res_track["ok"], f"track_subject failed: {res_track}")
                self.assertEqual(res_track["result"]["frameCount"], 1)
                self.assertIn("Roto Subject Mask", captured["ae_mask_track_subject"])
                self.assertIn("setTrackMatte", captured["ae_mask_track_subject"])
                self.assertIn("dimensionsSeparated", captured["ae_mask_track_subject"])
                # Clean temp preview file
                prev_p = res_track["result"].get("previewPath")
                if prev_p:
                    Path(prev_p).unlink(missing_ok=True)

                # 5. Anime style: held-frame ("on 2s") reuse + hard scene cut stop + ink snap
                vid_path = Path(td) / "anime_test.mp4"
                vw = cv2.VideoWriter(str(vid_path), cv2.VideoWriter_fourcc(*"mp4v"), 24.0, (240, 180))
                for _ in range(4):  # 4 identical frames (on 2s/4s)
                    fr = np.full((180, 240, 3), (220, 210, 190), dtype=np.uint8)
                    cv2.rectangle(fr, (80, 45), (160, 145), (55, 70, 220), -1)
                    cv2.rectangle(fr, (80, 45), (160, 145), (15, 15, 20), 2)
                    vw.write(fr)
                for _ in range(2):  # hard scene cut
                    vw.write(np.full((180, 240, 3), (15, 15, 85), dtype=np.uint8))
                vw.release()

                res_anime = ae_roto_mask.run_subject_roto_tracking(
                    source_path=str(vid_path),
                    rect=[65, 30, 110, 130],
                    fg_points=[[120, 95]],
                    bg_points=[[15, 15]],
                    propagate="forward",
                    style="anime",
                    output_mode="ae_mask",
                    keyframe_mode="hold",
                )
                self.assertEqual(res_anime["style"], "anime")
                self.assertEqual(res_anime["uniqueLiveFrames"], 2)
                self.assertEqual(res_anime["heldFramesReused"], 4)
                self.assertEqual(res_anime["duplicateFramesCut"], 4)
                self.assertEqual(res_anime["cutDetectedAtFrames"], [4])
                self.assertEqual(res_anime["maskFrames"][4]["shapes"], [])
                self.assertEqual(res_anime["maskFrames"][5]["shapes"], [])
                Path(res_anime["previewPath"]).unlink(missing_ok=True)

                # 6. Dead-frame compaction: cut duplicate holds + 1-frame white flash, bridge cleanly, restore exact duration
                vid_dead = Path(td) / "anime_dead.mp4"
                vw2 = cv2.VideoWriter(str(vid_dead), cv2.VideoWriter_fourcc(*"mp4v"), 24.0, (240, 180))
                dead_seq = [80, 80, 80, None, 100, 100, 100]  # 2 unique drawings on 3s + 1 white flash dead frame
                for x in dead_seq:
                    if x is None:
                        vw2.write(np.full((180, 240, 3), 252, dtype=np.uint8))
                    else:
                        fr = np.full((180, 240, 3), (220, 210, 190), dtype=np.uint8)
                        cv2.rectangle(fr, (x - 25, 45), (x + 25, 145), (55, 70, 220), -1)
                        cv2.rectangle(fr, (x - 25, 45), (x + 25, 145), (15, 15, 20), 2)
                        vw2.write(fr)
                vw2.release()

                res_dead = ae_roto_mask.run_subject_roto_tracking(
                    source_path=str(vid_dead),
                    rect=[40, 30, 80, 130],
                    fg_points=[[80, 95]],
                    bg_points=[[15, 15]],
                    propagate="forward",
                    style="anime",
                    remove_dead_frames=True,
                    output_mode="ae_mask",
                    keyframe_mode="hold",
                )
                self.assertEqual(res_dead["originalFrameCount"], 7)
                self.assertEqual(res_dead["uniqueLiveFrames"], 2)
                self.assertEqual(res_dead["duplicateFramesCut"], 4)
                self.assertEqual(res_dead["blankFramesCut"], 1)
                self.assertEqual(len(res_dead["maskFrames"]), 7)
                self.assertEqual(res_dead["maskFrames"][3]["deadReason"], "blank")
                self.assertEqual(res_dead["maskFrames"][3]["shapes"], [])
                self.assertGreaterEqual(len(res_dead["maskFrames"][4]["shapes"]), 1)  # bridged cleanly over flash!
                Path(res_dead["previewPath"]).unlink(missing_ok=True)

    def test_storyboard_stitcher_and_inline_image(self):
        if not ae_extensions.HAS_PILLOW:
            self.skipTest("Pillow not installed")
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            frames = []
            for i in range(4):
                fp = tdp / f"frame_{i}.png"
                Image.new("RGB", (320, 180), (40 * i, 80, 120)).save(fp)
                frames.append((i * 0.5, fp))
            sheet = ae_extensions.stitch_storyboard(frames, tdp / "sheet.png", columns=2)
            self.assertIsNotNone(sheet)
            self.assertTrue(sheet.exists())
            blk = ae_extensions.encode_image_for_mcp(sheet)
            self.assertEqual(blk["type"], "image")
            self.assertEqual(blk["mimeType"], "image/png")
            self.assertGreater(len(blk["data"]), 200)

    def test_performance_and_render_optimizations(self):
        # 1. Prelude caching in $.global shrinks per-call payload >15x & installs in 1 round trip
        full_jsx = server.build_wrapped_jsx("return 1;", use_cached_prelude=False)
        fast_jsx = server.build_wrapped_jsx("return 1;", use_cached_prelude=True)
        self.assertGreater(len(full_jsx) / len(fast_jsx), 15.0)
        self.assertIn("$.global.__agyPreludeVer", full_jsx)
        self.assertIn("__agyNeedPrelude", fast_jsx)

        # 2. CEP Bridge HTTP keep-alive & zero-disk-I/O token fast path
        cep_html = (Path(__file__).resolve().parent.parent / "cep-bridge" / "index.html").read_text(encoding="utf-8")
        self.assertIn("keepAliveTimeout", cep_html)
        self.assertIn("refreshDiskToken", cep_html)

        # 3. ae_comp(action="optimize_render") routing + JSX generation
        _, _, err_lite = ae_profiles.resolve_merged_tool_call("ae_comp", {"action": "optimize_render"}, "lightweight")
        self.assertIsNotNone(err_lite)
        tgt_n, _, err_n = ae_profiles.resolve_merged_tool_call("ae_comp", {"action": "optimize_render", "resolution": "half"}, "normal")
        self.assertIsNone(err_n)
        self.assertEqual(tgt_n, "ae_optimize_comp_render")

        captured = {}

        def mock_run(jsx, **kw):
            captured[kw.get("label", "unknown")] = jsx
            return {"ok": True, "result": {}}

        ae_roadmap_tools.handle_roadmap_tool(
            "ae_optimize_comp_render",
            {"resolution": "half", "draft3d": True, "replaceGaussianWithFastBoxBlur": True, "muteHeavyEffectsForPreview": True},
            mock_run,
        )
        opt_jsx = captured["ae_optimize_comp_render"]
        self.assertIn("resolutionFactor", opt_jsx)
        self.assertIn("ADBE Box Blur2", opt_jsx)
        self.assertIn("draft3d", opt_jsx)

        # 4. Native batch setValuesAtTimes across keyframe/marker/pixel-art/roto tools
        with unittest.mock.patch.object(server, "run_extendscript", side_effect=mock_run):
            server.handle_tool_call(
                "ae_set_keyframes",
                {"layer": 1, "propertyPath": "Opacity", "keyframes": [{"time": 0, "value": 0}, {"time": 1, "value": 100}]},
                profile="full",
            )
            self.assertIn("setValuesAtTimes", captured["ae_set_keyframes"])
        ae_roadmap_tools.handle_roadmap_tool("ae_retime_keyframes", {"layer": 1, "propertyPath": "Opacity", "offsetSeconds": 1}, mock_run)
        self.assertIn("setValuesAtTimes", captured["ae_retime_keyframes"])
        ae_extensions.handle_extra_tool("ae_manage_markers", {"action": "add_bpm_grid", "bpm": 120}, mock_run, server.IPC_TEMP_DIR)
        self.assertIn("setValuesAtTimes", captured["ae_manage_markers"])
        ae_roadmap_tools.handle_roadmap_tool("ae_timeline_pixel_art", {"preset": "bad_apple", "mode": "comp_grid", "columns": 6, "rows": 4, "frameCount": 4}, mock_run)
        self.assertIn("setValuesAtTimes", captured["ae_timeline_pixel_art"])

        # 5. Lighter AE rendering: baked static lookAt, centralized sliders, Fast Box Blur, O(1) text fast path
        ae_roadmap_tools.handle_roadmap_tool("ae_setup_proximity_effector", {"layers": [1, 2], "driveBlur": True}, mock_run)
        prox_jsx = captured["ae_setup_proximity_effector"]
        self.assertIn("Proximity Weight", prox_jsx)
        self.assertIn("ADBE Box Blur2", prox_jsx)

        ae_roadmap_tools.handle_roadmap_tool("ae_create_pie_chart", {"slices": [{"label": "A", "value": 60}, {"label": "B", "value": 40}]}, mock_run)
        self.assertIn("Total Value (Auto)", captured["ae_create_pie_chart"])

        ae_roadmap_tools.handle_roadmap_tool("ae_3d_spatial_layout", {"layout": "ring", "layers": [1, 2, 3], "faceCenter": True}, mock_run)
        self.assertIn('oriProp.expression = ""', captured["ae_3d_spatial_layout"])
        ae_roadmap_tools.handle_roadmap_tool("ae_3d_shape_builder", {"shape": "pyramid"}, mock_run)
        self.assertIn('fOri.expression = ""', captured["ae_3d_shape_builder"])

        ae_roadmap_tools.handle_roadmap_tool("ae_text_field_effector", {"layer": 1, "scaleBoost": 0, "maxRotation": 0}, mock_run)
        tf_jsx = captured["ae_text_field_effector"]
        self.assertIn("sourceRectAtTime(tRef, false)", tf_jsx)
        self.assertIn("scaleVal !== 0", tf_jsx)

        ae_extensions.handle_extra_tool("ae_apply_motion_preset", {"layer": 1, "preset": "zoom_in_blur"}, mock_run, server.IPC_TEMP_DIR)
        self.assertIn("ADBE Box Blur2", captured["ae_apply_motion_preset"])
        ae_extensions.handle_extra_tool("ae_set_text_style", {"layer": 1, "addBackgroundBox": True}, mock_run, server.IPC_TEMP_DIR)
        self.assertIn("sourceText.numKeys > 0", captured["ae_set_text_style"])

        # 6. Anime mask add-on (when installed): batched setValuesAtTimes, Fast Box Blur, exact FFT cyclic alignment
        ae_roto_mask = server._load_anime_mask_addon()
        if ae_roto_mask is not None:
            self.assertIn("setValuesAtTimes", ae_roto_mask.JSX_APPLY_ROTO_RESULT)
            self.assertIn("ADBE Box Blur2", ae_roto_mask.JSX_APPLY_ROTO_RESULT)
            self.assertIn("setValuesAtTimes", ae_roto_mask.JSX_MANAGE_MASKS)
            if ae_roto_mask.HAS_CV2:
                import math
                prev = [(100.0 * math.cos(2 * math.pi * i / 32), 100.0 * math.sin(2 * math.pi * i / 32)) for i in range(32)]
                shifted = prev[11:] + prev[:11]
                aligned = ae_roto_mask._align_ring_to_previous(shifted, prev)
                max_err = max(math.hypot(aligned[i][0] - prev[i][0], aligned[i][1] - prev[i][1]) for i in range(32))
                self.assertLess(max_err, 1e-6)

    def test_wave2_batch_bake_dis_and_gpu_optimizations(self):
        # 1. Zero-block CEP Bridge /ping endpoint, helper & redesigned Tools/Logs UI
        cep_html = (Path(__file__).resolve().parent.parent / "cep-bridge" / "index.html").read_text(encoding="utf-8")
        self.assertIn('req.url === "/ping"', cep_html)
        self.assertIn("TOOL_CATALOG", cep_html)
        self.assertIn("pane-tools", cep_html)
        self.assertIn("pane-logs", cep_html)
        for removed_id in ('id="cmdCount"', 'id="lastLatency"', 'id="queueDepth"', 'id="pauseBtn"', 'id="rotateBtn"', "tbadge"):
            self.assertNotIn(removed_id, cep_html, f"Removed UI element still present: {removed_id}")
        self.assertTrue(callable(server.ping_cep_bridge))

        # 2. ae_batch / ae_execute_jsx(steps=...) fuses multiple pure-JSX steps into ONE round trip + ONE undo group!
        fused_calls = []

        def fake_live(jsx, **kw):
            fused_calls.append({"jsx": jsx, "label": kw.get("label"), "undo_name": kw.get("undo_name")})
            return {
                "ok": True,
                "result": {
                    "allSucceeded": True,
                    "results": [
                        {"step": 0, "tool": "ae_comp", "ok": True, "result": {"name": "BatchComp"}},
                        {"step": 1, "tool": "ae_add_layer", "ok": True, "result": {"name": "BG"}},
                        {"step": 2, "tool": "ae_add_layer", "ok": True, "result": {"name": "Title"}},
                        {"step": 3, "tool": "ae_transform", "ok": True, "result": {"name": "Title"}},
                    ],
                },
            }

        with unittest.mock.patch.object(server, "_execute_extendscript_live", side_effect=fake_live):
            b_res = server.handle_tool_call(
                "ae_execute_jsx",
                {
                    "undoName": "Build Hero Scene",
                    "steps": [
                        {"tool": "ae_comp", "args": {"action": "create", "name": "BatchComp"}},
                        {"tool": "ae_add_layer", "args": {"layerType": "solid", "name": "BG", "color": "#111118"}},
                        {"tool": "ae_add_layer", "args": {"layerType": "text", "name": "Title", "text": "FAST"}},
                        {"tool": "ae_transform", "args": {"layer": "Title", "opacity": 90}},
                    ],
                },
                profile="lightweight",
            )
            self.assertTrue(b_res["ok"], f"batch failed: {b_res}")
            self.assertEqual(b_res["result"]["fusedRoundTrips"], 1)
            self.assertEqual(b_res["result"]["stepsExecuted"], 4)
            self.assertEqual(len(fused_calls), 1)
            self.assertIn("beginSuppressDialogs", fused_calls[0]["jsx"])
            self.assertIn("draft3d", fused_calls[0]["jsx"])
            self.assertIn("addComp", fused_calls[0]["jsx"])
            self.assertIn("addSolid", fused_calls[0]["jsx"])
            self.assertIn("addText", fused_calls[0]["jsx"])

            # Profile boundary strictly enforced inside steps (lightweight blocks ae_3d_scene & nested ae_batch)
            b_blocked = server.handle_tool_call(
                "ae_execute_jsx",
                {"steps": [{"tool": "ae_3d_scene", "args": {"action": "shape_builder", "shape": "cube"}}]},
                profile="lightweight",
            )
            self.assertFalse(b_blocked["ok"])

            b_nested = server.handle_tool_call(
                "ae_batch",
                {"steps": [{"tool": "ae_batch", "args": {"steps": []}}]},
                profile="full",
            )
            self.assertFalse(b_nested["ok"])
            self.assertIn("nested", b_nested["error"].lower())

        # 3. ae_animate(action="bake_expressions") routing & native batched JSX
        _, _, err_bake_lite = ae_profiles.resolve_merged_tool_call("ae_animate", {"action": "bake_expressions"}, "lightweight")
        self.assertIsNotNone(err_bake_lite)
        tgt_b, _, err_b = ae_profiles.resolve_merged_tool_call("ae_animate", {"action": "bake_expressions", "sampleStep": 2}, "normal")
        self.assertIsNone(err_b)
        self.assertEqual(tgt_b, "ae_bake_expressions")

        captured = {}

        def mock_run(jsx, **kw):
            captured[kw.get("label", "unknown")] = jsx
            return {"ok": True, "result": {}}

        ae_roadmap_tools.handle_roadmap_tool("ae_bake_expressions", {"layer": 1, "sampleStep": 2}, mock_run)
        bake_jsx = captured["ae_bake_expressions"]
        self.assertIn("setValuesAtTimes", bake_jsx)
        self.assertIn("valsNearlyEqual", bake_jsx)
        self.assertIn("expressionEnabled = false", bake_jsx)

        # 4. Deep ae_optimize_comp_render audit (proxies, 32-bpc, Cinema 4D, Motion Tile, live expressions)
        ae_roadmap_tools.handle_roadmap_tool(
            "ae_optimize_comp_render",
            {"toggleProxies": "enable", "bitsPerChannel": 16, "switchToClassic3D": True},
            mock_run,
        )
        opt2 = captured["ae_optimize_comp_render"]
        self.assertIn("useProxy", opt2)
        self.assertIn("bitsPerChannel", opt2)
        self.assertIn("ADBE Advanced 3d", opt2)
        self.assertIn("extreme_motion_tile", opt2)
        self.assertIn("high_expression_count", opt2)

        # 5. Viewer redraw draft3d guard on heavy multi-layer builders
        ae_roadmap_tools.handle_roadmap_tool("ae_3d_spatial_layout", {"layout": "ring", "layers": [1, 2]}, mock_run)
        self.assertIn("__prevDraft3dLayout", captured["ae_3d_spatial_layout"])
        ae_roadmap_tools.handle_roadmap_tool("ae_3d_shape_builder", {"shape": "cube"}, mock_run)
        self.assertIn("__prevDraft3dShape", captured["ae_3d_shape_builder"])
        with unittest.mock.patch.object(server, "_execute_extendscript_live", side_effect=mock_run):
            server.handle_tool_call("ae_decompose_text", {"layer": 1, "splitInto": "words"}, profile="full")
            self.assertIn("__prevDraftDec", captured["ae_decompose_text"])

        # 6. Anime mask Wave 2: DISOpticalFlow, seed ROI, work-res contours scaled to orig coords, parallel both-dir tracking
        ae_roto_mask = server._load_anime_mask_addon()
        if ae_roto_mask is not None and ae_roto_mask.HAS_CV2:
            import cv2, numpy as np
            # Work-res contour coordinate scaling check (4x upscale -> exact source coords)
            tiny_alpha = np.zeros((100, 100), dtype=np.float32)
            tiny_alpha[25:75, 25:75] = 1.0
            shapes, _ = ae_roto_mask.alpha_to_ae_contours(tiny_alpha, coord_scale_x=4.0, coord_scale_y=4.0)
            self.assertEqual(len(shapes), 1)
            xs = [v[0] for v in shapes[0]["vertices"]]
            self.assertGreater(max(xs), 280.0)
            self.assertLess(min(xs), 120.0)

            # Mid-clip parallel forward+backward propagation test
            with tempfile.TemporaryDirectory() as td:
                vp = Path(td) / "bidir.mp4"
                vw = cv2.VideoWriter(str(vp), cv2.VideoWriter_fourcc(*"mp4v"), 24.0, (240, 180))
                for i in range(6):
                    fr = np.full((180, 240, 3), (220, 210, 190), dtype=np.uint8)
                    cx = 90 + i * 8
                    cv2.rectangle(fr, (cx - 25, 45), (cx + 25, 145), (55, 70, 220), -1)
                    cv2.rectangle(fr, (cx - 25, 45), (cx + 25, 145), (15, 15, 20), 2)
                    vw.write(fr)
                vw.release()
                res_bi = ae_roto_mask.run_subject_roto_tracking(
                    source_path=str(vp),
                    seed_time_sec=3.0 / 24.0,
                    rect=[80, 35, 75, 120],
                    fg_points=[[114, 95]],
                    bg_points=[[15, 15]],
                    propagate="both",
                    engine="grabcut_flow",
                    style="anime",
                    output_mode="ae_mask",
                    keyframe_mode="hold",
                )
                self.assertEqual(res_bi["engineUsed"], "grabcut_dis_flow")
                self.assertEqual(len(res_bi["maskFrames"]), 6)
                self.assertGreaterEqual(len(res_bi["maskFrames"][0]["shapes"]), 1)
                self.assertGreaterEqual(len(res_bi["maskFrames"][5]["shapes"]), 1)
                Path(res_bi["previewPath"]).unlink(missing_ok=True)

    def test_mask_v2_precomp_cadence_neural_holes_and_storyboard(self):
        # 1. Storyboard honors startTime/endTime + PNG IEND flush check in server.py and ae_extensions.py (always runs!)
        captured_sb = {}

        def mock_sb_run(jsx, **kw):
            captured_sb["jsx"] = jsx
            return {"ok": True, "result": {"compName": "Comp 1", "compDuration": 20.0, "startTime": 1.0, "endTime": 7.0, "frames": []}}

        ae_extensions.handle_extra_tool(
            "ae_capture_storyboard",
            {"startTime": 1.0, "endTime": 7.0, "frameCount": 6},
            mock_sb_run,
            server.IPC_TEMP_DIR,
        )
        self.assertIn("args.startTime", captured_sb["jsx"])
        self.assertIn("args.endTime", captured_sb["jsx"])
        self.assertIn("$.sleep", captured_sb["jsx"])
        srv_src = (Path(__file__).resolve().parent.parent / "server.py").read_text(encoding="utf-8")
        ext_src = (Path(__file__).resolve().parent.parent / "ae_extensions.py").read_text(encoding="utf-8")
        self.assertIn('b"IEND"', srv_src)
        self.assertIn('b"IEND"', ext_src)

        ae_roto_mask = server._load_anime_mask_addon()
        if ae_roto_mask is None:
            return

        # 2. Direct Precomp support in JSX templates + affine coordinate transform
        self.assertIn("instanceof CompItem", ae_roto_mask.JSX_PROBE_LAYER_SOURCE)
        self.assertIn("precomp_passthrough", ae_roto_mask.JSX_PROBE_LAYER_SOURCE)
        self.assertIn("precomp_render", ae_roto_mask.JSX_PROBE_LAYER_SOURCE)
        self.assertIn("saveFrameToPng", ae_roto_mask.JSX_RENDER_PRECOMP_FRAMES)
        self.assertIn("afterCutBehavior", ae_roto_mask.JSX_APPLY_ROTO_RESULT)
        self.assertIn("unmask", ae_roto_mask.JSX_APPLY_ROTO_RESULT)
        self.assertIn("firstFrameTime", ae_roto_mask.JSX_APPLY_ROTO_RESULT)

        # Affine transform check: 50% scale + [240, 135] offset
        shp_in = [{
            "vertices": [[100.0, 200.0], [300.0, 200.0], [200.0, 400.0]],
            "inTangents": [[-10.0, 0.0], [0.0, -10.0], [10.0, 0.0]],
            "outTangents": [[10.0, 0.0], [0.0, 10.0], [-10.0, 0.0]],
            "closed": True,
            "isHole": False,
        }]
        shp_out = ae_roto_mask._transform_shapes_affine(shp_in, sx=0.5, sy=0.5, ox=240.0, oy=135.0)
        self.assertEqual(shp_out[0]["vertices"][0], [290.0, 235.0])
        self.assertEqual(shp_out[0]["inTangents"][0], [-5.0, 0.0])

        # 2b. SOTA BiRefNet-ToonOut & BEN2 model presets + fast IS-Net quality tier
        self.assertIn("birefnet-toonout", ae_roto_mask.MODEL_PRESETS)
        self.assertIn("ben2", ae_roto_mask.MODEL_PRESETS)
        self.assertIn("birefnet-general", ae_roto_mask.MODEL_PRESETS)
        self.assertIn("isnet-anime", ae_roto_mask.MODEL_PRESETS)
        self.assertIn("isnet-general", ae_roto_mask.MODEL_PRESETS)
        if ae_roto_mask.HAS_ORT:
            mp_hi, tag_hi = ae_roto_mask._resolve_onnx_model(None, style="anime", quality="high", auto_download=False)
            if mp_hi:
                self.assertIn(tag_hi, ("birefnet-toonout", "isnet-anime"))
            mp_fast, tag_fast = ae_roto_mask._resolve_onnx_model(None, style="anime", quality="fast", auto_download=False)
            if mp_fast:
                self.assertEqual(tag_fast, "isnet-anime")

        if ae_roto_mask.HAS_CV2:
            import cv2, numpy as np

            # 3. Inner hole preservation + smooth curved Bezier handles (zero jagged polygons!)
            donut = np.zeros((200, 200), dtype=np.uint8)
            cv2.circle(donut, (100, 100), 75, 255, -1)
            cv2.circle(donut, (100, 100), 14, 0, -1)  # ~615 px = 1.54% of frame
            filled = ae_roto_mask._fill_small_holes(donut)  # default max_hole_ratio=0.0012
            self.assertEqual(int(filled[100, 100]), 0)  # real hole preserved!
            shapes_h, _ = ae_roto_mask.alpha_to_ae_contours(filled.astype(np.float32) / 255.0, include_holes=True)
            self.assertEqual(len(shapes_h), 2)
            self.assertFalse(shapes_h[0]["isHole"])
            self.assertTrue(shapes_h[1]["isHole"])
            curved = sum(
                1 for it, ot in zip(shapes_h[0]["inTangents"], shapes_h[0]["outTangents"])
                if abs(it[0]) > 1e-3 or abs(it[1]) > 1e-3 or abs(ot[0]) > 1e-3 or abs(ot[1]) > 1e-3
            )
            self.assertGreater(curved, len(shapes_h[0]["vertices"]) * 0.7)

            with tempfile.TemporaryDirectory() as td:
                # 4. Automatic dead-frame cadence detection: stepped anime vs smooth continuous 3D CGI
                v_stepped = Path(td) / "stepped_anime.mp4"
                vw_s = cv2.VideoWriter(str(v_stepped), cv2.VideoWriter_fourcc(*"mp4v"), 24.0, (240, 180))
                for x in [70, 70, 70, 95, 95, 95, 120, 120, 120]:  # animated on 3s
                    fr = np.full((180, 240, 3), (225, 215, 200), dtype=np.uint8)
                    cv2.rectangle(fr, (x - 24, 45), (x + 24, 145), (50, 70, 220), -1)
                    vw_s.write(fr)
                vw_s.release()

                v_cont = Path(td) / "smooth_3d.mp4"
                vw_c = cv2.VideoWriter(str(v_cont), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (240, 180))
                for i in range(9):  # moves smoothly every single frame (no dead frames!)
                    fr = np.full((180, 240, 3), (225, 215, 200), dtype=np.uint8)
                    x = 50 + i * 16
                    cv2.rectangle(fr, (x - 24, 45), (x + 24, 145), (50, 70, 220), -1)
                    vw_c.write(fr)
                vw_c.release()

                # Preview-only cadence check on both videos!
                prev_s = ae_roto_mask.run_subject_roto_tracking(
                    source_path=str(v_stepped), rect=[40, 35, 70, 120], preview_only=True, engine="grabcut_flow", style="auto"
                )
                self.assertEqual(prev_s["detectedCadence"], "stepped_anime")
                self.assertTrue(prev_s["hasHeldDeadFrames"])
                self.assertTrue(prev_s["deadFrameCompactionWouldRun"])
                Path(prev_s["previewPath"]).unlink(missing_ok=True)

                prev_c = ae_roto_mask.run_subject_roto_tracking(
                    source_path=str(v_cont), rect=[20, 35, 70, 120], preview_only=True, engine="grabcut_flow", style="auto"
                )
                self.assertEqual(prev_c["detectedCadence"], "continuous")
                self.assertFalse(prev_c["hasHeldDeadFrames"])
                self.assertFalse(prev_c["deadFrameCompactionWouldRun"])
                Path(prev_c["previewPath"]).unlink(missing_ok=True)

                # Full auto-cadence track on stepped anime -> dead-frame compaction automatically ON!
                res_s = ae_roto_mask.run_subject_roto_tracking(
                    source_path=str(v_stepped),
                    rect=[40, 35, 70, 120],
                    fg_points=[[70, 95]],
                    bg_points=[[15, 15]],
                    propagate="forward",
                    engine="grabcut_flow",
                    style="auto",
                    remove_dead_frames=None,
                )
                self.assertEqual(res_s["detectedCadence"], "stepped_anime")
                self.assertTrue(res_s["deadFrameCompactionApplied"])
                self.assertGreaterEqual(res_s["duplicateFramesCut"], 4)
                self.assertEqual(len(res_s["maskFrames"]), 9)
                Path(res_s["previewPath"]).unlink(missing_ok=True)

                # Full auto-cadence track on smooth 3D -> dead-frame compaction automatically OFF!
                res_c = ae_roto_mask.run_subject_roto_tracking(
                    source_path=str(v_cont),
                    rect=[20, 35, 70, 120],
                    fg_points=[[50, 95]],
                    bg_points=[[15, 15]],
                    propagate="forward",
                    engine="grabcut_flow",
                    style="auto",
                    remove_dead_frames=None,
                )
                self.assertEqual(res_c["detectedCadence"], "continuous")
                self.assertFalse(res_c["deadFrameCompactionApplied"])
                self.assertEqual(res_c["duplicateFramesCut"], 0)
                self.assertEqual(res_c["uniqueLiveFrames"], 9)
                Path(res_c["previewPath"]).unlink(missing_ok=True)

                # 5. End-to-end Precomp passthrough + Precomp render routing: masks applied directly on Precomp layer!
                precomp_calls = []

                def mock_precomp_passthrough(jsx, **kw):
                    lbl = kw.get("label", "")
                    precomp_calls.append((lbl, jsx))
                    if lbl == "ae_mask_probe_source":
                        return {
                            "ok": True,
                            "result": {
                                "compName": "Main Comp",
                                "compFps": 24.0,
                                "compStartTime": 0.0,
                                "compInPoint": 0.0,
                                "compOutPoint": 0.375,
                                "stretch": 100.0,
                                "layerName": "Precomp 1",
                                "sourceMode": "precomp_passthrough",
                                "isPrecomp": True,
                                "sourcePath": str(v_stepped),
                                "sourceWidth": 240,
                                "sourceHeight": 180,
                                "targetWidth": 480,
                                "targetHeight": 360,
                                "srcStartSec": 0.0,
                                "srcEndSec": 0.375,
                                "innerStartTime": 0.0,
                                "innerStretch": 100.0,
                                "innerTransform": {"scale": [200.0, 200.0], "anchor": [120.0, 90.0], "position": [240.0, 180.0]},
                            },
                        }
                    if lbl == "ae_mask_track_subject":
                        return {"ok": True, "result": {"layer": "Precomp 1", "outputMode": "ae_mask"}}
                    return {"ok": True, "result": {}}

                pc_out = ae_roto_mask.handle_roto_mask_action(
                    {
                        "action": "track_subject",
                        "compName": "Main Comp",
                        "layer": 1,
                        "rect": [80, 70, 140, 240],
                        "fgPoints": [[140, 190]],
                        "bgPoints": [[30, 30]],
                        "propagate": "forward",
                        "engine": "grabcut_flow",
                        "returnInlinePreview": False,
                    },
                    mock_precomp_passthrough,
                )
                self.assertTrue(pc_out["ok"])
                self.assertEqual(pc_out["result"]["sourceMode"], "precomp_passthrough")
                self.assertEqual(pc_out["result"]["layer"], "Precomp 1")
                self.assertEqual(pc_out["result"]["detectedCadence"], "stepped_anime")
                self.assertTrue(pc_out["result"]["deadFrameCompactionApplied"])
                call_labels = [c[0] for c in precomp_calls]
                self.assertIn("ae_mask_probe_source", call_labels)
                self.assertIn("ae_mask_track_subject", call_labels)
                Path(pc_out["result"]["previewPath"]).unlink(missing_ok=True)

                # Complex precomp_render path: exports temp PNGs, tracks, scales to Precomp res, cleans temp dir!
                render_dir_seen = []

                def mock_precomp_render(jsx, **kw):
                    lbl = kw.get("label", "")
                    if lbl == "ae_mask_probe_source":
                        return {
                            "ok": True,
                            "result": {
                                "compName": "Main Comp",
                                "compFps": 24.0,
                                "compStartTime": 0.0,
                                "compInPoint": 0.0,
                                "compOutPoint": 2.0 / 24.0,
                                "stretch": 100.0,
                                "layerName": "Complex Precomp",
                                "sourceMode": "precomp_render",
                                "isPrecomp": True,
                                "targetWidth": 480,
                                "targetHeight": 360,
                            },
                        }
                    if lbl == "ae_mask_render_precomp":
                        import re as _re
                        m = _re.search(r'"frameDir"\s*:\s*"([^"]+)"', jsx)
                        self.assertIsNotNone(m)
                        fdir = Path(m.group(1))
                        render_dir_seen.append(fdir)
                        frames_meta = []
                        for k in range(3):
                            fp = fdir / f"pc_{k:05d}.png"
                            fr = np.full((180, 240, 3), (225, 215, 200), dtype=np.uint8)
                            x = 70 + k * 20
                            cv2.rectangle(fr, (x - 24, 45), (x + 24, 145), (50, 70, 220), -1)
                            cv2.imwrite(str(fp), fr)
                            frames_meta.append({"path": str(fp), "compTime": round(k / 24.0, 5)})
                        return {"ok": True, "result": {"frames": frames_meta}}
                    if lbl == "ae_mask_track_subject":
                        return {"ok": True, "result": {"layer": "Complex Precomp", "outputMode": "ae_mask"}}
                    return {"ok": True, "result": {}}

                pr_out = ae_roto_mask.handle_roto_mask_action(
                    {
                        "action": "track_subject",
                        "compName": "Main Comp",
                        "layer": 1,
                        "rect": [80, 70, 140, 240],
                        "fgPoints": [[140, 190]],
                        "bgPoints": [[30, 30]],
                        "propagate": "forward",
                        "engine": "grabcut_flow",
                        "returnInlinePreview": False,
                    },
                    mock_precomp_render,
                )
                self.assertTrue(pr_out["ok"])
                self.assertEqual(pr_out["result"]["sourceMode"], "precomp_render")
                self.assertEqual(pr_out["result"]["layer"], "Complex Precomp")
                self.assertEqual(pr_out["result"]["originalFrameCount"], 3)
                self.assertEqual(len(render_dir_seen), 1)
                self.assertFalse(render_dir_seen[0].exists())  # temp PNG dir cleaned up!
                Path(pr_out["result"]["previewPath"]).unlink(missing_ok=True)

    def test_nested_undo_group_guard(self):
        # 1. Inner beginUndoGroup / endUndoGroup calls (including nested parens) are stripped to void 0,
        #    while string literals and comments are preserved verbatim!
        raw_user_jsx = """
        // app.beginUndoGroup("commented out")
        /* app.endUndoGroup(); */
        var msg = "app.beginUndoGroup('in string')";
        app.beginUndoGroup("Inner (" + (1 + 2) + ")");
        try {
            var x = 1;
        } finally {
            app.endUndoGroup();
        }
        return msg;
        """
        cleaned, count = server._strip_nested_undo_groups(raw_user_jsx)
        self.assertEqual(count, 2)
        self.assertIn('// app.beginUndoGroup("commented out")', cleaned)
        self.assertIn('/* app.endUndoGroup(); */', cleaned)
        self.assertIn('"app.beginUndoGroup(\'in string\')"', cleaned)
        self.assertIn("void 0;", cleaned)

        # 2. build_wrapped_jsx emits exactly 1 real beginUndoGroup + 1 real endUndoGroup inside finally
        wrapped = server.build_wrapped_jsx(
            'app.beginUndoGroup("Nested"); throw new Error("Object is invalid"); app.endUndoGroup();',
            undo_name="Outer Undo",
            use_cached_prelude=True,
        )
        self.assertEqual(wrapped.count("app.beginUndoGroup("), 1)
        self.assertEqual(wrapped.count("app.endUndoGroup("), 1)
        self.assertIn("finally {", wrapped)
        self.assertIn("__undoOpen = false;", wrapped)

        # 3. ae_execute_jsx hoists raw beginUndoGroup even when undoName="" is passed, while read-only skips undo
        seen_undo = []

        def mock_run(jsx, **kw):
            seen_undo.append(kw.get("undo_name"))
            return {"ok": True, "result": None}

        with unittest.mock.patch.object(server, "run_extendscript", side_effect=mock_run):
            server.handle_tool_call(
                "ae_execute_jsx",
                {"code": 'app.beginUndoGroup("Oops"); app.endUndoGroup();', "undoName": ""},
                profile="full",
            )
            server.handle_tool_call(
                "ae_execute_jsx",
                {"code": "return app.project.numItems;", "undoName": ""},
                profile="full",
            )
        self.assertEqual(seen_undo[0], "MCP Script")
        self.assertEqual(seen_undo[1], "")


if __name__ == "__main__":
    unittest.main()
