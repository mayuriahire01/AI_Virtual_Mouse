# System Architecture

## Overview

Virtual Mouse Pro is a cross-platform (Windows 10/11 & Ubuntu/Linux X11), real-time hand gesture recognition system that replaces a physical mouse with hand movements captured via a webcam. The system uses MediaPipe for hand landmark detection, maps specific finger configurations to mouse actions (move, click, double click, scroll, drag, screenshot), controls the OS cursor through a unified, fail-safe mouse controller, and persists user-isolated gesture & screenshot history via Supabase Auth, PostgreSQL RLS, and Supabase Storage.

## Architecture Diagram

```mermaid
graph LR
    A["Webcam"] --> B["OpenCV\nFrame Capture & Dynamic Res"]
    B --> C["Frame Pre-processing\nFlip + Read-Only RGB"]
    C --> D["MediaPipe Hands (Lite)\nLandmark Detection"]
    D --> E["Gesture Engine\nState-Based Transitions"]
    E --> F{"Action\nClassifier"}
    F --> G["Move Pointer\n(EMA + Deadzone)"]
    F --> H["Left / Right / Double Click\n(Edge-Triggered)"]
    F --> I["Scroll Up / Down\n(Rate-Throttled)"]
    F --> J["Drag & Drop\n(Safe Auto-Release)"]
    F --> K["Screenshot\n(Guarded Capture)"]
    G & H & I & J --> L["SafeMouseController &\nPlatformAdapter (Win32 / X11)"]
    K --> M["Save to src/Screenshots/<user_id>/ &\nSupabase Storage + gesture_history"]
```

## Module Breakdown

| Module | Responsibility |
|---|---|
| `src/main.py` | Application entry point. Lifespan context, unique `BOOT_ID` generation, FastAPI server, static UI hosting, and background engine initialization. |
| `src/core/hand_tracker.py` | MediaPipe Hands wrapper. Provides `find_hands()`, landmark extraction, handedness invariance, and finger state detection. |
| `src/core/gesture_engine.py` | Computer vision pipeline, state-based gesture transitions, coordinate interpolation, EMA smoothing, screenshot persistence, and runtime telemetry. |
| `src/core/mouse_controller.py` | Unified, fail-safe OS mouse abstraction with emergency button release guarantees and guarded screenshot capture. |
| `src/platform_adapter/` | Hardware Abstraction Layer with automatic OS detection (`WindowsPlatformAdapter` & `LinuxPlatformAdapter`) and strict lazy imports. |
| `src/platform_adapter/camera.py` | Cross-platform camera adapter layer (`WindowsCameraAdapter` via `CAP_DSHOW`/`CAP_MSMF`, `LinuxCameraAdapter` via `CAP_V4L2`, `/dev/video*` permission diagnostics, and WSL2 fallback). |
| `src/platform_adapter/wsl_bridge.py` | Authenticated WSL2 companion bridge (`WSLHostCameraCapture` & `WSLHostDesktopBridge`) enabling Ubuntu WSL2 processes to stream physical webcam frames and control the native Windows desktop cursor with emergency button release. |
| `src/services/` | Cloud and system services (`supabase_service.py` for Auth/PostgreSQL/Storage and `platform_service.py` for diagnostics). |
| `src/api/` | FastAPI REST endpoints (`/api/auth`, `/api/history`, `/api/history/screenshot/{record_id}`, `/api/engine`). |
| `src/ui/` | Tactical single-page desktop interface (`index.html`, `app.css`, `app.js`) with `sessionStorage` session isolation and screenshot preview modal. |
| `src/config.py` | Centralized parameters, distance thresholds, smoothing factors, timing constants, and environment variable overrides. |

## Gesture Classification Logic

The system uses a state-based decision tree based on landmark distances and edge-triggered finger state transitions:

**Level 1 — Mode Selection** (thumb tip ↔ index PIP distance):
- **< MOVE_THRESHOLD (30px)** → Move Pointer mode
- **≥ MOVE_THRESHOLD (30px)** → Click / Scroll / Screenshot mode

**Level 2 — Action Selection** (`[thumb, index, middle, ring, pinky]`):

