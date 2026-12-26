#!/usr/bin/env python3
"""
Adobe After Effects 2023 MCP Server (v2.1) for Antigravity
==========================================================
Provides 66 comprehensive Model Context Protocol (MCP) tools, 3 live MCP
Resources, and 5 workflow MCP Prompts to inspect, build, animate, trace,
preview, and render compositions in Adobe After Effects 2023 on Windows.

Architecture (Dual-Transport Bridge):
1. Primary Transport (CEP HTTP Bridge on 127.0.0.1:8765):
   Executes ExtendScript inside After Effects in <15ms with zero window focus
   stealing via the bundled `com.antigravity.ae-mcp` CEP extension (with FIFO
   queueing, token auth, and live telemetry/control panel).
2. Fallback Transport (`AfterFX.com -r <temp_script.jsx>`):
   Automatically used whenever the CEP HTTP port is not yet listening. Uses the
   console wrapper with hidden `STARTUPINFO` so After Effects never minimizes.
3. Headless Render Transport (`aerender.exe`):
   Used for background rendering of saved `.aep` compositions.
"""

import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ae_extensions import (
    EXTRA_TOOLS,
    MCP_PROMPTS,
    MCP_RESOURCES,
    encode_image_for_mcp,
    get_prompt_messages,
    handle_extra_tool,
)
from ae_roadmap_tools import ROADMAP_TOOLS, handle_roadmap_tool
from ae_profiles import (
    ANIME_MASK_ADDON_FILE,
    VALID_PROFILES,
    get_profile_tools,
    is_anime_mask_addon_available,
    is_legacy_tool_allowed,
    normalize_profile,
    resolve_merged_tool_call,
)
import importlib.util as _importlib_util

_ANIME_ADDON_MOD = None
_ANIME_ADDON_MTIME: int = -1


def _load_anime_mask_addon():
    """Dynamically load optional addons/anime-mask/ae_roto_mask.py with automatic mtime hot-reload."""
    global _ANIME_ADDON_MOD, _ANIME_ADDON_MTIME
    if not is_anime_mask_addon_available():
        return None
    try:
        cur_mtime = ANIME_MASK_ADDON_FILE.stat().st_mtime_ns
    except OSError:
        cur_mtime = -1
    if _ANIME_ADDON_MOD is not None and cur_mtime == _ANIME_ADDON_MTIME:
        return _ANIME_ADDON_MOD
    spec = _importlib_util.spec_from_file_location("ae_addon_anime_mask", str(ANIME_MASK_ADDON_FILE))
    if spec is None or spec.loader is None:
        return None
    mod = _importlib_util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _ANIME_ADDON_MOD = mod
    _ANIME_ADDON_MTIME = cur_mtime
    return mod

ACTIVE_PROFILE: str = normalize_profile(os.environ.get("AE_MCP_PROFILE", "full"))


def set_active_profile(profile: str) -> str:
    """Switch active MCP profile ('lightweight', 'normal', or 'full')."""
    global ACTIVE_PROFILE
    ACTIVE_PROFILE = normalize_profile(profile)
    return ACTIVE_PROFILE


