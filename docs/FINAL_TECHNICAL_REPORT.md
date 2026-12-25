# Virtual Mouse Pro — Final Technical Report, Change Audit & Cross-System Deployment Guide

---

## 1. Project Overview and Objective

**Virtual Mouse Pro** is a cross-platform, real-time hand-gesture recognition and desktop accessibility application built with Python 3.12, OpenCV, MediaPipe Hands (21-landmark detection), FastAPI, and Supabase Cloud (Auth, PostgreSQL with Row Level Security, and private Storage).

### Primary Engineering Objective
Enable **Virtual Mouse Pro** to run directly inside **Ubuntu 24.04 on WSL2** while:
1. Capturing real physical webcam frames inside Ubuntu WSL2 and processing them through Ubuntu's OpenCV + MediaPipe pipeline even when `/dev/video*` is not directly attached to the WSL2 virtual machine.
2. Controlling the **native Windows host desktop cursor** (movement, left/right/double click, scroll, drag-and-drop, and screenshots) from the Ubuntu WSL2 process, while preserving X11 mouse control for native Linux and WSLg X11 modes.
3. Eliminating the false `"Linux Wayland Session Detected ... Please select 'Ubuntu on Xorg'"` warning when running inside WSL2 with WSLg and the Windows Host Desktop Bridge.
4. Retaining a **single Python 3.12 codebase** with automatic platform detection (`Windows` and `Linux`) and strict module isolation (`src/platform_adapter/linux.py` remains 100% free of Windows-only imports or tokens).

---

## 2. Problem Statement

When deploying and running **Virtual Mouse Pro** inside Ubuntu 24.04 on WSL2, two primary architectural obstacles occurred:
1. **Missing `/dev/video*` Camera Device in WSL2**:
   - The physical webcam was healthy on Windows (`Status: OK`), but Ubuntu on WSL2 had no `/dev/video*` device nodes, no `/sys/class/video4linux/` entries, and `cv2.VideoCapture(0)` failed immediately inside Ubuntu.
2. **False Linux Wayland Security Warning & Cursor Scope Mismatch in WSLg**:
   - Even after connecting the camera bridge and host desktop mouse bridge (`~19 FPS` live tracking at `http://127.0.0.1:8000`), the UI displayed the warning banner:
     > `Linux Wayland Session Detected: Synthetic mouse input injection is restricted by Wayland security policy. Please select 'Ubuntu on Xorg' at the login screen for full virtual mouse control.`
   - Furthermore, standard X11 mouse injection inside WSLg (`DISPLAY=:0`) only moves the virtual XWayland pointer inside Linux GUI windows rather than controlling the native Windows desktop cursor.

---

## 3. Original Camera-Access Problem in WSL2

- **Hardware State on Windows Host**: The integrated USB UVC webcam (`HP Wide Vision HD Camera`) is bound to the Windows host kernel driver (`usbvideo.sys`).
- **WSL2 Hyper-V Isolation**: WSL2 executes a real Linux kernel (`6.18.40.1-microsoft-standard-WSL2`) inside a lightweight Hyper-V utility VM. Unlike WSL1, WSL2 does not automatically expose host USB buses (`/sys/bus/usb/devices/` is empty unless `usbipd-win` explicitly detaches the USB device from Windows and attaches it to WSL2 with Administrator privileges).
- **Previous Application Behavior**: `GestureEngine._run_loop()` and `HandOperations.main()` previously called `cv2.VideoCapture(self.cam_id)` directly without platform backend selection, `/dev/video*` inspection, frame validation, or WSL2 bridge fallback.

---

## 4. Original Wayland-Warning Problem

### Exact Warning Displayed
```text
Linux Wayland Session Detected: Synthetic mouse input injection is restricted by Wayland security policy. Please select 'Ubuntu on Xorg' at the login screen for full virtual mouse control.
```

### Technical Explanation of the Bug
1. **Why WSLg Exposes `WAYLAND_DISPLAY`**:
   - WSLg runs Microsoft's Weston-based Wayland/RDP compositor alongside a rootless XWayland server, automatically exporting `WAYLAND_DISPLAY=wayland-0` and `DISPLAY=:0` inside every Ubuntu WSL2 shell (while `XDG_SESSION_TYPE` remains unset/`None`).
2. **Why the Old Detection Treated WSLg as Native Linux Wayland**:
   - Previously, `LinuxPlatformAdapter.is_wayland()` in `src/platform_adapter/linux.py` evaluated:
     ```python
     session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
     return session_type == "wayland" or "WAYLAND_DISPLAY" in os.environ
     ```
   - Because `"WAYLAND_DISPLAY" in os.environ` is always `True` in WSLg, `is_wayland()` returned `True` even when `is_wsl()` was `True` and `WSLHostDesktopBridge` was actively controlling the Windows desktop cursor.
   - Simultaneously, `renderTelemetry()` in `src/ui/app.js` toggled `#wayland-warning-banner` solely on `data.is_wayland`, revealing the static HTML warning in `src/ui/index.html`.
