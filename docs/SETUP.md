# Virtual Mouse Pro — Setup, Cross-System Deployment & Troubleshooting Guide

This guide provides repeatable installation, configuration, validation, and troubleshooting instructions for deploying **Virtual Mouse Pro** on:
1. **Windows 10/11 + Ubuntu 24.04 on WSL2** (Dual-Environment WSL2 Mode — running the application inside Ubuntu WSL2 while controlling the Windows desktop cursor and streaming physical webcam frames).
2. **Windows 10/11 (Native)**.
3. **Ubuntu / Debian Linux (Native X11)**.

No machine-specific paths, usernames, or drive letters are required; the application resolves paths relative to the repository root (`<PROJECT_ROOT>`) and supports environment variable overrides.

---

## 1. Prerequisites

| Requirement | Windows + Ubuntu WSL2 | Native Windows 10/11 | Native Ubuntu Linux (X11) |
| :--- | :--- | :--- | :--- |
| **Operating System** | Windows 10/11 with WSL2 (`wsl --install -d Ubuntu-24.04`) | Windows 10/11 (64-bit) | Ubuntu 22.04 / 24.04 (`Xorg` session) |
| **Python Version** | Python 3.12 on Windows **and** Python 3.12 in Ubuntu WSL2 | Python 3.12 | Python 3.12 |
| **Webcam** | Internal or USB webcam enabled in Windows Device Manager | Internal or USB webcam | V4L2-compatible USB/integrated webcam (`/dev/video0`) |
| **WSL Interop** | Enabled (default in WSL2: `/proc/sys/fs/binfmt_misc/WSLInterop`) | N/A | N/A |

---

## 2. Step-by-Step Setup on a New Windows + Ubuntu WSL2 Computer

When running Virtual Mouse Pro from **Ubuntu WSL2**, all computer vision, MediaPipe 21-landmark hand tracking, gesture state machines, FastAPI endpoints, and Supabase persistence run inside Ubuntu WSL2. When `/dev/video*` is not attached to the WSL2 VM, the application uses a lightweight Windows Python companion worker (`venv/Scripts/python.exe`) over an authenticated OS pipe to read raw camera frames (`WSLHostCameraCapture`) and move the native Windows desktop cursor (`WSLHostDesktopBridge`).

### Step 2.1 — Place the Project in a Shared Directory
Place or clone the project on your Windows filesystem so both Windows Python and Ubuntu WSL2 can access the same directory:
- Example Windows path: `<DRIVE>:\<path>\virtual-mouse`
- Corresponding Ubuntu WSL2 path: `/mnt/<drive>/<path>/virtual-mouse`

### Step 2.2 — Create the Windows Companion Virtual Environment (PowerShell)
Open **Windows PowerShell** in the project root:
```powershell
cd "<DRIVE>:\<path>\virtual-mouse"

# Verify Python 3.12 is installed on Windows
python --version

# Create the Windows virtual environment at ./venv
python -m venv venv
.\venv\Scripts\activate

# Install required packages (OpenCV, PyAutoGUI, Pynput, Screeninfo, etc.)
pip install --upgrade pip
pip install -r requirements.txt
```
> **Why `./venv` is needed for WSL2 Bridge Mode:** `find_windows_python()` in `src/platform_adapter/wsl_bridge.py` automatically discovers `<PROJECT_ROOT>/venv/Scripts/python.exe` (or `.venv/Scripts/python.exe`, or `VMOUSE_WINDOWS_PYTHON`) to run the token-authenticated camera and desktop mouse companion workers on the Windows host.

### Step 2.3 — Create the Ubuntu WSL2 Virtual Environment (Ubuntu Terminal)
Open your **Ubuntu WSL2** terminal:
```bash
cd "/mnt/<drive>/<path>/virtual-mouse"

# 1. Install required Ubuntu system packages
sudo apt update
sudo apt install -y python3 python3-venv python3-pip python3-tk scrot libgl1 libglib2.0-0 v4l-utils

# 2. Create the Linux virtual environment at ./venv_linux
python3 -m venv venv_linux
source venv_linux/bin/activate

# 3. Install Python dependencies inside Ubuntu WSL2
pip install --upgrade pip
pip install -r requirements.txt
```

### Step 2.4 — Configure `.env` (Supabase Cloud & Server Settings)
Copy `.env.example` to `.env` in the project root:
```bash
cp .env.example .env
```
Edit `.env` with your Supabase project URL and public anon key:
```env
SUPABASE_URL=https://your-project-id.supabase.co
SUPABASE_ANON_KEY=your-anon-public-key

HOST=127.0.0.1
PORT=8000
```
If setting up a new Supabase project:
1. Open the **Supabase SQL Editor** and execute [`database/schema.sql`](../database/schema.sql) to create `profiles`, `gesture_history` (with `screenshot_path`), the private `screenshots` storage bucket, and Row Level Security (RLS) policies.
2. In **Authentication -> Providers -> Email**, disable **"Confirm email"** so newly registered accounts can sign in immediately.

---

## 3. Validating Hardware & Bridges Before Starting (`--diagnose`)