def get_active_tools(profile: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return the token-optimized merged tool schemas for the active (or specified) profile."""
    return get_profile_tools(profile or ACTIVE_PROFILE)


def get_active_resources(profile: Optional[str] = None) -> List[Dict[str, Any]]:
    p = normalize_profile(profile or ACTIVE_PROFILE)
    if p == "lightweight":
        return [r for r in MCP_RESOURCES if r.get("uri") != "ae://installed/inventory"]
    return MCP_RESOURCES


def get_active_prompts(profile: Optional[str] = None) -> List[Dict[str, Any]]:
    p = normalize_profile(profile or ACTIVE_PROFILE)
    if p == "lightweight":
        return []
    return MCP_PROMPTS

# ---------------------------------------------------------------------------
# Auto-Discovery, Paths & Per-User Bridge Auth Token
# ---------------------------------------------------------------------------

def discover_ae_support_dir() -> Path:
    """Locate the Adobe After Effects Support Files directory on Windows."""
    env_override = os.environ.get("AE_SUPPORT_DIR")
    if env_override:
        return Path(env_override)
    adobe_root = Path(r"C:\Program Files\Adobe")
    preferred_years = ["2026", "2025", "2024", "2023", "2022", "2021"]
    for yr in preferred_years:
        cand = adobe_root / f"Adobe After Effects {yr}" / "Support Files"
        if (cand / "AfterFX.exe").exists():
            return cand
    if adobe_root.exists():
        for entry in sorted(adobe_root.glob("Adobe After Effects *"), reverse=True):
            cand = entry / "Support Files"
            if (cand / "AfterFX.exe").exists():
                return cand
    return adobe_root / "Adobe After Effects 2023" / "Support Files"


def get_user_ae_version_dirs() -> List[Path]:
    """Return all user-scoped After Effects version folders under %APPDATA%."""
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return []
    ae_user_root = Path(appdata) / "Adobe" / "After Effects"
    if not ae_user_root.exists():
        return []
    return [
        p for p in sorted(ae_user_root.iterdir(), reverse=True)
        if p.is_dir() and p.name.lower() != "logs"
    ]


def get_token_file_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "AntigravityAEMCP"
    base.mkdir(parents=True, exist_ok=True)
    return base / "bridge_token.txt"


_TOKEN_CACHE: Tuple[Optional[str], int, Optional[str]] = (None, -1, None)


def get_or_create_bridge_token() -> str:
    """Load or generate a per-user 256-bit shared secret (mtime-cached in memory)."""
    global _TOKEN_CACHE
    env_tok = os.environ.get("AE_MCP_AUTH_TOKEN", "").strip()
    if env_tok:
        return env_tok
    tok_path = get_token_file_path()
    try:
        st = tok_path.stat()
        cached_path, cached_mtime, cached_tok = _TOKEN_CACHE
        if cached_tok and cached_path == str(tok_path) and cached_mtime == st.st_mtime_ns:
            return cached_tok
        existing = tok_path.read_text(encoding="utf-8", errors="ignore").strip()
        if len(existing) >= 32:
            _TOKEN_CACHE = (str(tok_path), st.st_mtime_ns, existing)
            return existing
    except FileNotFoundError:
        pass
    token = secrets.token_hex(32)
    tok_path.write_text(token, encoding="utf-8")
    # Best-effort restrict file permissions to current user on Windows
    try:
        user = os.environ.get("USERNAME", "")
        if os.name == "nt" and user:
            subprocess.run(
                ["icacls", str(tok_path), "/inheritance:r", "/grant:r", f"{user}:(R,W)"],
                capture_output=True,
                timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            os.chmod(tok_path, 0o600)
    except Exception:
        pass
    try:
        _TOKEN_CACHE = (str(tok_path), tok_path.stat().st_mtime_ns, token)
    except Exception:
        _TOKEN_CACHE = (str(tok_path), -1, token)
    return token


AE_SUPPORT_DIR = discover_ae_support_dir()
AFTERFX_EXE = AE_SUPPORT_DIR / "AfterFX.exe"
AFTERFX_COM = AE_SUPPORT_DIR / "AfterFX.com"
AERENDER_EXE = AE_SUPPORT_DIR / "aerender.exe"
CEP_BRIDGE_URL = os.environ.get("AE_MCP_BRIDGE_URL", "http://127.0.0.1:8765")
IPC_TEMP_DIR = Path(tempfile.gettempdir()) / "antigravity_ae_mcp"
IPC_TEMP_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Core ExtendScript (ES3) Runtime Prelude
# ---------------------------------------------------------------------------

JSX_PRELUDE = r"""
function __agyEscapeStr(str) {
    return String(str)
        .replace(/\\/g, "\\\\")
        .replace(/"/g, '\\"')
        .replace(/\r/g, "\\r")
        .replace(/\n/g, "\\n")
        .replace(/\t/g, "\\t");
}

function __agyToJson(val, depth) {
    if (depth === undefined) depth = 0;
    if (depth > 12) return '"[MaxDepth]"';
    if (val === null || val === undefined) return "null";
    var t = typeof val;
    if (t === "number") {
        return isFinite(val) ? String(val) : "null";
    }
    if (t === "boolean") {
        return val ? "true" : "false";
    }
    if (t === "string") {
        return '"' + __agyEscapeStr(val) + '"';
    }
    if (val instanceof Array || (val && typeof val.length === "number" && typeof val !== "string" && typeof val !== "function" && !(val instanceof Object && val.reflect && val.reflect.name === "File"))) {
        var arrParts = [];
        for (var i = 0; i < val.length; i++) {
            arrParts.push(__agyToJson(val[i], depth + 1));
        }
        return "[" + arrParts.join(",") + "]";
    }
    if (t === "object") {
        if (val instanceof File || val instanceof Folder) {
            return '"' + __agyEscapeStr(val.fsName) + '"';
        }
        var objParts = [];
        for (var k in val) {
            if (val.hasOwnProperty(k)) {
                var v = val[k];
                if (typeof v !== "function") {
                    objParts.push('"' + __agyEscapeStr(k) + '":' + __agyToJson(v, depth + 1));
                }
            }
        }
        return "{" + objParts.join(",") + "}";
    }
    return '"' + __agyEscapeStr(String(val)) + '"';
}

function __agyNormalizeColor(c, fallback) {
    if (!c) return fallback || [1, 1, 1];
    if (typeof c === "string") {
        var hex = c.replace(/^#/, "").replace(/\s+/g, "");
        if (hex.length === 3) {
            hex = hex.charAt(0) + hex.charAt(0) + hex.charAt(1) + hex.charAt(1) + hex.charAt(2) + hex.charAt(2);
        }
        if (hex.length >= 6) {
            var r = parseInt(hex.substring(0, 2), 16) / 255.0;
            var g = parseInt(hex.substring(2, 4), 16) / 255.0;
            var b = parseInt(hex.substring(4, 6), 16) / 255.0;
            return [r, g, b];
        }
        return fallback || [1, 1, 1];
    }
    if (c instanceof Array && c.length >= 3) {
        var rVal = Number(c[0]);
        var gVal = Number(c[1]);
        var bVal = Number(c[2]);
        if (rVal > 1.0 || gVal > 1.0 || bVal > 1.0) {
            return [rVal / 255.0, gVal / 255.0, bVal / 255.0];
        }
        return [rVal, gVal, bVal];
    }
    return fallback || [1, 1, 1];
}

function __agyFindComp(nameOrId) {
    if (!app.project) {
        app.newProject();
    }
    if (nameOrId !== undefined && nameOrId !== null && nameOrId !== "") {
        var numId = Number(nameOrId);
        for (var i = 1; i <= app.project.numItems; i++) {
            var it = app.project.item(i);
            if (it instanceof CompItem) {
                if (it.name === String(nameOrId) || (!isNaN(numId) && it.id === numId)) {
                    return it;
                }
            }
        }
        throw new Error("Composition not found: " + nameOrId);
    }
    if (app.project.activeItem && (app.project.activeItem instanceof CompItem)) {
        return app.project.activeItem;
    }
    var lastComp = null;
    for (var j = 1; j <= app.project.numItems; j++) {
        var item = app.project.item(j);
        if (item instanceof CompItem) {
            lastComp = item;
        }
    }
    if (lastComp) return lastComp;
    throw new Error("No active composition found. Create a composition first or pass compName.");
}

function __agyFindLayer(comp, layerIdentifier) {
    if (layerIdentifier === undefined || layerIdentifier === null || layerIdentifier === "") {
        if (comp.selectedLayers && comp.selectedLayers.length > 0) {
            return comp.selectedLayers[0];
        }
        if (comp.numLayers > 0) {
            return comp.layer(1);
        }
        throw new Error("No layers in composition '" + comp.name + "'.");
    }
    if (typeof layerIdentifier === "number" || (/^\d+$/.test(String(layerIdentifier)))) {
        var idx = parseInt(layerIdentifier, 10);
        if (idx >= 1 && idx <= comp.numLayers) {
            return comp.layer(idx);
        }
    }
    var byName = comp.layer(String(layerIdentifier));
    if (byName) return byName;
    for (var i = 1; i <= comp.numLayers; i++) {
        if (comp.layer(i).name.toLowerCase() === String(layerIdentifier).toLowerCase()) {
            return comp.layer(i);
        }
    }
    throw new Error("Layer '" + layerIdentifier + "' not found in composition '" + comp.name + "'.");
}

function __agyClassifyLayer(layer) {
    if (layer instanceof CameraLayer) return "Camera";
    if (layer instanceof LightLayer) return "Light";
    if (layer instanceof TextLayer) return "Text";
    if (layer instanceof ShapeLayer) return "Shape";
    if (layer.nullLayer) return "Null";
    if (layer.adjustmentLayer) return "Adjustment";
    if (layer instanceof AVLayer) {
        if (layer.source && (layer.source instanceof CompItem)) return "Precomp";
        if (layer.source && layer.source.mainSource && (layer.source.mainSource instanceof SolidSource)) return "Solid";
        return "AVLayer";
    }
    return "Layer";
}

function __agySerializeLayerSummary(layer) {
    var info = {
        index: layer.index,
        name: layer.name,
        type: __agyClassifyLayer(layer),
        enabled: layer.enabled,
        solo: layer.solo,
        shy: layer.shy,
        locked: layer.locked,
        inPoint: Number(layer.inPoint.toFixed(4)),
        outPoint: Number(layer.outPoint.toFixed(4)),
        startTime: Number(layer.startTime.toFixed(4)),
        stretch: layer.stretch,
        parentIndex: layer.parent ? layer.parent.index : null,
        parentName: layer.parent ? layer.parent.name : null,
        label: layer.label
    };
    try {
        info.threeDLayer = Boolean(layer.threeDLayer);
        info.adjustmentLayer = Boolean(layer.adjustmentLayer);
    } catch (_) {}
    try {
        var tr = layer.property("ADBE Transform Group");
        if (tr) {
            info.transform = {
                anchorPoint: tr.property("ADBE Anchor Point") ? tr.property("ADBE Anchor Point").value : null,
                position: tr.property("ADBE Position") ? tr.property("ADBE Position").value : null,
                scale: tr.property("ADBE Scale") ? tr.property("ADBE Scale").value : null,
                rotation: tr.property("ADBE Rotate Z") ? tr.property("ADBE Rotate Z").value : null,
                opacity: tr.property("ADBE Opacity") ? tr.property("ADBE Opacity").value : null
            };
        }
    } catch (_) {}
    try {
        var fxGroup = layer.property("ADBE Effect Parade");
        if (fxGroup && fxGroup.numProperties > 0) {
            var fxList = [];
            for (var e = 1; e <= fxGroup.numProperties; e++) {
                var fx = fxGroup.property(e);
                fxList.push({
                    index: e,
                    name: fx.name,
                    matchName: fx.matchName,
                    enabled: fx.enabled
                });
            }
            info.effects = fxList;
        }
    } catch (_) {}
    return info;
}

function __agySerializeCompSummary(comp) {
    return {
        id: comp.id,
        name: comp.name,
        width: comp.width,
        height: comp.height,
        duration: Number(comp.duration.toFixed(4)),
        frameRate: Number(comp.frameRate.toFixed(4)),
        pixelAspect: comp.pixelAspect,
        bgColor: comp.bgColor,
        numLayers: comp.numLayers,
        workAreaStart: Number(comp.workAreaStart.toFixed(4)),
        workAreaDuration: Number(comp.workAreaDuration.toFixed(4)),
        isActive: (app.project.activeItem === comp)
    };
}

function __agyResolveProperty(layer, propPath) {
    if (!propPath) throw new Error("Property path is required.");
    var shortcuts = {
        "anchorpoint": ["ADBE Transform Group", "ADBE Anchor Point"],
        "anchor point": ["ADBE Transform Group", "ADBE Anchor Point"],
        "transform.anchorpoint": ["ADBE Transform Group", "ADBE Anchor Point"],
        "transform.anchor point": ["ADBE Transform Group", "ADBE Anchor Point"],
        "position": ["ADBE Transform Group", "ADBE Position"],
        "transform.position": ["ADBE Transform Group", "ADBE Position"],
        "xposition": ["ADBE Transform Group", "ADBE Position_0"],
        "yposition": ["ADBE Transform Group", "ADBE Position_1"],
        "zposition": ["ADBE Transform Group", "ADBE Position_2"],
        "scale": ["ADBE Transform Group", "ADBE Scale"],
        "transform.scale": ["ADBE Transform Group", "ADBE Scale"],
        "rotation": ["ADBE Transform Group", "ADBE Rotate Z"],
        "zrotation": ["ADBE Transform Group", "ADBE Rotate Z"],
        "z rotation": ["ADBE Transform Group", "ADBE Rotate Z"],
        "transform.rotation": ["ADBE Transform Group", "ADBE Rotate Z"],
        "xrotation": ["ADBE Transform Group", "ADBE Rotate X"],
        "x rotation": ["ADBE Transform Group", "ADBE Rotate X"],
        "transform.x rotation": ["ADBE Transform Group", "ADBE Rotate X"],
        "yrotation": ["ADBE Transform Group", "ADBE Rotate Y"],
        "y rotation": ["ADBE Transform Group", "ADBE Rotate Y"],
        "transform.y rotation": ["ADBE Transform Group", "ADBE Rotate Y"],
        "orientation": ["ADBE Transform Group", "ADBE Orientation"],
        "transform.orientation": ["ADBE Transform Group", "ADBE Orientation"],
        "opacity": ["ADBE Transform Group", "ADBE Opacity"],
        "transform.opacity": ["ADBE Transform Group", "ADBE Opacity"],
        "sourcetext": ["ADBE Text Properties", "ADBE Text Document"],
        "source text": ["ADBE Text Properties", "ADBE Text Document"],
        "text.source text": ["ADBE Text Properties", "ADBE Text Document"]
    };
    var lower = String(propPath).toLowerCase().replace(/^\s+|\s+$/g, "");
    var segments;
    if (shortcuts[lower]) {
        segments = shortcuts[lower];
    } else {
        segments = String(propPath).split(".");
    }
    var groupAliases = {
        "transform": "ADBE Transform Group",
        "effects": "ADBE Effect Parade",
        "effect": "ADBE Effect Parade",
        "contents": "ADBE Root Vectors Group",
        "text": "ADBE Text Properties",
        "masks": "ADBE Mask Parade",
        "audio": "ADBE Audio Group",
        "light options": "ADBE Light Options Group",
        "camera options": "ADBE Camera Options Group"
    };
    var curr = layer;
    for (var i = 0; i < segments.length; i++) {
        var seg = segments[i].replace(/^\s+|\s+$/g, "");
        if (!seg) continue;
        var mapped = (i === 0 && groupAliases[seg.toLowerCase()]) ? groupAliases[seg.toLowerCase()] : seg;
        var next = null;
        try { next = curr.property(mapped); } catch (_) {}
        if (!next && mapped !== seg) {
            try { next = curr.property(seg); } catch (_) {}
        }
        if (!next && (/^\d+$/.test(seg))) {
            try { next = curr.property(parseInt(seg, 10)); } catch (_) {}
        }
        if (!next && curr.numProperties) {
            for (var p = 1; p <= curr.numProperties; p++) {
                var child = curr.property(p);
                if (child.name.toLowerCase() === seg.toLowerCase() || child.matchName.toLowerCase() === seg.toLowerCase()) {
                    next = child;
                    break;
                }
            }
        }
        if (!next) {
            throw new Error("Could not resolve property segment '" + seg + "' in path '" + propPath + "' on layer '" + layer.name + "'.");
        }
        curr = next;
    }
    return curr;
}
"""


# ---------------------------------------------------------------------------
# Dual-Transport Execution Engine (CEP HTTP Bridge + AfterFX.exe -r Fallback)
# ---------------------------------------------------------------------------

def is_afterfx_running() -> bool:
    """Check if the main After Effects GUI process is currently running on Windows."""
    if ping_cep_bridge(timeout=0.35) is not None:
        return True
    try:
        # Filter >100 MB working set so orphaned `-r` launcher stubs (~30-50 MB) aren't mistaken for the live AE GUI
        res = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq AfterFX.exe", "/FI", "MEMUSAGE gt 100000", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return "afterfx.exe" in res.stdout.lower()
    except Exception:
        return False


def _is_loopback_bridge_url(url: str) -> bool:
    """Verify the configured bridge URL targets loopback only so auth tokens can never leak off-machine."""
    try:
        parsed = urllib.parse.urlparse(url)
        return parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


_PRELUDE_VER = "2.2"
_BRIDGE_LOCK = threading.Lock()
_BRIDGE_CONN: Optional[http.client.HTTPConnection] = None
_BRIDGE_CONN_TARGET: Optional[Tuple[str, int]] = None
_AE_PRELUDE_WARM: bool = False
_BATCH_CAPTURE_LOCAL = threading.local()


def _bridge_http_request(
    method: str,
    path: str,
    body_bytes: Optional[bytes] = None,
    timeout: float = 35.0,
) -> Tuple[int, str]:
    """Send an HTTP request over a persistent loopback keep-alive socket (auto-reconnects on drop)."""
    global _BRIDGE_CONN, _BRIDGE_CONN_TARGET
    parsed = urllib.parse.urlparse(CEP_BRIDGE_URL)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 8765
    token = get_or_create_bridge_token()
    headers = {
        "X-AE-MCP-Token": token,
        "Connection": "keep-alive",
    }
    if body_bytes is not None:
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(body_bytes))

    with _BRIDGE_LOCK:
        for attempt in range(2):
            try:
                if _BRIDGE_CONN is None or _BRIDGE_CONN_TARGET != (host, port):
                    if _BRIDGE_CONN is not None:
                        try:
                            _BRIDGE_CONN.close()
                        except Exception:
                            pass
                    _BRIDGE_CONN = http.client.HTTPConnection(host, port, timeout=timeout)
                    _BRIDGE_CONN_TARGET = (host, port)
                else:
                    _BRIDGE_CONN.timeout = timeout
                    if _BRIDGE_CONN.sock is not None:
                        _BRIDGE_CONN.sock.settimeout(timeout)

                _BRIDGE_CONN.request(method, path, body=body_bytes, headers=headers)
                resp = _BRIDGE_CONN.getresponse()
                raw = resp.read().decode("utf-8", errors="replace")
                status = resp.status
                if resp.will_close:
                    try:
                        _BRIDGE_CONN.close()
                    except Exception:
                        pass
                    _BRIDGE_CONN = None
                return status, raw
            except Exception:
                if _BRIDGE_CONN is not None:
                    try:
                        _BRIDGE_CONN.close()
                    except Exception:
                        pass
                    _BRIDGE_CONN = None
                if attempt == 1:
                    raise
        raise RuntimeError("CEP bridge connection failed")


def ping_cep_bridge(timeout: float = 0.35) -> Optional[Dict[str, Any]]:
    """Ultra-fast Node-only CEP liveness check (/ping) — never blocks AE's ExtendScript UI thread."""
    if not _is_loopback_bridge_url(CEP_BRIDGE_URL):
        return None
    try:
        status, raw = _bridge_http_request("GET", "/ping", body_bytes=None, timeout=timeout)
        if status == 200:
            return json.loads(raw)
        if status == 404:
            # Backward-compatible fallback for older bridge panels without /ping
            return check_cep_bridge(timeout=timeout)
        return None
    except Exception:
        return None


def check_cep_bridge(timeout: float = 0.8) -> Optional[Dict[str, Any]]:
    """Ping the local CEP HTTP bridge inside After Effects (includes live comp probe)."""
    if not _is_loopback_bridge_url(CEP_BRIDGE_URL):
        return None
    try:
        status, raw = _bridge_http_request("GET", "/health", body_bytes=None, timeout=timeout)
        if status == 200:
            return json.loads(raw)
        return None
    except Exception:
        return None


def _build_prelude_install_jsx() -> str:
    """Install JSX_PRELUDE helpers once into AE's $.global so subsequent calls skip 11 KB of re-parsing."""
    return f"""(function() {{
{JSX_PRELUDE}
    $.global.__agyEscapeStr = __agyEscapeStr;
    $.global.__agyToJson = __agyToJson;
    $.global.__agyNormalizeColor = __agyNormalizeColor;
    $.global.__agyFindComp = __agyFindComp;
    $.global.__agyFindLayer = __agyFindLayer;
    $.global.__agyClassifyLayer = __agyClassifyLayer;
    $.global.__agySerializeLayerSummary = __agySerializeLayerSummary;
    $.global.__agySerializeCompSummary = __agySerializeCompSummary;
    $.global.__agyResolveProperty = __agyResolveProperty;
    try {{
        app.preferences.savePrefAsBool("Main Pref Section v2", "Pref_WARN_WHEN_RUNNING_SCRIPTS", false);
    }} catch (_) {{}}
    $.global.__agyPreludeVer = {_PRELUDE_VER!r};
    return '{{"ok":true,"preludeCached":"{_PRELUDE_VER}"}}';
}})();"""


_UNDO_CALL_RE = re.compile(r"app\s*\.\s*(?:beginUndoGroup|endUndoGroup)\s*\(")


def _strip_nested_undo_groups(code: str) -> Tuple[str, int]:
    """
    Neutralize inner `app.beginUndoGroup(...)` / `app.endUndoGroup()` calls outside strings & comments.
    After Effects does NOT support nested undo groups and corrupts its in-memory undo stack if an inner
    beginUndoGroup() is left unclosed on error. Replacing with `void 0` preserves valid ES3 syntax everywhere.
    """
    if "beginUndoGroup" not in code and "endUndoGroup" not in code:
        return code, 0

    out: List[str] = []
    n = len(code)
    i = 0
    stripped = 0

    def _skip_string(idx: int) -> int:
        quote = code[idx]
        idx += 1
        while idx < n:
            ch = code[idx]
            if ch == "\\":
                idx += 2
                continue
            if ch == quote:
                return idx + 1
            idx += 1
        return n

    def _skip_line_comment(idx: int) -> int:
        nl = code.find("\n", idx + 2)
        return n if nl == -1 else nl + 1

    def _skip_block_comment(idx: int) -> int:
        end = code.find("*/", idx + 2)
        return n if end == -1 else end + 2

    while i < n:
        ch = code[i]
        if ch in ('"', "'"):
            j = _skip_string(i)
            out.append(code[i:j])
            i = j
            continue
        if ch == "/" and i + 1 < n:
            nxt = code[i + 1]
            if nxt == "/":
                j = _skip_line_comment(i)
                out.append(code[i:j])
                i = j
                continue
            if nxt == "*":
                j = _skip_block_comment(i)
                out.append(code[i:j])
                i = j
                continue

        if ch == "a" and (i == 0 or not (code[i - 1].isalnum() or code[i - 1] in ("_", "$", "."))):
            m = _UNDO_CALL_RE.match(code, i)
            if m:
                j = m.end()
                depth = 1
                while j < n and depth > 0:
                    c2 = code[j]
                    if c2 in ('"', "'"):
                        j = _skip_string(j)
                        continue
                    if c2 == "/" and j + 1 < n and code[j + 1] == "/":
                        j = _skip_line_comment(j)
                        continue
                    if c2 == "/" and j + 1 < n and code[j + 1] == "*":
                        j = _skip_block_comment(j)
                        continue
                    if c2 == "(":
                        depth += 1
                    elif c2 == ")":
                        depth -= 1
                    j += 1
                if depth == 0:
                    out.append("void 0")
                    stripped += 1
                    i = j
                    continue

        out.append(ch)
        i += 1

    return "".join(out), stripped


def build_wrapped_jsx(
    jsx_body: str,
    undo_name: Optional[str] = None,
    result_file: Optional[Path] = None,
    use_cached_prelude: bool = False,
) -> str:
    """Wrap an ExtendScript body in a safe IIFE with JSON output, balanced undo guard, and optional file write."""
    undo_begin = ""
    undo_end = ""
    if undo_name:
        jsx_body, _ = _strip_nested_undo_groups(jsx_body)
        undo_begin = f'var __undoOpen = false; try {{ app.beginUndoGroup({js_val(str(undo_name))}); __undoOpen = true; }} catch (_) {{}}\n'
        undo_end = 'if (__undoOpen) { __undoOpen = false; try { app.endUndoGroup(); } catch (_) {} }\n'

    file_write_block = ""
    if result_file is not None:
        final_js = js_val(str(result_file).replace("\\", "/"))
        tmp_js = js_val(str(result_file).replace("\\", "/") + ".tmp")
        name_js = js_val(result_file.name)
        file_write_block = f"""
    try {{
        var __tmpFile = new File({tmp_js});
        __tmpFile.encoding = "UTF-8";
        if (__tmpFile.open("w")) {{
            __tmpFile.write(__jsonOut);
            __tmpFile.close();
            var __finalFile = new File({final_js});
            if (__finalFile.exists) __finalFile.remove();
            __tmpFile.rename({name_js});
        }}
    }} catch (__fe) {{}}
"""

    if use_cached_prelude and result_file is None:
        prelude_block = (
            f'    if ($.global.__agyPreludeVer !== "{_PRELUDE_VER}") {{ return \'{{"__agyNeedPrelude":true}}\'; }}\n'
        )
    else:
        prelude_block = f"""{JSX_PRELUDE}
    if ($.global.__agyPreludeVer !== "{_PRELUDE_VER}") {{
        $.global.__agyEscapeStr = __agyEscapeStr;
        $.global.__agyToJson = __agyToJson;
        $.global.__agyNormalizeColor = __agyNormalizeColor;
        $.global.__agyFindComp = __agyFindComp;
        $.global.__agyFindLayer = __agyFindLayer;
        $.global.__agyClassifyLayer = __agyClassifyLayer;
        $.global.__agySerializeLayerSummary = __agySerializeLayerSummary;
        $.global.__agySerializeCompSummary = __agySerializeCompSummary;
        $.global.__agyResolveProperty = __agyResolveProperty;
        try {{
            app.preferences.savePrefAsBool("Main Pref Section v2", "Pref_WARN_WHEN_RUNNING_SCRIPTS", false);
        }} catch (_) {{}}
        $.global.__agyPreludeVer = "{_PRELUDE_VER}";
    }}"""

    return f"""(function() {{
{prelude_block}
    {undo_begin}
    var __envelope;
    try {{
        var __userFn = function() {{
{jsx_body}
        }};
        var __res = __userFn();
        __envelope = {{ ok: true, result: (__res === undefined ? null : __res) }};
    }} catch (__err) {{
        __envelope = {{
            ok: false,
            error: String(__err.message || __err.toString()),
            line: __err.line || null
        }};
    }} finally {{
        {undo_end}
    }}
    var __jsonOut = __agyToJson(__envelope);
{file_write_block}
    return __jsonOut;
}})();
"""


def run_extendscript(
    jsx_body: str,
    undo_name: Optional[str] = None,
    label: str = "MCP Command",
    timeout: float = 35.0,
    auto_launch: bool = True,
) -> Dict[str, Any]:
    """
    Execute ExtendScript in After Effects (or capture into ae_batch when fusing steps).
    1. Fast path: persistent keep-alive CEP HTTP Bridge (127.0.0.1:8765) with $.global
       prelude caching (skips ~11 KB prelude re-parsing & pref writes after call #1).
    2. Fallback: non-minimizing `AfterFX.com -r <script.jsx>` with SW_HIDE STARTUPINFO.
    """
    # Thread-safe capture hook used by ae_batch to fuse multiple pure-JSX steps into 1 round trip & 1 undo group
    capture_bucket = getattr(_BATCH_CAPTURE_LOCAL, "bucket", None)
    if capture_bucket is not None:
        capture_bucket.append({"jsx": jsx_body, "undo_name": undo_name, "label": label})
        return {"ok": True, "result": {"__batchCaptured": True}}
    return _execute_extendscript_live(
        jsx_body, undo_name=undo_name, label=label, timeout=timeout, auto_launch=auto_launch
    )


def _execute_extendscript_live(
    jsx_body: str,
    undo_name: Optional[str] = None,
    label: str = "MCP Command",
    timeout: float = 35.0,
    auto_launch: bool = True,
) -> Dict[str, Any]:
    global _AE_PRELUDE_WARM

    # 1. Try fast authenticated CEP HTTP Bridge first (loopback-only token guard)
    # Call #1 installs JSX_PRELUDE onto $.global in the same round trip; calls #2+ send only the tiny ~580 B wrapper!
    if _is_loopback_bridge_url(CEP_BRIDGE_URL):
        try:
            for _retry in range(2):
                wrapped_http = build_wrapped_jsx(
                    jsx_body,
                    undo_name=undo_name,
                    result_file=None,
                    use_cached_prelude=_AE_PRELUDE_WARM,
                )
                payload_bytes = json.dumps({"script": wrapped_http, "label": label}).encode("utf-8")
                status, raw = _bridge_http_request("POST", "/eval", body_bytes=payload_bytes, timeout=timeout)
                if status == 503:
                    return {
                        "ok": False,
                        "paused": True,
                        "error": (
                            "Antigravity MCP Bridge is currently PAUSED by the user in After Effects. "
                            "Click 'Resume' in the Antigravity MCP Bridge panel to allow commands again."
                        ),
                    }
                if status in (401, 403):
                    return {
                        "ok": False,
                        "error": (
                            f"CEP HTTP Bridge rejected authentication (HTTP {status}). "
                            "Restart After Effects once so it loads the latest bridge token."
                        ),
                    }
                if status == 200:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict) and parsed.get("__agyNeedPrelude"):
                        _AE_PRELUDE_WARM = False
                        continue
                    _AE_PRELUDE_WARM = True
                    if isinstance(parsed, dict):
                        parsed["transport"] = "cep-http"
                        return parsed
                break
        except Exception:
            _AE_PRELUDE_WARM = False

    # 2. Fallback to AfterFX.com -r <temp_script.jsx> (avoids GUI minimization caused by AfterFX.exe -r)
    if not AFTERFX_EXE.exists():
        return {
            "ok": False,
            "error": f"AfterFX.exe not found at {AFTERFX_EXE}",
        }

    running = is_afterfx_running()
    if not running:
        if not auto_launch:
            return {
                "ok": False,
                "error": "After Effects is not currently running. Call `ae_launch` first or set auto_launch=True.",
            }
        subprocess.Popen([str(AFTERFX_EXE)])
        # Wait for AfterFX & CEP bridge to initialize
        start_wait = time.time()
        while time.time() - start_wait < 30.0:
            if ping_cep_bridge(timeout=0.35):
                # CEP bridge came online during launch!
                return run_extendscript(jsx_body, undo_name=undo_name, label=label, timeout=timeout, auto_launch=False)
            if is_afterfx_running():
                time.sleep(2.5)
                if ping_cep_bridge(timeout=0.35):
                    return run_extendscript(jsx_body, undo_name=undo_name, label=label, timeout=timeout, auto_launch=False)
                break
            time.sleep(0.5)

    req_id = uuid.uuid4().hex[:12]
    jsx_file = IPC_TEMP_DIR / f"cmd_{req_id}.jsx"
    res_file = IPC_TEMP_DIR / f"res_{req_id}.json"

    wrapped_cli = build_wrapped_jsx(jsx_body, undo_name=undo_name, result_file=res_file)
    jsx_file.write_text(wrapped_cli, encoding="utf-8-sig")

    cli_runner = AFTERFX_COM if AFTERFX_COM.exists() else AFTERFX_EXE
    cli_proc = None
    try:
        popen_kwargs: Dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            # Hide only the console wrapper window without altering After Effects' GUI window state
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0  # SW_HIDE
            popen_kwargs["startupinfo"] = si
        cli_proc = subprocess.Popen(
            [str(cli_runner), "-r", str(jsx_file)],
            **popen_kwargs,
        )
        deadline = time.time() + timeout
        while time.time() < deadline:
            if res_file.exists():
                try:
                    txt = res_file.read_text(encoding="utf-8", errors="replace").strip()
                    if txt:
                        data = json.loads(txt)
                        if isinstance(data, dict):
                            data["transport"] = "afterfx-com" if cli_runner == AFTERFX_COM else "afterfx-cli"
                            return data
                except Exception:
                    pass
            time.sleep(0.15)

        return {
            "ok": False,
            "error": (
                f"Timed out after {timeout}s waiting for After Effects to execute script. "
                "Make sure After Effects is not blocked by a modal dialog, and open Window > Extensions > Antigravity MCP Bridge for instant execution."
            ),
        }
    finally:
        if cli_proc is not None and cli_proc.poll() is None:
            try:
                cli_proc.terminate()
                cli_proc.wait(timeout=2)
            except Exception:
                pass
        for f in (jsx_file, res_file, Path(str(res_file) + ".tmp")):
            try:
                if f.exists():
                    f.unlink()
            except Exception:
                pass


def js_val(v: Any) -> str:
    """Serialize a Python value as a safe JavaScript literal."""
    return json.dumps(v)


# ---------------------------------------------------------------------------
# Tool Definitions (Schemas)
# ---------------------------------------------------------------------------

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "ae_status",
        "description": "Check if Adobe After Effects 2023 is installed and running, check bridge status (CEP HTTP vs CLI), and return active project and composition summary.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query_app": {
                    "type": "boolean",
                    "description": "If After Effects is running, query its live project and composition state (default: true).",
                }
            },
        },
    },
    {
        "name": "ae_launch",
        "description": "Launch Adobe After Effects 2023 on the PC if it is not already open, optionally opening a .aep project file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "projectPath": {
                    "type": "string",
                    "description": "Optional absolute path to a .aep project file to open on launch.",
                },
                "waitSeconds": {
                    "type": "number",
                    "description": "Seconds to wait for After Effects to initialize (default: 20).",
                },
            },
        },
    },
    {
        "name": "ae_get_project_info",
        "description": "Get comprehensive details about the currently open After Effects project, including file path, color depth, frame rate settings, and all compositions, folders, and footage items.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ae_create_project",
        "description": "Create a new blank project in After Effects 2023, optionally saving it immediately to a .aep path.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "savePath": {
                    "type": "string",
                    "description": "Optional absolute path where the new .aep project should be saved.",
                }
            },
        },
    },
    {
        "name": "ae_open_project",
        "description": "Open an existing .aep project file in After Effects 2023.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "projectPath": {
                    "type": "string",
                    "description": "Absolute path to the .aep file to open.",
                }
            },
            "required": ["projectPath"],
        },
    },
    {
        "name": "ae_save_project",
        "description": "Save the active After Effects project, optionally to a new .aep file path (Save As).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "savePath": {
                    "type": "string",
                    "description": "Optional absolute path to save the .aep file. Omit to save in-place.",
                }
            },
        },
    },
    {
        "name": "ae_import_footage",
        "description": "Import a file (video, image, audio, Illustrator/Photoshop, or .aep) into the project, optionally adding it directly into a composition.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "filePath": {
                    "type": "string",
                    "description": "Absolute path to the file on disk to import.",
                },
                "sequence": {
                    "type": "boolean",
                    "description": "Import numbered images as an image sequence (default: false).",
                },
                "compName": {
                    "type": "string",
                    "description": "Optional composition name to immediately add the imported footage into as a layer.",
                },
            },
            "required": ["filePath"],
        },
    },
    {
        "name": "ae_list_comps",
        "description": "List all compositions in the current After Effects project with dimensions, duration, frameRate, and layer count.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ae_create_comp",
        "description": "Create a new composition in After Effects and open it in the Composition viewer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Composition name (e.g., 'Main Comp')."},
                "width": {"type": "integer", "description": "Width in pixels (default: 1920)."},
                "height": {"type": "integer", "description": "Height in pixels (default: 1080)."},
                "duration": {"type": "number", "description": "Duration in seconds (default: 10.0)."},
                "frameRate": {"type": "number", "description": "Frames per second (default: 30.0)."},
                "bgColor": {
                    "description": "Background color as [r, g, b] (0..1 or 0..255) or hex string like '#0D0D12'.",
                },
                "pixelAspect": {"type": "number", "description": "Pixel aspect ratio (default: 1.0)."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "ae_get_comp_details",
        "description": "Inspect a composition in detail, returning all layers with their index, type, timing, 3D/adjustment flags, transform values, and applied effects.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {
                    "type": "string",
                    "description": "Composition name or ID. Omit to use the active composition.",
                }
            },
        },
    },
    {
        "name": "ae_modify_comp",
        "description": "Update an existing composition's settings (name, width, height, duration, frameRate, bgColor, workAreaStart, workAreaDuration).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Target composition name or ID (omit for active comp)."},
                "newName": {"type": "string", "description": "New name for the composition."},
                "width": {"type": "integer", "description": "New width in pixels."},
                "height": {"type": "integer", "description": "New height in pixels."},
                "duration": {"type": "number", "description": "New duration in seconds."},
                "frameRate": {"type": "number", "description": "New frame rate in fps."},
                "bgColor": {"description": "New background color as [r,g,b] or '#RRGGBB'."},
                "workAreaStart": {"type": "number", "description": "Work area start time in seconds."},
                "workAreaDuration": {"type": "number", "description": "Work area duration in seconds."},
            },
        },
    },
    {
        "name": "ae_add_solid_layer",
        "description": "Add a solid layer or adjustment layer to a composition.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Target composition name (omit for active comp)."},
                "name": {"type": "string", "description": "Layer name (default: 'Solid')."},
                "color": {"description": "Solid color as [r, g, b] (0..1 or 0..255) or hex '#RRGGBB'."},
                "width": {"type": "integer", "description": "Width in pixels (defaults to comp width)."},
                "height": {"type": "integer", "description": "Height in pixels (defaults to comp height)."},
                "duration": {"type": "number", "description": "Duration in seconds (defaults to comp duration)."},
                "isAdjustment": {
                    "type": "boolean",
                    "description": "Set true to make this an Adjustment Layer (default: false).",
                },
            },
        },
    },
    {
        "name": "ae_add_text_layer",
        "description": "Add a styled text layer to a composition with font, size, fill/stroke colors, alignment, tracking, and position.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Target composition name (omit for active comp)."},
                "text": {"type": "string", "description": "The text content to display."},
                "name": {"type": "string", "description": "Optional layer name (defaults to text content)."},
                "fontSize": {"type": "number", "description": "Font size in px (default: 72)."},
                "font": {"type": "string", "description": "PostScript font name (e.g., 'Arial-BoldMT', 'SegoeUI-Bold')."},
                "fillColor": {"description": "Text fill color as [r, g, b] or '#RRGGBB' (default: '#FFFFFF')."},
                "strokeColor": {"description": "Optional text stroke color as [r, g, b] or '#RRGGBB'."},
                "strokeWidth": {"type": "number", "description": "Stroke width in px (default: 0)."},
                "justification": {
                    "type": "string",
                    "enum": ["LEFT", "CENTER", "RIGHT"],
                    "description": "Paragraph alignment (default: 'CENTER').",
                },
                "tracking": {"type": "number", "description": "Letter tracking value (e.g., 50)."},
                "position": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Position [x, y] or [x, y, z] (defaults to center of comp).",
                },
                "inPoint": {"type": "number", "description": "Layer inPoint in seconds."},
                "outPoint": {"type": "number", "description": "Layer outPoint in seconds."},
            },
            "required": ["text"],
        },
    },
    {
        "name": "ae_add_shape_layer",
        "description": "Add a parametric shape layer (rectangle, ellipse, polygon, or star) with customizable size, roundness, fill, stroke, and optional Trim Paths.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Target composition name (omit for active comp)."},
                "name": {"type": "string", "description": "Layer name (default: 'Shape Layer')."},
                "shapeType": {
                    "type": "string",
                    "enum": ["rectangle", "ellipse", "polygon", "star"],
                    "description": "Parametric shape type (default: 'rectangle').",
                },
                "size": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "[width, height] in pixels for rectangle/ellipse (default: [400, 400]).",
                },
                "roundness": {"type": "number", "description": "Corner roundness for rectangle (default: 0)."},
                "points": {"type": "number", "description": "Number of points for polygon/star (default: 5)."},
                "outerRadius": {"type": "number", "description": "Outer radius for polygon/star (default: 200)."},
                "innerRadius": {"type": "number", "description": "Inner radius for star (default: 100)."},
                "fillColor": {"description": "Fill color as [r, g, b] or '#RRGGBB'. Set null to disable fill."},
                "fillOpacity": {"type": "number", "description": "Fill opacity 0..100 (default: 100)."},
                "strokeColor": {"description": "Optional stroke color as [r, g, b] or '#RRGGBB'."},
                "strokeWidth": {"type": "number", "description": "Stroke width in pixels (default: 0)."},
                "position": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Layer position [x, y] (defaults to comp center).",
                },
                "addTrimPaths": {
                    "type": "boolean",
                    "description": "If true, adds a Trim Paths operator to the shape group.",
                },
                "mergePaths": {
                    "type": "string",
                    "enum": ["merge", "add", "subtract", "intersect", "exclude"],
                    "description": "Optional Merge Paths boolean mode.",
                },
                "offsetPaths": {
                    "type": "number",
                    "description": "Optional Offset Paths amount in pixels (+ expands, - shrinks).",
                },
                "roundCorners": {
                    "type": "number",
                    "description": "Optional Round Corners modifier radius in pixels.",
                },
                "gradientColors": {
                    "type": "array",
                    "description": "Optional 2-4 hex/RGB colors to apply a scriptable Gradient Ramp (2 colors) or 4-Color Gradient (3-4 colors) onto the shape layer.",
                },
                "gradientType": {
                    "type": "string",
                    "enum": ["linear", "radial"],
                    "description": "Gradient ramp type when gradientColors has 2 colors (default: 'linear').",
                },
            },
        },
    },
    {
        "name": "ae_add_null_camera_light",
        "description": "Add a Null object, Camera, or Light layer to a composition.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Target composition name (omit for active comp)."},
                "layerType": {
                    "type": "string",
                    "enum": ["null", "camera", "light"],
                    "description": "Type of layer to create.",
                },
                "name": {"type": "string", "description": "Name for the new layer."},
                "threeD": {"type": "boolean", "description": "For null layers, enable 3D layer switch (default: false)."},
                "cameraZoom": {"type": "number", "description": "For cameras, zoom value in pixels."},
                "lightType": {
                    "type": "string",
                    "enum": ["PARALLEL", "SPOT", "POINT", "AMBIENT"],
                    "description": "For lights, the light type (default: 'POINT').",
                },
                "lightIntensity": {"type": "number", "description": "For lights, intensity percentage (default: 100)."},
                "lightColor": {"description": "For lights, color as [r,g,b] or '#RRGGBB'."},
                "position": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Optional initial position [x, y] or [x, y, z].",
                },
            },
            "required": ["layerType"],
        },
    },
    {
        "name": "ae_add_item_to_comp",
        "description": "Add an existing project item (imported footage or precomp, identified by name or ID) as a layer into a composition.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "itemNameOrId": {"type": "string", "description": "Name or integer ID of the project item to add."},
                "compName": {"type": "string", "description": "Target composition name (omit for active comp)."},
                "startTime": {"type": "number", "description": "Layer start time in seconds (default: 0)."},
            },
            "required": ["itemNameOrId"],
        },
    },
    {
        "name": "ae_modify_layer",
        "description": "Modify a layer's attributes, timing, switches (3D, adjustment, solo, shy, enabled, locked), blending mode, parent, or duplicate/delete/reorder it.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based layer index."},
                "newName": {"type": "string", "description": "Rename the layer."},
                "inPoint": {"type": "number", "description": "New inPoint in seconds."},
                "outPoint": {"type": "number", "description": "New outPoint in seconds."},
                "startTime": {"type": "number", "description": "New startTime in seconds."},
                "stretch": {"type": "number", "description": "Time stretch percentage (100 = normal)."},
                "enabled": {"type": "boolean", "description": "Toggle layer visibility (eyeball)."},
                "solo": {"type": "boolean", "description": "Toggle solo switch."},
                "shy": {"type": "boolean", "description": "Toggle shy switch."},
                "locked": {"type": "boolean", "description": "Toggle lock switch."},
                "threeDLayer": {"type": "boolean", "description": "Toggle 3D layer switch."},
                "adjustmentLayer": {"type": "boolean", "description": "Toggle adjustment layer switch."},
                "parentLayer": {"description": "Set parent layer by index or name (pass null or 0 to unparent)."},
                "blendingMode": {
                    "type": "string",
                    "description": "Blending mode (e.g., 'NORMAL', 'ADD', 'MULTIPLY', 'SCREEN', 'OVERLAY', 'SOFT_LIGHT', 'DIFFERENCE').",
                },
                "trackMatteType": {
                    "type": "string",
                    "enum": ["NO_TRACK_MATTE", "ALPHA", "ALPHA_INVERTED", "LUMA", "LUMA_INVERTED"],
                    "description": "Track matte mode for the layer.",
                },
                "action": {
                    "type": "string",
                    "enum": ["none", "duplicate", "delete", "moveToBeginning", "moveToEnd"],
                    "description": "Optional structural action to perform on the layer.",
                },
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_set_layer_mask",
        "description": "Create or modify a mask on a layer (rectangle, ellipse, custom Bezier polygon, SVG path `d` string, or traced raster image silhouette with automatic outer ADD / inner SUBTRACT hole ordering) with mask mode, feather, opacity, expansion, and inverted settings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based index."},
                "maskName": {"type": "string", "description": "Optional name for the mask."},
                "shapeType": {
                    "type": "string",
                    "enum": ["rectangle", "ellipse", "custom", "svg", "image"],
                    "description": "Mask shape type (default: 'rectangle'; auto-switches when svgPath/svgFilePath/imagePath is provided).",
                },
                "rect": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "[x, y, width, height] in layer coordinates for rectangle/ellipse mask, or target bounding rect when fitting svgPath/imagePath.",
                },
                "vertices": {
                    "type": "array",
                    "description": "For 'custom' shapeType, array of [x, y] vertex coordinates, e.g. [[0,0],[500,0],[500,500],[0,500]].",
                },
                "inTangents": {"type": "array", "description": "Optional [ix, iy] relative incoming Bezier tangents for 'custom' shapeType."},
                "outTangents": {"type": "array", "description": "Optional [ox, oy] relative outgoing Bezier tangents for 'custom' shapeType."},
                "svgPath": {"type": "string", "description": "Optional SVG path `d` string (supports M/L/H/V/C/S/Q/T/A/Z) converted to AE Bezier mask(s)."},
                "svgFilePath": {"type": "string", "description": "Optional path to an `.svg` file whose paths are converted to AE Bezier mask(s)."},
                "imagePath": {"type": "string", "description": "Optional path to a PNG/JPG/WebP silhouette to trace into smooth cubic-Bezier masks."},
                "simplifyTolerance": {"type": "number", "description": "Contour simplification tolerance in px for imagePath (default: 2.0)."},
                "smoothness": {"type": "number", "description": "Bezier curve smoothing 0..1 for imagePath (default: 0.35)."},
                "maskMode": {
                    "type": "string",
                    "enum": ["NONE", "ADD", "SUBTRACT", "INTERSECT", "LIGHTEN", "DARKEN", "DIFFERENCE"],
                    "description": "Mask blending mode (default: 'ADD').",
                },
                "inverted": {"type": "boolean", "description": "Invert the mask (default: false)."},
                "feather": {
                    "description": "Mask feather in pixels as a number (e.g. 25) or [fx, fy].",
                },
                "opacity": {"type": "number", "description": "Mask opacity 0..100 (default: 100)."},
                "expansion": {"type": "number", "description": "Mask expansion in pixels (default: 0)."},
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_batch_set_layer_properties",
        "description": "Batch-apply transform and timing properties across multiple layers at once, with optional time stagger (great for cascading animations).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layers": {
                    "type": "array",
                    "description": "List of layer names or 1-based indices to update. Omit to apply to all layers in the composition.",
                },
                "position": {"type": "array", "items": {"type": "number"}, "description": "[x, y] or [x, y, z]."},
                "scale": {"description": "Uniform scale number or [sx, sy] percentage."},
                "rotation": {"type": "number", "description": "Rotation in degrees."},
                "opacity": {"type": "number", "description": "Opacity 0..100."},
                "threeDLayer": {"type": "boolean", "description": "Enable/disable 3D on all target layers."},
                "blendingMode": {"type": "string", "description": "Blending mode name (e.g. 'SCREEN', 'MULTIPLY', 'ADD')."},
                "staggerStartTime": {
                    "type": "number",
                    "description": "Optional time offset in seconds between each layer's startTime (e.g. 0.08 cascades each layer by 80ms).",
                },
            },
        },
    },
    {
        "name": "ae_precompose_layers",
        "description": "Pre-compose one or more layers in a composition into a new nested composition.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layerIndices": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "1-based layer indices to pre-compose (e.g., [1, 2]).",
                },
                "newCompName": {"type": "string", "description": "Name for the new pre-composition."},
                "moveAllAttributes": {
                    "type": "boolean",
                    "description": "Move all attributes into the new composition (default: true).",
                },
            },
            "required": ["layerIndices", "newCompName"],
        },
    },
    {
        "name": "ae_set_transform",
        "description": "Set static transform properties (anchorPoint, position, scale, rotation, opacity, 3D orientation/rotations) on a layer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based index."},
                "anchorPoint": {"type": "array", "items": {"type": "number"}, "description": "[x, y] or [x, y, z]."},
                "position": {"type": "array", "items": {"type": "number"}, "description": "[x, y] or [x, y, z]."},
                "scale": {
                    "description": "Uniform number (e.g. 120) or [sx, sy] / [sx, sy, sz] percentage.",
                },
                "rotation": {"type": "number", "description": "2D / Z rotation in degrees."},
                "rotationX": {"type": "number", "description": "3D X rotation in degrees."},
                "rotationY": {"type": "number", "description": "3D Y rotation in degrees."},
                "orientation": {"type": "array", "items": {"type": "number"}, "description": "3D orientation [x, y, z]."},
                "opacity": {"type": "number", "description": "Opacity percentage (0..100)."},
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_set_keyframes",
        "description": "Animate any layer property by setting keyframes with optional easing ('easy_ease', 'easy_ease_in', 'easy_ease_out', 'linear', 'hold') and velocity/influence.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based index."},
                "propertyPath": {
                    "type": "string",
                    "description": "Property path such as 'Position', 'Scale', 'Rotation', 'Opacity', 'Anchor Point', or dotted path like 'Effects.Gaussian Blur.Blurriness' or 'Contents.Group 1.Transform.Position'.",
                },
                "clearExisting": {
                    "type": "boolean",
                    "description": "Remove existing keyframes on this property before adding new ones (default: false).",
                },
                "keyframes": {
                    "type": "array",
                    "description": "List of keyframe objects: { time: number (sec), value: any, easing?: 'easy_ease'|'easy_ease_in'|'easy_ease_out'|'linear'|'hold', influence?: number (1..100), speed?: number }.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "time": {"type": "number"},
                            "value": {},
                            "easing": {
                                "type": "string",
                                "enum": ["easy_ease", "easy_ease_in", "easy_ease_out", "linear", "hold"],
                            },
                            "influence": {"type": "number"},
                            "speed": {"type": "number"},
                        },
                        "required": ["time", "value"],
                    },
                },
            },
            "required": ["layer", "propertyPath", "keyframes"],
        },
    },
    {
        "name": "ae_set_expression",
        "description": "Set or clear an ExtendScript/JavaScript expression on any layer property (e.g. 'wiggle(3, 25)', 'time * 90', 'loopOut(\"cycle\")').",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based index."},
                "propertyPath": {
                    "type": "string",
                    "description": "Property path (e.g. 'Position', 'Rotation', 'Opacity', 'Effects.Glow.Glow Intensity').",
                },
                "expression": {
                    "type": "string",
                    "description": "Expression code string. Pass empty string '' to remove the expression.",
                },
            },
            "required": ["layer", "propertyPath", "expression"],
        },
    },
    {
        "name": "ae_apply_effect",
        "description": "Apply an After Effects effect (by display name or matchName, e.g. 'Gaussian Blur', 'Glow', 'Drop Shadow', 'Fill', 'Gradient Ramp') to a layer and optionally set its parameters.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based index."},
                "effectName": {
                    "type": "string",
                    "description": "Effect display name or matchName (e.g. 'Gaussian Blur' / 'ADBE Gaussian Blur 2', 'Glow' / 'ADBE Glo2', 'Fill' / 'ADBE Fill', 'Drop Shadow' / 'ADBE Drop Shadow', 'Gradient Ramp' / 'ADBE Ramp').",
                },
                "customName": {
                    "type": "string",
                    "description": "Optional custom name for the applied effect instance in the Effect Controls panel.",
                },
                "params": {
                    "type": "object",
                    "description": "Optional dictionary of effect parameter names/indices to values (e.g. {'Blurriness': 40}).",
                },
            },
            "required": ["layer", "effectName"],
        },
    },
    {
        "name": "ae_get_layer_properties",
        "description": "Inspect the property tree of a layer (Transform, Effects, Contents/Shapes, Text, Masks) to discover exact property names, matchNames, and current values.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based index."},
                "groupPath": {
                    "type": "string",
                    "description": "Optional starting group path (e.g. 'Effects', 'Contents', 'Transform', 'Text'). Omit to inspect top-level groups.",
                },
                "maxDepth": {
                    "type": "integer",
                    "description": "Maximum recursion depth (default: 3).",
                },
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_capture_frame",
        "description": "Render a single frame of a composition at a specified time (in seconds) to a PNG file on disk and optionally return it inline as an MCP image so you can visually inspect it right away.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "time": {
                    "type": "number",
                    "description": "Time in seconds to capture (defaults to current comp time / CTI).",
                },
                "outputPath": {
                    "type": "string",
                    "description": "Optional absolute path for the output .png file.",
                },
                "returnInlineImage": {
                    "type": "boolean",
                    "description": "Include base64 PNG image directly in the MCP response for instant visual verification (default: true).",
                },
            },
        },
    },
    {
        "name": "ae_render_comp",
        "description": "Render a composition to disk using either After Effects' built-in Render Queue or headless aerender.exe.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "outputPath": {
                    "type": "string",
                    "description": "Absolute output file path (e.g., 'C:/renders/output.mp4', 'C:/renders/output.mov', or 'C:/renders/frame_[#####].png').",
                },
                "useAerender": {
                    "type": "boolean",
                    "description": "If true, saves the project and runs aerender.exe headlessly in the background (default: false, uses in-app Render Queue).",
                },
                "startFrame": {"type": "integer", "description": "Optional start frame for aerender."},
                "endFrame": {"type": "integer", "description": "Optional end frame for aerender."},
            },
            "required": ["outputPath"],
        },
    },
    {
        "name": "ae_list_installed_scripts_and_plugins",
        "description": "List all installed scripts (.jsx/.jsxbin), ScriptUI Panels (Flex, Origami, TextEvo 2, AutoSway, Ease and Wizz, DecomposeText, Depth Wish, Super Lines, FX Console), .ffx presets, CEP extensions (Flow, Overlord, TheAnimeScripter, Petals), and third-party plugins/effects (Deep Glow 2, Sapphire, Trapcode, Video Copilot Saber/Twitch/Element, RSMB, Twixtor, Magic Bullet, Red Giant Universe, Pixel Sorter, OLM, etc.).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query_live_effects": {
                    "type": "boolean",
                    "description": "If After Effects is running, also query `app.effects` for exact matchNames of all installed effects (default: false).",
                },
                "effectSearch": {
                    "type": "string",
                    "description": "Optional substring filter when querying `app.effects` (e.g., 'glow', 'sapphire', 'saber', 'blur').",
                },
            },
        },
    },
    {
        "name": "ae_run_installed_script",
        "description": "Run or open any installed script or ScriptUI Panel in After Effects 2023 (e.g., 'Flex.jsxbin', 'Origami.jsxbin', 'textevo2.jsxbin', 'Super Lines.jsxbin', 'AutoSway.jsxbin', 'Ease and Wizz.jsx', 'DecomposeText.jsx', 'Depth Wish 2.52.jsx', 'Scale Composition.jsx', 'NumberCounter.jsx'), optionally selecting target layers first.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scriptName": {
                    "type": "string",
                    "description": "Name or filename of the installed script or ScriptUI panel (e.g. 'Flex.jsxbin', 'textevo2.jsxbin', 'Origami.jsxbin', 'Super Lines.jsxbin', 'AutoSway.jsxbin', 'Scale Composition.jsx').",
                },
                "mode": {
                    "type": "string",
                    "enum": ["auto", "menu_command", "eval_file"],
                    "description": "'auto' (default) tries After Effects' Window/Scripts menu command first (ideal for dockable ScriptUI panels like Flex, Origami, TextEvo 2) and falls back to $.evalFile.",
                },
                "compName": {
                    "type": "string",
                    "description": "Optional composition to make active before running the script.",
                },
                "selectLayers": {
                    "type": "array",
                    "description": "Optional list of layer names or 1-based indices to select before running the script.",
                },
            },
            "required": ["scriptName"],
        },
    },
    {
        "name": "ae_apply_ease_and_wizz",
        "description": "Directly apply an Ease and Wizz 2.6.1 easing expression from the user's installed `easingExpressions` library (Expo, Elastic, Bounce, Back, Quart, Quint, Circ, Cubic, Quad, Sine) to any keyframed layer property without needing to click the UI panel.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Layer name or 1-based index."},
                "propertyPath": {
                    "type": "string",
                    "description": "Property path (e.g. 'Position', 'Scale', 'Rotation', 'Opacity').",
                },
                "curve": {
                    "type": "string",
                    "enum": ["expo", "elastic", "bounce", "back", "quart", "quint", "cubic", "quad", "circ", "sine"],
                    "description": "Easing curve family (default: 'expo').",
                },
                "direction": {
                    "type": "string",
                    "enum": ["in", "out", "inout"],
                    "description": "Easing direction: 'in', 'out', or 'inout' (default: 'inout').",
                },
                "keys": {
                    "type": "string",
                    "enum": ["all", "start-and-end", "start-only", "end-only"],
                    "description": "Which keyframes to ease (default: 'all').",
                },
                "curvaceous": {
                    "type": "boolean",
                    "description": "Use Ease and Wizz 'Curvaceous' motion-path mode if available for the curve (default: false).",
                },
            },
            "required": ["layer", "propertyPath"],
        },
    },
    {
        "name": "ae_decompose_text",
        "description": "Headlessly execute the user's installed DecomposeText script logic on a text layer—splitting it into individual Characters, Words, or Lines layers while preserving positioning.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Text layer name or 1-based index."},
                "splitInto": {
                    "type": "string",
                    "enum": ["characters", "words", "lines"],
                    "description": "How to split the text layer (default: 'characters').",
                },
                "preserveOriginalPositionWithExpressions": {
                    "type": "boolean",
                    "description": "Keep exact kerning/position via Text Animator expression selectors (default: true).",
                },
            },
            "required": ["layer"],
        },
    },
    {
        "name": "ae_apply_preset",
        "description": "Apply any .ffx animation preset (such as AutoSway `ASL.ffx` / `ASP.ffx`, user presets, or Adobe built-in presets) to a layer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "compName": {"type": "string", "description": "Composition name (omit for active comp)."},
                "layer": {"description": "Target layer name or 1-based index."},
                "presetNameOrPath": {
                    "type": "string",
                    "description": "Preset filename (e.g., 'ASL.ffx', 'ASP.ffx') or full path to a .ffx file.",
                },
            },
            "required": ["layer", "presetNameOrPath"],
        },
    },
    {
        "name": "ae_execute_jsx",
        "description": "Execute arbitrary custom ExtendScript (.jsx) code directly inside Adobe After Effects 2023 and return the result as JSON. Helper functions `__agyFindComp(name)`, `__agyFindLayer(comp, id)`, `__agyNormalizeColor(c)`, and `__agyResolveProperty(layer, path)` are preloaded in scope.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "ExtendScript code body. Use `return ...;` to return any value or object back to the agent.",
                },
                "undoName": {
                    "type": "string",
                    "description": "Optional undo group label (default: 'Antigravity Script'). Pass null to disable undo wrapping.",
                },
            },
            "required": ["code"],
        },
    },
] + EXTRA_TOOLS + ROADMAP_TOOLS