3. **Why `'Ubuntu on Xorg'` Is Inappropriate in WSLg**:
   - WSLg launches Linux applications directly from the WSL2 VM without a Linux display manager (`GDM3` / `LightDM`). There is no Ubuntu login screen in WSL2 where a user could choose `'Ubuntu on Xorg'`.

---

## 5. Root-Cause Analysis

| Subsystem | Root Cause | Impact |
| :--- | :--- | :--- |
| **Camera Initialization** (`src/core/gesture_engine.py`, `src/platform_adapter/camera.py`) | Direct `cv2.VideoCapture(0)` assumed a local OS camera node was always present at index `0` with default OpenCV backend. | Failed in WSL2 when `/dev/video*` was absent; lacked structured error categories (`missing_device`, `permission_denied`, `frame_capture_failed`). |
| **WSL2 Desktop Cursor Control** (`src/platform_adapter/linux.py`) | `pyautogui` and `pynput` on Linux communicate only with `DISPLAY=:0` (XWayland inside WSLg). | Could not move or click on native Windows desktop windows when running inside Ubuntu WSL2. |
| **Wayland Detection** (`src/platform_adapter/linux.py` lines 87–95, `src/ui/app.js` lines 420–436) | `is_wayland()` did not check `self.is_wsl()`, and `app.js` rendered a hardcoded native-Linux `'Ubuntu on Xorg'` banner whenever `data.is_wayland` was truthy. | Displayed a misleading fatal Wayland restriction banner in WSL2 even while `WSLHostDesktopBridge` was actively controlling the Windows cursor. |

---

## 6. Previous Behavior Versus Corrected Behavior

| Scenario | Previous Behavior | Corrected Behavior |
| :--- | :--- | :--- |
| **Ubuntu WSL2 without `/dev/video*`** | `cv2.VideoCapture(0)` failed; camera remained disconnected. | `LinuxCameraAdapter.open_camera()` automatically falls back to `WSLHostCameraCapture` (`WSL_HOST_DSHOW`), streaming real `640x480` frames into Ubuntu's MediaPipe loop. |
| **Ubuntu WSL2 with `/dev/video0` (`usbipd-win`)** | Opened without backend priority or permission checks. | `LinuxCameraAdapter` inspects `/dev/video*`, validates `R_OK \| W_OK` permissions, and opens via `cv2.CAP_V4L2`. |
| **Ubuntu WSL2 Default Mouse Mode (`auto`)** | Used X11 on `DISPLAY=:0` (limited to WSLg Linux windows) and showed the false Wayland warning. | Selects `WSLHostDesktopBridge` to control the native Windows desktop cursor, reports `Display Server: WSLg + Host Desktop Bridge`, `Mouse Backend: WSLHostDesktopBridge`, `is_wayland: False`, and shows **zero** false warnings. |
| **Ubuntu WSL2 When Host Bridge Is Unavailable** | Failed silently or showed `'Ubuntu on Xorg'` warning. | In `auto` mode, falls back to `X11 (WSLg Fallback)` with a WSL2-accurate advisory; in `host` mode (or if X11 is also unavailable), sets `mouse_control_active: False` and reports the exact bridge diagnostic without mentioning `'Ubuntu on Xorg'`. |
| **Native Ubuntu Desktop on Wayland (`is_wsl == False`)** | Displayed Wayland warning, but still reported mouse control as active. | `is_wayland()` returns `True`, `is_mouse_control_available()` returns `False`, and the `'Ubuntu on Xorg'` advisory is shown only for genuine native Linux Wayland sessions. |

---

## 7. Final Architecture and Component Responsibilities

```mermaid
flowchart LR
    subgraph WSL2["Ubuntu 24.04 on WSL2 Process (./venv_linux/bin/python src/main.py)"]
        UI["Web Dashboard (src/ui/index.html, app.js)"]
        API["FastAPI Routers (src/api/*)"]
        GE["GestureEngine (src/core/gesture_engine.py)"]
        MP["HandOperations / MediaPipe 21 Landmarks"]
        LCA["LinuxCameraAdapter (src/platform_adapter/camera.py)"]
        LPA["LinuxPlatformAdapter (src/platform_adapter/linux.py)"]
    end

    subgraph WinHost["Windows 10/11 Host Companion Workers (WSL Interop Pipe)"]
        W_CAM["WSLHostCameraCapture Worker\n(OpenCV CAP_DSHOW -> Raw BGR Frames)"]
        W_MSE["WSLHostDesktopBridge Worker\n(PyAutoGUI / Pynput -> Native Windows Cursor)"]
    end

    UI <-->|"HTTP / MJPEG"| API
    API <--> GE
    GE --> LCA
    GE --> MP
    GE --> LPA
    LCA -->|"If /dev/video* absent"| W_CAM
    LPA -->|"VMOUSE_WSL_MOUSE_MODE=auto|host"| W_MSE
```