From the **Ubuntu WSL2** terminal, run the built-in diagnostic check:
```bash
cd "/mnt/<drive>/<path>/virtual-mouse"
./venv_linux/bin/python -B src/main.py --diagnose
```

Expected healthy output on Ubuntu WSL2:
```text
================================================================
VIRTUAL MOUSE PRO — ENVIRONMENT & HARDWARE DIAGNOSTICS
================================================================
  Python Version : 3.12.x
  Detected OS    : Linux
  WSL2 Runtime   : True
  Display Server : WSLg + Host Desktop Bridge
  Mouse Backend  : WSLHostDesktopBridge (Available=True)
  Camera Adapter : LinuxCameraAdapter
  Monitors       : [(0, 0, <WIDTH>, <HEIGHT>)]
  Cloud Service  : Supabase Cloud (Connected=True)
  Linux /dev/video* Nodes      : None
  Accessible /dev/video* Nodes : None

[1/3] Testing Camera Capture...
  -> PASSED: Camera opened (index=0, backend=WSL_HOST_DSHOW, resolution=640x480, valid_frame=True)
[2/3] Testing MediaPipe 21-Landmark Hand Tracker on Physical Frame...
  -> PASSED: MediaPipe processed physical camera frame successfully.
[3/3] Testing Mouse Emergency Release Safety...
  -> PASSED: Mouse controller emergency release verified.
================================================================
```

---

## 4. Normal Application Startup & Shutdown

### Start from Ubuntu WSL2
```bash
cd "/mnt/<drive>/<path>/virtual-mouse"
./venv_linux/bin/python src/main.py
```
- Starts the FastAPI server on `http://127.0.0.1:8000`.
- Automatically launches the default Windows browser pointing to `http://127.0.0.1:8000` (or open `http://127.0.0.1:8000` manually).
- Sign in or create an account to open the dashboard and begin gesture control.

### Clean Shutdown
- Click **Stop Mouse** in the web UI to stop the gesture engine at any time, or press `Ctrl+C` in the Ubuntu WSL2 terminal.
- On shutdown, `engine_instance.stop()`, `adapter.release_all()`, and `atexit` handlers guarantee that all held mouse buttons are released and camera/bridge processes are terminated cleanly.

---

## 5. Configuration Environment Variables

All runtime behavior can be customized via environment variables (in `.env` or on the command line) without editing source code:

| Environment Variable | Default | Allowed Values | Description |
| :--- | :--- | :--- | :--- |
| `VMOUSE_CAM_ID` / `VMOUSE_CAM_INDEX` | `0` | `0`, `1`, `2`, ... | Preferred camera index probed first before fallback indices `[0, 1, 2]`. |
| `VMOUSE_CAM_BACKEND` | `auto` | `auto`, `dshow`, `msmf`, `v4l2`, `wsl_bridge`, `any` | Camera capture backend selection. |
| `VMOUSE_WSL_CAMERA_BRIDGE` | `auto` | `auto`, `enabled`, `disabled` | Controls whether Ubuntu WSL2 uses `WSLHostCameraCapture` when `/dev/video*` is absent. |
| `VMOUSE_WSL_MOUSE_MODE` | `auto` | `auto`, `host`, `x11` | `auto`/`host`: control native Windows desktop cursor via `WSLHostDesktopBridge`. `x11`: control only WSLg Linux X11 apps. |
| `VMOUSE_MOUSE_BACKEND` | `auto` | `auto`, `windows`, `linux`, `host`, `x11` | Overrides the platform mouse adapter mode. |
| `VMOUSE_WINDOWS_PYTHON` | *(auto)* | Path to `python.exe` | Explicit Linux path to the Windows Python interpreter if `venv/Scripts/python.exe` is in a custom location. |

---

## 6. Decision-Based Troubleshooting Guide (Cases A – F)

### Case A — Ubuntu WSL2, Host Bridge Available (Standard Operation)
- **Symptoms**: `--diagnose` shows `Display Server: WSLg + Host Desktop Bridge`, `Mouse Backend: WSLHostDesktopBridge (Available=True)`, and `backend=WSL_HOST_DSHOW`.
- **Verification**:
  1. Run `./venv_linux/bin/python -B src/main.py --diagnose`.
  2. Start the server: `./venv_linux/bin/python src/main.py`.
  3. Log in at `http://127.0.0.1:8000` and verify that the sidebar badge reads `Linux (WSLg + Host Desktop Bridge)`, no Wayland warning banner is displayed, and hand movement moves the native Windows cursor.