# ---------------------------------------------------------------------------
# Tool Handlers
# ---------------------------------------------------------------------------

def handle_tool_call(name: str, args: Dict[str, Any], profile: Optional[str] = None) -> Dict[str, Any]:
    active_p = normalize_profile(profile or ACTIVE_PROFILE)
    raw_args = args or {}
    if name == "ae_batch" or (name == "ae_execute_jsx" and isinstance(raw_args.get("steps"), list)):
        return _execute_batch_steps(raw_args, active_p)
    mapped_name, mapped_args, early_err = resolve_merged_tool_call(name, raw_args, active_p)
    if early_err is not None:
        return early_err
    if mapped_name is not None:
        name = mapped_name
        args = mapped_args
    elif not is_legacy_tool_allowed(name, active_p):
        return {
            "ok": False,
            "error": f"Tool '{name}' is not enabled in the '{active_p}' profile. Switch to 'normal' or 'full'.",
        }
    return _dispatch_internal_tool(name, args or {})


_HYBRID_BATCH_TOOLS = {
    "ae_status",
    "ae_launch",
    "ae_capture_frame",
    "ae_render_comp",
    "ae_capture_storyboard",
    "ae_list_installed_scripts_and_plugins",
}


def _build_fused_batch_jsx(
    jsx_steps: List[Tuple[int, str, str]],
    stop_on_error: bool = True,
    pause_viewer: bool = True,
) -> str:
    """Fuse multiple pure-JSX tool steps into ONE ExtendScript IIFE & ONE undo group (with optional viewer draft guard)."""
    parts = [
        "var __bRes = [];",
        "var __bOk = true;",
        f"var __stopOnErr = {'true' if stop_on_error else 'false'};",
        "var __prevDraftComp = null, __prevDraftVal = false;",
    ]
    if pause_viewer and len(jsx_steps) >= 2:
        parts.append(
            "try { app.beginSuppressDialogs(); } catch (_) {}\n"
            "try { if (app.project && app.project.activeItem && (app.project.activeItem instanceof CompItem)) { "
            "__prevDraftComp = app.project.activeItem; __prevDraftVal = Boolean(__prevDraftComp.draft3d); "
            "if (!__prevDraftVal) __prevDraftComp.draft3d = true; } } catch (_) {}"
        )
    parts.append("try {")
    for idx, label, body in jsx_steps:
        parts.append(
            f"(function() {{\n"
            f"  try {{\n"
            f"    var __r = (function() {{\n{body}\n    }})();\n"
            f"    __bRes.push({{ step: {idx}, tool: {js_val(label)}, ok: true, result: (__r === undefined ? null : __r) }});\n"
            f"  }} catch (__e) {{\n"
            f"    __bOk = false;\n"
            f"    __bRes.push({{ step: {idx}, tool: {js_val(label)}, ok: false, error: String(__e.message || __e.toString()) }});\n"
            f"    if (__stopOnErr) throw __e;\n"
            f"  }}\n"
            f"}})();"
        )
    parts.append("} catch (__batchAbort) {}")
    if pause_viewer and len(jsx_steps) >= 2:
        parts.append(
            "finally {\n"
            "  if (__prevDraftComp) { try { __prevDraftComp.draft3d = __prevDraftVal; } catch (_) {} }\n"
            "  try { app.endSuppressDialogs(false); } catch (_) {}\n"
            "}"
        )
    parts.append("return { allSucceeded: __bOk, results: __bRes };")
    return "\n".join(parts)