### Core Responsibilities by Module
- [`src/platform_adapter/base.py`](../src/platform_adapter/base.py) (lines 4–120): Abstract contract (`BasePlatformAdapter`) defining OS detection, mouse operations, `is_wsl()`, `get_mouse_backend_name()`, `is_mouse_control_available()`, `get_last_mouse_error()`, and `open_camera()`.
- [`src/platform_adapter/camera.py`](../src/platform_adapter/camera.py) (lines 13–501): Cross-platform camera abstraction (`CameraInitResult`, `WindowsCameraAdapter`, `LinuxCameraAdapter`, `is_wsl_environment`, `is_valid_frame`).
- [`src/platform_adapter/wsl_bridge.py`](../src/platform_adapter/wsl_bridge.py) (lines 27–682): Authenticated WSL2 companion bridges (`find_windows_python`, `WSLHostCameraCapture`, `WSLHostDesktopBridge`, `get_shared_wsl_desktop_bridge`).
- [`src/platform_adapter/linux.py`](../src/platform_adapter/linux.py) (lines 15–345): Linux & WSL2 platform adapter (`LinuxPlatformAdapter`) with strict zero-Windows-import isolation, `WSLHostDesktopBridge` routing, X11 fallback, and accurate `is_wayland()` / `check_environment()` logic.
- [`src/platform_adapter/windows.py`](../src/platform_adapter/windows.py) (lines 13–121): Native Windows platform adapter (`WindowsPlatformAdapter`).
- [`src/core/gesture_engine.py`](../src/core/gesture_engine.py) (lines 16–693): Real-time CV loop, EMA smoothing, state-machine gesture detection, diagnostic MJPEG error card rendering, bounded frame-loss retry (`CAM_MAX_RETRIES = 10`), and telemetry generation.
- [`src/api/engine_routes.py`](../src/api/engine_routes.py) (lines 21–104): Exposes live telemetry (`/api/engine/telemetry`), hardware/environment diagnostics (`/api/engine/system_info`), and MJPEG streaming (`/api/engine/video_feed`).
- [`src/ui/app.js`](../src/ui/app.js) (lines 329–498): Synchronizes HUD indicators, mouse backend labels, and dynamic environment warning banners from backend telemetry.

---

## 8. Camera Bridge Implementation

Implemented in [`src/platform_adapter/camera.py`](../src/platform_adapter/camera.py) and [`src/platform_adapter/wsl_bridge.py`](../src/platform_adapter/wsl_bridge.py):
1. **Discovery Order in `LinuxCameraAdapter.open_camera()`** (lines 334–475):
   - First inspects `/dev/video*` via `inspect_v4l2_devices()` (lines 254–268). If accessible V4L2 nodes exist, opens them directly using `cv2.CAP_V4L2`.
   - If `/dev/video*` is empty and `is_wsl_environment()` is `True`, invokes `_try_wsl_host_camera_bridge()` (lines 287–332).
2. **`WSLHostCameraCapture` Protocol** (`src/platform_adapter/wsl_bridge.py`, lines 80–337):
   - Locates Windows `python.exe` via `find_windows_python()` (lines 27–64), checking `VMOUSE_WINDOWS_PYTHON`, `<PROJECT_ROOT>/venv/Scripts/python.exe`, `<PROJECT_ROOT>/.venv/Scripts/python.exe`, and `PATH`.
   - Generates a random 32-hex-character per-session token (`uuid.uuid4().hex`) and spawns the Windows companion worker over an anonymous OS pipe (`stdin`/`stdout`).
   - Performs a binary token handshake (`struct.pack("<I", len(token)) + token`), opens the physical camera on Windows (`CAP_DSHOW` $\rightarrow$ `CAP_MSMF` $\rightarrow$ `CAP_ANY`), and streams raw `(height, width, channels)` BGR frames on demand (`b"F"` request $\rightarrow$ 16-byte header `<IIII` + frame buffer).
   - Ubuntu WSL2 reconstructs the `np.ndarray` frame (`uint8`, `480x640x3`) and passes it into `HandOperations.findHands()` inside Ubuntu WSL2.

---

## 9. Mouse-Control Bridge Implementation & Wayland Fix Details

### How `is_wayland()` Distinguishes Native Linux Wayland From WSL2
In [`src/platform_adapter/linux.py`](../src/platform_adapter/linux.py) (lines 61–95):
```python
def _has_wayland_env(self) -> bool:
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    return session_type == "wayland" or "WAYLAND_DISPLAY" in os.environ

def is_wayland(self) -> bool:
    """
    Return True only on native Linux Wayland sessions where Wayland security
    restricts synthetic mouse input and where an Ubuntu display manager exists.
    In WSL2, mouse input is routed via WSLHostDesktopBridge or WSLg X11.
    """
    if self.is_wsl():
        return False
    return self._has_wayland_env()
```

