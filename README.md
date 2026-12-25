# Virtual Mouse Pro — Cross-Platform Gesture-Controlled Virtual Mouse

![Virtual Mouse Pro](assets/demo/demo_thumbnail.png)

Your hand is your mouse. **Virtual Mouse Pro** is a real-time hand gesture recognition system and touchless desktop accessibility platform that replaces your physical mouse with hand movements captured through a webcam.

Built with **ONE CODEBASE** that runs seamlessly on both **Windows 10/11** and **Ubuntu/Linux (X11)** under **Python 3.12**, featuring automated OS detection, Supabase Cloud authentication, user profiles, persistent gesture & screenshot history, and a tactical hardware-inspired desktop interface.

---

## Key Features

- **Single Codebase & Auto OS Detection** — Automatically determines whether it is running on Windows (`WindowsPlatformAdapter` via Win32 `SendInput` / DWM) or Ubuntu/Linux (`LinuxPlatformAdapter` via X11 / Xlib / XTest), activating platform-specific adapters with zero manual configuration and strict lazy OS module imports.
- **Supabase Cloud Integration & Session Lifecycle** — Direct email/password user authentication via Supabase Auth, user profiles, and persistent gesture history backed by Supabase PostgreSQL with Row Level Security (RLS). Every fresh application launch (`python src/main.py`) generates a new server `boot_id` requiring explicit login, while browser refreshes within the same server run stay authenticated via `sessionStorage`.
- **User-Isolated Screenshot History & Preview Modal** — Fist-to-open-hand screenshots are saved to user-scoped directories (`src/Screenshots/<user_id>/`) and uploaded to private Supabase Storage (`screenshots/<user_id>/<timestamp>_<uuid>.png`), with inline thumbnail previews and a full-resolution lightbox modal in Gesture History strictly isolated per user (`GET /api/history/screenshot/{record_id}`).
- **Tactical Studio Desktop UI** — Carbon/Obsidian dark accessibility interface featuring:
  - **Dashboard**: System overview, real-time FPS, active gesture display, and quick launchers.
  - **Virtual Mouse Workspace**: Live camera stream with MediaPipe landmark HUD, runtime sensitivity sliders (smoothing, sensitivity, scroll rate), and mouse start/pause/stop controls.
  - **Gesture History**: User-isolated, searchable, filterable, and paginated logs with inline screenshot thumbnails and modal viewer.
  - **Settings**: System diagnostics, monitor geometry, and tuning threshold reference.
  - **User Profile**: Account details, display name editing, and password management.
  - **About Page**: Accessibility mission, technical architecture, and gesture cheat sheet.
- **Fail-Safe Mouse Controller** — Guaranteed emergency release of all mouse buttons on hand loss, pinky release, camera disconnect, or application shutdown (zero stuck buttons).
- **Decoupled Smoothing (EMA)** — Exponential moving average smoothing decoupled from dead-zone filters, eliminating stationary jitter without cursor freezing.
- **Invariant Dual-Hand Detection** — Handedness-aware palm-relative thumb tracking working identically for left and right hands.
- **Edge-Triggered Clicks & 2-Tap Double Click** — State transitions fire exactly one action per tap; two valid index-finger taps within `0.40s` reliably trigger a Double Click.
- **Controlled Scrolling** — Cooldown-throttled scroll steps (`0.12s` interval) to prevent runaway scrolling.

---

## Gesture Guide

| Gesture | Finger State / Movement | Action Triggered |
| :--- | :--- | :--- |
| **Move Pointer** | Bring THUMB_TIP (4) & INDEX_PIP (6) together (< 30px) | Smooth pointer movement |
| **Left Click** | Curl INDEX_TIP (8) down and up once (Middle, Ring, Pinky UP) | Left Mouse Click |
| **Double Click** | Double-tap INDEX_TIP (8) down twice within 0.40s | Double Click |
| **Right Click** | Curl MIDDLE_TIP (12) down and up once (Index, Ring, Pinky UP) | Right Mouse Click |
| **Drag & Drop** | Pinch INDEX_TIP (8) & MIDDLE_TIP (12) together (< 27px) | Left Button Hold & Drag |
| **Scroll Down** | Close RING_TIP (16) + INDEX_TIP (8) down (Middle & Pinky UP) | Scroll Down (throttled) |
| **Scroll Up** | Close RING_TIP (16) + MIDDLE_TIP (12) down (Index & Pinky UP) | Scroll Up (throttled) |
| **Screenshot** | Close hand into a fist (`[0,0,0,0,0]`), then open hand | Capture PNG & log to Gesture History |

---

## Installation & Setup

### Prerequisites
- Python 3.12
- Physical or virtual webcam