def _execute_batch_steps(args: Dict[str, Any], active_p: str) -> Dict[str, Any]:
    """Execute a multi-step tool sequence in minimal round trips (fusing consecutive JSX steps into 1 call & 1 undo group)."""
    steps = args.get("steps")
    if not isinstance(steps, list) or len(steps) == 0:
        return {"ok": False, "error": "steps must be a non-empty array of {tool, args} objects."}
    if len(steps) > 60:
        return {"ok": False, "error": "Maximum 60 steps per ae_batch call."}

    stop_on_error = bool(args.get("stopOnError", True))
    pause_viewer = bool(args.get("pauseViewer", True))
    batch_undo = str(args.get("undoName") or f"Antigravity Batch ({len(steps)} steps)")

    all_results: List[Dict[str, Any]] = []
    collected_images: List[Dict[str, Any]] = []
    pending_jsx: List[Tuple[int, str, str]] = []
    round_trips = 0
    aborted = False

    def _flush_pending() -> bool:
        nonlocal round_trips, aborted
        if not pending_jsx:
            return True
        fused = _build_fused_batch_jsx(pending_jsx, stop_on_error=stop_on_error, pause_viewer=pause_viewer)
        lbl = f"ae_batch({len(pending_jsx)})"
        pending_jsx.clear()
        round_trips += 1
        res = run_extendscript(fused, undo_name=batch_undo, label=lbl)
        if not res.get("ok"):
            all_results.append({"ok": False, "error": res.get("error", "Batch execution failed")})
            if stop_on_error:
                aborted = True
                return False
            return True
        inner = res.get("result") or {}
        sub_res = inner.get("results") if isinstance(inner, dict) else None
        if isinstance(sub_res, list):
            all_results.extend(sub_res)
            if stop_on_error and not inner.get("allSucceeded", True):
                aborted = True
                return False
        return True

    for idx, raw_step in enumerate(steps):
        if aborted:
            break
        if not isinstance(raw_step, dict) or not raw_step.get("tool"):
            all_results.append({"step": idx, "ok": False, "error": "Each step must be {tool, args?}."})
            if stop_on_error:
                aborted = True
                break
            continue

        s_tool = str(raw_step["tool"])
        s_args = raw_step.get("args") or {}
        if s_tool == "ae_batch" or (s_tool == "ae_execute_jsx" and isinstance(s_args.get("steps"), list)):
            all_results.append({"step": idx, "tool": s_tool, "ok": False, "error": "Nested ae_batch calls are not allowed."})
            if stop_on_error:
                aborted = True
                break
            continue

        mapped_name, mapped_args, early_err = resolve_merged_tool_call(s_tool, s_args, active_p)
        if early_err is not None:
            all_results.append({"step": idx, "tool": s_tool, "ok": False, "error": early_err.get("error", "Blocked")})
            if stop_on_error:
                aborted = True
                break
            continue
        target = mapped_name if mapped_name is not None else s_tool
        fwd_args = mapped_args if mapped_name is not None else s_args
        if mapped_name is None and not is_legacy_tool_allowed(target, active_p):
            all_results.append({
                "step": idx,
                "tool": s_tool,
                "ok": False,
                "error": f"Tool '{target}' is not enabled in the '{active_p}' profile.",
            })
            if stop_on_error:
                aborted = True
                break
            continue

        is_hybrid = target in _HYBRID_BATCH_TOOLS or (
            target == "ae_set_layer_mask"
            and str(fwd_args.get("action") or "set").lower() in ("track_subject", "propagate")
        )
        if is_hybrid:
            if not _flush_pending():
                break
            round_trips += 1
            h_res = _dispatch_internal_tool(target, fwd_args)
            if isinstance(h_res, dict) and "_mcp_images" in h_res:
                imgs = h_res.pop("_mcp_images", None)
                if imgs:
                    collected_images.extend(imgs)
            step_entry: Dict[str, Any] = {"step": idx, "tool": s_tool, "ok": bool(h_res.get("ok", False))}
            if step_entry["ok"]:
                step_entry["result"] = h_res.get("result")
            else:
                step_entry["error"] = h_res.get("error", "Step failed")
            all_results.append(step_entry)
            if stop_on_error and not step_entry["ok"]:
                aborted = True
                break
            continue

        # Pure-JSX tool: capture its generated ExtendScript without executing yet so consecutive steps fuse!
        bucket: List[Dict[str, Any]] = []
        _BATCH_CAPTURE_LOCAL.bucket = bucket
        try:
            dry_res = _dispatch_internal_tool(target, fwd_args)
        finally:
            _BATCH_CAPTURE_LOCAL.bucket = None

        if len(bucket) == 1:
            pending_jsx.append((idx, s_tool, bucket[0]["jsx"]))
        elif len(bucket) > 1:
            for sub_j in bucket:
                pending_jsx.append((idx, s_tool, sub_j["jsx"]))
        else:
            # Tool returned directly without ExtendScript (e.g. validation error)
            step_entry = {"step": idx, "tool": s_tool, "ok": bool(dry_res.get("ok", False))}
            if step_entry["ok"]:
                step_entry["result"] = dry_res.get("result")
            else:
                step_entry["error"] = dry_res.get("error", "Step failed")
            all_results.append(step_entry)
            if stop_on_error and not step_entry["ok"]:
                aborted = True
                break

    if not aborted:
        _flush_pending()

    all_ok = all(bool(r.get("ok", False)) for r in all_results) and len(all_results) > 0
    out: Dict[str, Any] = {
        "ok": all_ok,
        "result": {
            "totalStepsRequested": len(steps),
            "stepsExecuted": len(all_results),
            "fusedRoundTrips": round_trips,
            "allSucceeded": all_ok,
            "results": all_results,
        },
    }
    if collected_images:
        out["_mcp_images"] = collected_images
    if not all_ok:
        first_err = next((r.get("error") for r in all_results if not r.get("ok")), "One or more batch steps failed.")
        out["error"] = str(first_err)
    return out