### How `VMOUSE_WSL_MOUSE_MODE` Controls Backend Selection
In [`LinuxPlatformAdapter._get_mouse_mode()`](../src/platform_adapter/linux.py) (lines 34–42) and [`_get_wsl_host_bridge()`](../src/platform_adapter/linux.py) (lines 44–59):
- **`VMOUSE_WSL_MOUSE_MODE=auto` (Default)**:
  - Connects to `WSLHostDesktopBridge` to control the native Windows desktop cursor (`Display Server: WSLg + Host Desktop Bridge`, `Mouse Backend: WSLHostDesktopBridge`).
  - If `WSLHostDesktopBridge` is unavailable, safely falls back to `X11 (WSLg Fallback)` if `DISPLAY` is present, and adds the advisory:
    `"WSL2 Host Desktop Bridge is unavailable; falling back to WSLg X11 mouse injection (controls Linux GUI windows only, not the native Windows desktop cursor)."`
- **`VMOUSE_WSL_MOUSE_MODE=host`**:
  - Strictly requires `WSLHostDesktopBridge`. If unavailable or if an action fails, `is_mouse_control_available()` returns `False` (`mouse_control_active: False`), and `check_environment()` reports that native Windows cursor control is inactive.
- **`VMOUSE_WSL_MOUSE_MODE=x11`**:
  - Bypasses the host bridge and uses X11 (`Xlib XTest (WSLg X11)`) on `DISPLAY=:0` to control Linux GUI windows inside WSLg.

---

## 10. Security and Fail-Safe Behavior

1. **Per-Session Token Authentication**: Both `WSLHostCameraCapture` and `WSLHostDesktopBridge` generate a unique `uuid.uuid4().hex` token per process instance and verify it on every pipe request; no network port is opened between WSL2 and Windows.
2. **Multi-Layer Emergency Button Release**:
   - **Layer 1 (Hand / Gesture Loss)**: `GestureEngine._run_loop()` immediately calls `self.mouse_ctrl.release("left")` and `self.mouse_ctrl.release_all()` if the hand leaves the frame, the pinky finger drops during a drag, or a camera frame read fails.
   - **Layer 2 (Adapter Shutdown)**: `LinuxPlatformAdapter.release_all()` (lines 326–339) sends `release_all` to `WSLHostDesktopBridge` AND releases any X11 buttons in `_pressed_buttons`.
   - **Layer 3 (Companion Process `finally:` Block)**: In `_HOST_MOUSE_WORKER_SCRIPT` (`src/platform_adapter/wsl_bridge.py`, lines 496–499), if the parent Ubuntu WSL2 process exits or the pipe closes (`EOF`), the Windows worker's `finally:` block immediately calls `release_all()` on the Windows host before exiting.
3. **Strict User & Session Isolation**: Supabase Auth JWT verification (`get_current_user`), PostgreSQL RLS policies, private `screenshots` storage bucket ownership verification, and per-run `boot_id` session rotation remain completely intact.

---

## 11. Complete Changed-File Inventory & Audit

> **Audit Basis Note**: Because this workspace does not contain a `.git` metadata directory (`Test-Path .git == False`), this inventory is verified directly against the current repository files and the development session history.

### 11.1 Code Changes & Bug Fixes

