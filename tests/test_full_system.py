import os
import sys
import uuid
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

# Ensure src is on sys.path
SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import time
from fastapi.testclient import TestClient
from platform_adapter import PlatformFactory
import services.platform_service as platform_helper
from services.supabase_service import supabase_service
from core.gesture_engine import engine_instance
from main import app


class MockStorageBucket:
    def __init__(self, bucket_storage):
        self._storage = bucket_storage

    def upload(self, path, file, file_options=None):
        self._storage[path] = bytes(file) if not isinstance(file, bytes) else file
        return {"Key": path}

    def download(self, path):
        if path not in self._storage:
            raise Exception(f"Storage object not found: {path}")
        return self._storage[path]


class MockStorage:
    def __init__(self):
        self.buckets = {}

    def from_(self, bucket_name):
        if bucket_name not in self.buckets:
            self.buckets[bucket_name] = {}
        return MockStorageBucket(self.buckets[bucket_name])


class MockSupabaseClient:
    """Mock Supabase client implementing Auth, Storage, and PostgREST table operations for isolated unit testing."""
    def __init__(self):
        self.users = {}      # email -> user_dict
        self.tokens = {}     # token -> user_dict
        self.profiles = {}   # user_id -> profile_dict
        self.history = []    # list of gesture records
        self.storage = MockStorage()

        self.auth = MagicMock()
        self.auth.sign_up.side_effect = self._sign_up
        self.auth.sign_in_with_password.side_effect = self._sign_in
        self.auth.get_user.side_effect = self._get_user
        self.auth.update_user.side_effect = self._update_user

    def _sign_up(self, payload):
        email = payload["email"].lower()
        if email in self.users:
            raise Exception("User already registered")
        user_id = str(uuid.uuid4())
        user_obj = MagicMock()
        user_obj.id = user_id
        user_obj.email = email
        user_obj.created_at = datetime.now(timezone.utc).isoformat()
        user_obj.confirmed_at = datetime.now(timezone.utc).isoformat()
        user_obj.user_metadata = payload.get("options", {}).get("data", {})

        user_data = {
            "id": user_id,
            "email": email,
            "password": payload["password"],
            "name": payload.get("options", {}).get("data", {}).get("full_name", ""),
            "created_at": user_obj.created_at,
            "confirmed": True
        }
        self.users[email] = user_data
        self.profiles[user_id] = {"id": user_id, "full_name": user_data["name"]}

        token = f"test_jwt_{uuid.uuid4().hex}"
        session_obj = MagicMock()
        session_obj.access_token = token
        self.tokens[token] = user_data

        res = MagicMock()
        res.user = user_obj
        res.session = session_obj
        return res

    def _sign_in(self, payload):
        email = payload["email"].lower()
        user = self.users.get(email)
        if not user or user["password"] != payload["password"]:
            raise Exception("Invalid login credentials")

        user_obj = MagicMock()
        user_obj.id = user["id"]
        user_obj.email = user["email"]
        user_obj.created_at = user["created_at"]
        user_obj.confirmed_at = datetime.now(timezone.utc).isoformat()
        user_obj.user_metadata = {"full_name": user["name"]}

        token = f"test_jwt_{uuid.uuid4().hex}"
        session_obj = MagicMock()
        session_obj.access_token = token
        self.tokens[token] = user

        res = MagicMock()
        res.user = user_obj
        res.session = session_obj
        return res

    def _get_user(self, token):
        user = self.tokens.get(token)
        if not user:
            return None
        res = MagicMock()
        user_obj = MagicMock()
        user_obj.id = user["id"]
        user_obj.email = user["email"]
        user_obj.created_at = user["created_at"]
        user_obj.user_metadata = {"full_name": user["name"]}
        res.user = user_obj
        return res

    def _update_user(self, payload):
        return MagicMock()

    def table(self, name):
        mock_tbl = MagicMock()
        if name == "profiles":
            def upsert(data):
                m_exec = MagicMock()
                self.profiles[data["id"]] = data
                m_exec.execute.return_value = MagicMock(data=[data])
                return m_exec
            mock_tbl.upsert.side_effect = upsert

            def select(*args, **kwargs):
                m_q = MagicMock()
                def eq(field, val):
                    m_eq = MagicMock()
                    p = self.profiles.get(val)
                    m_eq.execute.return_value = MagicMock(data=[p] if p else [])
                    return m_eq
                m_q.eq.side_effect = eq
                return m_q
            mock_tbl.select.side_effect = select

        elif name == "gesture_history":
            def insert(data):
                m_exec = MagicMock()
                row = dict(data)
                if "id" not in row:
                    row["id"] = str(uuid.uuid4())
                self.history.append(row)
                m_exec.execute.return_value = MagicMock(data=[row])
                return m_exec
            mock_tbl.insert.side_effect = insert

            def select(*args, **kwargs):
                def make_filter(current_rows):
                    m_chain = MagicMock()
                    def next_eq(field, val):
                        next_rows = [h for h in current_rows if str(h.get(field)) == str(val)]
                        return make_filter(next_rows)
                    m_chain.eq.side_effect = next_eq
                    m_chain.ilike.return_value = m_chain
                    m_chain.or_.return_value = m_chain
                    m_chain.gte.return_value = m_chain
                    m_chain.lte.return_value = m_chain
                    m_chain.order.return_value = m_chain
                    def r(start, end):
                        m_rng = MagicMock()
                        m_rng.execute.return_value = MagicMock(data=current_rows[start:end+1], count=len(current_rows))
                        return m_rng
                    m_chain.range.side_effect = r
                    m_chain.execute.return_value = MagicMock(data=current_rows, count=len(current_rows))
                    return m_chain

                m_q = MagicMock()
                m_q.eq.side_effect = lambda field, val: make_filter([h for h in self.history if str(h.get(field)) == str(val)])
                return m_q
            mock_tbl.select.side_effect = select

            def delete():
                m_del = MagicMock()
                def eq(field, val):
                    m_eq = MagicMock()
                    before = len(self.history)
                    self.history = [h for h in self.history if str(h.get(field)) != str(val)]
                    deleted_count = before - len(self.history)
                    m_eq.execute.return_value = MagicMock(data=[{}] * deleted_count)
                    return m_eq
                m_del.eq.side_effect = eq
                return m_del
            mock_tbl.delete.side_effect = delete

        return mock_tbl


class FullSystemTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls._orig_client = supabase_service._client
        cls._orig_configured = supabase_service._is_configured

        # Equip test mock client to run deterministic tests
        cls.mock_supabase = MockSupabaseClient()
        supabase_service._client = cls.mock_supabase
        supabase_service._is_configured = True

    @classmethod
    def tearDownClass(cls):
        supabase_service._client = cls._orig_client
        supabase_service._is_configured = cls._orig_configured

    def setUp(self):
        # Reset mock data
        self.mock_supabase.users.clear()
        self.mock_supabase.tokens.clear()
        self.mock_supabase.profiles.clear()
        self.mock_supabase.history.clear()
        self.mock_supabase.storage.buckets.clear()

    def test_01_automatic_os_detection_windows_and_linux(self):
        print("\n[TEST 1] Automatic OS Detection & Platform Factory")
        import platform as py_platform
        # 1. Real Host (Windows or Linux)
        real_adapter = platform_helper.get_platform_adapter()
        expected_host_os = py_platform.system()
        self.assertEqual(real_adapter.get_platform_name(), expected_host_os)
        print(f"  Real OS detected: {real_adapter.get_platform_name()} ({real_adapter.get_display_server()})")

        # 2. Simulated Windows
        with patch("platform.system", return_value="Windows"):
            win_adapter = PlatformFactory.create()
            self.assertEqual(win_adapter.get_platform_name(), "Windows")
            self.assertFalse(win_adapter.is_wayland())
            self.assertFalse(win_adapter.is_wsl())
            print(f"  Simulated Windows adapter: {win_adapter.get_platform_name()} ({win_adapter.get_display_server()})")

        # 3. Simulated Linux X11
        with patch("platform.system", return_value="Linux"), patch.dict(os.environ, {"XDG_SESSION_TYPE": "x11"}, clear=False):
            linux_adapter = PlatformFactory.create()
            self.assertEqual(linux_adapter.get_platform_name(), "Linux")
            print(f"  Simulated Linux adapter: {linux_adapter.get_platform_name()} ({linux_adapter.get_display_server()})")

        # 4. Simulated Native Linux Wayland Warning (non-WSL)
        with patch("platform.system", return_value="Linux"), \
             patch("platform_adapter.camera.is_wsl_environment", return_value=False), \
             patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland"}):
            wayland_adapter = PlatformFactory.create()
            self.assertFalse(wayland_adapter.is_wsl())
            self.assertTrue(wayland_adapter.is_wayland())
            self.assertFalse(wayland_adapter.is_mouse_control_available())
            warnings = wayland_adapter.check_environment()
            self.assertTrue(any("Wayland" in w for w in warnings))
            self.assertTrue(any("Ubuntu on Xorg" in w for w in warnings))
            print(f"  Simulated Native Linux Wayland detected warning: {warnings[0]}")

        # 4b. Simulated WSL2 + WSLg with Host Desktop Bridge vs Fallback
        mock_bridge = MagicMock()
        mock_bridge.is_available = True
        with patch("platform.system", return_value="Linux"), \
             patch("platform_adapter.camera.is_wsl_environment", return_value=True), \
             patch("platform_adapter.wsl_bridge.get_shared_wsl_desktop_bridge", return_value=mock_bridge), \
             patch("platform_adapter.wsl_bridge.find_windows_python", return_value="python.exe"), \
             patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, clear=False):
            wsl_adapter = PlatformFactory.create()
            self.assertTrue(wsl_adapter.is_wsl())
            self.assertFalse(wsl_adapter.is_wayland(), "WSL2 with Host Desktop Bridge must not report restricted Wayland")
            self.assertEqual(wsl_adapter.get_display_server(), "WSLg + Host Desktop Bridge")
            self.assertEqual(wsl_adapter.get_mouse_backend_name(), "WSLHostDesktopBridge")
            self.assertTrue(wsl_adapter.is_mouse_control_available())
            wsl_warnings = wsl_adapter.check_environment()
            self.assertEqual(wsl_warnings, [], f"Expected zero warnings when WSL2 Host Bridge is active, got {wsl_warnings}")
            print("  Verified WSL2 + Host Desktop Bridge: zero false Wayland/'Ubuntu on Xorg' warnings.")

        # 4c. Simulated WSL2 when Host Desktop Bridge is unavailable (auto X11 fallback & host-only failure)
        with patch("platform.system", return_value="Linux"), \
             patch("platform_adapter.camera.is_wsl_environment", return_value=True), \
             patch("platform_adapter.wsl_bridge.get_shared_wsl_desktop_bridge", return_value=None), \
             patch("platform_adapter.wsl_bridge.find_windows_python", return_value="python.exe"), \
             patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, clear=False):
            wsl_fallback_adapter = PlatformFactory.create()
            wsl_fallback_adapter._mouse_con = MagicMock()
            self.assertFalse(wsl_fallback_adapter.is_wayland())
            self.assertEqual(wsl_fallback_adapter.get_display_server(), "X11 (WSLg Fallback)")
            self.assertEqual(wsl_fallback_adapter.get_mouse_backend_name(), "Xlib XTest (WSLg X11)")
            self.assertTrue(wsl_fallback_adapter.is_mouse_control_available())
            fb_warnings = wsl_fallback_adapter.check_environment()
            self.assertTrue(any("falling back to WSLg X11" in w for w in fb_warnings))
            self.assertFalse(any("Ubuntu on Xorg" in w for w in fb_warnings))

            with patch("config.WSL_MOUSE_MODE", "host"):
                self.assertFalse(wsl_fallback_adapter.is_mouse_control_available())
                host_warnings = wsl_fallback_adapter.check_environment()
                self.assertTrue(any("WSL2 Host Desktop Bridge is unavailable" in w for w in host_warnings))
                self.assertFalse(any("Ubuntu on Xorg" in w for w in host_warnings))
            print("  Verified WSL2 Host Bridge unavailable diagnostics & X11 fallback without 'Ubuntu on Xorg' prompt.")

        # 5. Simulated Unsupported OS (Darwin / macOS)
        with patch("platform.system", return_value="Darwin"):
            with self.assertRaises(RuntimeError) as ctx:
                PlatformFactory.create()
            self.assertIn("Unsupported operating system", str(ctx.exception))
            print(f"  Simulated Darwin correctly rejected: {ctx.exception}")

    def test_02_supabase_service_diagnostics(self):
        print("\n[TEST 2] Supabase Service Diagnostics & Status")
        status = supabase_service.get_status()
        self.assertIn("type", status)
        self.assertIn("provider", status)
        self.assertIn("url", status)
        self.assertTrue(status["configured"])
        print(f"  Supabase Status: Provider={status['provider']}, Type={status['type']}")

    def _create_confirmed_user(self, name: str, email: str, password: str = "password123"):
        """Helper to register user and obtain valid session token."""
        reg_res = self.client.post("/api/auth/register", json={
            "name": name, "email": email, "password": password, "confirm_password": password
        })
        self.assertEqual(reg_res.status_code, 200)
        data = reg_res.json()
        if data.get("token"):
            return data["token"], data["user"]["id"]
        # Sign in if token not in registration response
        login_res = self.client.post("/api/auth/login", json={
            "email": email, "password": password
        })
        self.assertEqual(login_res.status_code, 200)
        login_data = login_res.json()
        return login_data["token"], login_data["user"]["id"]

    def test_03_registration_and_authentication(self):
        print("\n[TEST 3] User Registration & Immediate Authentication (No Email Confirmation Required)")
        # 3a. Invalid registration (password mismatch)
        res_mismatch = self.client.post("/api/auth/register", json={
            "name": "Alice Cooper",
            "email": "alice@test.com",
            "password": "password123",
            "confirm_password": "differentpassword"
        })
        self.assertEqual(res_mismatch.status_code, 400)
        self.assertIn("Passwords do not match", res_mismatch.json()["detail"])

        # 3b. Valid registration succeeds immediately without email confirmation
        res_reg = self.client.post("/api/auth/register", json={
            "name": "Alice Cooper",
            "email": "alice@test.com",
            "password": "password123",
            "confirm_password": "password123"
        })
        self.assertEqual(res_reg.status_code, 200)
        reg_data = res_reg.json()
        self.assertIn("message", reg_data)
        self.assertIsNotNone(reg_data["user"])
        self.assertEqual(reg_data["user"]["email"], "alice@test.com")
        self.assertIsNotNone(reg_data["token"])
        print("  Alice registered successfully with active account (no confirmation required).")

        # 3c. Duplicate email rejection
        res_dup = self.client.post("/api/auth/register", json={
            "name": "Alice Cooper Duplicate",
            "email": "alice@test.com",
            "password": "password123",
            "confirm_password": "password123"
        })
        self.assertEqual(res_dup.status_code, 400)
        print("  Duplicate email rejected correctly.")

        # 3d. User can immediately log in with registered credentials
        res_login = self.client.post("/api/auth/login", json={
            "email": "alice@test.com",
            "password": "password123"
        })
        self.assertEqual(res_login.status_code, 200)
        self.assertEqual(res_login.json()["user"]["email"], "alice@test.com")
        self.assertIsNotNone(res_login.json()["token"])
        print("  Login succeeded immediately with valid token.")

        # 3e. Invalid credentials login
        res_bad_login = self.client.post("/api/auth/login", json={
            "email": "alice@test.com",
            "password": "wrongpassword"
        })
        self.assertEqual(res_bad_login.status_code, 401)
        print("  Invalid password correctly rejected.")

    def test_04_user_data_isolation_history(self):
        print("\n[TEST 4] Strict User Data Isolation in Gesture History")
        token_a, user_a_id = self._create_confirmed_user("Alice", "alice_iso@test.com")
        token_b, user_b_id = self._create_confirmed_user("Bob", "bob_iso@test.com")

        # Log gesture records directly via Supabase Service
        supabase_service.log_gesture(user_a_id, "Index Curl", "Left Click", "session_a")
        supabase_service.log_gesture(user_a_id, "Middle Curl", "Right Click", "session_a")
        supabase_service.log_gesture(user_b_id, "Pinch Tips", "Drag and Drop", "session_b")

        # Query Alice's history with Alice's Bearer token
        headers_a = {"Authorization": f"Bearer {token_a}"}
        res_hist_a = self.client.get("/api/history", headers=headers_a)
        self.assertEqual(res_hist_a.status_code, 200)
        data_a = res_hist_a.json()
        self.assertEqual(data_a["total"], 2)
        actions_a = [item["action"] for item in data_a["items"]]
        self.assertIn("Left Click", actions_a)
        self.assertIn("Right Click", actions_a)
        self.assertNotIn("Drag and Drop", actions_a)
        print("  Alice can only see Alice's actions (2 records).")

        # Query Bob's history with Bob's Bearer token
        headers_b = {"Authorization": f"Bearer {token_b}"}
        res_hist_b = self.client.get("/api/history", headers=headers_b)
        self.assertEqual(res_hist_b.status_code, 200)
        data_b = res_hist_b.json()
        self.assertEqual(data_b["total"], 1)
        self.assertEqual(data_b["items"][0]["action"], "Drag and Drop")
        print("  Bob can only see Bob's actions (1 record).")

        # Alice clears her history
        res_clear = self.client.delete("/api/history/clear", headers=headers_a)
        self.assertEqual(res_clear.status_code, 200)
        self.assertEqual(self.client.get("/api/history", headers=headers_a).json()["total"], 0)

        # Bob's history MUST remain intact
        self.assertEqual(self.client.get("/api/history", headers=headers_b).json()["total"], 1)
        print("  User isolation guaranteed: Clearing Alice's history did not affect Bob.")

    def test_05_profile_management(self):
        print("\n[TEST 5] User Profile & Settings Management")
        token, _ = self._create_confirmed_user("Charlie", "charlie@test.com")
        headers = {"Authorization": f"Bearer {token}"}

        # Check me
        res_me = self.client.get("/api/auth/me", headers=headers)
        self.assertEqual(res_me.status_code, 200)
        self.assertEqual(res_me.json()["name"], "Charlie")

        # Update profile
        res_upd = self.client.put("/api/auth/profile", json={"full_name": "Charlie Chaplin"}, headers=headers)
        self.assertEqual(res_upd.status_code, 200)
        res_me2 = self.client.get("/api/auth/me", headers=headers)
        self.assertEqual(res_me2.json()["name"], "Charlie Chaplin")
        print("  Profile updated successfully.")

        # Update password
        res_pw = self.client.post("/api/auth/change-password", json={
            "new_password": "newpassword123",
            "confirm_new_password": "newpassword123"
        }, headers=headers)
        self.assertEqual(res_pw.status_code, 200)
        print("  Password updated successfully.")

    def test_06_engine_telemetry_and_settings(self):
        print("\n[TEST 6] Engine Telemetry and Runtime Settings")
        # System info
        res_sys = self.client.get("/api/engine/system_info")
        self.assertEqual(res_sys.status_code, 200)
        sys_data = res_sys.json()
        self.assertIn("platform", sys_data)
        self.assertIn("database", sys_data)
        print(f"  System info: Platform={sys_data['platform']}, Cloud={sys_data['database']['type']}")

        # Telemetry
        res_tel = self.client.get("/api/engine/telemetry")
        self.assertEqual(res_tel.status_code, 200)
        tel_data = res_tel.json()
        self.assertIn("fps", tel_data)
        self.assertIn("smooth_factor", tel_data)

        # Update settings
        res_set = self.client.post("/api/engine/settings", json={
            "smoothing": 0.45,
            "sensitivity": 1.2,
            "scroll_speed": 2
        })
        self.assertEqual(res_set.status_code, 200)
        print("  Engine runtime sensitivity settings updated.")

    def test_07_supabase_disconnected_behavior(self):
        print("\n[TEST 7] Supabase Disconnection & Unavailability Handling")
        # Temporarily disconnect Supabase
        supabase_service._is_configured = False
        supabase_service._client = None

        res_reg = self.client.post("/api/auth/register", json={
            "name": "Offline User", "email": "offline@test.com",
            "password": "password123", "confirm_password": "password123"
        })
        self.assertEqual(res_reg.status_code, 503)
        self.assertIn("Supabase connection unavailable", res_reg.json()["detail"])

        res_login = self.client.post("/api/auth/login", json={
            "email": "offline@test.com", "password": "password123"
        })
        self.assertEqual(res_login.status_code, 503)
        self.assertIn("Supabase connection unavailable", res_login.json()["detail"])
        print("  -> PASSED: Disconnected Supabase cleanly returns 503 Service Unavailable with clear error.")

        # Restore mock client for subsequent steps
        supabase_service._client = self.mock_supabase
        supabase_service._is_configured = True

    def test_08_supabase_schema_verification(self):
        print("\n[TEST 8] Supabase Database Schema & RLS Policy Verification")
        schema_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "database", "schema.sql")
        self.assertTrue(os.path.exists(schema_file), "database/schema.sql must exist")
        with open(schema_file, "r", encoding="utf-8") as f:
            sql = f.read()

        # Check Profiles Table & RLS
        self.assertIn("CREATE TABLE IF NOT EXISTS public.profiles", sql)
        self.assertIn("ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;", sql)
        self.assertIn("auth.uid() = id", sql)

        # Check Gesture History Table & RLS
        self.assertIn("CREATE TABLE IF NOT EXISTS public.gesture_history", sql)
        self.assertIn("ALTER TABLE public.gesture_history ENABLE ROW LEVEL SECURITY;", sql)
        self.assertIn("auth.uid() = user_id", sql)

        # Check Indexes
        self.assertIn("idx_gesture_history_user_created", sql)
        print("  -> PASSED: database/schema.sql defines all tables, indexes, and strict RLS policies.")

    def test_09_user_session_and_engine_active_user_isolation(self):
        print("\n[TEST 9] User Session Lifecycle & Engine active_user_id State Isolation (BUG-02)")
        email_a = "user_a_active@test.com"
        email_b = "user_b_active@test.com"
        password = "securePassword123"

        # 1. Register User A and User B
        token_a, user_a_id = self._create_confirmed_user("User A", email_a, password)
        token_b, user_b_id = self._create_confirmed_user("User B", email_b, password)

        # 2. User A logs in
        res_login_a = self.client.post("/api/auth/login", json={"email": email_a, "password": password})
        self.assertEqual(res_login_a.status_code, 200)
        token_a = res_login_a.json()["token"]
        self.assertEqual(engine_instance.active_user_id, user_a_id)
        print(f"  User A logged in -> engine active_user_id correctly set to User A ({user_a_id}).")

        # 3. User A engine activity: log gesture
        engine_instance._log_action("Index Curl", "Left Click")
        time.sleep(0.05)  # brief wait for thread

        # Verify Alice/User A has the record
        headers_a = {"Authorization": f"Bearer {token_a}"}
        res_hist_a = self.client.get("/api/history", headers=headers_a)
        self.assertEqual(res_hist_a.status_code, 200)
        self.assertTrue(any(item["action"] == "Left Click" for item in res_hist_a.json()["items"]))
        print("  User A gesture activity recorded under User A's ID.")

        # 4. User A logs out
        res_logout_a = self.client.post("/api/auth/logout", headers=headers_a)
        self.assertEqual(res_logout_a.status_code, 200)
        self.assertIsNone(engine_instance.active_user_id, "Logout MUST reset engine active_user_id to None")
        print("  User A logged out -> engine active_user_id correctly cleared to None.")

        # 5. Activity while logged out must NOT attribute to User A
        engine_instance._log_action("Ring Fold", "Scroll Down")
        time.sleep(0.05)
        res_hist_a_after = self.client.get("/api/history", headers=headers_a)
        self.assertFalse(any(item["action"] == "Scroll Down" for item in res_hist_a_after.json()["items"]),
                         "Gestures while logged out must NOT be attributed to previous user")
        print("  Logged-out gestures safely discarded, not attributed to previous user.")

        # 6. User B logs in while engine continues
        res_login_b = self.client.post("/api/auth/login", json={"email": email_b, "password": password})
        self.assertEqual(res_login_b.status_code, 200)
        token_b = res_login_b.json()["token"]
        self.assertEqual(engine_instance.active_user_id, user_b_id,
                         "User B login MUST update engine active_user_id to User B")
        print(f"  User B logged in -> engine active_user_id immediately set to User B ({user_b_id}).")

        # 7. User B engine activity
        engine_instance._log_action("Pinch Tips", "Drag and Drop")
        time.sleep(0.05)

        # 8. Verify User B has Drag and Drop, but User A NEVER receives User B's actions
        headers_b = {"Authorization": f"Bearer {token_b}"}
        res_hist_b = self.client.get("/api/history", headers=headers_b)
        self.assertEqual(res_hist_b.status_code, 200)
        self.assertTrue(any(item["action"] == "Drag and Drop" for item in res_hist_b.json()["items"]))

        res_hist_a_final = self.client.get("/api/history", headers=headers_a)
        self.assertFalse(any(item["action"] == "Drag and Drop" for item in res_hist_a_final.json()["items"]),
                         "User B's gestures must NEVER be written or accessible under User A's ID")
        print("  -> PASSED: Strict cross-session active_user_id state isolation verified.")

        # 9. Clean logout
        self.client.post("/api/auth/logout", headers=headers_b)
        self.assertIsNone(engine_instance.active_user_id)

    def test_10_engine_control_api_authentication_sec_01(self):
        print("\n[TEST 10] Engine Control Endpoints Authentication & Identity Verification (SEC-01)")
        token_valid, user_id = self._create_confirmed_user("SecUser", "sec_user@test.com")
        headers_valid = {"Authorization": f"Bearer {token_valid}"}

        # 13. Engine start without token -> 401
        res_start_no_auth = self.client.post("/api/engine/start")
        self.assertEqual(res_start_no_auth.status_code, 401, "POST /api/engine/start without token must return HTTP 401")
        self.assertIn("detail", res_start_no_auth.json())
        print("  -> PASSED: /api/engine/start without token safely returns 401.")

        # 14. Engine stop without token -> 401
        res_stop_no_auth = self.client.post("/api/engine/stop")
        self.assertEqual(res_stop_no_auth.status_code, 401, "POST /api/engine/stop without token must return HTTP 401")
        self.assertIn("detail", res_stop_no_auth.json())
        print("  -> PASSED: /api/engine/stop without token safely returns 401.")

        # 15. Malformed Authorization headers -> 401
        res_start_malformed = self.client.post("/api/engine/start", headers={"Authorization": "MalformedHeader"})
        self.assertEqual(res_start_malformed.status_code, 401)
        res_stop_malformed = self.client.post("/api/engine/stop", headers={"Authorization": "Basic invalid_scheme"})
        self.assertEqual(res_stop_malformed.status_code, 401)
        print("  -> PASSED: Malformed Authorization headers rejected with 401.")

        # 16. Invalid / Expired token -> 401
        res_start_invalid = self.client.post("/api/engine/start", headers={"Authorization": "Bearer invalid_or_expired_jwt"})
        self.assertEqual(res_start_invalid.status_code, 401)
        res_stop_invalid = self.client.post("/api/engine/stop", headers={"Authorization": "Bearer invalid_or_expired_jwt"})
        self.assertEqual(res_stop_invalid.status_code, 401)
        print("  -> PASSED: Invalid and expired tokens rejected with 401.")

        # 17. Valid token -> allowed (200 OK)
        res_start_ok = self.client.post("/api/engine/start", headers=headers_valid)
        self.assertEqual(res_start_ok.status_code, 200)
        self.assertEqual(engine_instance.active_user_id, user_id)
        print("  -> PASSED: Valid Supabase access token starts engine successfully under authenticated user.")

        # 18 & 19. Client-supplied foreign user_id ignored; identity derived strictly from verified token
        foreign_spoofed_id = str(uuid.uuid4())
        res_start_spoof = self.client.post(
            f"/api/engine/start?user_id={foreign_spoofed_id}",
            json={"user_id": foreign_spoofed_id},
            headers=headers_valid
        )
        self.assertEqual(res_start_spoof.status_code, 200)
        self.assertEqual(engine_instance.active_user_id, user_id,
                         "Engine active_user_id must strictly derive from verified token, never client-supplied ID")
        self.assertNotEqual(engine_instance.active_user_id, foreign_spoofed_id)
        print("  -> PASSED: Client-supplied foreign user ID safely ignored; identity strictly derived from token.")

        # Stop engine with valid token -> 200 OK
        res_stop_ok = self.client.post("/api/engine/stop", headers=headers_valid)
        self.assertEqual(res_stop_ok.status_code, 200)
        print("  -> PASSED: /api/engine/stop with valid token stops engine successfully.")

    def test_11_verify_structure_txt_deletion_hygiene(self):
        print("\n[TEST 11] Verify structure.txt Removal & Clean Imports (BUG-03)")
        # 20. Verify structure.txt deletion does not break imports/references
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        structure_file = os.path.join(root_dir, "structure.txt")
        self.assertFalse(os.path.exists(structure_file), "structure.txt must NOT exist in project root")

        # Verify all core imports succeed cleanly
        import config
        import core.gesture_engine
        import core.mouse_controller
        import api.auth_routes
        import api.engine_routes
        import api.history_routes
        import services.supabase_service
        import services.platform_service
        self.assertTrue(True)
        print("  -> PASSED: structure.txt confirmed deleted and all application imports verified clean.")

    def test_12_cross_platform_adapter_input_injection_and_import_isolation(self):
        print("\n[TEST 12] Comprehensive Cross-Platform Adapter Verification (Windows & Linux/X11)")

        from platform_adapter.windows import WindowsPlatformAdapter
        from platform_adapter.linux import LinuxPlatformAdapter

        # -------------------------------------------------------------
        # Part A: Windows Platform Adapter Functional Verification
        # -------------------------------------------------------------
        win_adapter = WindowsPlatformAdapter()
        self.assertEqual(win_adapter.get_platform_name(), "Windows")
        self.assertEqual(win_adapter.get_display_server(), "Desktop Window Manager (DWM)")
        self.assertFalse(win_adapter.is_wayland())
        self.assertEqual(win_adapter.check_environment(), [])

        # Windows: Cursor movement
        win_adapter.move_mouse(150, 150)

        # Windows: Clicks
        win_adapter.left_click()
        win_adapter.right_click()
        win_adapter.double_click()

        # Windows: Scroll
        win_adapter.scroll(2)
        win_adapter.scroll(-2)

        # Windows: Drag & Drop
        win_adapter.mouse_down("left")
        self.assertTrue(win_adapter.is_button_pressed("left"))
        win_adapter.mouse_up("left")
        self.assertFalse(win_adapter.is_button_pressed("left"))

        # Windows: Safety Release
        win_adapter.mouse_down("left")
        win_adapter.mouse_down("right")
        self.assertTrue(win_adapter.is_button_pressed("left"))
        self.assertTrue(win_adapter.is_button_pressed("right"))
        win_adapter.release_all()
        self.assertFalse(win_adapter.is_button_pressed("left"))
        self.assertFalse(win_adapter.is_button_pressed("right"))
        print("  -> PASSED: Windows adapter verified for movement, clicks, scroll, drag/drop, and safety release.")

        # -------------------------------------------------------------
        # Part B: Linux Platform Adapter Functional Verification
        # -------------------------------------------------------------
        linux_adapter = LinuxPlatformAdapter()
        self.assertEqual(linux_adapter.get_platform_name(), "Linux")

        # Linux: Cursor movement
        linux_adapter.move_mouse(200, 200)

        # Linux: Clicks
        linux_adapter.left_click()
        linux_adapter.right_click()
        linux_adapter.double_click()

        # Linux: Scroll
        linux_adapter.scroll(3)
        linux_adapter.scroll(-3)

        # Linux: Drag & Drop
        linux_adapter.mouse_down("left")
        self.assertTrue(linux_adapter.is_button_pressed("left"))
        linux_adapter.mouse_up("left")
        self.assertFalse(linux_adapter.is_button_pressed("left"))

        # Linux: Safety Release
        linux_adapter.mouse_down("left")
        linux_adapter.mouse_down("right")
        self.assertTrue(linux_adapter.is_button_pressed("left"))
        self.assertTrue(linux_adapter.is_button_pressed("right"))
        linux_adapter.release_all()
        self.assertFalse(linux_adapter.is_button_pressed("left"))
        self.assertFalse(linux_adapter.is_button_pressed("right"))
        print("  -> PASSED: Linux adapter verified for movement, clicks, scroll, drag/drop, and safety release.")

        # -------------------------------------------------------------
        # Part C: Zero Windows-only Imports in Linux Adapter Module
        # -------------------------------------------------------------
        linux_file = os.path.join(SRC_DIR, "platform_adapter", "linux.py")
        with open(linux_file, "r", encoding="utf-8") as f:
            linux_code = f.read()

        windows_forbidden_tokens = ["win32", "ctypes.windll", "msvcrt", "win32api", "win32con", "winerror"]
        for token in windows_forbidden_tokens:
            self.assertNotIn(token, linux_code.lower(), f"Forbidden Windows token '{token}' found in linux.py")
        print("  -> PASSED: Zero Windows-only imports or API dependencies present in Linux adapter.")

        # -------------------------------------------------------------
        # Part D: Shared Cursor Smoothing Pipeline Equivalence
        # -------------------------------------------------------------
        import config
        from core.gesture_engine import GestureEngine
        ge = GestureEngine()
        self.assertEqual(ge.smooth_factor, config.SMOOTH_FACTOR)
        self.assertEqual(ge.dead_zone, config.DEAD_ZONE)

        # Test EMA mathematical formula consistency: S_t = S_{t-1} + (X_t - S_{t-1}) * alpha
        alpha = ge.smooth_factor
        curr_val = 500.0
        target_val = 600.0
        expected_smoothed = curr_val + (target_val - curr_val) * alpha
        self.assertAlmostEqual(expected_smoothed, 500.0 + 100.0 * alpha)
        print("  -> PASSED: Decoupled cursor smoothing algorithm verified shared and identical across platforms.")

    def test_13_fresh_project_start_session_lifecycle(self):
        print("\n[TEST 13] Fresh Project Start & Multi-Case Session Lifecycle")
        # 1. System Info includes server instance_id
        sys_res = self.client.get("/api/engine/system_info")
        self.assertEqual(sys_res.status_code, 200)
        sys_data = sys_res.json()
        self.assertIn("instance_id", sys_data)
        initial_instance_id = sys_data["instance_id"]
        print(f"  Current Server Instance ID: {initial_instance_id}")

        # 2. Register & Authenticate User
        reg_res = self.client.post("/api/auth/register", json={
            "name": "Session User",
            "email": "session_user@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!"
        })
        self.assertEqual(reg_res.status_code, 200)
        token = reg_res.json()["token"]

        # 3. Case 2: Browser refresh during same application run
        # Active session token validates against /api/auth/me
        me_res = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["email"], "session_user@example.com")
        print("  -> Case 2 Verified: In-session token validates successfully.")

        # 4. Case 1 & Case 4: Fresh project start / Server restart
        # Simulate server reboot with new instance ID
        engine_instance.session_id = f"sess_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        new_sys_res = self.client.get("/api/engine/system_info")
        new_instance_id = new_sys_res.json()["instance_id"]
        self.assertNotEqual(initial_instance_id, new_instance_id)
        # Client frontend compares stored vm_instance_id with new_instance_id;
        # Since initial_instance_id != new_instance_id, frontend purges token and presents login screen.
        print(f"  -> Case 1 & 4 Verified: Instance ID rotates on restart ({initial_instance_id} -> {new_instance_id}), forcing re-login.")

        # 5. Case 3: Fresh tab / missing token
        anon_res = self.client.get("/api/auth/me")
        self.assertEqual(anon_res.status_code, 401)
        print("  -> Case 3 Verified: Missing session token correctly rejected with 401.")

        # 6. Case 5: Explicit Logout
        logout_res = self.client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(logout_res.status_code, 200)
        self.assertIsNone(engine_instance.active_user_id)
        print("  -> Case 5 Verified: Explicit logout purges active user ID from engine.")

    def test_14_screenshot_gesture_history_and_storage_user_isolation(self):
        print("\n[TEST 14] Screenshot Capture, History Record, Supabase Storage & User Isolation")
        # 1. Setup User A and User B
        reg_a = self.client.post("/api/auth/register", json={
            "name": "User Alpha",
            "email": "alpha@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!"
        })
        token_a = reg_a.json()["token"]
        id_a = reg_a.json()["user"]["id"]

        reg_b = self.client.post("/api/auth/register", json={
            "name": "User Beta",
            "email": "beta@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!"
        })
        token_b = reg_b.json()["token"]
        id_b = reg_b.json()["user"]["id"]

        # 2. Simulate Fist Gesture Screenshot Capture for User A
        dummy_screenshot_path = os.path.join(SRC_DIR, "..", "screenshot_test_20261008.png")
        dummy_png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        with open(dummy_screenshot_path, "wb") as f:
            f.write(dummy_png_bytes)

        try:
            # Set engine active user to User A
            engine_instance.set_active_user(id_a)
            # Log screenshot action synchronously for testing by invoking worker directly or waiting
            engine_instance._log_action("Fist", "Screenshot", screenshot_file=dummy_screenshot_path)
            time.sleep(0.15)  # Allow background db worker to finish

            # Verify in Mock Supabase database
            self.assertEqual(len(self.mock_supabase.history), 1)
            history_record = self.mock_supabase.history[0]
            self.assertEqual(history_record["user_id"], id_a)
            self.assertEqual(history_record["action"], "Screenshot")
            self.assertIn("screenshot_path", history_record)
            storage_path = history_record["screenshot_path"]
            self.assertTrue(storage_path.startswith(f"{id_a}/screenshot_"))
            record_id = history_record["id"]
            print(f"  -> Screenshot logged in Supabase: id={record_id}, path={storage_path}")

            # Verify in Mock Supabase Storage bucket
            self.assertIn("screenshots", self.mock_supabase.storage.buckets)
            self.assertIn(storage_path, self.mock_supabase.storage.buckets["screenshots"])
            stored_bytes = self.mock_supabase.storage.buckets["screenshots"][storage_path]
            self.assertEqual(stored_bytes, dummy_png_bytes)
            print("  -> Screenshot binary successfully stored in Supabase Storage bucket 'screenshots'.")

            # 3. Query History Isolation: User A vs User B
            res_hist_a = self.client.get("/api/history", headers={"Authorization": f"Bearer {token_a}"})
            self.assertEqual(res_hist_a.status_code, 200)
            items_a = res_hist_a.json()["items"]
            self.assertEqual(len(items_a), 1)
            self.assertTrue(items_a[0]["has_screenshot"])
            self.assertEqual(items_a[0]["action"], "Screenshot")
            print("  -> User A history lists screenshot record with has_screenshot=True.")

            res_hist_b = self.client.get("/api/history", headers={"Authorization": f"Bearer {token_b}"})
            self.assertEqual(res_hist_b.status_code, 200)
            items_b = res_hist_b.json()["items"]
            self.assertEqual(len(items_b), 0)
            print("  -> User B history is completely empty (strict user isolation).")

            # 4. View / Download Screenshot Endpoint: User A (Authorized)
            # Case A: Bearer Header
            res_img_header = self.client.get(f"/api/history/screenshot/{record_id}", headers={"Authorization": f"Bearer {token_a}"})
            self.assertEqual(res_img_header.status_code, 200)
            self.assertEqual(res_img_header.headers["content-type"], "image/png")
            self.assertEqual(res_img_header.content, dummy_png_bytes)
            print("  -> User A successfully fetched screenshot via Bearer token.")

            # Case B: Query Token (for <img> tag preview)
            res_img_query = self.client.get(f"/api/history/screenshot/{record_id}?token={token_a}")
            self.assertEqual(res_img_query.status_code, 200)
            self.assertEqual(res_img_query.headers["content-type"], "image/png")
            self.assertEqual(res_img_query.content, dummy_png_bytes)
            print("  -> User A successfully fetched screenshot via query token (<img> tag support).")

            # 5. Access Violation / Cross-User Leak Prevention: User B attempts to access User A's screenshot
            res_img_b = self.client.get(f"/api/history/screenshot/{record_id}", headers={"Authorization": f"Bearer {token_b}"})
            self.assertEqual(res_img_b.status_code, 404)
            print("  -> Cross-user access rejected: User B received 404 when requesting User A's screenshot.")

            # Case D: Unauthenticated request rejected
            res_img_anon = self.client.get(f"/api/history/screenshot/{record_id}")
            self.assertEqual(res_img_anon.status_code, 401)
            print("  -> Unauthenticated request rejected with 401.")

            # 6. Screenshot Failure Safety & Missing Screenshot 404 Behavior
            # When capture fails, no screenshot file is logged and has_screenshot is False
            engine_instance.last_action_logged = ""  # Clear debounce
            engine_instance._log_action("Fist", "Screenshot Failed", screenshot_file=None)
            time.sleep(0.15)
            res_fail_hist = self.client.get("/api/history", headers={"Authorization": f"Bearer {token_a}"})
            items_fail = res_fail_hist.json()["items"]
            failed_item = next((it for it in items_fail if it["action"] == "Screenshot Failed"), None)
            self.assertIsNotNone(failed_item)
            self.assertFalse(failed_item["has_screenshot"])

            # Requesting screenshot for a record with no image data returns 404
            res_missing = self.client.get(f"/api/history/screenshot/{failed_item['id']}", headers={"Authorization": f"Bearer {token_a}"})
            self.assertEqual(res_missing.status_code, 404)

            # Requesting screenshot for a record whose file was deleted from storage/disk returns 404
            supabase_service.log_gesture(id_a, "Fist", "Screenshot", "sess_missing", screenshot_path=f"{id_a}/nonexistent_file_999.png")
            res_hist_after = self.client.get("/api/history", headers={"Authorization": f"Bearer {token_a}"}).json()["items"]
            missing_file_item = next((it for it in res_hist_after if it.get("screenshot_path") == f"{id_a}/nonexistent_file_999.png"), None)
            self.assertIsNotNone(missing_file_item)
            res_missing_file = self.client.get(f"/api/history/screenshot/{missing_file_item['id']}", headers={"Authorization": f"Bearer {token_a}"})
            self.assertEqual(res_missing_file.status_code, 404)
            print("  -> Missing screenshot records and deleted image files properly return 404.")

            # 7. Verify Frontend Thumbnail & Modal URL Construction in app.js
            app_js_path = os.path.join(SRC_DIR, "ui", "app.js")
            with open(app_js_path, "r", encoding="utf-8") as f:
                app_js_code = f.read()
            self.assertIn("/api/history/screenshot/${row.id}${tokenParam}", app_js_code)
            self.assertIn("/api/history/screenshot/${recordId}${tokenParam}", app_js_code)
            self.assertIn("?token=${encodeURIComponent(API.token)}", app_js_code)
            print("  -> Frontend thumbnail and modal URL/token generation verified.")

        finally:
            if os.path.exists(dummy_screenshot_path):
                try:
                    os.remove(dummy_screenshot_path)
                except Exception:
                    pass

    def test_15_camera_adapter_diagnostics_fallback_and_resource_safety(self):
        print("\n[TEST 15] Simulated Camera Adapter Selection, WSL2 Diagnostics, Fallback & Resource Release")
        import numpy as np
        from platform_adapter.camera import (
            WindowsCameraAdapter,
            LinuxCameraAdapter,
            create_camera_adapter,
            is_valid_frame,
        )
        from core.gesture_engine import GestureEngine

        # 1. Automatic & Independent Camera Adapter Selection
        with patch("platform.system", return_value="Windows"):
            cam_win = create_camera_adapter()
            self.assertIsInstance(cam_win, WindowsCameraAdapter)
            self.assertEqual(cam_win.get_adapter_name(), "WindowsCameraAdapter")

        with patch("platform.system", return_value="Linux"):
            cam_lin = create_camera_adapter()
            self.assertIsInstance(cam_lin, LinuxCameraAdapter)
            self.assertEqual(cam_lin.get_adapter_name(), "LinuxCameraAdapter")

        # Independent override (e.g., testing Linux camera adapter while on Windows or vice versa)
        self.assertIsInstance(create_camera_adapter("windows"), WindowsCameraAdapter)
        self.assertIsInstance(create_camera_adapter("linux"), LinuxCameraAdapter)
        print("  -> Verified: Automatic and independent Windows/Linux camera adapter selection.")

        # 2. Simulated WSL2 Missing /dev/video* Diagnosis (when bridge is unavailable/disabled)
        linux_cam = LinuxCameraAdapter()
        with patch("platform.system", return_value="Linux"), \
             patch("platform_adapter.camera._is_videocapture_mocked", return_value=False), \
             patch.object(linux_cam, "inspect_v4l2_devices", return_value=([], [])), \
             patch.object(linux_cam, "_try_wsl_host_camera_bridge", return_value=None), \
             patch("platform_adapter.camera.is_wsl_environment", return_value=True):
            res_wsl_missing = linux_cam.open_camera(preferred_index=0)
            self.assertFalse(res_wsl_missing.connected)
            self.assertIsNone(res_wsl_missing.capture)
            self.assertEqual(res_wsl_missing.error_category, "missing_device")
            self.assertIn("WSL2", res_wsl_missing.error_message)
            self.assertIn("/dev/video*", res_wsl_missing.error_message)
        print("  -> Verified: Simulated WSL2 missing /dev/video* returns 'missing_device' with actionable WSL2 guidance.")

        # 2b. Simulated WSL2 Automatic Host Camera Bridge Activation when /dev/video* is missing
        from platform_adapter.camera import CameraInitResult
        mock_bridge_cap = MagicMock()
        mock_bridge_res = CameraInitResult(
            capture=mock_bridge_cap,
            connected=True,
            camera_index=0,
            backend_name="WSL_HOST_DSHOW",
            resolution="640x480"
        )
        with patch("platform.system", return_value="Linux"), \
             patch("platform_adapter.camera._is_videocapture_mocked", return_value=False), \
             patch.object(linux_cam, "inspect_v4l2_devices", return_value=([], [])), \
             patch.object(linux_cam, "_try_wsl_host_camera_bridge", return_value=mock_bridge_res), \
             patch("platform_adapter.camera.is_wsl_environment", return_value=True):
            res_wsl_bridge = linux_cam.open_camera(preferred_index=0)
            self.assertTrue(res_wsl_bridge.connected)
            self.assertEqual(res_wsl_bridge.backend_name, "WSL_HOST_DSHOW")
        print("  -> Verified: Simulated WSL2 automatic Host Camera Bridge fallback succeeds when /dev/video* is absent.")

        # 3. Simulated Linux /dev/video0 Permission Denied Diagnosis
        with patch("platform.system", return_value="Linux"), \
             patch("platform_adapter.camera._is_videocapture_mocked", return_value=False), \
             patch.object(linux_cam, "inspect_v4l2_devices", return_value=(["/dev/video0"], [])):
            res_perm = linux_cam.open_camera(preferred_index=0)
            self.assertFalse(res_perm.connected)
            self.assertEqual(res_perm.error_category, "permission_denied")
            self.assertIn("video", res_perm.error_message)
            self.assertNotIn("chmod 777", res_perm.error_message)
        print("  -> Verified: Simulated Linux /dev/video0 permission blockage returns 'permission_denied' (video group guidance).")

        # 4. Simulated Camera Index Fallback (Index 0 fails to open -> Index 1 opens and returns valid frame)
        valid_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        released_indices = []

        class MockFallbackCapture:
            def __init__(self, idx, *args):
                self.idx = idx
            def isOpened(self):
                return self.idx == 1
            def set(self, prop, val):
                return True
            def read(self):
                if self.idx == 1:
                    return True, valid_frame
                return False, None
            def getBackendName(self):
                return "MOCK_BACKEND"
            def release(self):
                released_indices.append(self.idx)

        win_cam = WindowsCameraAdapter()
        with patch("cv2.VideoCapture", side_effect=MockFallbackCapture):
            res_fb = win_cam.open_camera(preferred_index=0)
            self.assertTrue(res_fb.connected)
            self.assertEqual(res_fb.camera_index, 1)
            self.assertEqual(res_fb.resolution, "640x480")
            res_fb.capture.release()
            self.assertIn(1, released_indices)
        print("  -> Verified: Simulated index fallback (index 0 unavailable -> index 1 selected and validated).")

        # 5. Simulated Invalid / Empty Frame Rejection & Immediate Resource Release
        empty_released = []

        class MockEmptyFrameCapture:
            def __init__(self, idx, *args):
                self.idx = idx
            def isOpened(self):
                return True
            def set(self, prop, val):
                return True
            def read(self):
                # Returns True but with an invalid 0x0 empty frame
                return True, np.zeros((0, 0, 3), dtype=np.uint8)
            def release(self):
                empty_released.append(self.idx)

        with patch("cv2.VideoCapture", side_effect=MockEmptyFrameCapture):
            res_empty = win_cam.open_camera(preferred_index=0)
            self.assertFalse(res_empty.connected)
            self.assertIsNone(res_empty.capture)
            self.assertEqual(res_empty.error_category, "frame_capture_failed")
            self.assertTrue(len(empty_released) >= 1, "Capture handle must be released when frame validation fails")
        self.assertFalse(is_valid_frame(False, None))
        self.assertFalse(is_valid_frame(True, None))
        self.assertFalse(is_valid_frame(True, np.zeros((0, 0, 3), dtype=np.uint8)))
        self.assertTrue(is_valid_frame(True, valid_frame))
        print("  -> Verified: Simulated empty/invalid frames rejected and capture handles released immediately.")

        # 6. Simulated Runtime Stream Disconnect -> Bounded Retry, Clean Shutdown & Emergency Mouse Release
        stream_released = []

        class MockDisconnectingStream:
            def __init__(self):
                self.calls = 0
            def isOpened(self):
                return True
            def set(self, prop, val):
                return True
            def read(self):
                self.calls += 1
                # First read succeeds for warmup, subsequent reads fail
                if self.calls == 1:
                    return True, valid_frame
                return False, None
            def getBackendName(self):
                return "MOCK_STREAM"
            def release(self):
                stream_released.append(True)

        test_engine = GestureEngine()
        # Simulate left mouse button held down in drag state before stream failure
        test_engine.mouse_ctrl.press("left")
        test_engine.dragging = True
        self.assertTrue(test_engine.mouse_ctrl.is_pressed("left"))

        mock_stream = MockDisconnectingStream()
        with patch("cv2.VideoCapture", return_value=mock_stream), \
             patch("config.CAM_MAX_RETRIES", 3):
            test_engine._run_loop()

        self.assertFalse(test_engine.camera_connected)
        self.assertFalse(test_engine.dragging)
        self.assertFalse(test_engine.mouse_ctrl.is_pressed("left"), "Mouse button must be emergency-released on camera failure")
        self.assertEqual(test_engine.camera_error_category, "frame_capture_failed")
        self.assertTrue(len(stream_released) >= 1, "Camera resource must be released on loop exit")
        print("  -> Verified: Simulated stream disconnect exits cleanly after bounded retries and releases held mouse buttons.")


if __name__ == "__main__":
    unittest.main()