def _dispatch_internal_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "ae_status":
        running = is_afterfx_running()
        cep = check_cep_bridge(timeout=0.6) if running else None
        status_info: Dict[str, Any] = {
            "profile": ACTIVE_PROFILE,
            "installedAddons": {"anime-mask": is_anime_mask_addon_available()},
            "installed": AFTERFX_EXE.exists(),
            "afterfxExe": str(AFTERFX_EXE),
            "aerenderExe": str(AERENDER_EXE),
            "running": running,
            "cepBridgeOnline": cep is not None,
            "cepBridgeDetails": cep,
        }
        if running and args.get("query_app", True):
            jsx = """
            var activeComp = null;
            if (app.project && app.project.activeItem && (app.project.activeItem instanceof CompItem)) {
                activeComp = __agySerializeCompSummary(app.project.activeItem);
            }
            return {
                version: app.version,
                buildName: app.buildName,
                projectFile: (app.project && app.project.file) ? app.project.file.fsName : null,
                numItems: app.project ? app.project.numItems : 0,
                activeComp: activeComp
            };
            """
            app_res = run_extendscript(jsx, label="ae_status", auto_launch=False)
            status_info["liveState"] = app_res
        return {"ok": True, "result": status_info}

    if name == "ae_launch":
        project_path = args.get("projectPath")
        wait_seconds = float(args.get("waitSeconds", 20.0))
        if not AFTERFX_EXE.exists():
            return {"ok": False, "error": f"AfterFX.exe not found at {AFTERFX_EXE}"}
        cmd = [str(AFTERFX_EXE)]
        if project_path:
            resolved_proj = Path(project_path).resolve()
            if not resolved_proj.exists():
                return {"ok": False, "error": f"Project file not found: {resolved_proj}"}
            cmd.append(str(resolved_proj))
        if not is_afterfx_running() or project_path:
            subprocess.Popen(cmd)
        deadline = time.time() + wait_seconds
        cep = None
        while time.time() < deadline:
            cep = check_cep_bridge(timeout=0.5)
            if cep:
                break
            time.sleep(0.8)
        return {
            "ok": True,
            "result": {
                "running": is_afterfx_running(),
                "cepBridgeOnline": cep is not None,
                "cepBridgeDetails": cep,
            },
        }

    if name == "ae_get_project_info":
        jsx = """
        if (!app.project) app.newProject();
        var comps = [];
        var footage = [];
        var folders = [];
        for (var i = 1; i <= app.project.numItems; i++) {
            var it = app.project.item(i);
            if (it instanceof CompItem) {
                comps.push(__agySerializeCompSummary(it));
            } else if (it instanceof FolderItem) {
                folders.push({ id: it.id, name: it.name, numItems: it.numItems });
            } else if (it instanceof FootageItem) {
                footage.push({
                    id: it.id,
                    name: it.name,
                    width: it.width,
                    height: it.height,
                    duration: it.duration,
                    file: (it.mainSource && it.mainSource.file) ? it.mainSource.file.fsName : null
                });
            }
        }
        return {
            projectFile: app.project.file ? app.project.file.fsName : null,
            bitsPerChannel: app.project.bitsPerChannel,
            workingSpace: app.project.workingSpace,
            numItems: app.project.numItems,
            compositions: comps,
            folders: folders,
            footage: footage
        };
        """
        return run_extendscript(jsx, label="ae_get_project_info")

    if name == "ae_create_project":
        save_path = args.get("savePath")
        jsx = f"""
        var proj = app.newProject();
        var savePath = {js_val(save_path)};
        if (savePath) {{
            var f = new File(savePath);
            proj.save(f);
        }}
        return {{
            created: true,
            projectFile: proj.file ? proj.file.fsName : null
        }};
        """
        return run_extendscript(jsx, label="ae_create_project")

    if name == "ae_open_project":
        project_path = args["projectPath"]
        jsx = f"""
        var f = new File({js_val(project_path)});
        if (!f.exists) throw new Error("Project file does not exist: " + f.fsName);
        var proj = app.open(f);
        return {{
            opened: true,
            projectFile: proj.file ? proj.file.fsName : f.fsName,
            numItems: proj.numItems
        }};
        """
        return run_extendscript(jsx, label="ae_open_project")

    if name == "ae_save_project":
        save_path = args.get("savePath")
        jsx = f"""
        if (!app.project) throw new Error("No open project to save.");
        var savePath = {js_val(save_path)};
        if (savePath) {{
            var f = new File(savePath);
            if (f.parent && !f.parent.exists) f.parent.create();
            app.project.save(f);
        }} else {{
            if (!app.project.file) throw new Error("Project has never been saved; provide savePath.");
            app.project.save();
        }}
        return {{
            saved: true,
            projectFile: app.project.file ? app.project.file.fsName : savePath
        }};
        """
        return run_extendscript(jsx, label="ae_save_project")

    if name == "ae_import_footage":
        file_path = args["filePath"]
        sequence = bool(args.get("sequence", False))
        comp_name = args.get("compName")
        jsx = f"""
        if (!app.project) app.newProject();
        var f = new File({js_val(file_path)});
        if (!f.exists) throw new Error("File not found: " + f.fsName);
        var io = new ImportOptions(f);
        io.sequence = {js_val(sequence)};
        var imported = app.project.importFile(io);
        var addedLayer = null;
        var compName = {js_val(comp_name)};
        if (compName) {{
            var comp = __agyFindComp(compName);
            var lyr = comp.layers.add(imported);
            addedLayer = __agySerializeLayerSummary(lyr);
        }}
        return {{
            id: imported.id,
            name: imported.name,
            typeName: imported.typeName,
            addedToComp: addedLayer
        }};
        """
        return run_extendscript(jsx, undo_name="Import Footage", label="ae_import_footage")

    if name == "ae_list_comps":
        jsx = """
        if (!app.project) app.newProject();
        var comps = [];
        for (var i = 1; i <= app.project.numItems; i++) {
            var it = app.project.item(i);
            if (it instanceof CompItem) {
                comps.push(__agySerializeCompSummary(it));
            }
        }
        return { count: comps.length, compositions: comps };
        """
        return run_extendscript(jsx, label="ae_list_comps")

    if name == "ae_create_comp":
        comp_name = args["name"]
        width = int(args.get("width", 1920))
        height = int(args.get("height", 1080))
        duration = float(args.get("duration", 10.0))
        frame_rate = float(args.get("frameRate", 30.0))
        pixel_aspect = float(args.get("pixelAspect", 1.0))
        bg_color = args.get("bgColor", [0.07, 0.07, 0.09])
        jsx = f"""
        if (!app.project) app.newProject();
        var comp = app.project.items.addComp(
            {js_val(comp_name)},
            {js_val(width)},
            {js_val(height)},
            {js_val(pixel_aspect)},
            {js_val(duration)},
            {js_val(frame_rate)}
        );
        comp.bgColor = __agyNormalizeColor({js_val(bg_color)}, [0.07, 0.07, 0.09]);
        try {{ comp.openInViewer(); }} catch (_) {{}}
        return __agySerializeCompSummary(comp);
        """
        return run_extendscript(jsx, undo_name="Create Composition", label="ae_create_comp")

    if name == "ae_get_comp_details":
        comp_name = args.get("compName")
        jsx = f"""
        var comp = __agyFindComp({js_val(comp_name)});
        var layers = [];
        for (var i = 1; i <= comp.numLayers; i++) {{
            layers.push(__agySerializeLayerSummary(comp.layer(i)));
        }}
        var summary = __agySerializeCompSummary(comp);
        summary.time = Number(comp.time.toFixed(4));
        summary.layers = layers;
        return summary;
        """
        return run_extendscript(jsx, label="ae_get_comp_details")

    if name == "ae_modify_comp":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        if (args.newName) comp.name = String(args.newName);
        if (args.width) comp.width = parseInt(args.width, 10);
        if (args.height) comp.height = parseInt(args.height, 10);
        if (args.duration) comp.duration = Number(args.duration);
        if (args.frameRate) comp.frameRate = Number(args.frameRate);
        if (args.bgColor) comp.bgColor = __agyNormalizeColor(args.bgColor, comp.bgColor);
        if (args.workAreaStart !== undefined) comp.workAreaStart = Number(args.workAreaStart);
        if (args.workAreaDuration !== undefined) comp.workAreaDuration = Number(args.workAreaDuration);
        return __agySerializeCompSummary(comp);
        """
        return run_extendscript(jsx, undo_name="Modify Composition", label="ae_modify_comp")

    if name == "ae_add_solid_layer":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var w = args.width ? parseInt(args.width, 10) : comp.width;
        var h = args.height ? parseInt(args.height, 10) : comp.height;
        var dur = args.duration ? Number(args.duration) : comp.duration;
        var col = __agyNormalizeColor(args.color, [0.15, 0.15, 0.2]);
        var lyrName = args.name || (args.isAdjustment ? "Adjustment Layer" : "Solid");
        var lyr = comp.layers.addSolid(col, lyrName, w, h, comp.pixelAspect, dur);
        if (args.isAdjustment) {{
            lyr.adjustmentLayer = true;
        }}
        return __agySerializeLayerSummary(lyr);
        """
        return run_extendscript(jsx, undo_name="Add Solid Layer", label="ae_add_solid_layer")

    if name == "ae_add_text_layer":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = comp.layers.addText(String(args.text));
        if (args.name) lyr.name = String(args.name);
        var textProp = lyr.property("ADBE Text Properties").property("ADBE Text Document");
        var doc = textProp.value;
        doc.text = String(args.text);
        doc.fontSize = args.fontSize ? Number(args.fontSize) : 72;
        if (args.font) {{
            try {{ doc.font = String(args.font); }} catch (_) {{}}
        }}
        doc.applyFill = true;
        doc.fillColor = __agyNormalizeColor(args.fillColor, [1, 1, 1]);
        if (args.strokeColor) {{
            doc.applyStroke = true;
            doc.strokeColor = __agyNormalizeColor(args.strokeColor, [0, 0, 0]);
            doc.strokeWidth = args.strokeWidth ? Number(args.strokeWidth) : 2;
        }} else if (args.strokeWidth) {{
            doc.applyStroke = true;
            doc.strokeWidth = Number(args.strokeWidth);
        }}
        var just = String(args.justification || "CENTER").toUpperCase();
        if (just === "LEFT") doc.justification = ParagraphJustification.LEFT_JUSTIFY;
        else if (just === "RIGHT") doc.justification = ParagraphJustification.RIGHT_JUSTIFY;
        else doc.justification = ParagraphJustification.CENTER_JUSTIFY;
        if (args.tracking !== undefined) doc.tracking = Number(args.tracking);
        textProp.setValue(doc);

        var tr = lyr.property("ADBE Transform Group");
        if (args.position) {{
            tr.property("ADBE Position").setValue(args.position);
        }} else {{
            tr.property("ADBE Position").setValue([comp.width / 2, comp.height / 2]);
        }}
        if (args.inPoint !== undefined) lyr.inPoint = Number(args.inPoint);
        if (args.outPoint !== undefined) lyr.outPoint = Number(args.outPoint);
        return __agySerializeLayerSummary(lyr);
        """
        return run_extendscript(jsx, undo_name="Add Text Layer", label="ae_add_text_layer")

    if name == "ae_add_shape_layer":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = comp.layers.addShape();
        lyr.name = args.name || "Shape Layer";

        var rootVectors = lyr.property("ADBE Root Vectors Group");
        var vecGroup = rootVectors.addProperty("ADBE Vector Group");
        vecGroup.name = "Shape Group";

        var shapeType = String(args.shapeType || "rectangle").toLowerCase();
        var sz = args.size || [400, 400];

        if (shapeType === "ellipse") {{
            var ellipse = vecGroup.property("ADBE Vectors Group").addProperty("ADBE Vector Shape - Ellipse");
            ellipse.property("ADBE Vector Ellipse Size").setValue([Number(sz[0]), Number(sz[1])]);
        }} else if (shapeType === "polygon" || shapeType === "star") {{
            var star = vecGroup.property("ADBE Vectors Group").addProperty("ADBE Vector Shape - Star");
            star.property("ADBE Vector Star Type").setValue(shapeType === "polygon" ? 2 : 1);
            if (args.points !== undefined) star.property("ADBE Vector Star Points").setValue(Number(args.points));
            if (args.outerRadius !== undefined) star.property("ADBE Vector Star Outer Radius").setValue(Number(args.outerRadius));
            if (shapeType === "star" && args.innerRadius !== undefined) {{
                star.property("ADBE Vector Star Inner Radius").setValue(Number(args.innerRadius));
            }}
        }} else {{
            var rect = vecGroup.property("ADBE Vectors Group").addProperty("ADBE Vector Shape - Rect");
            rect.property("ADBE Vector Rect Size").setValue([Number(sz[0]), Number(sz[1])]);
            if (args.roundness !== undefined) {{
                rect.property("ADBE Vector Rect Roundness").setValue(Number(args.roundness));
            }}
        }}

        var hasStroke = Boolean(args.strokeColor || (args.strokeWidth && Number(args.strokeWidth) > 0));
        if (hasStroke) {{
            var stroke = vecGroup.property("ADBE Vectors Group").addProperty("ADBE Vector Graphic - Stroke");
            stroke.property("ADBE Vector Stroke Color").setValue(__agyNormalizeColor(args.strokeColor, [1, 1, 1]));
            stroke.property("ADBE Vector Stroke Width").setValue(args.strokeWidth !== undefined ? Number(args.strokeWidth) : 4);
        }}

        var wantsGrad = Boolean(args.gradientColors && args.gradientColors.length >= 2);
        if (args.fillColor !== null || (wantsGrad && !hasStroke)) {{
            var fill = vecGroup.property("ADBE Vectors Group").addProperty("ADBE Vector Graphic - Fill");
            fill.property("ADBE Vector Fill Color").setValue(__agyNormalizeColor(args.fillColor, wantsGrad ? [1, 1, 1] : [0.25, 0.55, 1.0]));
            if (args.fillOpacity !== undefined) {{
                fill.property("ADBE Vector Fill Opacity").setValue(Number(args.fillOpacity));
            }}
        }}

        if (args.addTrimPaths) {{
            vecGroup.property("ADBE Vectors Group").addProperty("ADBE Vector Filter - Trim");
        }}
        if (args.mergePaths) {{
            var mMap = {{ "merge": 1, "add": 2, "subtract": 3, "intersect": 4, "exclude": 5 }};
            var mp = vecGroup.property("ADBE Vectors Group").addProperty("ADBE Vector Filter - Merge");
            mp.property("ADBE Vector Merge Type").setValue(mMap[String(args.mergePaths).toLowerCase()] || 1);
        }}
        if (args.offsetPaths !== undefined && args.offsetPaths !== null) {{
            var op = vecGroup.property("ADBE Vectors Group").addProperty("ADBE Vector Filter - Offset");
            op.property("ADBE Vector Offset Amount").setValue(Number(args.offsetPaths));
        }}
        if (args.roundCorners !== undefined && args.roundCorners !== null) {{
            var rc = vecGroup.property("ADBE Vectors Group").addProperty("ADBE Vector Filter - RC");
            rc.property("ADBE Vector RoundCorner Radius").setValue(Number(args.roundCorners));
        }}

        if (args.position) {{
            lyr.property("ADBE Transform Group").property("ADBE Position").setValue(args.position);
        }} else {{
            lyr.property("ADBE Transform Group").property("ADBE Position").setValue([comp.width / 2, comp.height / 2]);
        }}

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
        return run_extendscript(jsx, undo_name="Add Shape Layer", label="ae_add_shape_layer")

    if name == "ae_add_null_camera_light":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var t = String(args.layerType).toLowerCase();
        var lyr;
        if (t === "null") {{
            lyr = comp.layers.addNull(comp.duration);
            if (args.name) lyr.name = String(args.name);
            if (args.threeD) lyr.threeDLayer = true;
        }} else if (t === "camera") {{
            var camName = args.name || "Camera 1";
            var center = [comp.width / 2, comp.height / 2];
            lyr = comp.layers.addCamera(camName, center);
            if (args.cameraZoom !== undefined) {{
                lyr.property("ADBE Camera Options Group").property("ADBE Camera Zoom").setValue(Number(args.cameraZoom));
            }}
        }} else if (t === "light") {{
            var lightName = args.name || "Light 1";
            var lCenter = [comp.width / 2, comp.height / 2];
            lyr = comp.layers.addLight(lightName, lCenter);
            var lt = String(args.lightType || "POINT").toUpperCase();
            if (lt === "PARALLEL") lyr.lightType = LightType.PARALLEL;
            else if (lt === "SPOT") lyr.lightType = LightType.SPOT;
            else if (lt === "AMBIENT") lyr.lightType = LightType.AMBIENT;
            else lyr.lightType = LightType.POINT;
            var lo = lyr.property("ADBE Light Options Group");
            if (args.lightIntensity !== undefined) lo.property("ADBE Light Intensity").setValue(Number(args.lightIntensity));
            if (args.lightColor) lo.property("ADBE Light Color").setValue(__agyNormalizeColor(args.lightColor, [1, 1, 1]));
        }} else {{
            throw new Error("Invalid layerType: " + args.layerType);
        }}
        if (args.position) {{
            lyr.property("ADBE Transform Group").property("ADBE Position").setValue(args.position);
        }}
        return __agySerializeLayerSummary(lyr);
        """
        return run_extendscript(jsx, undo_name="Add Null/Camera/Light", label="ae_add_null_camera_light")

    if name == "ae_add_item_to_comp":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var target = args.itemNameOrId;
        var numId = Number(target);
        var found = null;
        for (var i = 1; i <= app.project.numItems; i++) {{
            var it = app.project.item(i);
            if (it.name === String(target) || (!isNaN(numId) && it.id === numId)) {{
                found = it;
                break;
            }}
        }}
        if (!found) throw new Error("Project item not found: " + target);
        var lyr = comp.layers.add(found);
        if (args.startTime !== undefined) lyr.startTime = Number(args.startTime);
        return __agySerializeLayerSummary(lyr);
        """
        return run_extendscript(jsx, undo_name="Add Item to Comp", label="ae_add_item_to_comp")

    if name == "ae_modify_layer":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        if (args.locked === false) lyr.locked = false;
        if (args.newName !== undefined) lyr.name = String(args.newName);
        if (args.startTime !== undefined) lyr.startTime = Number(args.startTime);
        if (args.inPoint !== undefined) lyr.inPoint = Number(args.inPoint);
        if (args.outPoint !== undefined) lyr.outPoint = Number(args.outPoint);
        if (args.stretch !== undefined) lyr.stretch = Number(args.stretch);
        if (args.enabled !== undefined) lyr.enabled = Boolean(args.enabled);
        if (args.solo !== undefined) lyr.solo = Boolean(args.solo);
        if (args.shy !== undefined) lyr.shy = Boolean(args.shy);
        if (args.threeDLayer !== undefined) lyr.threeDLayer = Boolean(args.threeDLayer);
        if (args.adjustmentLayer !== undefined) lyr.adjustmentLayer = Boolean(args.adjustmentLayer);
        if (args.parentLayer !== undefined) {{
            if (args.parentLayer === null || args.parentLayer === 0 || args.parentLayer === "") {{
                lyr.parent = null;
            }} else {{
                lyr.parent = __agyFindLayer(comp, args.parentLayer);
            }}
        }}
        if (args.blendingMode) {{
            var bmName = String(args.blendingMode).toUpperCase();
            if (BlendingMode[bmName] !== undefined) {{
                lyr.blendingMode = BlendingMode[bmName];
            }}
        }}
        if (args.trackMatteType) {{
            var tmName = String(args.trackMatteType).toUpperCase();
            if (TrackMatteType[tmName] !== undefined) {{
                lyr.trackMatteType = TrackMatteType[tmName];
            }}
        }}
        var action = String(args.action || "none");
        if (action === "delete") {{
            var deletedName = lyr.name;
            var deletedIdx = lyr.index;
            lyr.remove();
            return {{ deleted: true, index: deletedIdx, name: deletedName }};
        }} else if (action === "duplicate") {{
            var dup = lyr.duplicate();
            return __agySerializeLayerSummary(dup);
        }} else if (action === "moveToBeginning") {{
            lyr.moveToBeginning();
        }} else if (action === "moveToEnd") {{
            lyr.moveToEnd();
        }}
        if (args.locked === true) lyr.locked = true;
        return __agySerializeLayerSummary(lyr);
        """
        return run_extendscript(jsx, undo_name="Modify Layer", label="ae_modify_layer")

    if name == "ae_set_layer_mask":
        m_action = str(args.get("action") or "").strip().lower()
        if m_action and m_action != "set":
            addon = _load_anime_mask_addon()
            if addon is None:
                return {
                    "ok": False,
                    "error": (
                        f"Mask action '{m_action}' requires the optional Anime Mask Tracking Add-on. "
                        "Install it via `python addons/anime-mask/install_addon.py` (or extract the add-on into addons/anime-mask/)."
                    ),
                }
            return addon.handle_roto_mask_action(args, run_extendscript)

        resolved_shapes = None
        if args.get("svgPath") or args.get("svgFilePath") or args.get("imagePath"):
            try:
                from ae_roadmap_paths import resolve_paths_input
                path_args = dict(args)
                if args.get("rect") and not path_args.get("targetRect"):
                    path_args["targetRect"] = args["rect"]
                resolved_shapes = resolve_paths_input(path_args, default_center_at_origin=False)["shapes"]
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        jsx = f"""
        var args = {js_val(args)};
        var tracedShapes = {js_val(resolved_shapes)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var maskParade = lyr.property("ADBE Mask Parade");
        if (!maskParade) throw new Error("Layer '" + lyr.name + "' does not support masks.");

        function applyMaskSettings(mAtom, isHoleOverride) {{
            if (args.inverted !== undefined) mAtom.inverted = Boolean(args.inverted);
            if (isHoleOverride === true) {{
                mAtom.maskMode = MaskMode.SUBTRACT;
            }} else if (args.maskMode) {{
                var mm = String(args.maskMode).toUpperCase();
                if (MaskMode[mm] !== undefined) mAtom.maskMode = MaskMode[mm];
            }} else if (isHoleOverride === false) {{
                mAtom.maskMode = MaskMode.ADD;
            }}
            if (args.feather !== undefined) {{
                var fVal = (typeof args.feather === "number") ? [args.feather, args.feather] : args.feather;
                mAtom.property("ADBE Mask Feather").setValue(fVal);
            }}
            if (args.opacity !== undefined) mAtom.property("ADBE Mask Opacity").setValue(Number(args.opacity));
            if (args.expansion !== undefined) mAtom.property("ADBE Mask Offset").setValue(Number(args.expansion));
        }}

        if (tracedShapes && tracedShapes.length > 0) {{
            var created = [];
            for (var ti = 0; ti < tracedShapes.length; ti++) {{
                var sd = tracedShapes[ti];
                var mName = args.maskName ? (tracedShapes.length > 1 ? (String(args.maskName) + " " + (ti + 1)) : String(args.maskName)) : ((sd.isHole ? "Hole Mask " : "Path Mask ") + (ti + 1));
                var mAtom = maskParade.addProperty("ADBE Mask Atom");
                mAtom.name = mName;
                var mShp = new Shape();
                mShp.vertices = sd.vertices;
                mShp.inTangents = sd.inTangents;
                mShp.outTangents = sd.outTangents;
                mShp.closed = Boolean(sd.closed);
                mAtom.property("ADBE Mask Shape").setValue(mShp);
                applyMaskSettings(mAtom, Boolean(sd.isHole));
                created.push({{ name: mAtom.name, index: mAtom.propertyIndex, mode: sd.isHole ? "SUBTRACT" : "ADD", vertices: sd.vertices.length }});
            }}
            return {{
                layer: lyr.name,
                maskCount: created.length,
                masks: created
            }};
        }}

        var mask = null;
        if (args.maskName) {{
            mask = maskParade.property(String(args.maskName));
        }}
        if (!mask) {{
            mask = maskParade.addProperty("ADBE Mask Atom");
            if (args.maskName) mask.name = String(args.maskName);
        }}
        var myShape = new Shape();
        var st = String(args.shapeType || "rectangle").toLowerCase();
        var r = args.rect || [100, 100, comp.width - 200, comp.height - 200];
        var rx = Number(r[0]), ry = Number(r[1]), rw = Number(r[2]), rh = Number(r[3]);
        if (st === "custom" && args.vertices && args.vertices.length >= 3) {{
            myShape.vertices = args.vertices;
            if (args.inTangents) myShape.inTangents = args.inTangents;
            if (args.outTangents) myShape.outTangents = args.outTangents;
            myShape.closed = true;
        }} else if (st === "ellipse") {{
            var cx = rx + rw / 2, cy = ry + rh / 2;
            var kx = (rw / 2) * 0.55228475, ky = (rh / 2) * 0.55228475;
            myShape.vertices = [[cx, ry], [rx + rw, cy], [cx, ry + rh], [rx, cy]];
            myShape.inTangents = [[-kx, 0], [0, -ky], [kx, 0], [0, ky]];
            myShape.outTangents = [[kx, 0], [0, ky], [-kx, 0], [0, -ky]];
            myShape.closed = true;
        }} else {{
            myShape.vertices = [[rx, ry], [rx + rw, ry], [rx + rw, ry + rh], [rx, ry + rh]];
            myShape.closed = true;
        }}
        mask.property("ADBE Mask Shape").setValue(myShape);
        applyMaskSettings(mask, null);
        return {{
            layer: lyr.name,
            maskName: mask.name,
            maskIndex: mask.propertyIndex,
            inverted: mask.inverted
        }};
        """
        return run_extendscript(jsx, undo_name="Set Layer Mask", label="ae_set_layer_mask")

    if name == "ae_batch_set_layer_properties":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var targets = [];
        if (args.layers && args.layers.length > 0) {{
            for (var i = 0; i < args.layers.length; i++) {{
                targets.push(__agyFindLayer(comp, args.layers[i]));
            }}
        }} else {{
            for (var j = 1; j <= comp.numLayers; j++) {{
                targets.push(comp.layer(j));
            }}
        }}
        var updated = [];
        for (var k = 0; k < targets.length; k++) {{
            var lyr = targets[k];
            var tr = lyr.property("ADBE Transform Group");
            if (args.threeDLayer !== undefined) lyr.threeDLayer = Boolean(args.threeDLayer);
            if (args.blendingMode) {{
                var bm = String(args.blendingMode).toUpperCase();
                if (BlendingMode[bm] !== undefined) lyr.blendingMode = BlendingMode[bm];
            }}
            if (tr) {{
                if (args.position !== undefined) tr.property("ADBE Position").setValue(args.position);
                if (args.scale !== undefined) {{
                    var s = (typeof args.scale === "number") ? [args.scale, args.scale, args.scale] : args.scale;
                    tr.property("ADBE Scale").setValue(s);
                }}
                if (args.rotation !== undefined) tr.property("ADBE Rotate Z").setValue(Number(args.rotation));
                if (args.opacity !== undefined) tr.property("ADBE Opacity").setValue(Number(args.opacity));
            }}
            if (args.staggerStartTime !== undefined) {{
                lyr.startTime = k * Number(args.staggerStartTime);
            }}
            updated.push(__agySerializeLayerSummary(lyr));
        }}
        return {{ updatedCount: updated.length, layers: updated }};
        """
        return run_extendscript(jsx, undo_name="Batch Set Layer Properties", label="ae_batch_set_layer_properties")

    if name == "ae_precompose_layers":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var moveAll = (args.moveAllAttributes === undefined) ? true : Boolean(args.moveAllAttributes);
        var precomp = comp.layers.precompose(args.layerIndices, String(args.newCompName), moveAll);
        return __agySerializeCompSummary(precomp);
        """
        return run_extendscript(jsx, undo_name="Precompose Layers", label="ae_precompose_layers")

    if name == "ae_set_transform":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var tr = lyr.property("ADBE Transform Group");
        if (!tr) throw new Error("Layer does not have a Transform group.");

        if (args.anchorPoint !== undefined) tr.property("ADBE Anchor Point").setValue(args.anchorPoint);
        if (args.position !== undefined) tr.property("ADBE Position").setValue(args.position);
        if (args.scale !== undefined) {{
            var s = args.scale;
            if (typeof s === "number") s = [s, s, s];
            else if (s instanceof Array && s.length === 2) s = [s[0], s[1], 100];
            tr.property("ADBE Scale").setValue(s);
        }}
        if (args.rotation !== undefined) tr.property("ADBE Rotate Z").setValue(Number(args.rotation));
        if (args.rotationX !== undefined) {{
            if (!lyr.threeDLayer) lyr.threeDLayer = true;
            tr.property("ADBE Rotate X").setValue(Number(args.rotationX));
        }}
        if (args.rotationY !== undefined) {{
            if (!lyr.threeDLayer) lyr.threeDLayer = true;
            tr.property("ADBE Rotate Y").setValue(Number(args.rotationY));
        }}
        if (args.orientation !== undefined) {{
            if (!lyr.threeDLayer) lyr.threeDLayer = true;
            tr.property("ADBE Orientation").setValue(args.orientation);
        }}
        if (args.opacity !== undefined) tr.property("ADBE Opacity").setValue(Number(args.opacity));

        return __agySerializeLayerSummary(lyr);
        """
        return run_extendscript(jsx, undo_name="Set Transform", label="ae_set_transform")

    if name == "ae_set_keyframes":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var prop = __agyResolveProperty(lyr, args.propertyPath);
        if (!prop.canVaryOverTime) {{
            throw new Error("Property '" + prop.name + "' cannot be keyframed.");
        }}
        if (args.clearExisting && prop.numKeys > 0) {{
            for (var k = prop.numKeys; k >= 1; k--) {{
                prop.removeKey(k);
            }}
        }}
        var kfs = args.keyframes || [];
        var pvt = prop.propertyValueType;
        var easeDim = 1;
        if (pvt === PropertyValueType.TwoD) easeDim = 2;
        else if (pvt === PropertyValueType.ThreeD) easeDim = 3;

        var timesBatch = [];
        var valsBatch = [];
        for (var i = 0; i < kfs.length; i++) {{
            var kf = kfs[i];
            var t = Number(kf.time);
            var val = kf.value;
            if (prop.matchName === "ADBE Scale" && typeof val === "number") {{
                val = [val, val, val];
            }} else if ((pvt === PropertyValueType.COLOR) || (prop.name.toLowerCase().indexOf("color") !== -1)) {{
                val = __agyNormalizeColor(val, [1, 1, 1]);
            }}
            timesBatch.push(t);
            valsBatch.push(val);
        }}
        if (timesBatch.length > 1) {{
            prop.setValuesAtTimes(timesBatch, valsBatch);
        }} else if (timesBatch.length === 1) {{
            prop.setValueAtTime(timesBatch[0], valsBatch[0]);
        }}

        for (var j = 0; j < kfs.length; j++) {{
            var kf2 = kfs[j];
            if (!kf2.easing) continue;
            var keyIdx = prop.nearestKeyIndex(Number(kf2.time));
            var mode = String(kf2.easing).toLowerCase();
            var inf = (kf2.influence !== undefined) ? Math.max(0.1, Math.min(100, Number(kf2.influence))) : 33.333;
            var spd = (kf2.speed !== undefined) ? Number(kf2.speed) : 0;

            if (mode === "hold") {{
                prop.setInterpolationTypeAtKey(keyIdx, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
            }} else if (mode === "linear") {{
                prop.setInterpolationTypeAtKey(keyIdx, KeyframeInterpolationType.LINEAR, KeyframeInterpolationType.LINEAR);
            }} else {{
                var easeObj = new KeyframeEase(spd, inf);
                var linObj = new KeyframeEase(0, 0.1);
                var inArr = [];
                var outArr = [];
                for (var d = 0; d < easeDim; d++) {{
                    inArr.push(mode === "easy_ease_out" ? linObj : easeObj);
                    outArr.push(mode === "easy_ease_in" ? linObj : easeObj);
                }}
                var inType = (mode === "easy_ease_out") ? KeyframeInterpolationType.LINEAR : KeyframeInterpolationType.BEZIER;
                var outType = (mode === "easy_ease_in") ? KeyframeInterpolationType.LINEAR : KeyframeInterpolationType.BEZIER;
                try {{
                    prop.setInterpolationTypeAtKey(keyIdx, inType, outType);
                    prop.setTemporalEaseAtKey(keyIdx, inArr, outArr);
                }} catch (_) {{}}
            }}
        }}

        return {{
            layer: lyr.name,
            property: prop.name,
            matchName: prop.matchName,
            numKeys: prop.numKeys
        }};
        """
        return run_extendscript(jsx, undo_name="Set Keyframes", label="ae_set_keyframes")

    if name == "ae_set_expression":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var prop = __agyResolveProperty(lyr, args.propertyPath);
        if (!prop.canSetExpression) {{
            throw new Error("Property '" + prop.name + "' does not support expressions.");
        }}
        prop.expression = String(args.expression || "");
        return {{
            layer: lyr.name,
            property: prop.name,
            expression: prop.expression,
            expressionEnabled: prop.expressionEnabled,
            expressionError: prop.expressionError || null
        }};
        """
        return run_extendscript(jsx, undo_name="Set Expression", label="ae_set_expression")

    if name == "ae_apply_effect":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var fxParade = lyr.property("ADBE Effect Parade");
        if (!fxParade) throw new Error("Layer '" + lyr.name + "' cannot receive effects.");

        var fxAliases = {{
            "gaussian blur": "ADBE Gaussian Blur 2",
            "fast box blur": "ADBE Box Blur2",
            "directional blur": "ADBE Motion Blur",
            "radial blur": "ADBE Radial Blur",
            "cc radial fast blur": "CC Radial Fast Blur",
            "glow": "ADBE Glo2",
            "drop shadow": "ADBE Drop Shadow",
            "fill": "ADBE Fill",
            "gradient ramp": "ADBE Ramp",
            "ramp": "ADBE Ramp",
            "4-color gradient": "ADBE 4ColorGradient",
            "curves": "ADBE CurvesCustom",
            "levels": "ADBE Easy Levels2",
            "lumetri color": "ADBE Lumetri",
            "hue/saturation": "ADBE HUE SATURATION",
            "tint": "ADBE Tint",
            "tritone": "ADBE Tritone",
            "turbulent displace": "ADBE Turbulent Displace",
            "fractal noise": "ADBE Fractal Noise",
            "noise": "ADBE Noise2",
            "motion tile": "ADBE Tile",
            "transform": "ADBE Geometry2",
            "echo": "ADBE Echo",
            "posterize time": "ADBE Posterize Time",
            "roughen edges": "ADBE Roughen Edges",
            "wave warp": "ADBE Wave Warp",
            "displacement map": "ADBE Displacement Map",
            "set matte": "ADBE Set Matte3",
            "simple choker": "ADBE Simple Choker",
            "linear wipe": "ADBE Linear Wipe",
            "venetian blinds": "ADBE Venetian Blinds",
            "cc light sweep": "CC Light Sweep",
            "cc page turn": "CC Page Turn",
            "slider control": "ADBE Slider Control",
            "color control": "ADBE Color Control",
            "checkbox control": "ADBE Checkbox Control",
            "point control": "ADBE Point Control",
            "angle control": "ADBE Angle Control"
        }};
        var requested = String(args.effectName);
        var reqLower = requested.toLowerCase();
        var mapped = fxAliases[reqLower] || requested;
        var fx = null;

        function tryAdd(id) {{
            try {{ return fxParade.addProperty(id); }} catch (_) {{ return null; }}
        }}

        fx = tryAdd(mapped);
        if (!fx && mapped !== requested) fx = tryAdd(requested);
        if (!fx && app.effects) {{
            // Smart fuzzy resolution against all installed native + 3rd-party plugins (Deep Glow 2, Sapphire, Saber, RSMB, Twixtor, Trapcode, Magic Bullet, etc.)
            var exactMatch = null;
            var substrMatch = null;
            for (var ei = 0; ei < app.effects.length; ei++) {{
                var ef = app.effects[ei];
                var dLow = ef.displayName.toLowerCase();
                var mLow = ef.matchName.toLowerCase();
                if (dLow === reqLower || mLow === reqLower) {{
                    exactMatch = ef.matchName;
                    break;
                }}
                if (!substrMatch && (dLow.indexOf(reqLower) !== -1 || mLow.indexOf(reqLower) !== -1)) {{
                    substrMatch = ef.matchName;
                }}
            }}
            if (exactMatch) fx = tryAdd(exactMatch);
            if (!fx && substrMatch) fx = tryAdd(substrMatch);
        }}
        if (!fx) {{
            throw new Error("Could not find or apply effect '" + requested + "'. Call ae_list_installed_scripts_and_plugins with query_live_effects=true to inspect exact installed effect names.");
        }}
        if (args.customName) fx.name = String(args.customName);

        var appliedParams = [];
        if (args.params) {{
            for (var pName in args.params) {{
                if (args.params.hasOwnProperty(pName)) {{
                    var pVal = args.params[pName];
                    var subProp = fx.property(pName);
                    if (!subProp && (/^[0-9]+$/.test(pName))) {{
                        subProp = fx.property(parseInt(pName, 10));
                    }}
                    if (subProp) {{
                        if (subProp.propertyValueType === PropertyValueType.COLOR) {{
                            pVal = __agyNormalizeColor(pVal, [1, 1, 1]);
                        }}
                        subProp.setValue(pVal);
                        appliedParams.push(subProp.name);
                    }}
                }}
            }}
        }}

        var propSummary = [];
        for (var i = 1; i <= fx.numProperties; i++) {{
            var p = fx.property(i);
            var valPreview = null;
            try {{ valPreview = p.value; }} catch (_) {{}}
            propSummary.push({{
                index: i,
                name: p.name,
                matchName: p.matchName,
                value: valPreview
            }});
        }}
        return {{
            layer: lyr.name,
            effectName: fx.name,
            matchName: fx.matchName,
            appliedParams: appliedParams,
            properties: propSummary
        }};
        """
        return run_extendscript(jsx, undo_name="Apply Effect", label="ae_apply_effect")

    if name == "ae_get_layer_properties":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var maxDepth = (args.maxDepth !== undefined) ? parseInt(args.maxDepth, 10) : 3;
        var root = args.groupPath ? __agyResolveProperty(lyr, args.groupPath) : lyr;

        function dumpTree(propOrGroup, depth) {{
            var node = {{
                name: propOrGroup.name,
                matchName: propOrGroup.matchName || null
            }};
            if (propOrGroup.numProperties !== undefined && propOrGroup.numProperties > 0) {{
                node.numProperties = propOrGroup.numProperties;
                if (depth < maxDepth) {{
                    var children = [];
                    for (var i = 1; i <= propOrGroup.numProperties; i++) {{
                        try {{
                            children.push(dumpTree(propOrGroup.property(i), depth + 1));
                        }} catch (_) {{}}
                    }}
                    node.properties = children;
                }}
            }} else {{
                try {{ node.value = propOrGroup.value; }} catch (_) {{}}
                try {{ node.numKeys = propOrGroup.numKeys; }} catch (_) {{}}
                try {{ if (propOrGroup.expression) node.expression = propOrGroup.expression; }} catch (_) {{}}
            }}
            return node;
        }}
        return dumpTree(root, 0);
        """
        return run_extendscript(jsx, label="ae_get_layer_properties")

    if name == "ae_capture_frame":
        out_path = args.get("outputPath")
        if not out_path:
            out_path = str(IPC_TEMP_DIR / f"frame_{int(time.time())}_{uuid.uuid4().hex[:6]}.png")
        out_file = Path(out_path).resolve()
        out_file.parent.mkdir(parents=True, exist_ok=True)
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var t = (args.time !== undefined && args.time !== null) ? Number(args.time) : comp.time;
        var outFile = new File({js_val(str(out_file))});
        if (outFile.exists) outFile.remove();
        var origRes = comp.resolutionFactor;
        var useDraft = (args.draftResolution === undefined) ? (comp.width >= 2560) : Boolean(args.draftResolution);
        try {{
            if (useDraft) {{
                try {{ comp.resolutionFactor = (comp.width >= 3840) ? [4, 4] : [2, 2]; }} catch (_) {{}}
            }}
            if (typeof comp.saveFrameToPng === "function") {{
                comp.saveFrameToPng(t, outFile);
            }}
        }} finally {{
            if (useDraft) {{
                try {{ comp.resolutionFactor = origRes; }} catch (_) {{}}
            }}
        }}
        return {{
            compName: comp.name,
            time: t,
            outputPath: outFile.fsName,
            exists: outFile.exists
        }};
        """
        res = run_extendscript(jsx, label="ae_capture_frame")
        # Wait cleanly until AE finishes flushing the full PNG (verify PNG IEND trailer, not just 0-byte stub)
        deadline = time.time() + 6.0
        while time.time() < deadline:
            try:
                if out_file.exists():
                    sz = out_file.stat().st_size
                    if sz > 32:
                        with open(out_file, "rb") as _pf:
                            _pf.seek(max(0, sz - 24))
                            if b"IEND" in _pf.read(24):
                                break
            except OSError:
                pass
            time.sleep(0.1)
        if isinstance(res.get("result"), dict):
            res["result"]["exists"] = out_file.exists()
            res["result"]["sizeBytes"] = out_file.stat().st_size if out_file.exists() else 0
        if args.get("returnInlineImage", True) and out_file.exists() and out_file.stat().st_size > 0:
            img_block = encode_image_for_mcp(out_file)
            if img_block:
                res["_mcp_images"] = [img_block]
        return res

    if name == "ae_render_comp":
        out_path = str(Path(args["outputPath"]).resolve())
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        use_aerender = bool(args.get("useAerender", False))
        comp_name = args.get("compName")

        if use_aerender:
            if not AERENDER_EXE.exists():
                return {"ok": False, "error": f"aerender.exe not found at {AERENDER_EXE}"}
            temp_aep = IPC_TEMP_DIR / f"render_proj_{int(time.time())}_{uuid.uuid4().hex[:6]}.aep"
            prep_jsx = f"""
            var comp = __agyFindComp({js_val(comp_name)});
            var usedTemp = false;
            var aepPath = null;
            if (app.project.file && app.project.file.exists) {{
                app.project.save();
                aepPath = app.project.file.fsName;
            }} else {{
                var aepFile = new File({js_val(str(temp_aep))});
                app.project.save(aepFile);
                aepPath = aepFile.fsName;
                usedTemp = true;
            }}
            return {{ compName: comp.name, aepPath: aepPath, usedTemp: usedTemp }};
            """
            prep = run_extendscript(prep_jsx, label="ae_render_comp_save")
            if not prep.get("ok"):
                return prep
            resolved_comp_name = prep["result"]["compName"]
            aep_path = prep["result"]["aepPath"]
            used_temp = bool(prep["result"].get("usedTemp", False))
            cmd = [
                str(AERENDER_EXE),
                "-project", aep_path,
                "-comp", resolved_comp_name,
                "-output", out_path,
            ]
            if args.get("startFrame") is not None:
                cmd += ["-s", str(int(args["startFrame"]))]
            if args.get("endFrame") is not None:
                cmd += ["-e", str(int(args["endFrame"]))]
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=300,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                return {
                    "ok": proc.returncode == 0,
                    "result": {
                        "engine": "aerender.exe",
                        "returnCode": proc.returncode,
                        "outputPath": out_path,
                        "stdoutTail": proc.stdout[-1500:] if proc.stdout else "",
                        "stderrTail": proc.stderr[-1500:] if proc.stderr else "",
                    },
                }
            finally:
                if used_temp and temp_aep.exists():
                    try:
                        temp_aep.unlink()
                    except Exception:
                        pass

        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var rqi = app.project.renderQueue.items.add(comp);
        var om = rqi.outputModule(1);
        om.file = new File({js_val(out_path)});
        app.project.renderQueue.render();
        return {{
            engine: "renderQueue",
            compName: comp.name,
            outputPath: om.file.fsName,
            status: String(rqi.status)
        }};
        """
        return run_extendscript(jsx, label="ae_render_comp", timeout=180.0)

    if name == "ae_list_installed_scripts_and_plugins":
        scripts_dir = AE_SUPPORT_DIR / "Scripts"
        scriptui_dir = scripts_dir / "ScriptUI Panels"
        plugins_dir = AE_SUPPORT_DIR / "Plug-ins"
        mediacore_dir = Path(r"C:\Program Files\Adobe\Common\Plug-ins\7.0\MediaCore")
        cep_sys_dir = Path(r"C:\Program Files (x86)\Common Files\Adobe\CEP\extensions")
        cep_user_dir = Path(os.environ.get("APPDATA", "")) / "Adobe" / "CEP" / "extensions"

        def list_files(folder: Path, patterns: List[str]) -> List[str]:
            if not folder.exists():
                return []
            out = []
            for p in sorted(folder.iterdir()):
                if p.is_file() and any(p.name.lower().endswith(ext) for ext in patterns):
                    out.append(p.name)
            return out

        def list_dirs(folder: Path) -> List[str]:
            if not folder.exists():
                return []
            return [p.name for p in sorted(folder.iterdir()) if p.is_dir()]

        ffx_files = []
        for root_dir in [scriptui_dir, AE_SUPPORT_DIR / "Presets"]:
            if root_dir.exists():
                for ffx in root_dir.rglob("*.ffx"):
                    ffx_files.append(str(ffx))

        info: Dict[str, Any] = {
            "scripts": list_files(scripts_dir, [".jsx", ".jsxbin"]),
            "scriptUIPanels": list_files(scriptui_dir, [".jsx", ".jsxbin"]),
            "easeAndWizzInstalled": (scriptui_dir / "easingExpressions").exists(),
            "autoSwayPresets": [str(p) for p in (scriptui_dir / "AutoSway_ffx").glob("*.ffx")] if (scriptui_dir / "AutoSway_ffx").exists() else [],
            "cepExtensions": sorted(list(set(list_dirs(cep_sys_dir) + list_dirs(cep_user_dir)))),
            "aePluginFolders": list_dirs(plugins_dir),
            "mediaCorePluginFolders": list_dirs(mediacore_dir),
            "presetCount": len(ffx_files),
        }

        if args.get("query_live_effects") and is_afterfx_running():
            search_q = (args.get("effectSearch") or "").lower()
            jsx = f"""
            var q = {js_val(search_q)};
            var list = [];
            if (app.effects) {{
                for (var i = 0; i < app.effects.length; i++) {{
                    var ef = app.effects[i];
                    if (!q || ef.displayName.toLowerCase().indexOf(q) !== -1 || ef.matchName.toLowerCase().indexOf(q) !== -1 || ef.category.toLowerCase().indexOf(q) !== -1) {{
                        list.push({{
                            displayName: ef.displayName,
                            matchName: ef.matchName,
                            category: ef.category
                        }});
                    }}
                }}
            }}
            return list;
            """
            live_fx = run_extendscript(jsx, label="ae_list_installed_effects", auto_launch=False)
            info["liveEffects"] = live_fx.get("result")

        return {"ok": True, "result": info}

    if name == "ae_run_installed_script":
        script_name = args["scriptName"]
        mode = args.get("mode", "auto")
        comp_name = args.get("compName")
        select_layers = args.get("selectLayers") or []

        # Search for matching script file (.jsx / .jsxbin) on disk
        search_dirs = [
            AE_SUPPORT_DIR / "Scripts" / "ScriptUI Panels",
            AE_SUPPORT_DIR / "Scripts",
        ] + [d / "Scripts" for d in get_user_ae_version_dirs()] + [
            d / "Scripts" / "ScriptUI Panels" for d in get_user_ae_version_dirs()
        ]
        found_path: Optional[Path] = None
        cand_path = Path(script_name)
        if cand_path.is_absolute():
            if cand_path.suffix.lower() not in (".jsx", ".jsxbin"):
                return {"ok": False, "error": "Only .jsx and .jsxbin script files may be executed."}
            if cand_path.exists():
                found_path = cand_path
        if not found_path:
            for d in search_dirs:
                if not d.exists():
                    continue
                for f in d.iterdir():
                    if (
                        f.is_file()
                        and f.suffix.lower() in (".jsx", ".jsxbin")
                        and (
                            f.name.lower() == script_name.lower()
                            or f.stem.lower() == script_name.lower()
                        )
                    ):
                        found_path = f
                        break
                if found_path:
                    break

        jsx = f"""
        var scriptName = {js_val(script_name)};
        var filePath = {js_val(str(found_path) if found_path else None)};
        var mode = {js_val(mode)};
        var compName = {js_val(comp_name)};
        var selectLayers = {js_val(select_layers)};

        if (compName || (selectLayers && selectLayers.length > 0)) {{
            var comp = __agyFindComp(compName);
            try {{ comp.openInViewer(); }} catch (_) {{}}
            if (selectLayers && selectLayers.length > 0) {{
                for (var i = 1; i <= comp.numLayers; i++) {{
                    comp.layer(i).selected = false;
                }}
                for (var j = 0; j < selectLayers.length; j++) {{
                    var lyr = __agyFindLayer(comp, selectLayers[j]);
                    lyr.selected = true;
                }}
            }}
        }}

        var cmdId = 0;
        if (mode === "auto" || mode === "menu_command") {{
            cmdId = app.findMenuCommandId(scriptName);
            if (!cmdId && filePath) {{
                var fObj = new File(filePath);
                cmdId = app.findMenuCommandId(fObj.name);
                if (!cmdId) {{
                    var noExt = fObj.name.replace(/\\.(jsx|jsxbin)$/i, "");
                    cmdId = app.findMenuCommandId(noExt);
                }}
            }}
            if (cmdId && cmdId !== 0) {{
                app.executeCommand(cmdId);
                return {{
                    executed: true,
                    method: "menu_command",
                    commandId: cmdId,
                    scriptName: scriptName,
                    filePath: filePath
                }};
            }}
        }}

        if (!filePath) {{
            throw new Error("Could not find installed script '" + scriptName + "' in Scripts or ScriptUI Panels.");
        }}
        var scriptFile = new File(filePath);
        if (!scriptFile.exists) {{
            throw new Error("Script file does not exist: " + filePath);
        }}
        $.evalFile(scriptFile);
        return {{
            executed: true,
            method: "eval_file",
            scriptName: scriptFile.name,
            filePath: scriptFile.fsName
        }};
        """
        return run_extendscript(jsx, label="ae_run_installed_script")

    if name == "ae_apply_ease_and_wizz":
        curve = str(args.get("curve", "expo")).lower().strip()
        direction = str(args.get("direction", "inout")).lower().strip()
        keys = str(args.get("keys", "all")).lower().strip()
        curvaceous = bool(args.get("curvaceous", False))

        # Strict allowlist validation to prevent path traversal (hyphens allowed in keys like 'start-and-end')
        if not (re.fullmatch(r"[a-z0-9]+", curve) and re.fullmatch(r"[a-z]+", direction) and re.fullmatch(r"[a-z0-9-]+", keys)):
            return {"ok": False, "error": "Invalid Ease and Wizz curve, direction, or keys parameter."}

        easing_dir = (AE_SUPPORT_DIR / "Scripts" / "ScriptUI Panels" / "easingExpressions").resolve()
        if not easing_dir.exists():
            return {"ok": False, "error": f"Ease and Wizz easingExpressions folder not found at {easing_dir}"}

        flavor = "curvaceous" if curvaceous else "easeandwizz"
        candidates = [
            f"{curve}-{direction}-{flavor}-{keys}.txt",
            f"{curve}-{direction}-easeandwizz-{keys}.txt",
            f"{curve}-{direction}-easeandwizz-all.txt",
        ]
        fpath: Optional[Path] = None
        for cand_name in candidates:
            cand = (easing_dir / cand_name).resolve()
            if cand.is_relative_to(easing_dir) and cand.is_file():
                fpath = cand
                break
        if fpath is None:
            return {"ok": False, "error": f"Ease and Wizz expression file not found: {candidates[0]}"}

        expr_code = fpath.read_text(encoding="utf-8", errors="replace")
        jsx = f"""
        var args = {js_val(args)};
        var exprCode = {js_val(expr_code)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        var prop = __agyResolveProperty(lyr, args.propertyPath);
        if (!prop.canSetExpression) {{
            throw new Error("Property '" + prop.name + "' cannot receive expressions.");
        }}
        prop.expression = exprCode;
        return {{
            layer: lyr.name,
            property: prop.name,
            easeAndWizzFile: {js_val(fpath.name)},
            expressionEnabled: prop.expressionEnabled,
            expressionError: prop.expressionError || null
        }};
        """
        return run_extendscript(jsx, undo_name="Apply Ease and Wizz", label="ae_apply_ease_and_wizz")

    if name == "ae_decompose_text":
        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var layer = __agyFindLayer(comp, args.layer);
        if (!(layer instanceof TextLayer)) {{
            throw new Error("Layer '" + layer.name + "' is not a TextLayer.");
        }}
        var splitMode = String(args.splitInto || "characters").toLowerCase();
        var useExpr = (args.preserveOriginalPositionWithExpressions === undefined) ? true : Boolean(args.preserveOriginalPositionWithExpressions);

        var textPos = layer.position.value;
        var textString = layer.sourceText.value.toString();
        var textBox = layer.sourceRectAtTime(comp.time, false);
        var textJust = layer.property("ADBE Text Properties").property("ADBE Text Document").value.justification;
        var textOffset = 0;
        if (textJust == ParagraphJustification.CENTER_JUSTIFY) textOffset -= textBox.width / 2;
        else if (textJust == ParagraphJustification.RIGHT_JUSTIFY) textOffset -= textBox.width;
        var textStartPos = [textPos[0] + textOffset, textPos[1], textPos.length > 2 ? textPos[2] : 0];
        var createdLayers = [];
        var __prevDraftDec = Boolean(comp.draft3d);
        try {{ comp.draft3d = true; }} catch (_) {{}}
        try {{

        if (splitMode === "words") {{
            var words = textString.split(/\\s+/);
            var lastLength = 0;
            for (var wordId = 0; wordId < words.length; wordId++) {{
                var word = words[wordId];
                if (!word) continue;
                var newLayer = layer.duplicate();
                newLayer.selected = false;
                newLayer.name = word;
                if (useExpr) {{
                    var animator = newLayer.property("ADBE Text Properties").property("ADBE Text Animators").addProperty("ADBE Text Animator");
                    var opacityProp = animator.property("ADBE Text Animator Properties").addProperty("ADBE Text Opacity");
                    var expressionSelector = animator.property("ADBE Text Selectors").addProperty("ADBE Text Expressible Selector");
                    opacityProp.setValue(0);
                    expressionSelector.property("ADBE Text Expressible Amount").expression = "selectorValue * (textIndex != " + (wordId + 1) + ");";
                    animator.property("ADBE Text Selectors").property("ADBE Text Expressible Selector").property("ADBE Text Range Type2").setValue(3);
                }} else {{
                    newLayer.sourceText.setValue(word);
                    var wordWidth = newLayer.sourceRectAtTime(comp.time, false).width;
                    if (wordId > 0) lastLength += 25;
                    newLayer.position.setValue([textStartPos[0] + lastLength, textStartPos[1]]);
                    lastLength += wordWidth;
                }}
                createdLayers.push(__agySerializeLayerSummary(newLayer));
            }}
        }} else if (splitMode === "lines") {{
            var lines = textString.split(/\\r+|\\n+/);
            var lastY = 0;
            for (var lineId = 0; lineId < lines.length; lineId++) {{
                var line = lines[lineId];
                if (!line) continue;
                var newLayer2 = layer.duplicate();
                newLayer2.selected = false;
                newLayer2.name = line;
                if (useExpr) {{
                    var animator2 = newLayer2.property("ADBE Text Properties").property("ADBE Text Animators").addProperty("ADBE Text Animator");
                    var opacityProp2 = animator2.property("ADBE Text Animator Properties").addProperty("ADBE Text Opacity");
                    var expressionSelector2 = animator2.property("ADBE Text Selectors").addProperty("ADBE Text Expressible Selector");
                    opacityProp2.setValue(0);
                    expressionSelector2.property("ADBE Text Expressible Amount").expression = "selectorValue * (textIndex != " + (lineId + 1) + ");";
                    animator2.property("ADBE Text Selectors").property("ADBE Text Expressible Selector").property("ADBE Text Range Type2").setValue(4);
                }} else {{
                    newLayer2.sourceText.setValue(line);
                    var lineHeight = newLayer2.sourceRectAtTime(comp.time, false).height;
                    newLayer2.position.setValue([textStartPos[0], textStartPos[1] + lastY]);
                    lastY += lineHeight + 25;
                }}
                createdLayers.push(__agySerializeLayerSummary(newLayer2));
            }}
        }} else {{
            var numSkips = 0;
            for (var charId = 0; charId < textString.length; charId++) {{
                var ch = textString.charAt(charId);
                if (/\\s+/.test(ch)) {{
                    numSkips++;
                    continue;
                }}
                var newLayer3 = layer.duplicate();
                newLayer3.selected = false;
                newLayer3.name = ch;
                if (useExpr) {{
                    var animator3 = newLayer3.property("ADBE Text Properties").property("ADBE Text Animators").addProperty("ADBE Text Animator");
                    var opacityProp3 = animator3.property("ADBE Text Animator Properties").addProperty("ADBE Text Opacity");
                    var expressionSelector3 = animator3.property("ADBE Text Selectors").addProperty("ADBE Text Expressible Selector");
                    opacityProp3.setValue(0);
                    expressionSelector3.property("ADBE Text Expressible Amount").expression = "selectorValue * (textIndex != " + (charId + 1 - numSkips) + ");";
                    animator3.property("ADBE Text Selectors").property("ADBE Text Expressible Selector").property("ADBE Text Range Type2").setValue(2);
                }} else {{
                    newLayer3.sourceText.setValue(ch);
                    newLayer3.position.setValue([textStartPos[0] + textBox.width * (charId / textString.length), textStartPos[1]]);
                }}
                createdLayers.push(__agySerializeLayerSummary(newLayer3));
            }}
        }}
        }} finally {{
            try {{ comp.draft3d = __prevDraftDec; }} catch (_) {{}}
        }}
        layer.enabled = false;
        return {{
            originalLayer: layer.name,
            splitInto: splitMode,
            createdCount: createdLayers.length,
            createdLayers: createdLayers
        }};
        """
        return run_extendscript(jsx, undo_name="Decompose Text", label="ae_decompose_text")

    if name == "ae_apply_preset":
        preset_q = args["presetNameOrPath"]
        preset_path: Optional[Path] = None
        cand = Path(preset_q)
        if cand.is_absolute():
            if cand.suffix.lower() != ".ffx":
                return {"ok": False, "error": "Preset file must have a .ffx extension."}
            if cand.exists():
                preset_path = cand
        else:
            preset_roots = [
                AE_SUPPORT_DIR / "Scripts" / "ScriptUI Panels" / "AutoSway_ffx",
                AE_SUPPORT_DIR / "Presets",
            ] + [d / "Presets" for d in get_user_ae_version_dirs()]
            for root_dir in preset_roots:
                if root_dir.exists():
                    for p in root_dir.rglob("*.ffx"):
                        if p.name.lower() == preset_q.lower() or p.stem.lower() == preset_q.lower():
                            preset_path = p
                            break
                if preset_path:
                    break
        if not preset_path:
            return {"ok": False, "error": f"Preset file not found: {preset_q}"}

        jsx = f"""
        var args = {js_val(args)};
        var comp = __agyFindComp(args.compName);
        var lyr = __agyFindLayer(comp, args.layer);
        for (var i = 1; i <= comp.numLayers; i++) comp.layer(i).selected = false;
        lyr.selected = true;
        var ffxFile = new File({js_val(str(preset_path))});
        lyr.applyPreset(ffxFile);
        return __agySerializeLayerSummary(lyr);
        """
        return run_extendscript(jsx, undo_name="Apply Preset", label="ae_apply_preset")

    if name == "ae_execute_jsx":
        code = args.get("code")
        if not code:
            return {"ok": False, "error": "Provide either 'code' (ES3 ExtendScript) or 'steps' (batch array)."}
        undo_name = args.get("undoName", "MCP Script")
        # If caller explicitly disabled undoName ("") but wrote raw beginUndoGroup/endUndoGroup in code,
        # hoist into the guarded outer undo group so thrown errors can never leave AE's undo stack unbalanced.
        if not undo_name and ("beginUndoGroup" in code or "endUndoGroup" in code):
            undo_name = "MCP Script"
        return run_extendscript(code, undo_name=undo_name, label="ae_execute_jsx")

    extra_result = handle_extra_tool(name, args, run_extendscript, IPC_TEMP_DIR)
    if extra_result is not None:
        return extra_result

    roadmap_result = handle_roadmap_tool(name, args, run_extendscript)
    if roadmap_result is not None:
        return roadmap_result

    return {"ok": False, "error": f"Unknown tool: {name}"}


# ---------------------------------------------------------------------------
# MCP JSON-RPC 2.0 Stdio Server Loop
# ---------------------------------------------------------------------------

def send_jsonrpc_message(msg: Dict[str, Any], use_content_length: bool = False) -> None:
    payload = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    if use_content_length:
        header = f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii")
        sys.stdout.buffer.write(header + payload)
    else:
        sys.stdout.buffer.write(payload + b"\n")
    sys.stdout.buffer.flush()


def handle_resource_read(uri: str) -> Dict[str, Any]:
    if uri == "ae://project/summary":
        data = handle_tool_call("ae_get_project_info", {}) if is_afterfx_running() else {
            "ok": True,
            "result": {"running": False, "note": "After Effects 2023 is not currently running."},
        }
        return {
            "contents": [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(data, indent=2, ensure_ascii=False),
                }
            ]
        }
    if uri == "ae://comp/active":
        data = handle_tool_call("ae_get_comp_details", {}) if is_afterfx_running() else {
            "ok": True,
            "result": {"running": False, "note": "After Effects 2023 is not currently running."},
        }
        return {
            "contents": [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(data, indent=2, ensure_ascii=False),
                }
            ]
        }
    if uri == "ae://installed/inventory":
        data = handle_tool_call("ae_list_installed_scripts_and_plugins", {"query_live_effects": False})
        return {
            "contents": [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(data, indent=2, ensure_ascii=False),
                }
            ]
        }
    raise ValueError(f"Unknown resource URI: {uri}")