| Action | Finger State Condition | Trigger Behavior |
|---|---|---|
| **Move Pointer** | Thumb tip + Index PIP distance < 30 | Continuous exponential moving average mapping |
| **Left Click** | Ring UP, Pinky UP, Index DOWN (`[_, 0, 1, 1, 1]`) | Single click on downward edge transition |
| **Double Click** | Double tap Index DOWN within 0.40s | Executes double click on 2nd valid tap |
| **Right Click** | Ring UP, Pinky UP, Middle DOWN (`[_, 1, 0, 1, 1]`) | Single right click on downward edge transition |
| **Scroll Up** | Ring DOWN, Middle DOWN, Index UP (`[_, 1, 0, 0, 1]`) | Throttled upward scroll (0.12s interval) |
| **Scroll Down** | Ring DOWN, Index DOWN, Middle UP (`[_, 0, 1, 0, 1]`) | Throttled downward scroll (0.12s interval) |
| **Drag & Drop** | Index tip + Middle tip pinch < 27px, Pinky UP | Locks left button; releases on separation (>= 35px), pinky drop, or lost hand |
| **Screenshot** | All fingers closed into fist (`[0, 0, 0, 0, 0]`) | Captures screen to `src/Screenshots/<user_id>/` & Supabase Storage; resets upon opening hand |

## Coordinate Mapping & Decoupled Smoothing

The system maps camera-space coordinates $(x_1, y_1)$ to screen-space $[0, \text{screen\_w}]$:

```
Screen X = interp(x1, [boundary, win_w - boundary], [0, screen_w])
Screen Y = interp(y1, [boundary, win_h - boundary], [0, screen_h])
```

Smoothing is decoupled from the deadzone:
1. **Exponential Moving Average Filter**:
   $$cloc_X = cloc_X + (Screen_X - cloc_X) \times \text{SMOOTH\_FACTOR}$$
   $$cloc_Y = cloc_Y + (Screen_Y - cloc_Y) \times \text{SMOOTH\_FACTOR}$$
2. **Deadzone Gating**: The OS pointer only dispatches an update if $\text{distance}(cloc, last\_sent) \ge \text{DEAD\_ZONE}$, suppressing stationary hand tremor without freezing fine movements.

## Cross-Platform & Ubuntu WSL2 Execution Architecture

```mermaid
flowchart TD
    subgraph Ubuntu_WSL2_or_Linux["Ubuntu WSL2 / Native Linux / Windows Process"]
        GE["GestureEngine (_run_loop)"]
        HT["HandOperations (MediaPipe 21 Landmarks)"]
        SMC["SafeMouseController"]
        CA["BaseCameraAdapter\n(WindowsCameraAdapter / LinuxCameraAdapter)"]
        PA["BasePlatformAdapter\n(WindowsPlatformAdapter / LinuxPlatformAdapter)"]
    end

    GE --> CA
    GE --> HT
    GE --> SMC
    SMC --> PA

    CA -->|"Windows Native"| W_CAM["DirectShow / MSMF (cv2.VideoCapture)"]
    CA -->|"Linux / WSL2 with /dev/video*"| L_CAM["V4L2 (/dev/video0..2)"]
    CA -->|"WSL2 without /dev/video* (Auto Fallback)"| WSL_CAM["WSLHostCameraCapture\n(Authenticated Pipe -> Windows python.exe)"]

    PA -->|"Windows Native"| W_MSE["Win32 SendInput / PyAutoGUI / Pynput"]
    PA -->|"WSL2 Auto / Host Mode"| WSL_MSE["WSLHostDesktopBridge\n(Authenticated Pipe -> Windows Desktop Cursor)"]
    PA -->|"Native Linux X11 or VMOUSE_WSL_MOUSE_MODE=x11"| L_MSE["X11 / Xlib / XTest (DISPLAY)"]
```

### Display Server & Wayland Detection Rules (`LinuxPlatformAdapter`)
- **Native Linux Wayland (`is_wsl() == False` and `XDG_SESSION_TYPE=wayland` / `WAYLAND_DISPLAY` set)**:
  - `is_wayland()` returns `True`, `is_mouse_control_available()` returns `False`, and `check_environment()` advises selecting `'Ubuntu on Xorg'` at the native Linux display manager.
- **Ubuntu WSL2 with WSLg (`is_wsl() == True`)**:
  - WSLg sets `WAYLAND_DISPLAY=wayland-0` and `DISPLAY=:0` even when no native Linux login manager exists.
  - In `auto` or `host` mode (`VMOUSE_WSL_MOUSE_MODE=auto|host`), `LinuxPlatformAdapter` uses `WSLHostDesktopBridge` to control the native Windows desktop cursor (`Display Server: WSLg + Host Desktop Bridge`, `Mouse Backend: WSLHostDesktopBridge`, `is_wayland: False`).
  - If `WSLHostDesktopBridge` is unavailable in `auto` mode, `LinuxPlatformAdapter` falls back to `X11 (WSLg Fallback)` on `DISPLAY=:0` and emits a WSL2-specific diagnostic without ever referencing `'Ubuntu on Xorg'`.