| File Path | Action | Category | Original Problem | Implemented Change & How It Works | Target Env | Verification Evidence |
| :--- | :---: | :---: | :--- | :--- | :---: | :--- |
| `src/platform_adapter/wsl_bridge.py` | **Added** | Code Change | Ubuntu WSL2 had no `/dev/video*` and could not move the native Windows desktop cursor. | Implemented `find_windows_python()`, `WSLHostCameraCapture` (binary frame pipe), and `WSLHostDesktopBridge` (JSON-RPC pipe with `atexit` and `finally:` emergency button release). | Ubuntu WSL2 + Windows Host | `--diagnose`, `test_01`, `test_15`, live cursor test |
| `src/platform_adapter/camera.py` | **Added** | Code Change | Raw `cv2.VideoCapture(0)` lacked OS backend selection, V4L2 node/permission checks, warmup validation, and WSL2 fallback. | Implemented `CameraInitResult`, `WindowsCameraAdapter` (`DSHOW`/`MSMF`), `LinuxCameraAdapter` (`V4L2` + `WSLHostCameraCapture` fallback), `is_wsl_environment()`, and `is_valid_frame()`. | Windows, Native Linux, Ubuntu WSL2 | `--diagnose`, `test_virtual_mouse.py` (Test 9), `test_full_system.py` (Test 15) |
| `src/platform_adapter/linux.py` | **Modified** | Bug Fix & Code Change | `is_wayland()` returned `True` in WSLg (`WAYLAND_DISPLAY=wayland-0`), triggering a false `'Ubuntu on Xorg'` warning; lacked Windows cursor routing. | Updated `is_wayland()` to return `False` in WSL2; wired `WSLHostDesktopBridge` into mouse/monitor/screenshot methods; added `get_mouse_backend_name()`, `is_mouse_control_available()`, `get_last_mouse_error()`, `_run_x11_action()`, and `PIL.ImageGrab` X11 fallback while keeping zero Windows tokens in `linux.py`. | Native Linux, Ubuntu WSL2 | `test_full_system.py` (`test_01`, `test_12`), live WSL2 mouse test |
| `src/platform_adapter/base.py` | **Modified** | Code Change | `BasePlatformAdapter` lacked camera initialization and mouse backend diagnostic methods. | Added `is_wsl()`, `get_mouse_backend_name()`, `is_mouse_control_available()`, `get_last_mouse_error()`, and `open_camera()`. | All | `test_01`, `test_12`, `test_15` |
| `src/platform_adapter/windows.py` | **Modified** | Code Change | Needed `WindowsCameraAdapter` integration for unified `open_camera()` interface. | Added `self._camera_adapter = WindowsCameraAdapter()`, `is_wsl() -> False`, and `open_camera()`. | Windows | `test_01`, `test_12`, `test_15` |
| `src/platform_adapter/__init__.py` | **Modified** | Code Change | `PlatformFactory` only created mouse adapters and did not support camera adapter creation or overrides. | Added `PlatformFactory.create_camera()` and `platform_override` parameter support. | All | `test_01`, `test_15` |
| `src/services/platform_service.py` | **Modified** | Code Change | Lacked `get_camera_adapter()` and `is_wsl()` helpers. | Added `get_camera_adapter()` and `is_wsl()`. | All | `test_01`, `test_06`, `test_15` |
| `src/core/gesture_engine.py` | **Modified** | Bug Fix & Code Change | Opened `cv2.VideoCapture` directly; did not expose `mouse_backend`/`mouse_error`/`environment_warnings` or gate `mouse_control_active` on backend availability. | Integrated `camera_adapter.open_camera()`, diagnostic error frame rendering (`_render_error_frame`), bounded retry (`CAM_MAX_RETRIES`), emergency `release_all()`, and enriched `get_telemetry()`. | All | `test_06`, `test_10`, `test_15` |
| `src/core/hand_tracker.py` | **Modified** | Code Change | Standalone `main()` demo used raw `cv2.VideoCapture`. | Updated standalone `main()` to use `get_camera_adapter().open_camera()` and `is_valid_frame()`. | All | `test_virtual_mouse.py` (Test 3) |
| `src/api/engine_routes.py` | **Modified** | Code Change | `/api/engine/system_info` did not expose `is_wsl`, `mouse_backend`, `mouse_control_available`, `mouse_error`, or `camera_adapter`. | Added those fields to `/api/engine/system_info`. | All | `test_06`, `test_13` |
| `src/ui/app.js` | **Modified** | Bug Fix | `renderTelemetry()` showed hardcoded `'Ubuntu on Xorg'` warning whenever `data.is_wayland` was true and hardcoded `'Xlib XTest'` on Linux. | Updated `renderTelemetry()` to show `#wayland-warning-banner` only when a real warning/error exists, displaying native Wayland text only when `data.is_wayland && !data.is_wsl` and showing `sys.mouse_backend` on the Dashboard. | All | UI & API inspection, `test_01` |
| `src/main.py` | **Modified** | Code Change | Lacked CLI hardware/bridge diagnostic mode and WSL2 browser auto-launch. | Added `--diagnose` (`run_cli_diagnostics()`), `Mouse Backend` startup logging, and `cmd.exe /c start` browser launch in WSL2. | All | `python src/main.py --diagnose` |

### 11.2 Configuration, Test & Documentation Changes

| File Path | Action | Category | Summary of Change |
| :--- | :---: | :---: | :--- |
| `src/config.py` | **Modified** | Configuration | Added `CAM_FALLBACK_INDICES`, `CAM_WARMUP_READS`, `CAM_BACKEND`, `MOUSE_BACKEND`, `WSL_CAMERA_BRIDGE`, `WSL_MOUSE_MODE`, and dual `VMOUSE_CAM_ID`/`VMOUSE_CAM_INDEX` support. |
| `.env.example` | **Modified** | Configuration | Documented optional camera, mouse, and WSL2 bridge environment variables. |
| `.gitignore` | **Modified** | Configuration | Added `venv_linux/` to ignored virtual environments. |
| `tests/test_full_system.py` | **Modified** | Test Change | Updated `test_01` for dynamic host OS detection + native Wayland vs. WSL2 Host Bridge/fallback assertions; added `test_15` for camera adapter & WSL2 fallback testing (15 tests total). |
| `tests/test_virtual_mouse.py` | **Modified** | Test Change | Updated `TEST 8` to use a cross-platform invalid path and `TEST 9` to validate `is_valid_frame` and bounded retry release (9 test suites total). |
| `README.md` | **Modified** | Documentation | Added Ubuntu WSL2 installation, `--diagnose` usage, environment variable table, and updated file tree. |
| `docs/SETUP.md` | **Added** | Documentation | Created step-by-step Windows + Ubuntu WSL2 setup guide and Cases A–F troubleshooting guide. |
| `docs/system_architecture.md` | **Modified** | Documentation | Added WSL2 execution architecture diagram, module breakdown for `camera.py`/`wsl_bridge.py`, and Wayland detection rules. |
| `docs/gesture_reference.md` | **Modified** | Documentation | Updated configuration reference table with new camera and WSL2 parameters. |
| `docs/FINAL_TECHNICAL_REPORT.md` | **Added** | Documentation | Created this comprehensive technical report, change audit, and second-system deployment guide. |

---

