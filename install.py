#!/usr/bin/env python3
"""
One-Step Installer for the Adobe After Effects MCP Server (Windows)
===================================================================
1. Copies the bundled `cep-bridge` extension to `%APPDATA%/Adobe/CEP/extensions/com.antigravity.ae-mcp`.
2. Enables `PlayerDebugMode = 1` in HKCU\\Software\\Adobe\\CSXS.9..15 so After Effects loads the local CEP bridge.
3. Initializes the per-user 256-bit auth token for the local bridge (`%LOCALAPPDATA%/AntigravityAEMCP/bridge_token.txt`).
4. Prints the ready-to-paste `mcp_config.json` snippet for Antigravity / Claude Desktop / Cursor.
"""

import json
import os
import shutil
import sys
from pathlib import Path

if os.name == "nt":
    import winreg  # type: ignore

REPO_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_DIR))
import server  # noqa: E402


def install_cep_extension() -> Path:
    src = REPO_DIR / "cep-bridge"
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise RuntimeError("APPDATA environment variable is not set.")
    dst = Path(appdata) / "Adobe" / "CEP" / "extensions" / "com.antigravity.ae-mcp"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    return dst


def enable_cep_debug_mode() -> None:
    if os.name != "nt":
        return
    for ver in range(9, 16):
        key_path = rf"Software\Adobe\CSXS.{ver}"
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                winreg.SetValueEx(key, "PlayerDebugMode", 0, winreg.REG_SZ, "1")
        except Exception as exc:
            print(f"[warn] Could not set PlayerDebugMode for CSXS.{ver}: {exc}")


def main() -> None:
    print("=== Adobe After Effects MCP Server v2.2 Installer ===")
    ae_dir = server.discover_ae_support_dir()
    print(f"Detected After Effects Support Files: {ae_dir}")
    if not (ae_dir / "AfterFX.exe").exists():
        print("[warn] AfterFX.exe was not found automatically. Set AE_SUPPORT_DIR in your MCP env config.")

    dst = install_cep_extension()
    print(f"[ok] Installed CEP Bridge extension to: {dst}")

    enable_cep_debug_mode()
    print("[ok] Enabled Adobe CEP PlayerDebugMode for CSXS.9 - CSXS.15")

    token = server.get_or_create_bridge_token()
    print(f"[ok] Bridge auth token ready ({len(token)} hex chars) at: {server.get_token_file_path()}")

    snippet = {
        "mcpServers": {
            "after-effects": {
                "command": sys.executable,
                "args": [str(REPO_DIR / "server.py")],
            }
        }
    }
    print("\nChoose one of the 3 token-optimized MCP versions for your mcp_config.json:")
    print("  1. Lightweight (~1.7k tokens, 10 tools): core 2D basics only -> server_lightweight.py")
    print("  2. Normal      (~5.0k tokens, 16 tools): full 2D + motion/rigs + basic 3D -> server_normal.py")
    print("  3. Full        (~5.7k tokens, 18 tools): all 66 capabilities merged -> server_full.py (or server.py)\n")
    print(json.dumps(snippet, indent=2))
    print("\nOr point args at server_lightweight.py / server_normal.py / server_full.py (or add '--profile', 'normal').")
    anime_installer = REPO_DIR / "addons" / "anime-mask" / "install_addon.py"
    if "--with-anime-mask" in sys.argv[1:]:
        if anime_installer.is_file():
            print("\n--- Installing Optional Anime Mask Tracking Add-on ---")
            import subprocess
            subprocess.run([sys.executable, str(anime_installer)], check=False)
        else:
            print("\n[warn] addons/anime-mask/install_addon.py not found; download the add-on into addons/anime-mask/.")
    elif anime_installer.is_file():
        print("\nOptional Add-on available: Anime Mask Tracking (anime cel mode + held-frame & cut detection)")
        print("  Install with: python addons/anime-mask/install_addon.py  (or python install.py --with-anime-mask)")
    print("\nNext steps:")
    print("1. Open After Effects -> Edit > Preferences > Scripting & Expressions.")
    print("2. Enable 'Allow Scripts to Write Files and Access Network'.")
    print("3. Restart After Effects and refresh MCP servers in your AI client.")


if __name__ == "__main__":
    main()