### Linux / Ubuntu System Dependencies (X11 & WSL2)
On Ubuntu/Debian or Ubuntu on WSL2, install the required system libraries:
```bash
sudo apt update
sudo apt install -y python3-tk scrot libgl1 libglib2.0-0 v4l-utils
```

> **Note on Native Linux Display Server:** On bare-metal Ubuntu, synthetic mouse input injection requires an **X11 session**. If running Ubuntu with Wayland, select **"Ubuntu on Xorg"** at the login screen.
>
> **Note on Ubuntu WSL2:** When running inside **Ubuntu on WSL2**, Virtual Mouse Pro supports two camera and mouse modes automatically without code edits:
> 1. **Native Linux V4L2 (`/dev/video*`) + WSL2 Host Camera Bridge Fallback**: Automatically uses `/dev/video*` (`CAP_V4L2`) if a USB webcam is attached to WSL2 via `usbipd-win`, or seamlessly streams real physical camera frames into Ubuntu's OpenCV/MediaPipe pipeline via the isolated `WSLHostCameraCapture` bridge when `/dev/video*` is absent.
> 2. **Windows Host Desktop Cursor vs. WSLg X11 Cursor (`VMOUSE_WSL_MOUSE_MODE`)**: By default (`auto` / `host`), the Ubuntu WSL2 process controls the **native Windows desktop cursor** via `WSLHostDesktopBridge`. Set `VMOUSE_WSL_MOUSE_MODE=x11` to control only Linux GUI windows inside WSLg.

### Installation

```bash
# 1. Clone the repository
git clone https://github.com/Rounak7721/Virtual-Mouse.git
cd Virtual-Mouse

# 2. Create virtual environment
# Windows:
python -m venv venv
.\venv\Scripts\activate

# Linux / Ubuntu (Native):
python3 -m venv venv
source venv_linux/bin/activate

# Ubuntu on WSL2 (when sharing a Dual-OS workspace with Windows):
python3 -m venv venv_linux
source venv_linux/bin/activate

# 3. Install dependencies
pip install -r requirements.txt
```