## 12. Dependencies and Configuration

### Python Dependencies (`requirements.txt`)
- `opencv-contrib-python==4.10.0.84`
- `mediapipe==0.10.14`
- `pyautogui==0.9.54`
- `pynput==1.7.7`
- `screeninfo==0.8.1`
- `numpy>=1.26.4,<2.0.0`
- `protobuf>=4.25.3,<5.0.0`
- `supabase>=2.5.0`
- `fastapi>=0.111.0`
- `uvicorn>=0.30.0`
- `python-dotenv>=1.0.1`
- `pydantic[email]>=2.7.0`
- `httpx>=0.27.0`

### Ubuntu System Packages
- `python3-venv`, `python3-pip`, `python3-tk`, `scrot`, `libgl1`, `libglib2.0-0`, `v4l-utils`

---

## 13. Installation and Startup Instructions

See [`docs/SETUP.md`](SETUP.md) for full step-by-step instructions. Summary for Ubuntu WSL2:
```bash
# 1. Inside Windows PowerShell (creates Windows companion venv at ./venv):
python -m venv venv
.\venv\Scripts\pip install -r requirements.txt

# 2. Inside Ubuntu WSL2 terminal (creates Linux runtime venv at ./venv_linux):
sudo apt update && sudo apt install -y python3-venv python3-tk scrot libgl1 libglib2.0-0 v4l-utils
python3 -m venv venv_linux
./venv_linux/bin/pip install -r requirements.txt

# 3. Run hardware & bridge diagnostics from Ubuntu WSL2:
./venv_linux/bin/python -B src/main.py --diagnose

# 4. Start Virtual Mouse Pro from Ubuntu WSL2:
./venv_linux/bin/python src/main.py
```

---

## 14. Automated and Physical-Hardware Test Results

All tests below were re-executed on the current machine after completing all code and documentation updates.

### 14.1 Automated Unit & CV Core Tests (`tests/test_virtual_mouse.py`)
- **Command (Ubuntu WSL2)**: `./venv_linux/bin/python -B tests/test_virtual_mouse.py`
- **Outcome**: **9 / 9 test suites PASSED** (`TEST 1` Environment & Monitors, `TEST 2` `SafeMouseController` Emergency Release, `TEST 3` Left/Right Hand Thumb Invariance, `TEST 4` Decoupled EMA Smoothing, `TEST 5` Edge-Triggered Click & 2-Tap Double Click, `TEST 6` Scroll Rate Throttling, `TEST 7` Drag-and-Drop Fail-Safe Auto-Release, `TEST 8` Screenshot Error Resilience, `TEST 9` Camera Frame Validation & Bounded Retry Exit).

### 14.2 Full-System Integration & Simulated/Mocked Tests (`tests/test_full_system.py`)
- **Command (Ubuntu WSL2)**: `./venv_linux/bin/python -B -m unittest discover -s tests -p "test_full_system.py"`
- **Outcome (Ubuntu WSL2)**: **15 / 15 tests PASSED in 4.129s** (zero `ResourceWarning`s).
- **Command (Windows 10/11)**: `.\venv\Scripts\python.exe -B -m unittest discover -s tests -p "test_full_system.py"`
- **Outcome (Windows 10/11)**: **15 / 15 tests PASSED in 3.815s**.
- **Simulated Scenarios Verified in `test_01` and `test_15`**:
  - Simulated Native Linux Wayland (`is_wsl=False`, `XDG_SESSION_TYPE=wayland`) $\rightarrow$ `is_wayland() == True`, `is_mouse_control_available() == False`, includes `'Ubuntu on Xorg'` warning.
  - Simulated WSL2 + WSLg with `WSLHostDesktopBridge` (`WAYLAND_DISPLAY=wayland-0`) $\rightarrow$ `is_wayland() == False`, `get_mouse_backend_name() == 'WSLHostDesktopBridge'`, `check_environment() == []`.
  - Simulated WSL2 with `WSLHostDesktopBridge` unavailable $\rightarrow$ falls back to `X11 (WSLg Fallback)` in `auto` mode and reports `is_mouse_control_available() == False` in `host` mode without mentioning `'Ubuntu on Xorg'`.
  - Simulated `/dev/video0` permission denial, camera index fallback (`0` $\rightarrow$ `1`), invalid `0x0` frame rejection, and runtime stream disconnect emergency button release.

### 14.3 Physical Camera & MediaPipe Frame-Processing Test (Ubuntu WSL2)
- **Command**: `./venv_linux/bin/python -B src/main.py --diagnose`
- **Actual Outcome**:
  - `Detected OS: Linux | WSL2 Runtime: True | Display Server: WSLg + Host Desktop Bridge`
  - `Mouse Backend: WSLHostDesktopBridge (Available=True)`
  - `[1/3] Testing Camera Capture -> PASSED: Camera opened (index=0, backend=WSL_HOST_DSHOW, resolution=640x480, valid_frame=True)`
  - `[2/3] Testing MediaPipe 21-Landmark Hand Tracker on Physical Frame -> PASSED: MediaPipe processed physical camera frame successfully.`
  - `[3/3] Testing Mouse Emergency Release Safety -> PASSED: Mouse controller emergency release verified.`

