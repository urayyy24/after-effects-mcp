# How to Install Adobe After Effects MCP Server (v2.1)

You can install this MCP server in **2 ways**:
1. **[Option 1: Install Automatically Using an AI Agent](#option-1-install-using-an-ai-agent-fastest)** *(recommended — just copy-paste one prompt)*
2. **[Option 2: Manual Installation (Step-by-Step)](#option-2-manual-installation-step-by-step)**

Before starting, choose which of the **3 token-optimized versions** you want:

| Version | File to Run | Tools | Est. Tokens | Best For |
| :--- | :--- | :---: | :---: | :--- |
| **Lightweight** | `server_lightweight.py` | 10 | ~1.7k | Lowest token usage — core 2D layers, keyframes, expressions, basic effects/masks, previews. |
| **Normal** | `server_normal.py` | 16 | ~5.0k | Most motion designers — full 2D/typography/rigs/tracing/scripts/plugins + **basic 3D** (`ae_camera_rig`, 3D layers/lights). |
| **Full** | `server_full.py` *(or `server.py`)* | 18 | ~5.7k | Everything — adds complex Classic-3D builders (`ae_3d_scene`), 3D billboard orbit, and on-demand Timeline Pixel Art. |

---

## Option 1: Install Using an AI Agent (Fastest)

If you use **Antigravity**, **Claude Code**, **Cursor**, or **Windsurf**, copy and paste this prompt into your AI Agent *(replace `Normal` with `Lightweight` or `Full` if you prefer another tier)*:

```text
Install the Adobe After Effects MCP Server from https://github.com/urayyy24/after-effects-mcp on my Windows PC using the Normal version (server_normal.py).

Please do the following steps:
1. Download or clone https://github.com/urayyy24/after-effects-mcp into a clean folder on my PC.
2. (Optional) Install Pillow via `pip install -r requirements.txt` so storyboard previews and image-to-mask tracing work.
3. Run `python install.py` to install the CEP Bridge extension into %APPDATA%\Adobe\CEP\extensions\com.antigravity.ae-mcp, enable Adobe CEP PlayerDebugMode, and generate my local bridge auth token.
4. Add the `after-effects` server entry to my MCP config pointing to `server_normal.py` (using my exact Python executable path).
5. Run `python -W error -m unittest discover -s tests -v` to confirm everything passes, and tell me the one setting I need to check inside After Effects Preferences.
```

### Final Step Inside After Effects (Required Once)
After your AI Agent finishes:
1. Open **Adobe After Effects**.
2. Go to **Edit → Preferences → Scripting & Expressions**.
3. Check **Allow Scripts to Write Files and Access Network** and click **OK**.
4. **Restart After Effects**, then refresh MCP servers in your AI client.
5. *(Optional)* Open **Window → Extensions → Antigravity MCP Bridge** to view live commands, latency, Pause/Resume AI, Undo Last, and Purge Cache controls.

---

## Option 2: Manual Installation (Step-by-Step)

### Prerequisites
- **Windows 10 / 11**
- **Adobe After Effects** (2021–2026)
- **Python 3.10+** — verify by opening PowerShell and running:
  ```powershell
  python --version
  ```

### Step 1: Download the Repository
- **With Git:**
  ```powershell
  git clone https://github.com/urayyy24/after-effects-mcp.git
  cd after-effects-mcp
  ```
- **Without Git:**
  1. Go to `https://github.com/urayyy24/after-effects-mcp` (or the **Releases** page for `v2.1.0`).
  2. Click **Code → Download ZIP** (or download the release source archive).
  3. Extract it to a permanent folder, e.g. `C:\Tools\after-effects-mcp`, and open PowerShell in that folder.

### Step 2: (Optional) Install Pillow
Pillow enables **storyboard contact sheets**, **inline image resizing**, **image-to-mask contour tracing**, and **GIF/image pixel art**:
```powershell
pip install -r requirements.txt
```
*(Skip this if you only use the **Lightweight** profile and want zero third-party packages.)*

### Step 3: Run the One-Step Installer
```powershell
python install.py
```
This automatically:
- Copies `cep-bridge/` to `%APPDATA%\Adobe\CEP\extensions\com.antigravity.ae-mcp`
- Sets `PlayerDebugMode = 1` in `HKCU\Software\Adobe\CSXS.9` through `CSXS.15`
- Generates your private 256-bit local bridge token at `%LOCALAPPDATA%\AntigravityAEMCP\bridge_token.txt`
- Prints your ready-to-paste MCP configuration snippet

### Step 4: Enable Scripting in After Effects
1. Open **After Effects**.
2. Go to **Edit → Preferences → Scripting & Expressions**.
3. Enable **Allow Scripts to Write Files and Access Network**.
4. **Restart After Effects** so the CEP Bridge extension loads.

### Step 5: Connect Your AI Client (`mcp_config.json`)
Add the `"after-effects"` entry to your AI client's MCP config file:
- **Antigravity**: `%USERPROFILE%\.gemini\config\mcp_config.json`
- **Claude Desktop**: `%APPDATA%\Claude\claude_desktop_config.json`
- **Cursor**: `%USERPROFILE%\.cursor\mcp.json`

Pick **one** of the 3 versions below (replace `C:\\Tools\\after-effects-mcp` with your actual folder path):

#### Lightweight Version *(~1.7k tokens, core basics only)*
```json
{
  "mcpServers": {
    "after-effects": {
      "command": "python",
      "args": ["C:\\Tools\\after-effects-mcp\\server_lightweight.py"]
    }
  }
}
```

#### Normal Version *(~5.0k tokens, full 2D + rigs + basic 3D)*
```json
{
  "mcpServers": {
    "after-effects": {
      "command": "python",
      "args": ["C:\\Tools\\after-effects-mcp\\server_normal.py"]
    }
  }
}
```

#### Full Version *(~5.7k tokens, all 66 capabilities merged)*
```json
{
  "mcpServers": {
    "after-effects": {
      "command": "python",
      "args": ["C:\\Tools\\after-effects-mcp\\server_full.py"]
    }
  }
}
```
> **Tip:** You can also run `server.py` with `["C:\\Tools\\after-effects-mcp\\server.py", "--profile", "normal"]` or set `"env": { "AE_MCP_PROFILE": "lightweight" }`.

### Step 6: Verify Installation
1. Run the test suite in PowerShell:
   ```powershell
   python -W error -m unittest discover -s tests -v
   ```
2. Restart or refresh your AI client and ask: **"Check my After Effects status."**
3. Inside After Effects, open **Window → Extensions → Antigravity MCP Bridge** to confirm the badge shows **Secured** or **Synced (Daemon)**.

---

## Troubleshooting

- **Bridge panel doesn't show up under Window → Extensions:** Re-run `python install.py` and fully restart After Effects.
- **After Effects not auto-detected:** Set `"env": { "AE_SUPPORT_DIR": "C:\\Program Files\\Adobe\\Adobe After Effects 2023\\Support Files" }` in your `mcp_config.json` entry.
- **"Bridge is currently PAUSED" message:** Click **Resume AI** inside the **Antigravity MCP Bridge** panel in After Effects.
- **Switching versions later:** Simply change `server_lightweight.py` / `server_normal.py` / `server_full.py` in `mcp_config.json` and refresh MCP servers—no need to reinstall the CEP Bridge.
