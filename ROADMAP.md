# After Effects MCP — Polished Feature Roadmap (`v2.1+`)

## 1. Read & Retime Existing Keyframes *(Done locally)*
- [x] **`ae_get_keyframes`**: Inspect keyframe times, values, interpolation types, and temporal/spatial ease handles on any layer property so the AI can match existing timing and refine user-created animations.
- [x] **`ae_retime_keyframes`**: Shift keyframes in time, reverse keyframe order (instant matching outros), and scale animation duration proportionally.
  - *Polish*: Properly swaps `inEase` and `outEase` handles when reversing keyframes so `easeOut` doesn't flip into `easeIn`, and preserves existing expressions.

## 2. Master Control Rigs & Expressions *(Done locally)*
- [x] **`ae_create_master_controller`**: Auto-create a Controller Null with Slider, Color, and Checkbox Controls (e.g., Primary/Accent Colors, Speed, Glow Intensity) and wire target layer properties to it with expressions.
  - *Polish*: Supports **auto-scanning** the comp (e.g., *"link every layer using `#6366F1` to `Accent Color`"*) so you don't have to manually list layer indices.

## 3. Gradient Fills, Merge Paths & Layer Sequencing *(Done locally)*
- [x] **Gradient Fills/Strokes, Merge Paths, Offset Paths & Round Corners (`ae_add_shape_modifiers`)**: Added `ae_add_shape_modifiers` for existing shape layers AND extended `ae_add_shape_layer` and `ae_add_custom_shape_path` with multi-color linear/radial gradients, Merge Paths (Merge, Add, Subtract, Intersect, Exclude), Offset Paths, and Round Corners.
- [x] **`ae_sequence_layers`**: Automatically stagger/sequence layers back-to-back with optional overlap and crossfade opacity transitions.

## 4. Smart Layout Auditor & Safe-Zone Versioning *(Done locally)*
- [x] **`ae_audit_comp_layout`**: Programmatically check for text/shape clipping outside title-safe margins, unintended overlaps, mismatched frame rates, or uncentered anchor points before rendering.
- [x] **`ae_version_up_project`**: One-command incremental save (`_v001` -> `_v002`) before major edits.

## 5. Intricate Mask & Vector Paths from Images or Ideas *(Done locally)*
- [x] **Shared SVG-to-AE Bezier Parser (`ae_trace_to_paths`, `ae_set_layer_mask`, `ae_add_custom_shape_path`)**: Convert standard SVG path strings (`M`, `L`, `H`, `V`, `C`, `S`, `Q`, `T`, `A`, `Z`) and `.svg` files into After Effects `Shape` objects (`vertices`, `inTangents`, `outTangents`, `closed`) for **both** `ae_set_layer_mask` and `ae_add_custom_shape_path`.
- [x] **Image-to-Mask Contour Tracer**: Trace alpha channels, silhouettes, or high-contrast line art from PNG/JPG/WebP images into simplified, smooth cubic-Bezier masks or shape layers.
  - *Polish*: Includes `simplifyTolerance` & `smoothness` parameters to prevent laggy vertex counts, and automatically orders outer `ADD` masks above inner `SUBTRACT` hole masks (with Even-Odd + Exclude Merge Paths on Shape Layers).

## 6. AI Layer-Namer & Color-Coder *(Done locally)*
- [x] **`ae_name_my_mess`**: Inspect unnamed/messy layers (`Shape Layer 47`, `Null 12`, `Adjustment Layer 3 (2)`) by their contents, text, position, size, and applied effects, then rename them cleanly (e.g., `BG_Dark_Gradient`, `Hero_Title_Text`, `Polish_DeepGlow_Adj`) and assign consistent After Effects label colors by role.
  - *Polish*: **Expression-safe**—detects `thisComp.layer("...")` references across the comp and either updates expression references automatically or skips referenced layers so nothing breaks.

## 7. Timeline Pixel Art ("Bad Apple!!") *(On-Demand Fun Mode — Done locally)*
- [x] **`ae_timeline_pixel_art`**: Convert a low-res black-and-white image, animated GIF, or built-in monochrome animation into timeline layer bars (`timeline_bars` using zero-clutter Shape Layers) or an animated vector grid (`comp_grid`).
- **Safety Rules**:
  - **Only run when explicitly prompted** by the user.
  - **Always generate inside a brand-new isolated composition**—never modify, overwrite, or disturb the user's original/active composition.

## 8. 3D Depth-Aware Parallax Scene Builder *(Done locally)*
- [x] **`ae_3d_parallax_scene`**: Push layers to custom Z-depths and mathematically compensate Scale (`100 * (zoom + z) / zoom`) so the starting frame stays identical, with optional Depth of Field.
- **UX & Polish**:
  - **Ask the user first** whether they want to keyframe the 3D Camera themselves or have the AI Agent animate the camera keyframes for them.
  - Reuses an existing Camera if one is already in the comp, and scales existing keyframed layers proportionally instead of overwriting keyframes.