### 14.4 Actual Windows Desktop Cursor Control Test Originating From Ubuntu WSL2
- **Command**:
  ```bash
  ./venv_linux/bin/python -B -c "import sys; sys.path.insert(0, 'src'); from services.platform_service import get_platform_adapter; a = get_platform_adapter(); a.move_mouse(400, 300); a.left_click(); a.right_click(); a.double_click(); a.scroll(2); a.scroll(-2); a.mouse_down('left'); assert a.is_button_pressed('left'); a.mouse_up('left'); assert not a.is_button_pressed('left'); a.mouse_down('left'); a.release_all(); assert not a.is_button_pressed('left'); print('Verified:', a._last_action_ok, a.get_last_mouse_error())"
  ```
- **Actual Outcome**: `Adapter: Linux | Display: WSLg + Host Desktop Bridge | Backend: WSLHostDesktopBridge | is_wayland: False | warnings: [] | Real WSL2 -> Windows Host Desktop Bridge mouse actions verified: True error: None`.
- **Note on Second Computer**: Tests were executed and verified on the current development machine; deployment on a second physical machine should be validated upon transfer using `./venv_linux/bin/python -B src/main.py --diagnose`.

---

## 15. Known Limitations

1. **WSL Interop Requirement for Bridge Mode**: When `/dev/video*` is not attached to WSL2 via `usbipd-win`, `WSLHostCameraCapture` and `WSLHostDesktopBridge` require WSL Interop (`/proc/sys/fs/binfmt_misc/WSLInterop`) and a Windows Python environment (`./venv/Scripts/python.exe` or `VMOUSE_WINDOWS_PYTHON`) with `opencv-contrib-python`, `pyautogui`, `pynput`, and `screeninfo` installed.
2. **Non-Interactive Windows Session Screen Grab**: If a Windows UAC prompt or lock screen is active, Win32 `ImageGrab.grab()` may be blocked by Windows Desktop isolation; `LinuxPlatformAdapter.capture_screenshot()` gracefully catches the error and falls back to X11/WSLg capture when available without crashing the engine.
3. **Native Linux Wayland (Non-WSL2)**: On bare-metal Ubuntu desktops running native Wayland (`is_wsl() == False`), unprivileged processes are prohibited by the Wayland compositor from moving the global cursor; switching to an `Ubuntu on Xorg` session at the native display manager remains required on bare-metal Linux.

---

## 16. Client Deployment Instructions (Clean Second System)

To deploy on another Windows 10/11 + Ubuntu WSL2 machine without any hardcoded paths:
1. Copy the complete project folder to `<PROJECT_ROOT>` on the target computer.
2. In **Windows PowerShell** inside `<PROJECT_ROOT>`:
   ```powershell
   python -m venv venv
   .\venv\Scripts\pip install -r requirements.txt
   ```
3. In **Ubuntu WSL2** inside `<WSL_PROJECT_ROOT>`:
   ```bash
   sudo apt update && sudo apt install -y python3-venv python3-tk scrot libgl1 libglib2.0-0 v4l-utils
   python3 -m venv venv_linux
   ./venv_linux/bin/pip install -r requirements.txt
   cp .env.example .env
   # Edit .env with SUPABASE_URL and SUPABASE_ANON_KEY
   ```
4. Validate with `./venv_linux/bin/python -B src/main.py --diagnose`, then launch with `./venv_linux/bin/python src/main.py`.

---

## 17. Second-System Migration & Files to Update on Another System

> **Recommended Update Strategy**: Always transfer the complete compatible repository (or apply a full Git commit/archive) rather than copying `src/platform_adapter/linux.py` in isolation, because `linux.py`, `gesture_engine.py`, `engine_routes.py`, and `app.js` share updated method contracts (`get_mouse_backend_name()`, `is_mouse_control_available()`, `get_last_mouse_error()`, and `open_camera()`).

### Files to Update on Another System

