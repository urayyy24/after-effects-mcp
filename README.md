# Adobe After Effects MCP Server (v2.2)

A zero-dependency Python **Model Context Protocol (MCP)** server with a fast, hardened **MCP Bridge v2.2** CEP panel for controlling **Adobe After Effects** (2021–2026 on Windows) from AI assistants such as **Antigravity**, **Claude Desktop**, **Claude Code**, and **Cursor**.

### What's New in v2.2
- **21.6× smaller bridge payloads & zero-block `/ping`**: One-time `$.global` ExtendScript prelude caching (`12.5 KB → 580 B/call`), persistent HTTP keep-alive, and zero-disk-I/O token checks.
- **Multi-step `ae_batch` fusion**: Pass `steps: [{tool, args}, ...]` to `ae_execute_jsx` (or `ae_batch`) to fuse up to 60 steps into **1 AE round trip** and **1 Undo Group**.
- **Lighter After Effects rendering**: Native C++ `setValuesAtTimes()` keyframe/marker batching, baked static 3D `lookAt()` orientations, GPU Fast Box Blur (`ADBE Box Blur2`), draft-resolution previews, **`ae_animate(action="bake_expressions")`**, and **`ae_comp(action="optimize_render")`**.
- **Redesigned MCP Bridge v2.2 panel**: Clean, harness-neutral UI (**Window → Extensions → MCP Bridge**) with a searchable grouped **Tools** browser, click-to-copy example prompts, zero-lag active comp auto-detection, and a **Logs** tab.
- **5.4× faster Anime Mask Tracking Add-on**: Dead-frame compaction, OpenCV `DISOpticalFlow`, seed/tracking ROI cropping, work-resolution parallel contours, streaming GPU `h264_nvenc` matte export, and `--gpu` DirectML ONNX support.

### 3 Token-Optimized Versions (Single Unified Codebase)
Choose the tier that fits your workflow and context budget (all 3 share the same CEP Bridge and receive every bug fix automatically):

| Profile | Entrypoint / Flag | Tools | Est. Schema Tokens | Included Capabilities |
| :--- | :--- | :---: | :---: | :--- |
| **Lightweight** | `server_lightweight.py` (`--profile lightweight`) | **10** | **~1.8k** *(−91%)* | Core project, comps, basic 2D layers (solid/text/shape/null), transforms, keyframes/expressions, basic effects & masks, frame capture, fused `ae_batch` & raw JSX. |
| **Normal** | `server_normal.py` (`--profile normal`) | **16** | **~5.2k** *(−74%)* | Everything in Lightweight + **basic 3D** (3D layers, Camera, Light, `ae_camera_rig`) + **`optimize_render`**, **`bake_expressions`**, motion presets, Flow Bezier curves, keyframe retiming, text animators & magnetic field effector, gradients/boolean modifiers, SVG/image Bezier tracer, pie/donut charts, proximity effector, 2D orbit rig, master controllers, audio, BPM markers, storyboard, layout audit, auto-namer, `.ffx` presets & ScriptUI panels. |
| **Full** | `server_full.py` / `server.py` (`--profile full`) | **18** | **~6.0k** *(−70%)* | Everything in Normal + **complex Classic-3D builders** (`ae_3d_scene`: parallax scene, 3D spatial layouts, pure Classic-3D shape builder), **3D billboard orbit**, and on-demand isolated-comp **Timeline Pixel Art** (`ae_timeline_pixel_art`). Covers 100% of all 69 underlying capabilities. |

- **Live MCP Resources** (`ae://project/summary`, `ae://comp/active`, `ae://installed/inventory`) & **5 Workflow Prompts** (`normal`/`full`).
- **Inline Image Vision**: `ae_preview_render` (`capture_frame` & `storyboard`) returns base64 PNG previews directly inside MCP responses.

---

## Quick Setup (Windows)

See **[INSTALL.md](INSTALL.md)** for the full step-by-step **Manual Install** and **AI Agent 1-Prompt Install** guides.

### Fastest Way: Install with an AI Agent
Paste this into **Antigravity**, **Claude Code**, or **Cursor** *(swap `Normal` for `Lightweight` or `Full` if preferred)*:

```text
Install https://github.com/urayyy24/after-effects-mcp on my Windows PC using the Normal version (server_normal.py): download the repo, optionally run `pip install -r requirements.txt`, run `python install.py`, add `after-effects` to my MCP config pointing to `server_normal.py`, and run `python -W error -m unittest discover -s tests -v` to verify.
```

### Manual Quick Install
### Prerequisites
- **Adobe After Effects** (2021–2026; auto-detected in `C:\Program Files\Adobe\Adobe After Effects *`, or set `AE_SUPPORT_DIR`)
- **Python 3.10+** (no required third-party packages)
- *(Optional)* `Pillow` (`pip install -r requirements.txt`) for stitched storyboard contact sheets, image-to-mask contour tracing, and inline image resizing

### Installation

1. **Clone or download this repository**
   ```bash
   git clone https://github.com/urayyy24/after-effects-mcp.git
   cd after-effects-mcp
   ```

2. **(Optional) Install Pillow for storyboards & image tracing**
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
   Pick `server_lightweight.py`, `server_normal.py`, or `server_full.py` in your MCP config:
   ```json
   {
     "mcpServers": {
       "after-effects": {
         "command": "python",
         "args": ["C:\\path\\to\\after-effects-mcp\\server_normal.py"]
       }
     }
   }
   ```