def handle_jsonrpc_request(req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = req.get("method")
    msg_id = req.get("id")
    params = req.get("params") or {}

    # Notifications (no id) do not receive a response
    if msg_id is None:
        return None

    if method == "initialize":
        client_version = params.get("protocolVersion", "2024-11-05")
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": client_version,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                    "prompts": {"listChanged": False},
                },
                "serverInfo": {
                    "name": f"after-effects-2023-{ACTIVE_PROFILE}" if ACTIVE_PROFILE != "full" else "after-effects-2023",
                    "version": "2.2.0",
                },
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": get_active_tools()}}

    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"resources": get_active_resources()}}

    if method == "resources/read":
        uri = params.get("uri", "")
        try:
            return {"jsonrpc": "2.0", "id": msg_id, "result": handle_resource_read(uri)}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": str(exc)},
            }

    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"prompts": get_active_prompts()}}

    if method == "prompts/get":
        p_name = params.get("name", "")
        p_args = params.get("arguments") or {}
        prompt_res = get_prompt_messages(p_name, p_args)
        if prompt_res is None:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": f"Unknown prompt: {p_name}"},
            }
        return {"jsonrpc": "2.0", "id": msg_id, "result": prompt_res}

    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        try:
            outcome = handle_tool_call(tool_name, tool_args)
            images = outcome.pop("_mcp_images", None) if isinstance(outcome, dict) else None
            is_err = not bool(outcome.get("ok", True))
            # Compact JSON saves extra response tokens across all profiles (strictly minified in lightweight)
            text_payload = (
                json.dumps(outcome, separators=(",", ":"), ensure_ascii=False)
                if ACTIVE_PROFILE == "lightweight"
                else json.dumps(outcome, ensure_ascii=False)
            )
            content_blocks: List[Dict[str, Any]] = [
                {
                    "type": "text",
                    "text": text_payload,
                }
            ]
            if images:
                content_blocks.extend(images)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": content_blocks,
                    "isError": is_err,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps({"ok": False, "error": str(exc)}, indent=2),
                        }
                    ],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {
            "code": -32601,
            "message": f"Method not found: {method}",
        },
    }


