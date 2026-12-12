#!/usr/bin/env python3
"""Automated security, schema, protocol, and JSX generation tests for after-effects-mcp."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_DIR))

import ae_extensions  # noqa: E402
import server  # noqa: E402


class TestAfterEffectsMCP(unittest.TestCase):
    def test_tool_registry_integrity(self):
        names = [t["name"] for t in server.TOOLS]
        self.assertEqual(len(names), len(set(names)), "Duplicate tool names found")
        self.assertEqual(len(names), 49)
        for tool in server.TOOLS:
            self.assertIn("description", tool)
            self.assertIn("inputSchema", tool)
            self.assertEqual(tool["inputSchema"].get("type"), "object")

    def test_mcp_protocol_endpoints(self):
        init = server.handle_jsonrpc_request({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05"},
        })
        self.assertEqual(init["result"]["serverInfo"]["version"], "2.0.1")
        self.assertIn("resources", init["result"]["capabilities"])
        self.assertIn("prompts", init["result"]["capabilities"])

        tlist = server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(len(tlist["result"]["tools"]), 49)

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
        self.assertIn("isValidHost", html, "Bridge must validate Host header against DNS rebinding")
        self.assertIn("MAX_BODY_BYTES", html, "Bridge must enforce request body size cap")
        self.assertNotIn("return JSON.stringify({ ver: app.version", html, "ExtendScript probe must be pure ES3 (no JSON.stringify)")
        self.assertTrue(hasattr(server, "AFTERFX_COM"), "Server must define AfterFX.com non-minimizing CLI fallback")

    def test_security_script_and_preset_extension_validation(self):
        res_bad_script = server.handle_tool_call("ae_run_installed_script", {"scriptName": r"C:\Windows\System32\calc.exe"})
        self.assertFalse(res_bad_script["ok"])
        self.assertIn(".jsx", res_bad_script["error"])

        res_bad_preset = server.handle_tool_call("ae_apply_preset", {"layer": 1, "presetNameOrPath": r"C:\Windows\System32\calc.exe"})
        self.assertFalse(res_bad_preset["ok"])
        self.assertIn(".ffx", res_bad_preset["error"])

    def test_no_personal_paths_or_secrets(self):
        files_to_scan = [
            REPO_DIR / "server.py",
            REPO_DIR / "ae_extensions.py",
            REPO_DIR / "install.py",
            REPO_DIR / "README.md",
            REPO_DIR / "cep-bridge" / "index.html",
            REPO_DIR / "cep-bridge" / "CSXS" / "manifest.xml",
        ]
        pii_pattern = re.compile(r"C:[\\/]+Users[\\/]+[A-Za-z0-9._-]+|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}")
        for fp in files_to_scan:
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


if __name__ == "__main__":
    unittest.main()