### Optional Environment Variables
| Variable | Purpose |
| :--- | :--- |
| `AE_MCP_PROFILE` | Select profile: `lightweight`, `normal`, or `full` (default: `full`). Or run `server_lightweight.py` / `server_normal.py` / `server_full.py` directly. |
| `AE_SUPPORT_DIR` | Override the auto-detected `Support Files` directory containing `AfterFX.exe` and `aerender.exe`. |
| `AE_MCP_BRIDGE_URL` | Override the default bridge URL (`http://127.0.0.1:8765`). |
| `AE_MCP_AUTH_TOKEN` | Provide an explicit 32+ char shared token instead of the auto-generated file in `%LOCALAPPDATA%\AntigravityAEMCP\bridge_token.txt`. |

---

## Merged Tool Reference (18 Tools Covering All 69 Capabilities)

### Core Tools (Lightweight, Normal & Full)
- `ae_project` — `status`, `launch`, `info`, `create`, `open`, `save`, `import_footage` *(+ `version_up`, `organize`, `undo_cache` in Normal/Full)*.
- `ae_comp` — `list`, `create`, `details`, `modify` *(+ `time_playback`, `markers`/BPM beat-grid, `audit` layout checker, `optimize_render` in Normal/Full)*.
- `ae_add_layer` — `solid`, `text`, `shape`, `null` *(+ `camera`, `light`, `custom_path` with SVG/image/gradients/modifiers, `item` in Normal/Full)*.
- `ae_layer` — `modify`, `delete`, `duplicate`, `moveToBeginning`, `moveToEnd`, `precompose`, `center_anchor`, `properties` *(+ `batch`, `align`, `sequence`, `name_my_mess` expression-safe auto-namer in Normal/Full)*.
- `ae_transform` — Static transforms (2D in Lightweight; 2D + basic 3D `rotationX`/`rotationY`/`orientation` in Normal/Full).
- `ae_animate` — `set_keyframes`, `get_keyframes`, `set_expression` *(+ `retime`, `motion_preset`, `bezier`, `ease_and_wizz`, `bake_expressions` in Normal/Full)*.
- `ae_effect` — `apply` (fuzzy-matched native & third-party plugins), `list`, `set`, `toggle`, `remove`, `reorder`, `copy_to` *(+ `.ffx` `preset` in Normal/Full)*.
- `ae_mask` — Rectangle, ellipse, or custom polygon masks *(+ `svgPath`, `svgFilePath`, `imagePath` contour tracer with auto `ADD`/`SUBTRACT` hole ordering in Normal/Full)*.
- `ae_preview_render` — `capture_frame` (draft-res inline vision PNG), `render` (Render Queue or headless `aerender.exe`) *(+ `storyboard` contact sheet, `render_queue` in Normal/Full)*.
- `ae_execute_jsx` — Run custom ES3 ExtendScript (`code`) OR fuse a multi-step `steps` batch (`ae_batch`) into 1 AE round trip & 1 Undo Group.

### Motion Design, Rigs & Basic 3D (Normal & Full)
- `ae_text` — `style` (responsive auto-background box), `animator` (Range Selector), `decompose` (chars/words/lines), `field_effector` (procedural Magnetic Repel/Attract null).
- `ae_shape` — `modifiers` (Gradient Fill/Stroke, Merge Paths, Offset Paths, Round Corners) & `trace_to_paths` (shared SVG & raster image Bezier tracer).
- `ae_scripts` — `list_installed` (scripts, ScriptUI panels, presets, plugins, live `app.effects`) & `run` (`.jsx`/`.jsxbin`).
- `ae_audio` — Layer dB levels, fade-in/fade-out, mute/unmute, and *Convert Audio to Keyframes*.
- `ae_rigs` — `master_controller`, `pie_chart` (self-balancing slider pie/donut), `proximity_effector` (scroll/focus distance rig), `orbit` (`2d` Ferris-Wheel in Normal; `2d` & `3d` Billboard in Full).
- `ae_camera_rig` — Basic 3D Camera + 3D Orbit Null rig with Depth of Field and smooth dolly/orbit animation.

### Complex Classic-3D & On-Demand Extras (Full Only)
- `ae_3d_scene` — `parallax_scene` (scale-compensated Z-depth parallax — asks user first for `cameraMode: "self"|"ai"`), `spatial_layout` (`ring`/`helix`/`tunnel`/`sphere`, multi-layer or single-layer duplicate), `shape_builder` (pure Classic-3D `cube`/`box`/`pyramid`/`triangular_prism`/`cylinder`/`room`/`corridor` without C4D renderer or unsolicited glow).
- `ae_timeline_pixel_art` — On-demand "Bad Apple!!" Timeline pixel art (`timeline_bars` or `comp_grid`), strictly on request and always created inside a brand-new isolated composition.

### Optional Add-ons (Download / Install Only What You Need)
- **[Anime Mask Tracking Add-on](addons/anime-mask/README.md)** (`addons/anime-mask/`) — optional subject-targeted, every-frame mask tracking & propagation tuned for **anime cel animation** (3-phase dead-frame compaction, OpenCV `DISOpticalFlow`, ink-line edge snapping, work-res parallel contours, streaming GPU `h264_nvenc` matte export, and optional DirectML/CUDA GPU ONNX support).
  - Install: `python addons/anime-mask/install_addon.py` *(add `--gpu` for DirectML/CUDA ONNX, or `python install.py --with-anime-mask`)*
  - Disable without deleting: set env `AE_MCP_DISABLE_ADDONS=anime-mask` *(auto-shrinks `ae_mask` schema to save tokens)*
  - Uninstall: delete `addons/anime-mask/`

---

## Running Tests

```bash
python -W error -m unittest discover -s tests -v
```

## License

MIT License — see [LICENSE](LICENSE).
