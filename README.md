# Adobe After Effects MCP Server (v2.0)

A zero-dependency Python **Model Context Protocol (MCP)** server with a hardened **CEP HTTP Bridge** for controlling **Adobe After Effects** (2021–2026 on Windows) from AI assistants such as **Antigravity**, **Claude Desktop**, and **Cursor**.

- **49 MCP Tools** covering compositions, layers, typography, kinetic text animators, custom Bezier vector paths, 16 studio motion presets, Flow-style cubic-bezier speed-graph curves, 3D camera rigs, BPM beat-grid markers, audio fades & audio-to-keyframes, effect management with smart third-party plugin resolution, project auto-organization, Render Queue templates, storyboard contact sheets, and installed scripts/presets (`Ease and Wizz`, `DecomposeText`, `.ffx` presets, ScriptUI panels).
- **3 Live MCP Resources** (`ae://project/summary`, `ae://comp/active`, `ae://installed/inventory`).
- **5 Workflow MCP Prompts** (`create_kinetic_title`, `create_lower_third`, `create_social_reel`, `polish_comp_with_plugins`, `audit_and_organize_project`).
- **Inline Image Vision**: `ae_capture_frame` and `ae_capture_storyboard` return base64 PNG previews directly inside MCP responses so vision-capable AI assistants can verify layout and animation frames immediately.

---

## Architecture & Security

1. **Authenticated Local CEP HTTP Bridge (`127.0.0.1:8765`)**:
   - Bundled in [`cep-bridge/`](cep-bridge/) and installed to `%APPDATA%\Adobe\CEP\extensions\com.antigravity.ae-mcp`.
   - Starts automatically in the background when After Effects opens, with an optional live dashboard panel under **Window > Extensions > Antigravity MCP Bridge**.
   - **Hardened against browser CSRF & DNS rebinding**:
     - Binds strictly to loopback (`127.0.0.1`).
     - Rejects any request containing an `Origin` header (`403 Forbidden`) and omits CORS headers.
     - Validates the `Host` header strictly (`127.0.0.1:8765` or `localhost:8765`).
     - Requires a per-user 256-bit random token (`X-AE-MCP-Token`) stored with user-only ACLs in `%LOCALAPPDATA%\AntigravityAEMCP\bridge_token.txt` and verified with constant-time comparison (`crypto.timingSafeEqual`).
     - Caps request payloads at 2 MB (`413 Payload Too Large`).
2. **CLI Fallback Transport (`AfterFX.exe -r`)**:
   - Automatically used if the CEP HTTP bridge is not yet active.
3. **Headless Renderer (`aerender.exe`)**:
   - Supports background rendering via `ae_render_comp` with `useAerender: true`.

---

## Quick Setup (Windows)

### Prerequisites
- **Adobe After Effects** (2021–2026; auto-detected in `C:\Program Files\Adobe\Adobe After Effects *`, or set `AE_SUPPORT_DIR`)
- **Python 3.10+** (no required third-party packages)
- *(Optional)* `Pillow` (`pip install -r requirements.txt`) for stitched storyboard contact sheets and automatic inline image resizing

### Installation

1. **Clone this repository**
   ```bash
   git clone https://github.com/Ray-Syamdra/after-effects-mcp.git
   cd after-effects-mcp
   ```

2. **(Optional) Install Pillow for storyboard contact sheets**
   ```bash
   pip install -r requirements.txt
   ```

3. **Install the CEP Bridge & generate your local auth token**
   ```bash
   python install.py
   ```
   This installs `cep-bridge/` into `%APPDATA%\Adobe\CEP\extensions\com.antigravity.ae-mcp`, enables `PlayerDebugMode = 1` for CSXS 9–15, creates your per-user auth token, and prints your ready-to-paste `mcp_config.json`.

4. **Enable After Effects scripting**
   - Open After Effects -> **Edit > Preferences > Scripting & Expressions**
   - Check **Allow Scripts to Write Files and Access Network**
   - Restart After Effects

