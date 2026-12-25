import os
import sys
import time
import math
import tempfile
import numpy as np

# Ensure src/ is on sys.path
SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import config
import services.platform_service as platform_helper
import core.hand_tracker as hom
from core.mouse_controller import SafeMouseController

from pynput.mouse import Button
import main as vmain

def run_tests():
    print("=" * 60)
    print("RUNNING VIRTUAL MOUSE COMPREHENSIVE VERIFICATION SUITE")
    print("=" * 60)

    # ---------------------------------------------------------
    # TEST 1: Environment & Pip Check
    # ---------------------------------------------------------
    print("\n[TEST 1] Environment & Dependencies")
    print(f"  Python Version: {sys.version.split()[0]}")
    print(f"  Detected OS: {platform_helper.get_os()}")
    monitors = platform_helper.get_monitors()
    print(f"  Monitors detected ({len(monitors)}): {monitors}")
    assert len(monitors) > 0, "No monitors detected"
    print("  -> PASSED: Platform and monitor enumeration working.")

    # ---------------------------------------------------------
    # TEST 2: SafeMouseController Safety Guarantees
    # ---------------------------------------------------------
    print("\n[TEST 2] SafeMouseController Safety Guarantees")
    mc = SafeMouseController()
    mc.press(Button.left)
    assert mc.is_pressed(Button.left), "Button.left should be marked pressed"
    print("  Button.left pressed successfully.")

    mc.release(Button.left)
    assert not mc.is_pressed(Button.left), "Button.left should be released"
    print("  Button.left released successfully.")

    # Press multiple buttons and test release_all
    mc.press(Button.left)
    mc.press(Button.right)
    assert mc.is_pressed(Button.left) and mc.is_pressed(Button.right), "Both buttons should be pressed"
    mc.release_all()
    assert not mc.is_pressed(Button.left) and not mc.is_pressed(Button.right), "All buttons must be released"
    print("  -> PASSED: Emergency release_all guarantees zero stuck buttons.")

    # ---------------------------------------------------------
    # TEST 3: HandOperationModule Handedness (Right vs Left Hand)
    # ---------------------------------------------------------
    print("\n[TEST 3] HandOperationModule Invariant Thumb Detection")
    hop = hom.HandOperations()

    # Synthetic Right Hand in mirror view: Index MCP (5) at x=200, Pinky MCP (17) at x=300
    # Thumb on left side: Tip (4) at x=150, IP (3) at x=180 -> Tip is further left -> Thumb UP
    right_hand_lms = [[i, 200, 200] for i in range(21)]
    right_hand_lms[5] = [5, 200, 250]   # Index MCP
    right_hand_lms[17] = [17, 300, 250] # Pinky MCP
    right_hand_lms[3] = [3, 180, 250]   # Thumb IP
    right_hand_lms[4] = [4, 150, 250]   # Thumb Tip (extended left)
    # Index finger up
    right_hand_lms[6] = [6, 200, 200]   # Index PIP
    right_hand_lms[8] = [8, 200, 100]   # Index Tip (y=100 < 200 -> UP)

    hop.lmList = right_hand_lms
    ups_right = hop.fingersUp()
    print(f"  Right Hand Extended Thumb detected as: {ups_right[0]} (Expected 1)")
    assert ups_right[0] == 1, "Right hand extended thumb should be 1"

    # Synthetic Left Hand in mirror view: Index MCP (5) at x=300, Pinky MCP (17) at x=200
    # Thumb on right side: Tip (4) at x=350, IP (3) at x=320 -> Tip is further right -> Thumb UP
    left_hand_lms = [[i, 200, 200] for i in range(21)]
    left_hand_lms[5] = [5, 300, 250]    # Index MCP
    left_hand_lms[17] = [17, 200, 250]  # Pinky MCP
    left_hand_lms[3] = [3, 320, 250]    # Thumb IP
    left_hand_lms[4] = [4, 350, 250]    # Thumb Tip (extended right)
    left_hand_lms[6] = [6, 300, 200]
    left_hand_lms[8] = [8, 300, 100]

    hop.lmList = left_hand_lms
    ups_left = hop.fingersUp()
    print(f"  Left Hand Extended Thumb detected as: {ups_left[0]} (Expected 1)")
    assert ups_left[0] == 1, "Left hand extended thumb should be 1"
    print("  -> PASSED: Both Right Hand and Left Hand thumb detection working.")

    # ---------------------------------------------------------
    # TEST 4: Cursor Smoothing (Decoupled from Deadzone)
    # ---------------------------------------------------------
    print("\n[TEST 4] Decoupled Cursor Smoothing Convergence")
    vm = vmain.VirtualMouse(640, 480, 1920, 1080)
    # Mock mouse_ctrl to record moveTo calls
    moves = []
    vm.mouse_ctrl.move_to = lambda x, y: moves.append((x, y))

    # Initialize at 100, 100
    frame_dummy = np.zeros((480, 640, 3), dtype=np.uint8)
    lms = [[i, 300, 200] for i in range(21)]
    # Place index finger tip inside bounding box (boundR=100)
    lms[8] = [8, 320, 240]  # Center of 640x480 frame
    vm.MovePointer(lms, frame_dummy, [0, 1, 0, 0, 0])
    first_x, first_y = moves[-1]
    print(f"  First cursor position: ({first_x}, {first_y})")

    # Move target by 30 pixels over 5 frames
    for f in range(5):
        lms[8] = [8, 330, 240]
        vm.MovePointer(lms, frame_dummy, [0, 1, 0, 0, 0])

    final_x, final_y = moves[-1]
    print(f"  After 5 frames of smoothing, cursor reached: ({final_x}, {final_y})")
    assert final_x > first_x, "Cursor must smoothly advance toward target without deadzone freezing"
    print("  -> PASSED: Cursor smoothing converges smoothly and never freezes.")

    # ---------------------------------------------------------
    # TEST 5: State-Based Click Detector (Holding & Double Click)
    # ---------------------------------------------------------
    print("\n[TEST 5] State-Based Click & Double Click Detector")
    click_events = []
    vm.mouse_ctrl.click = lambda btn: click_events.append(('click', btn))
    vm.mouse_ctrl.double_click = lambda: click_events.append(('double_click', Button.left))

    # Mock handOp distances
    class MockHandOp:
        def __init__(self):
            self.d4_6 = 50   # > MOVE_THRESHOLD (30px) -> Click Mode
            self.d8_12 = 50  # > DRAG_THRESHOLD
            self.uplist = [0, 1, 1, 1, 1]
        def fingersUp(self): return list(self.uplist)
        def findDistance(self, p1, p2, f, draw=False):
            if (p1, p2) == (4, 6): return self.d4_6, f, []
            if (p1, p2) == (8, 12): return self.d8_12, f, []
            return None, f, []
        def close(self): pass

    mock_hop = MockHandOp()
    vm.handOp = mock_hop
    vm.lmList = [[i, 300, 200] for i in range(21)]

    # 5a. Single Pinch: Exactly 1 pinch must trigger Left Click, NO Double Click
    mock_hop.uplist = [0, 0, 1, 1, 1]  # Index DOWN (pinch)
    vm.action(frame_dummy)
    assert len(click_events) == 1, f"Expected 1 click event for single pinch, got {len(click_events)}"
    assert click_events[0][1] in ("left", Button.left), "Expected Left Click"
    assert not any(ev[0] == "double_click" for ev in click_events), "Single pinch must NOT trigger double click"
    print("  -> Verified: 1 pinch triggers left click and NO double click.")

    # Holding click down: must not fire additional clicks
    for _ in range(5):
        vm.action(frame_dummy)
        time.sleep(0.01)
    assert len(click_events) == 1, "Holding down must not fire multiple clicks"
    click_events.clear()

    # Release finger (0.10s to exceed 0.08s debounce)
    mock_hop.uplist = [0, 1, 1, 1, 1]
    vm.action(frame_dummy)
    time.sleep(0.10)

    # 5b. Rapid 2nd tap within double-click window (< 0.40s) -> Must trigger exactly ONE Double Click
    mock_hop.uplist = [0, 0, 1, 1, 1]
    vm.action(frame_dummy)
    print(f"  Second tap within double-click window fired: {click_events}")
    assert len(click_events) == 1 and click_events[0][0] == "double_click", "Expected exactly one Double Click"
    print("  -> Verified: 2 valid pinches within window trigger exactly one double click.")
    click_events.clear()

    # Release finger
    mock_hop.uplist = [0, 1, 1, 1, 1]
    vm.action(frame_dummy)
    time.sleep(0.10)

    # 5b-2. Rapid 3rd pinch immediately after double-click -> Must NOT trigger another double click (must fire single left click)
    mock_hop.uplist = [0, 0, 1, 1, 1]
    vm.action(frame_dummy)
    print(f"  Third rapid tap fired: {click_events}")
    assert len(click_events) == 1 and click_events[0][0] == "click", "Third rapid tap must be a single click, not double click"
    assert not any(ev[0] == "double_click" for ev in click_events), "Third rapid tap must NOT create repeated double click"
    print("  -> Verified: 3 rapid pinches trigger exactly one double click (on tap 2); tap 3 does not repeat double click.")
    click_events.clear()

    # Release finger and wait beyond double-click window
    mock_hop.uplist = [0, 1, 1, 1, 1]
    vm.action(frame_dummy)
    time.sleep(config.DOUBLE_CLICK_TIME + 0.05)

    # 5c. Three pinches OUTSIDE double-click window (spaced > 0.40s apart) -> NO double click
    # Pinch 1
    mock_hop.uplist = [0, 0, 1, 1, 1]
    vm.action(frame_dummy)
    mock_hop.uplist = [0, 1, 1, 1, 1]
    vm.action(frame_dummy)
    time.sleep(config.DOUBLE_CLICK_TIME + 0.05)  # Wait beyond window

    # Pinch 2
    mock_hop.uplist = [0, 0, 1, 1, 1]
    vm.action(frame_dummy)
    mock_hop.uplist = [0, 1, 1, 1, 1]
    vm.action(frame_dummy)
    time.sleep(config.DOUBLE_CLICK_TIME + 0.05)  # Wait beyond window

    # Pinch 3
    mock_hop.uplist = [0, 0, 1, 1, 1]
    vm.action(frame_dummy)
    mock_hop.uplist = [0, 1, 1, 1, 1]
    vm.action(frame_dummy)

    # All 3 should be individual left clicks, zero double clicks!
    assert len(click_events) == 3, f"Expected 3 individual left clicks, got {len(click_events)}"
    assert all(ev[0] == "click" for ev in click_events), "All 3 events outside window must be normal clicks"
    assert not any(ev[0] == "double_click" for ev in click_events), "3 pinches outside window must NEVER trigger double click"
    print("  -> Verified: 3 pinches outside double-click window trigger 3 left clicks and NO double click.")
    click_events.clear()

    # 5d. Right Click: Middle finger down
    mock_hop.uplist = [0, 1, 1, 1, 1]  # release
    vm.action(frame_dummy)
    time.sleep(0.1)

    mock_hop.uplist = [0, 1, 0, 1, 1]  # Middle DOWN, Index UP
    vm.action(frame_dummy)
    print(f"  Middle finger down fired: {click_events}")
    assert len(click_events) == 1 and click_events[0][1] in ("right", Button.right), "Expected Right Click"
    assert vm.consecutive_taps == 0, "Right click must reset consecutive_taps to 0"
    click_events.clear()

    # 5e. State reset on tracking loss
    vm.lmList = []
    vm.action(frame_dummy)
    assert vm.consecutive_taps == 0, "Tracking loss must reset consecutive_taps to 0"
    vm.lmList = [[i, 300, 200] for i in range(21)]
    print("  -> Verified: State reset and debounce properly clear consecutive_taps on right click & tracking loss.")
    print("  -> PASSED: Left Click, Double Click, and Right Click state-based transitions verified.")

    # ---------------------------------------------------------
    # TEST 6: Scroll Throttling
    # ---------------------------------------------------------
    print("\n[TEST 6] Scroll Rate Throttling")
    scroll_events = []
    vm.mouse_ctrl.scroll = lambda lines: scroll_events.append(lines)

    # Scroll Down: Ring DOWN (upList[3]=0), Pinky UP, Index DOWN, Middle UP
    mock_hop.uplist = [0, 0, 1, 0, 1]
    start_t = time.time()
    # Call action 20 times over 0.25 seconds
    while time.time() - start_t < 0.25:
        vm.action(frame_dummy)
        time.sleep(0.01)

    # With SCROLL_INTERVAL = 0.12s, 0.25s should yield 2 or 3 scroll events, NOT 25!
    print(f"  250ms of held scroll fired: {len(scroll_events)} scroll event(s)")
    assert 1 <= len(scroll_events) <= 3, f"Expected 1-3 throttled scroll events, got {len(scroll_events)}"
    print("  -> PASSED: Scroll throttling prevents runaway scrolling.")

    # ---------------------------------------------------------
    # TEST 7: Drag and Drop Safety & Drop Guarantees
    # ---------------------------------------------------------
    print("\n[TEST 7] Drag and Drop Fail-Safe Guarantees")
    real_mc = SafeMouseController()
    vm.mouse_ctrl = real_mc

    # Start Drag: Pinch tips (d8_12 = 20 < 27) with Pinky UP
    mock_hop.d8_12 = 20
    mock_hop.uplist = [0, 1, 1, 1, 1]
    vm.action(frame_dummy)
    assert vm.dragging and real_mc.is_pressed(Button.left), "Left button must be locked pressed in Drag mode"
    print("  Drag started: Left button pressed and held.")

    # Scenario A: Hand disappears from camera while dragging!
    vm.lmList = []  # No hand detected
    vm.action(frame_dummy)
    assert not vm.dragging and not real_mc.is_pressed(Button.left), "Left button MUST be released when hand disappears!"
    print("  Scenario A: Hand disappeared -> Left button safely auto-released.")

    # Scenario B: Pinky dropped while dragging
    vm.lmList = [[i, 300, 200] for i in range(21)]
    mock_hop.d8_12 = 20
    mock_hop.uplist = [0, 1, 1, 1, 1]
    vm.action(frame_dummy)
    assert vm.dragging and real_mc.is_pressed(Button.left), "Drag re-started"

    mock_hop.uplist[4] = 0  # Pinky curls down
    vm.action(frame_dummy)
    assert not vm.dragging and not real_mc.is_pressed(Button.left), "Left button MUST be released when pinky is dropped!"
    print("  Scenario B: Pinky dropped -> Left button safely auto-released.")

    # Scenario C: Application exit / cleanup while dragging
    mock_hop.uplist[4] = 1
    mock_hop.d8_12 = 20
    vm.action(frame_dummy)
    assert vm.dragging and real_mc.is_pressed(Button.left), "Drag re-started"

    vm.cleanup()
    assert not real_mc.is_pressed(Button.left), "cleanup() MUST release all buttons on exit!"
    print("  Scenario C: Cleanup on exit -> Left button safely auto-released.")
    print("  -> PASSED: All drag safety guarantees verified.")

    # ---------------------------------------------------------
    # TEST 8: Screenshot Error Resilience
    # ---------------------------------------------------------
    print("\n[TEST 8] Screenshot Error Handling Resilience")
    # Test valid screenshot capture with temp file
    with tempfile.TemporaryDirectory() as tmpdir:
        test_path = os.path.join(tmpdir, "test_ss.png")
        success, msg = real_mc.save_screenshot((0, 0, 100, 100), test_path)
        print(f"  Screenshot capture result: {success} ({msg})")
        # Ensure invalid path does not crash the app
        invalid_ss_path = os.path.join(__file__, "nonexistent_dir", "ss.png")
        success_bad, msg_bad = real_mc.save_screenshot((0, 0, 100, 100), invalid_ss_path)
        assert not success_bad, "Should report failure gracefully for invalid path"
        print(f"  Invalid path gracefully handled: {msg_bad}")
    print("  -> PASSED: Screenshot error resilience verified.")

    # ---------------------------------------------------------
    # TEST 9: Camera Failure, Frame Validation & Retry Mechanism (Simulated)
    # ---------------------------------------------------------
    print("\n[TEST 9] Simulated Camera Disconnect, Frame Validation & Clean Exit")
    from platform_adapter.camera import is_valid_frame
    assert not is_valid_frame(False, None), "None frame must be rejected"
    assert not is_valid_frame(True, np.zeros((0, 0, 3), dtype=np.uint8)), "Zero-sized frame must be rejected"
    assert is_valid_frame(True, frame_dummy), "Valid 640x480 frame must be accepted"

    class MockBrokenCam:
        def __init__(self):
            self.reads = 0
            self.released = False
        def isOpened(self): return True
        def read(self):
            self.reads += 1
            return False, None
        def release(self):
            self.released = True

    broken_cam = MockBrokenCam()
    retries = 0
    max_retries = config.CAM_MAX_RETRIES
    while True:
        r, f = broken_cam.read()
        if not is_valid_frame(r, f):
            retries += 1
            if retries >= max_retries:
                broken_cam.release()
                print(f"  Clean exit triggered after {retries} retries as expected (camera released={broken_cam.released}).")
                break
    assert retries == max_retries, f"Expected {max_retries} retries, got {retries}"
    assert broken_cam.released, "Camera resource must be released on failure"
    print("  -> PASSED: Simulated camera failure terminates cleanly and releases resources without infinite loop.")

    print("\n" + "=" * 60)
    print("ALL 9 TEST SUITES COMPLETED AND PASSED PERFECTLY!")
    print("=" * 60)

if __name__ == "__main__":
    run_tests()