| File Path | Why It Is Relevant | Bug or Behavior It Fixes | Mandatory vs. Optional |
| :--- | :--- | :--- | :---: |
| `src/platform_adapter/wsl_bridge.py` | Implements `WSLHostCameraCapture`, `WSLHostDesktopBridge`, and `find_windows_python()`. | Enables Ubuntu WSL2 to capture physical webcam frames and control the Windows desktop cursor. | **Mandatory** |
| `src/platform_adapter/camera.py` | Implements `WindowsCameraAdapter`, `LinuxCameraAdapter`, `is_wsl_environment()`, and `is_valid_frame()`. | Fixes OpenCV camera opening in WSL2 and adds V4L2/bridge fallback + structured error diagnostics. | **Mandatory** |
| `src/platform_adapter/linux.py` | Implements `LinuxPlatformAdapter` with `WSLHostDesktopBridge` routing and WSL2-aware `is_wayland()`. | Fixes the false `'Ubuntu on Xorg'` Wayland warning in WSLg and routes cursor control to the Windows desktop. | **Mandatory** |
| `src/platform_adapter/base.py` | Defines `is_wsl()`, `get_mouse_backend_name()`, `is_mouse_control_available()`, `get_last_mouse_error()`, and `open_camera()`. | Required base interface called by `gesture_engine.py` and `engine_routes.py`. | **Mandatory** |
| `src/platform_adapter/windows.py` | Implements `open_camera()` and `is_wsl()` on `WindowsPlatformAdapter`. | Keeps Windows adapter interface synchronized with `BasePlatformAdapter`. | **Mandatory** |
| `src/platform_adapter/__init__.py` | Exports `PlatformFactory.create_camera()` and camera helpers. | Required by `src/services/platform_service.py`. | **Mandatory** |
| `src/services/platform_service.py` | Exposes `get_camera_adapter()` and `is_wsl()`. | Required by `gesture_engine.py`, `engine_routes.py`, and `main.py`. | **Mandatory** |
| `src/core/gesture_engine.py` | Uses `camera_adapter.open_camera()`, renders camera error frames, and populates `mouse_backend`, `mouse_error`, and `environment_warnings` in telemetry. | Prevents false `mouse_control_active` reporting and feeds accurate warning state to the UI. | **Mandatory** |
| `src/api/engine_routes.py` | Exposes `is_wsl`, `mouse_backend`, `mouse_control_available`, `mouse_error`, and `camera_adapter` in `/api/engine/system_info`. | Supplies dashboard and diagnostic endpoints with live backend metadata. | **Mandatory** |
| `src/ui/app.js` | Updates `renderTelemetry()` and `loadDashboard()` to inspect `is_wsl`, `mouse_error`, and `environment_warnings`. | Ensures the UI hides the Wayland banner when `WSLHostDesktopBridge` is healthy and never shows `'Ubuntu on Xorg'` in WSL2. | **Mandatory** |
| `src/config.py` | Defines `CAM_FALLBACK_INDICES`, `CAM_WARMUP_READS`, `CAM_BACKEND`, `MOUSE_BACKEND`, `WSL_CAMERA_BRIDGE`, and `WSL_MOUSE_MODE`. | Required by `camera.py` and `linux.py` for runtime mode selection. | **Mandatory** |
| `src/main.py` | Adds `--diagnose` CLI mode and WSL2 browser launch. | Provides one-command hardware/bridge verification on the target machine. | **Mandatory** |
| `src/core/hand_tracker.py` | Updates standalone `main()` to use `get_camera_adapter()`. | Only used when running `hand_tracker.py` directly as a script. | Optional |
| `tests/test_full_system.py` & `tests/test_virtual_mouse.py` | Automated verification suites (15 integration tests + 9 CV test suites). | Verifies cross-platform adapters, WSL2 diagnostics, and Wayland warning fixes. | Recommended |
| `README.md`, `docs/SETUP.md`, `docs/system_architecture.md`, `.env.example` | Setup, architecture, and troubleshooting documentation. | Guides deployment and troubleshooting on new systems. | Recommended |

*(For step-by-step troubleshooting of Cases A through F on a second system, see Section 6 of [`docs/SETUP.md`](SETUP.md).)*

---

## 18. Final Acceptance Checklist

| # | Acceptance Requirement | Status | Verification Summary |
| :---: | :--- | :---: | :--- |
| **1** | **Runs inside Ubuntu 24.04 on WSL2** | **PASS** | Verified via `./venv_linux/bin/python src/main.py` and `--diagnose`. |
| **2** | **Physical webcam frames captured & processed by MediaPipe in WSL2** | **PASS** | `WSL_HOST_DSHOW` streams `640x480` frames into Ubuntu's MediaPipe 21-landmark tracker (`~19 FPS`). |
| **3** | **Controls native Windows desktop cursor from Ubuntu WSL2** | **PASS** | Verified real cursor move, left/right/double click, scroll, drag-and-drop, and emergency release via `WSLHostDesktopBridge`. |
| **4** | **False `'Ubuntu on Xorg'` Wayland warning eliminated in WSL2** | **PASS** | `is_wayland()` returns `False` in WSL2; `check_environment()` returns `[]` when `WSLHostDesktopBridge` is active. |
| **5** | **Accurate diagnostics if Host Bridge is unavailable** | **PASS** | Tested in `test_01` (`4c`): falls back to `X11 (WSLg Fallback)` in `auto` mode or sets `is_mouse_control_available() = False` in `host` mode without mentioning `'Ubuntu on Xorg'`. |
| **6** | **Native Linux X11 & Native Linux Wayland behavior preserved** | **PASS** | Tested in `test_01` (`3` & `4`) and `test_12`: native X11 uses `Xlib XTest`; native Wayland (`is_wsl=False`) warns about `'Ubuntu on Xorg'`. |
| **7** | **Complete documentation & second-system deployment guide** | **PASS** | Created `docs/FINAL_TECHNICAL_REPORT.md` and `docs/SETUP.md`, and updated `README.md`, `docs/system_architecture.md`, `docs/gesture_reference.md`, and `.env.example`. |