### Case B — Ubuntu WSL2 Shows False `"Linux Wayland Session Detected ... Please select 'Ubuntu on Xorg'"` Warning
- **Root Cause**: The second machine is running an older copy of the codebase where `LinuxPlatformAdapter.is_wayland()` checked `"WAYLAND_DISPLAY" in os.environ` without checking `self.is_wsl()`, or the browser cached an older `app.js` / old Python process is still bound to port `8000`.
- **How to Verify & Fix (Do NOT hide with CSS)**:
  1. Inspect `/api/engine/system_info` while the server is running:
     ```bash
     curl -s http://127.0.0.1:8000/api/engine/system_info | python3 -m json.tool
     ```
     Check that `"is_wsl": true`, `"is_wayland": false`, `"mouse_backend": "WSLHostDesktopBridge"`, and `"environment_warnings": []`.
  2. Ensure all required updated files are present on the second machine (specifically `src/platform_adapter/linux.py`, `src/platform_adapter/base.py`, `src/platform_adapter/wsl_bridge.py`, `src/platform_adapter/camera.py`, `src/core/gesture_engine.py`, `src/api/engine_routes.py`, `src/ui/app.js`, `src/main.py`, and `src/config.py`).
  3. Stop any stale Python server processes in Ubuntu WSL2 (`pkill -f "src/main.py"`), restart `./venv_linux/bin/python src/main.py`, and perform a hard browser reload (`Ctrl+F5`).

### Case C — Host Bridge Unavailable in Ubuntu WSL2
- **Symptoms**: `--diagnose` or the UI banner reports `WSL2 Host Desktop Bridge is unavailable...` or `falling back to WSLg X11 mouse injection`.
- **Diagnostic Steps**:
  1. **Check WSL Interop**:
     ```bash
     ls -l /proc/sys/fs/binfmt_misc/WSLInterop*
     echo "WSL_INTEROP=$WSL_INTEROP"
     ```
     If missing, ensure `/etc/wsl.conf` has `[interop]\nenabled=true`, then run `wsl --shutdown` in Windows PowerShell and reopen Ubuntu.
  2. **Check Windows Python Path**:
     ```bash
     ./venv_linux/bin/python -B -c "import sys; sys.path.insert(0, 'src'); from platform_adapter.wsl_bridge import find_windows_python; print('Windows Python:', find_windows_python())"
     ```
     If `None`, either create `./venv` on Windows (`python -m venv venv && .\venv\Scripts\pip install -r requirements.txt`) or export `VMOUSE_WINDOWS_PYTHON="/mnt/c/Path/To/python.exe"`.
  3. **Check Windows Venv Dependencies**:
     Verify that the Windows interpreter has `opencv-contrib-python`, `pyautogui`, `pynput`, and `screeninfo` installed:
     ```bash
     ./venv/Scripts/python.exe -c "import cv2, pyautogui, pynput, screeninfo; print('Windows bridge dependencies OK')"
     ```

### Case D — Ubuntu WSL2 Has No `/dev/video0`
- **Explanation**: By default, WSL2 does **not** pass USB webcams into `/dev/video*`. **This is normal and does not indicate failure** when `WSLHostCameraCapture` is enabled (`VMOUSE_WSL_CAMERA_BRIDGE=auto`).
- **Verification**:
  Run `./venv_linux/bin/python -B src/main.py --diagnose`. Even when `Linux /dev/video* Nodes : None`, step `[1/3] Testing Camera Capture...` will report `PASSED: Camera opened (index=0, backend=WSL_HOST_DSHOW, resolution=640x480, valid_frame=True)`.
- **If Camera Still Fails to Open**:
  - Close any Windows applications locking the webcam (Zoom, Teams, Windows Camera app).
  - In Windows **Settings -> Privacy & security -> Camera**, ensure **Camera access** and **Let desktop apps access your camera** are turned **On**.

### Case E — Native Ubuntu/Linux Installation (Non-WSL2)
- **Explanation**: On a bare-metal or VM Ubuntu desktop installation (`is_wsl() == False`), there is no Windows host bridge.
- **Wayland vs. Xorg**:
  - Native Wayland (`XDG_SESSION_TYPE=wayland`) blocks unprivileged synthetic global mouse injection by security design. On a native Ubuntu desktop, log out and select **"Ubuntu on Xorg"** via the gear icon on the login screen.
- **Camera Permissions**:
  - Verify `/dev/video*` exists and your user is in the `video` group:
    ```bash
    ls -la /dev/video*
    sudo usermod -aG video $USER
    ```

### Case F — Camera & Hand Tracking Work, But Mouse Movement Does Not Work
- **Diagnostic Steps**:
  1. Check `/api/engine/telemetry` or `--diagnose` for `Mouse Backend`:
     - If `Mouse Backend` is `Xlib XTest (WSLg X11)`, cursor movement only affects Linux X11 windows inside WSLg, not the Windows desktop. Set `VMOUSE_WSL_MOUSE_MODE=auto` (or `host`) and verify `./venv/Scripts/python.exe` is installed so `WSLHostDesktopBridge` activates.
     - If `Mouse Backend` is `Unavailable`, `mouse_control_active` is automatically set to `False` so the UI never falsely reports mouse injection as active. Check `mouse_error` in `/api/engine/system_info`.
  2. Test real Windows desktop cursor movement directly from Ubuntu WSL2:
     ```bash
     ./venv_linux/bin/python -B -c "import sys; sys.path.insert(0, 'src'); from services.platform_service import get_platform_adapter; a = get_platform_adapter(); a.move_mouse(500, 500); a.release_all(); print('Backend:', a.get_mouse_backend_name(), 'LastActionOK:', a._last_action_ok, 'Error:', a.get_last_mouse_error())"
     ```