### Supabase Cloud Setup
To enable cloud authentication, profiles, and persistent screenshot history:
1. Create a project on [Supabase](https://supabase.com).
2. Execute [`database/schema.sql`](database/schema.sql) in the Supabase SQL Editor to create tables (`profiles`, `gesture_history` with `screenshot_path`), private storage bucket (`screenshots`), and Row Level Security (RLS) policies.
3. In **Authentication -> Providers -> Email**, ensure **"Confirm email"** is turned **OFF** so users can sign in immediately upon registration.
4. Copy `.env.example` to `.env` and populate your project URL and public Anon Key:
```env
SUPABASE_URL=https://your-project-id.supabase.co
SUPABASE_ANON_KEY=your-anon-public-key
```

---

## Running the Application

Launch the unified desktop web application:

```bash
# Windows or Native Ubuntu:
python src/main.py

# Ubuntu on WSL2:
./venv_linux/bin/python src/main.py
```

The application initializes the platform adapter and computer vision engine, starts the FastAPI server on `http://127.0.0.1:8000` (or the next available port up to `8010`), and automatically opens the interface in your default browser.

### Hardware & Environment Diagnostics (`--diagnose`)

Verify OS detection, display server, V4L2/WSL2 camera capture, MediaPipe 21-landmark processing, and fail-safe mouse release from the command line:

```bash
python src/main.py --diagnose
```

### Optional Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `VMOUSE_CAM_ID` / `VMOUSE_CAM_INDEX` | `0` | Preferred camera index (`0`, `1`, `2`, ...) |
| `VMOUSE_CAM_BACKEND` | `auto` | Camera backend (`auto`, `dshow`, `msmf`, `v4l2`, `wsl_bridge`, `any`) |
| `VMOUSE_WSL_CAMERA_BRIDGE` | `auto` | WSL2 host camera bridge when `/dev/video*` is absent (`auto`, `enabled`, `disabled`) |
| `VMOUSE_WSL_MOUSE_MODE` | `auto` | WSL2 mouse target: `auto`/`host` (native Windows desktop cursor) or `x11` (WSLg Linux apps) |
| `VMOUSE_MOUSE_BACKEND` | `auto` | Platform mouse adapter override (`auto`, `windows`, `linux`, `host`, `x11`) |
| `VMOUSE_WINDOWS_PYTHON` | *(auto)* | Optional explicit path to Windows `python.exe` for WSL2 companion bridge |

For full cross-system deployment and troubleshooting instructions, see [`docs/SETUP.md`](docs/SETUP.md) and [`docs/FINAL_TECHNICAL_REPORT.md`](docs/FINAL_TECHNICAL_REPORT.md).

---

## Running Tests

Run the complete automated verification test suites:

```bash
# 1. Computer Vision & Mouse Control Verification (9 Test Suites)
python -B tests/test_virtual_mouse.py

# 2. Full System Integration Verification (15 Tests: OS adapters, Camera Adapter & WSL2 Diagnostics, Cross-Platform Isolation, Boot ID, Supabase Auth, RLS, Screenshot Retrieval & Privacy)
python -B -m unittest tests/test_full_system.py

# 3. Live Production E2E Server Verification
python -B tests/verify_live_app.py
```

---

## Project Structure

```
Virtual-Mouse/
├── src/
│   ├── main.py                 # Application entry point, --diagnose CLI, FastAPI server & browser launch
│   ├── config.py               # Centralized parameters, thresholds, timings & env overrides
│   │
│   ├── core/                   # [Virtual Mouse Core Engine]
│   │   ├── __init__.py         # Exports GestureEngine, SafeMouseController, HandTracker
│   │   ├── gesture_engine.py   # Background vision loop, smoothing, state machine & screenshot capture
│   │   ├── hand_tracker.py     # MediaPipe wrapper — invariant handedness & 21 landmarks
│   │   └── mouse_controller.py # Safe mouse wrapper with emergency button release guarantees
│   │
│   ├── platform_adapter/       # [Hardware Abstraction Layer — Isolated OS & Camera Code]
│   │   ├── __init__.py         # PlatformFactory (Auto OS Detection: Windows vs Linux)
│   │   ├── base.py             # Abstract Base Platform Adapter interface
│   │   ├── camera.py           # Cross-platform camera adapters (DSHOW/MSMF, V4L2, WSL2 diagnostics)
│   │   ├── wsl_bridge.py       # Authenticated WSL2 Host Camera & Desktop Mouse companion bridge
│   │   ├── windows.py          # Windows implementation (Win32 SendInput & DWM detection)
│   │   └── linux.py            # Linux implementation (X11 / Xlib / XTest, WSL2 bridge & Wayland advisory)
│   │
│   ├── services/               # [Application Services & Cloud Integration]
│   │   ├── __init__.py         # Exports supabase_service, platform_service
│   │   ├── supabase_service.py # Supabase Cloud Auth, Profiles, Storage & RLS History persistence
│   │   └── platform_service.py # Runtime system diagnostics & monitor enumeration helper
│   │
│   ├── api/                    # [FastAPI REST API Layer]
│   │   ├── __init__.py         # Router aggregation
│   │   ├── auth_routes.py      # /api/auth: Register, Login, Me, Profile, Password, Logout
│   │   ├── history_routes.py   # /api/history: User-isolated paginated logs & screenshot endpoint
│   │   └── engine_routes.py    # /api/engine: Telemetry, Start/Stop/Pause, Settings, MJPEG feed
│   │
│   └── ui/                     # [Desktop Single-Page Application Interface]
│       ├── index.html          # HTML5 UI shell (Auth gateway, Dashboard, VM, History, Settings, Profile, About)
│       ├── app.css             # Tactical dark desktop accessibility theme & responsive layouts
│       └── app.js              # Frontend SPA controller, sessionStorage auth & live telemetry poller
│
├── database/                   # [PostgreSQL Schema & Security Policies]
│   └── schema.sql              # Supabase tables (profiles, gesture_history), storage bucket, RLS policies
│
├── tests/                      # [Automated Verification Suites]
│   ├── test_virtual_mouse.py   # 9 CV core test suites: smoothing, clicks, 2-tap double click, drag safety
│   ├── test_full_system.py     # 15 integration tests: OS/camera adapters, WSL2, Auth, RLS, screenshots
│   └── verify_live_app.py      # Live end-to-end server verification script
│
├── docs/                       # Architectural, setup, and technical documentation
│   ├── SETUP.md                # Repeatable cross-system setup, WSL2 configuration & troubleshooting guide
│   ├── FINAL_TECHNICAL_REPORT.md # Complete change audit, architecture report & deployment guide
│   ├── gesture_reference.md    # Finger landmark guide and parameter tuning reference
│   └── system_architecture.md  # System architecture diagram and module breakdown
│
├── assets/                     # Visual assets and documentation diagrams
│   ├── demo/demo_thumbnail.png # Application banner
│   └── images/                 # Hand landmark and overlay illustrations
│
├── requirements.txt            # Python 3.12 dependencies (OpenCV, MediaPipe, Supabase, FastAPI, Pydantic)
├── .env.example                # Example environment configuration template
├── .gitignore                  # Production Git ignore patterns
├── LICENSE                     # MIT License
└── README.md                   # Project documentation
```

---

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

