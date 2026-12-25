# Gesture & Configuration Reference

## Hand Landmarks

The system tracks 21 landmarks per hand using MediaPipe. Each landmark is identified by an index (0–20).

![Hand Landmarks](../assets/images/hand_landmarks.png)

The gesture engine relies on six key landmarks:

| Landmark | Index | Role in System | Marker Color |
|---|---|---|---|
| Thumb Tip | 4 | Move mode trigger (paired with index PIP) | Green |
| Index Finger PIP | 6 | Move mode trigger (paired with thumb tip) | Green |
| Index Finger Tip | 8 | Left click trigger, double click trigger, drag anchor | Red |
| Middle Finger Tip | 12 | Right click trigger, drag anchor | Red |
| Ring Finger Tip | 16 | Scroll mode trigger | Blue |
| Pinky Tip | 20 | Screenshot trigger, action guard | Pink |

## Gesture Guide

### Move Pointer
- **How**: Bring THUMB_TIP (4) and INDEX_FINGER_PIP (6) together (the two green dots closer than 30px). Point your index finger in the direction you want the cursor to move.
- **Visual cue**: Two green dots merge; display shows "Move Pointer" in green.

### Left Click
- **How**: With fingers spread apart, curl INDEX_FINGER_TIP (8) down and up once while keeping Middle finger up. Single transition triggers exactly one click.
- **Visual cue**: Display shows "Left Click" in red.

### Double Click
- **How**: Rapidly tap INDEX_FINGER_TIP (8) down twice within 0.40 seconds.
- **Visual cue**: Display shows "Double Click" in red.

### Right Click
- **How**: With fingers spread apart, curl MIDDLE_FINGER_TIP (12) down and up once while keeping Index finger up. Single transition triggers exactly one right click.
- **Visual cue**: Display shows "Right Click" in red.

### Scroll Mode
Enter scroll mode by curling RING_FINGER_TIP (16) down (with Pinky up):

- **Scroll Down**: With ring finger (16) down, put INDEX_FINGER_TIP (8) down (middle finger up).
- **Scroll Up**: With ring finger (16) down, put MIDDLE_FINGER_TIP (12) down (index finger up).
- **Throttling**: Scrolling is throttled to controlled increments to prevent runaway scrolling.
- **Visual cue**: Display shows "Scroll Up" or "Scroll Down" in blue.

### Drag & Drop
- **How**: Pinch INDEX_FINGER_TIP (8) and MIDDLE_FINGER_TIP (12) together sideways (< 27px) with Pinky finger up. Left button presses and locks. Move your hand to drag. Separate the tips apart (>= 35px) or drop your pinky to release.
- **Safety guarantee**: If hand leaves the camera frame or tracking drops, the left button is instantly released.
- **Visual cue**: Display shows "Drag and Drop" in red.

### Screenshot
- **How**: Close all fingers into a fist (all landmarks down), then open your hand. The screenshot is captured on the fist-close, and the flag resets when you open.
- **Saved to**: `src/Screenshots/<user_id>/screenshot_YYYYMMDD_HHMMSS_<uuid>.png` (and uploaded to private Supabase Storage `screenshots/<user_id>/` when authenticated, with inline thumbnail and modal preview in Gesture History).


## Configuration Reference

All parameters are centralized in `src/config.py`:

| Parameter | Default | Description |
|---|---|---|
| `CAM_ID` | `0` | Preferred camera device index (overridable via `VMOUSE_CAM_ID` or `VMOUSE_CAM_INDEX`) |
| `CAM_FALLBACK_INDICES` | `[0, 1, 2]` | Candidate camera indices probed when preferred index is unavailable |
| `CAM_WARMUP_READS` | `3` | Warmup frame read attempts used to validate non-empty video stream |
| `CAM_BACKEND` | `'auto'` | Camera backend override (`VMOUSE_CAM_BACKEND`: `auto`, `dshow`, `msmf`, `v4l2`, `wsl_bridge`, `any`) |
| `MOUSE_BACKEND` | `'auto'` | Platform mouse adapter override (`VMOUSE_MOUSE_BACKEND`: `auto`, `windows`, `linux`, `host`, `x11`) |
| `WSL_CAMERA_BRIDGE` | `'auto'` | WSL2 host camera bridge toggle (`VMOUSE_WSL_CAMERA_BRIDGE`: `auto`, `enabled`, `disabled`) |
| `WSL_MOUSE_MODE` | `'auto'` | WSL2 mouse target (`VMOUSE_WSL_MOUSE_MODE`: `auto`/`host` for Windows cursor, `x11` for WSLg Linux apps) |
| `PREF_WIN_W` | `640` | Preferred capture window width (px) |
| `PREF_WIN_H` | `480` | Preferred capture window height (px) |
| `CAM_MAX_RETRIES` | `10` | Max consecutive frame read failures before clean shutdown & button release |
| `SINGLE_MONITOR` | `True` | Restrict cursor to a single monitor |
| `MONITOR_NUMBER` | `1` | Which monitor to target (1-indexed) |
| `SMOOTH_FACTOR` | `0.5` | Cursor smoothing factor (0.1 = maximum smoothness, 1.0 = raw) |
| `DEAD_ZONE` | `2` | Minimum pixel movement required to dispatch pointer event |
| `BOUND_R` | `100` | Screen boundary margin (px) inside camera frame |
| `MOVE_THRESHOLD` | `30` | Max thumb-tip to index-PIP distance for Move mode (px) |
| `DRAG_THRESHOLD` | `27` | Max index-tip to middle-tip distance to start Drag (px) |
| `DRAG_RELEASE_THRESHOLD` | `35` | Distance between index and middle tips to release Drag (px) |
| `CLICK_DEBOUNCE_TIME` | `0.08` | Debounce filter for finger transitions (seconds) |
| `DOUBLE_CLICK_TIME` | `0.40` | Max interval between two taps to trigger Double Click (seconds) |
| `ACTION_DURATION` | `0.30` | Time to keep action label displayed (seconds) |
| `SCROLL_INTERVAL` | `0.12` | Minimum cooldown between consecutive scroll ticks (seconds) |
| `SCROLL_LINES` | `1` | Number of lines to scroll per step |
| `MARKER_RADIUS` | `5` | Radius of landmark markers on display (px) |
| `DETECT_CONF` | `0.7` | MediaPipe hand detection confidence threshold |
| `TRACK_CONF` | `0.7` | MediaPipe hand tracking confidence threshold |
| `MODEL_COMPLEXITY` | `0` | MediaPipe model complexity (0 = Lite, 1 = Full) |