## 9. 3D Carousel, Helix, Tunnel & Sphere Layouts *(Done locally)*
- [x] **`ae_3d_spatial_layout`**: Arrange layers into a 3D Ring/Carousel, Helix/Spiral, Fly-Through Tunnel, or Sphere parented to a central 3D Orbit Null.
- **Single-Layer & Cleanliness Polish**:
  - Supports **one single layer** (auto-duplicated `N` times) or multiple existing layers.
  - Optional `precompose` (with Collapse Transformations) or `shySubLayers` so the main timeline stays tidy.

## 10. Pure 3D Geometry Builder from Layers *(No C4D Renderer — Done locally)*
- [x] **`ae_3d_shape_builder`**: Construct clean 3D geometric objects (cube, rectangular box, pyramid, prism, cylinder, 3D room/corridor, etc.) purely out of After Effects 3D Shape/Solid layers parented to a 3D Control Null.
- **Rules & Polish**:
  - Uses standard Classic 3D layers (**without** switching to the Cinema 4D renderer).
  - Keeps styling clean/minimal by default—no unsolicited neon, glow, or heavy effects unless requested.
  - Optional `precompose` (Collapse Transformations) / `shySubLayers` for clean timelines, plus optional subtle **auto-shading** (darkening side/bottom faces slightly so 3D depth reads clearly).

## 11. Procedural Text "Magnetic Repel" Field Effector *(Done locally)*
- [x] **`ae_text_field_effector`**: Create a Controller Null (`Effector Null`) and wire a Text Layer's **Expression Selector** (`ADBE Text Expressible Selector`) to the distance between each character and the Null—so dragging or animating the Null pushes, scales, rotates, or scatters individual letters away procedurally.
- *Polish*: Includes **Falloff Radius**, **Push Strength**, **Scale Boost %**, **Max Rotation**, **Smooth Ease**, and **Repel / Attract** sliders on the Effector Null (with overshoot clamping), plus an optional `decomposePerCharacter` mode for 100% pixel-accurate multi-line physics.

## 12. Slider-Driven Pie & Donut Chart Generator *(Done locally)*
- [x] **`ae_create_pie_chart`**: Build a 100% native, self-balancing Pie or Donut Chart using Shape Layers, **Trim Paths**, and a **Master Controller Null** with per-slice **Slider Controls** and **Color Controls**.
- **Features**:
  - **Auto-Normalizing Slices**: Changing any slice slider automatically resizes and rotates all other slices to total 100% with no gaps or overlaps.
  - **Global Controls**: `Completion %` slider for 1-click draw-on animation, `Radius`, `Donut Thickness %` (pie vs. donut mode), and `Slice Gap`.
  - **Auto-Updating Labels**: Optional dynamic text labels (`Source Text` expression) that display live percentages and follow each slice's midpoint angle or sit in a clean legend.

## 13. Proximity Effector / Distance Falloff Rig *(Done locally)*
- [x] **`ae_setup_proximity_effector`**: Build a `Center Null` + `Controller Null` scroll/focus rig where target shapes, UI cards, or layers automatically scale, fade, or pop in Z-depth based on their distance to `Center Null` (`toComp()` / `toWorld()`).
- **Features**:
  - **Live Slider Controls on `Center Null`**: `Max Distance` (auto-scaled to comp resolution), `Min/Max Scale %`, `Min/Max Opacity %`, optional `Z-Depth Pop` / `Blur Falloff`, and `Smooth Ease` (`ease()`) vs. `Linear` (`linear()`) curve toggle.
  - **Auto-Parent & Space**: Automatically parents target layers to `Controller Null` with optional vertical/horizontal spacing so scrolling `Controller Null` immediately drives the focus effect.

## 14. 2D/3D Billboard Orbit Rig *(Done locally)*
- [x] **`ae_setup_orbit_rig`**: Orbit a set of images, cards, or layers around a center object (or `Orbit Center Null`) while keeping every orbiting layer **upright and facing the camera** (`billboard` / counter-rotation).
- **Features**:
  - **2D Mode ("Ferris Wheel" Orbit)**: Arranges layers on a circle or ellipse (`Radius X` / `Radius Y`) parented to `Orbit Center Null` with automatic counter-rotation expressions so items stay upright.
  - **3D Mode ("Billboard" 3D Orbit)**: Arranges 3D layers on a flat or tilted 3D ring passing in front of and behind the center object, using `Orient Towards Camera` (or 3D counter-rotation) plus optional depth-based opacity/blur falloff.
  - **Live Slider Controls**: `Orbit Angle / Speed`, `Radius X / Y`, `Orbit Tilt`, and `Billboard (Face Camera)` toggle.