5. **Connect to Antigravity / Claude Desktop / Cursor**
   Add the printed configuration to `~/.gemini/config/mcp_config.json` (or your MCP client's config):
   ```json
   {
     "mcpServers": {
       "after-effects": {
         "command": "python",
         "args": ["C:\\path\\to\\after-effects-mcp\\server.py"]
       }
     }
   }
   ```

### Optional Environment Variables
| Variable | Purpose |
| :--- | :--- |
| `AE_SUPPORT_DIR` | Override the auto-detected `Support Files` directory containing `AfterFX.exe` and `aerender.exe`. |
| `AE_MCP_BRIDGE_URL` | Override the default bridge URL (`http://127.0.0.1:8765`). |
| `AE_MCP_AUTH_TOKEN` | Provide an explicit 32+ char shared token instead of the auto-generated file in `%LOCALAPPDATA%\AntigravityAEMCP\bridge_token.txt`. |

---

## Complete Tool Reference (49 Tools)

### App, Project & Organization
- `ae_status` — Check installation, running state, CEP bridge health, and live active comp.
- `ae_launch` — Launch After Effects (optionally opening a `.aep` file).
- `ae_get_project_info` — Inspect project file, color depth, comps, folders, and footage.
- `ae_create_project` / `ae_open_project` / `ae_save_project` — Full project lifecycle.
- `ae_import_footage` — Import video, images, audio, PSD/AI, or image sequences.
- `ae_organize_project` — Auto-sort into numbered folders (`01_Comps`..`05_Solids`), create folders, move items, remove unused footage, or detect missing footage.
- `ae_undo_redo_and_cache` — Trigger native Undo/Redo or purge memory/disk/image caches.

### Compositions & Timeline
- `ae_list_comps` / `ae_create_comp` / `ae_get_comp_details` / `ae_modify_comp`
- `ae_manage_markers` — List, add, batch-add, clear, or auto-generate **BPM beat-grid markers** on comps or layers.
- `ae_set_time_and_playback` — Move CTI playhead, set work area, toggle Motion Blur, Frame Blending, Shutter Angle, Collapse Transformations, Time Remapping, or split layers cleanly at a timestamp.

### Layers, Layout & Typography
- `ae_add_solid_layer` / `ae_add_text_layer` / `ae_add_shape_layer` / `ae_add_null_camera_light` / `ae_add_item_to_comp`
- `ae_add_custom_shape_path` — Custom Bezier vector paths with Round/Dashed Strokes, Trim Paths, Wiggle Paths, and Repeater.
- `ae_set_text_style` — Update existing text typography + optionally attach an expression-driven **auto-sizing background box/pill**.
- `ae_add_text_animator` — Native AE Text Animators (Range Selector per character/word/line with smooth ramp & easing).
- `ae_center_anchor_point` — Reposition Anchor Point to any of 9 bounding-box points without moving the layer visually.
- `ae_align_and_distribute` — Align layers to comp/selection or distribute evenly horizontally, vertically, or in a grid.
- `ae_modify_layer` — Timing, switches, parenting, blending modes, track mattes, duplicate/delete/reorder.
- `ae_set_layer_mask` — Rectangle, ellipse, or custom polygon masks with feather, opacity, expansion, and mode.
- `ae_batch_set_layer_properties` — Batch-update transforms/blend/3D across layers + time staggering.
- `ae_precompose_layers` — Pre-compose layers into a nested composition.

### Animation, 3D Rigging, Audio & Effects
- `ae_set_transform` / `ae_set_keyframes` / `ae_set_expression`
- `ae_apply_motion_preset` — 16 ready-to-use motion presets (`pop_in`, `pop_out`, `fade_in`, `fade_out`, `slide_in_*`, `zoom_in_blur`, `spin_in`, `bounce_drop`, `float_idle`, `pulse_idle`, `glitch_flicker`, `typewriter`, `trim_draw_on`).
- `ae_apply_bezier_curve` — Flow-style cubic-bezier speed-graph easing (`easeOutExpo`, `easeInOutQuint`, `snappy`, `smooth`, `dramatic`, or custom `[x1, y1, x2, y2]`).
- `ae_setup_camera_rig` — One-call 3D Camera + 3D Orbit Null rig with Depth of Field and dolly/orbit/pan animation.
- `ae_manage_audio` — Mute/unmute, dB levels, smooth fade-in/fade-out keyframes, or *Convert Audio to Keyframes*.
- `ae_apply_effect` — Apply native or installed third-party effects with **automatic fuzzy matching** against `app.effects`.
- `ae_manage_effects` — List, update parameters, toggle enabled, reorder, copy to another layer, or remove effects.
- `ae_get_layer_properties` — Inspect full layer property trees.

### Installed Scripts, Presets & Plugins
- `ae_list_installed_scripts_and_plugins` — Scan installed scripts, ScriptUI panels, presets, CEP extensions, and live `app.effects`.
- `ae_run_installed_script` — Pre-select layers and run/open any installed `.jsx`/`.jsxbin` script or ScriptUI panel.
- `ae_apply_ease_and_wizz` — Headlessly apply Ease and Wizz curves directly to keyframed properties.
- `ae_decompose_text` — Headlessly split text layers into Characters, Words, or Lines layers.
- `ae_apply_preset` — Apply `.ffx` animation presets to any layer.

### Visual Preview, Rendering & Custom ExtendScript
- `ae_capture_frame` — Capture a frame to PNG + return it inline for visual inspection.
- `ae_capture_storyboard` — Capture multiple frames across the timeline and stitch a timestamp-labeled contact sheet PNG with inline vision preview.
- `ae_render_comp` — Render via Render Queue or headless `aerender.exe`.
- `ae_render_queue_manage` — List queue items, discover Render Settings & Output Module templates, queue comps with templates, clear, or render.
- `ae_execute_jsx` — Run any custom ExtendScript inside an undo group.

---

## Running Tests

```bash
python -W error -m unittest discover -s tests -v
```

## License

MIT License — see [LICENSE](LICENSE).