def main(profile: Optional[str] = None) -> None:
    # Support CLI flag `--profile lightweight|normal|full` or explicit launcher arg
    cli_profile = profile
    if cli_profile is None:
        argv = sys.argv[1:]
        for idx, tok in enumerate(argv):
            if tok == "--profile" and idx + 1 < len(argv):
                cli_profile = argv[idx + 1]
                break
            if tok.startswith("--profile="):
                cli_profile = tok.split("=", 1)[1]
                break
    if cli_profile:
        set_active_profile(cli_profile)

    stdin = sys.stdin.buffer
    use_content_length = False

    while True:
        line = stdin.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue

        if stripped.lower().startswith(b"content-length:"):
            use_content_length = True
            length = int(stripped.split(b":", 1)[1].strip())
            # Consume remaining headers until blank line
            while True:
                hdr = stdin.readline()
                if not hdr or hdr.strip() == b"":
                    break
            body = stdin.read(length)
            if not body:
                break
            raw_text = body.decode("utf-8", errors="replace")
        else:
            raw_text = stripped.decode("utf-8", errors="replace")

        try:
            msg = json.loads(raw_text)
        except Exception:
            continue

        if isinstance(msg, list):
            responses = []
            for item in msg:
                if isinstance(item, dict):
                    resp = handle_jsonrpc_request(item)
                    if resp is not None:
                        responses.append(resp)
            if responses:
                send_jsonrpc_message(responses, use_content_length=use_content_length)
        elif isinstance(msg, dict):
            resp = handle_jsonrpc_request(msg)
            if resp is not None:
                send_jsonrpc_message(resp, use_content_length=use_content_length)


if __name__ == "__main__":
    main()
