"""Unit tests for the TingTing build Red/Blue color tracker."""
import ast
import math
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock

from reminder_tingting import (
    DEFAULT_TINGTING_BLUE_KEY,
    DEFAULT_TINGTING_COOLDOWN,
    DEFAULT_TINGTING_KEY,
    DEFAULT_TINGTING_RED_KEY,
    DEFAULT_TINGTING_SELECT_WINDOW,
    TINGTING_CHOICE_KEYS,
    TINGTING_CHOICE_VK,
    TINGTING_SKILL_CHOICES,
    TINGTING_SKILL_VK,
    TingtingTracker,
    VK_LBUTTON,
    VK_RBUTTON,
    format_tingting_badge,
)


SOURCE = Path(__file__).resolve().parents[1] / "buff_reminder_v2_dizi_hotkey.py"


class TingtingTrackerTest(unittest.TestCase):
    def test_red_and_blue_selection_flow(self):
        tracker = TingtingTracker(select_window=4.0, cooldown=6.0)
        snap = tracker.snapshot(0.0)
        self.assertIsNone(snap["last_color"])
        self.assertFalse(snap["waiting"])

        # Clicking LMB/RMB before pressing skill key does nothing.
        changed, snap = tracker.step_keys(1.0, skill_edge=False, lmb_edge=True, rmb_edge=False)
        self.assertFalse(changed)
        self.assertIsNone(snap["last_color"])

        # Press martial skill key -> enter waiting window.
        changed, snap = tracker.step_keys(2.0, skill_edge=True, lmb_edge=False, rmb_edge=False)
        self.assertTrue(changed)
        self.assertTrue(snap["waiting"])
        self.assertAlmostEqual(snap["wait_remaining"], 4.0)

        # Left click -> records red and starts cooldown from cast_at (2.0 + 6.0 = 8.0).
        changed, snap = tracker.step_keys(2.5, skill_edge=False, lmb_edge=True, rmb_edge=False)
        self.assertTrue(changed)
        self.assertFalse(snap["waiting"])
        self.assertEqual(snap["last_color"], "red")
        self.assertEqual(snap["count"], 1)
        self.assertAlmostEqual(snap["cooldown_remaining"], 5.5)

        # Pressing skill key again during cooldown guard is ignored.
        changed, snap = tracker.step_keys(5.0, skill_edge=True, lmb_edge=False, rmb_edge=False)
        self.assertFalse(changed)
        self.assertFalse(snap["waiting"])
        # Normal attack RMB during cooldown does not overwrite last_color.
        changed, snap = tracker.step_keys(5.2, skill_edge=False, lmb_edge=False, rmb_edge=True)
        self.assertFalse(changed)
        self.assertEqual(snap["last_color"], "red")

        # After cooldown expires (t >= 8.0), skill key enters waiting again -> RMB records blue.
        changed, snap = tracker.step_keys(8.1, skill_edge=True, lmb_edge=False, rmb_edge=False)
        self.assertTrue(changed)
        self.assertTrue(snap["waiting"])
        self.assertEqual(snap["last_color"], "red")

        changed, snap = tracker.step_keys(8.4, skill_edge=False, lmb_edge=False, rmb_edge=True)
        self.assertTrue(changed)
        self.assertFalse(snap["waiting"])
        self.assertEqual(snap["last_color"], "blue")
        self.assertEqual(snap["count"], 2)

    def test_same_poll_click_and_held_button_do_not_misfire(self):
        tracker = TingtingTracker(select_window=4.0, cooldown=6.0)
        # Same-tick skill + LMB only enters waiting, does not consume that LMB.
        changed, snap = tracker.step_keys(10.0, skill_edge=True, lmb_edge=True, rmb_edge=False)
        self.assertTrue(changed)
        self.assertTrue(snap["waiting"])
        self.assertIsNone(snap["last_color"])

        # Simultaneous LMB + RMB in one tick is ambiguous and ignored.
        changed, snap = tracker.step_keys(10.2, skill_edge=False, lmb_edge=True, rmb_edge=True)
        self.assertFalse(changed)
        self.assertTrue(snap["waiting"])
        self.assertIsNone(snap["last_color"])

        # Mashing skill key again while waiting does not cancel or reset wait_until.
        changed, snap = tracker.step_keys(11.0, skill_edge=True, lmb_edge=False, rmb_edge=False)
        self.assertFalse(changed)
        self.assertTrue(snap["waiting"])
        self.assertAlmostEqual(snap["wait_remaining"], 3.0)

        # Clean RMB rising edge records blue.
        changed, snap = tracker.step_keys(11.5, skill_edge=False, lmb_edge=False, rmb_edge=True)
        self.assertTrue(changed)
        self.assertEqual(snap["last_color"], "blue")

    def test_timeout_preserves_previous_color_and_does_not_lock_cooldown(self):
        tracker = TingtingTracker(select_window=3.0, cooldown=6.0)
        tracker.on_skill_press(1.0)
        tracker.on_mouse_choice("red", 1.2)

        # Cast at t=10.0, never pick a color -> times out at t=13.0.
        self.assertTrue(tracker.on_skill_press(10.0))
        changed, snap = tracker.step_keys(13.1, skill_edge=False, lmb_edge=False, rmb_edge=False)
        self.assertTrue(changed)
        self.assertFalse(snap["waiting"])
        self.assertEqual(snap["last_color"], "red")
        self.assertEqual(snap["cooldown_remaining"], 0.0)

        # Can immediately re-trigger without cooldown lockout.
        self.assertTrue(tracker.on_skill_press(13.2))

    def test_zero_cooldown_disables_lockout_and_reset_clears_state(self):
        tracker = TingtingTracker(select_window=4.0, cooldown=0.0)
        tracker.on_skill_press(1.0)
        tracker.on_mouse_choice("red", 1.1)
        self.assertTrue(tracker.on_skill_press(1.2))
        tracker.on_mouse_choice("blue", 1.3)
        self.assertEqual(tracker.snapshot(1.4)["last_color"], "blue")

        snap = tracker.reset()
        self.assertIsNone(snap["last_color"])
        self.assertFalse(snap["waiting"])
        self.assertEqual(snap["count"], 0)
        self.assertEqual(snap["cooldown_remaining"], 0.0)

    def test_badge_preserves_last_color_while_waiting(self):
        red_waiting = {
            "last_color": "red",
            "waiting": True,
            "wait_remaining": 3.4,
            "cooldown_remaining": 0.0,
        }
        badge = format_tingting_badge(red_waiting, skill_key="Q")
        self.assertEqual(badge["title"], "上次：红")
        self.assertEqual(badge["bg"], "#b91c1c")
        self.assertEqual(badge["border"], "#facc15")
        self.assertIn("选色中", badge["subtitle"])
        self.assertIn("3.4s", badge["subtitle"])

        blue_idle = {
            "last_color": "blue",
            "waiting": False,
            "wait_remaining": None,
            "cooldown_remaining": 4.2,
        }
        badge_blue = format_tingting_badge(blue_idle, skill_key="E")
        self.assertEqual(badge_blue["title"], "上次：蓝")
        self.assertEqual(badge_blue["bg"], "#1d4ed8")
        self.assertIn("4.2s", badge_blue["subtitle"])

        preview_badge = format_tingting_badge(None, skill_key="Q", preview=True)
        self.assertEqual(preview_badge["title"], "上次：红")
        self.assertIn("预览", preview_badge["subtitle"])


class TingtingIntegrationTest(unittest.TestCase):
    def _build_app(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ReminderApp")
        env = dict(
            tk=types.SimpleNamespace(Tk=object, TclError=RuntimeError),
            Path=Path, ROOT=Path("/nonexistent-test-assets"), Image=Mock(), math=math,
            sys=types.SimpleNamespace(platform="test"),
            clamp=lambda v, lo, hi: max(lo, min(hi, v)),
            save_config=Mock(), winsound=Mock(), threading=Mock(),
            messagebox=Mock(), filedialog=Mock(),
            DEFAULT_TINGTING_BLUE_KEY=DEFAULT_TINGTING_BLUE_KEY,
            DEFAULT_TINGTING_COOLDOWN=DEFAULT_TINGTING_COOLDOWN,
            DEFAULT_TINGTING_KEY=DEFAULT_TINGTING_KEY,
            DEFAULT_TINGTING_RED_KEY=DEFAULT_TINGTING_RED_KEY,
            DEFAULT_TINGTING_SELECT_WINDOW=DEFAULT_TINGTING_SELECT_WINDOW,
            TINGTING_CHOICE_KEYS=TINGTING_CHOICE_KEYS,
            TINGTING_CHOICE_VK=TINGTING_CHOICE_VK,
            TINGTING_SKILL_CHOICES=TINGTING_SKILL_CHOICES,
            TINGTING_SKILL_VK=TINGTING_SKILL_VK,
            TingtingTracker=TingtingTracker,
            TingtingIconMatcher=Mock(),
            TINGTING_CHOICE_ICON_PATH=Path("/nonexistent-test-assets/choice.png"),
            TINGTING_BLOCK_ICON_PATH=Path("/nonexistent-test-assets/block.png"),
            save_diamond_template=Mock(),
            VK_LBUTTON=VK_LBUTTON,
            VK_RBUTTON=VK_RBUTTON,
            format_tingting_badge=format_tingting_badge,
        )
        exec(compile(ast.Module(body=[cls], type_ignores=[]), str(SOURCE), "exec"), env)
        app = env["ReminderApp"].__new__(env["ReminderApp"])
        app.root = Mock()
        app.cfg = {
            "tingting_enabled": True,
            "tingting_skill_key": "Q",
            "tingting_red_key": "左键",
            "tingting_blue_key": "R",
            "tingting_select_window": 4.0,
            "tingting_cooldown": 6.0,
            "tingting_overlay_position": None,
            "tingting_q_roi": [],
        }
        app.tingting_tracker = TingtingTracker()
        app.tingting_matcher = Mock(ready=False, has_block=False)
        import threading
        app._tingting_q_lock = threading.Lock()
        app._tingting_q_latest = None
        app.tingting_overlay = Mock()
        app.tingting_overlay_preview = False
        app.tingting_overlay_drag = None
        app._tingting_overlay_parts = None
        return app, env

    def test_tingting_overlay_drag_persists_position(self):
        app, env = self._build_app()
        win = app.tingting_overlay
        win.winfo_x.return_value, win.winfo_y.return_value = 120, 240
        app._position_overlay = Mock()

        app._start_tingting_drag(types.SimpleNamespace(x_root=130, y_root=260), win)
        app._move_tingting_drag(types.SimpleNamespace(x_root=330, y_root=460), win)
        app._position_overlay.assert_called_with(win, 320, 440)

        win.winfo_x.return_value, win.winfo_y.return_value = 320, 440
        app._end_tingting_drag(types.SimpleNamespace(x_root=330, y_root=460), win)
        self.assertEqual(app.cfg["tingting_overlay_position"], [320, 440])
        env["save_config"].assert_called_once_with(app.cfg)
        self.assertIsNone(app.tingting_overlay_drag)

    def test_pause_clears_tingting_color_and_hides_overlay(self):
        app, _ = self._build_app()
        app.worker = Mock()
        app.worker.is_alive.return_value = True
        app.pause_event = types.SimpleNamespace(
            _set=False,
            is_set=lambda: app.pause_event._set,
            set=lambda: setattr(app.pause_event, "_set", True),
            clear=lambda: setattr(app.pause_event, "_set", False),
        )
        app._state_lock = Mock()
        app._state_lock.__enter__ = Mock(return_value=None)
        app._state_lock.__exit__ = Mock(return_value=False)
        app.catalog = Mock()
        app.dizi_detector = Mock()
        app.tracker = Mock()
        app.refresh_detector = Mock()
        app.overlay = None
        app.vars = {k: Mock() for k in ("monitor", "dizi", "dizi_repeat", "identity", "refresh")}
        app.tingting_status_var = Mock()

        app.tingting_tracker.on_skill_press(1.0)
        app.tingting_tracker.on_mouse_choice("red", 1.2)
        self.assertEqual(app.tingting_tracker.snapshot(1.3)["last_color"], "red")

        # Pause clears recorded color and hides overlay.
        app.toggle_pause()
        self.assertIsNone(app.tingting_tracker.snapshot(2.0)["last_color"])
        self.assertIsNone(app.tingting_overlay)

        # Resume re-opens TingTing overlay with clean unrecorded state.
        app._apply_tingting_state = Mock()
        app.toggle_pause()
        app._apply_tingting_state.assert_called_once()
        resumed_state = app._apply_tingting_state.call_args.args[0]
        self.assertIsNone(resumed_state["last_color"])

    def test_tingting_uses_no_audio_on_state_update(self):
        app, env = self._build_app()
        app.tingting_status_var = Mock()
        app._ensure_tingting_overlay = Mock()
        app._apply_tingting_state({"last_color": "red", "waiting": False, "cooldown_remaining": 5.0})
        env["winsound"].PlaySound.assert_not_called()
        env["winsound"].Beep.assert_not_called()

    def test_verify_choice_spear_instant_and_cache_fallback(self):
        app, _ = self._build_app()
        # Unconfigured -> always allow (pure key mode).
        allowed, res = app._verify_tingting_choice_spear(10.0)
        self.assertTrue(allowed)
        self.assertIsNone(res)

        # Configure ROI + matcher.
        app.cfg["tingting_q_roi"] = [100, 100, 180, 180]
        app.tingting_matcher = Mock(ready=True, has_block=True)
        app.capture = Mock()
        app.capture.grab_rgb.return_value = "fake_rgb"

        # Choice spear on instant grab -> allow.
        app.tingting_matcher.classify.return_value = {"weapon": "choice", "choice_score": 0.91, "block_score": 0.12}
        allowed, res = app._verify_tingting_choice_spear(10.0)
        self.assertTrue(allowed)
        self.assertEqual(res["weapon"], "choice")

        # Block spear on instant grab -> reject (even if recent cache was choice!).
        app.tingting_matcher.classify.return_value = {"weapon": "block", "choice_score": 0.15, "block_score": 0.88}
        allowed, res = app._verify_tingting_choice_spear(10.05)
        self.assertFalse(allowed)
        self.assertEqual(res["weapon"], "block")

        # Put a fresh choice result in cache, then simulate an instant unknown (cast flash) -> fallback preserves cache!
        app._tingting_q_latest = (20.0, {"weapon": "choice", "choice_score": 0.90, "block_score": 0.10})
        app.tingting_matcher.classify.return_value = {"weapon": "unknown", "choice_score": 0.30, "block_score": 0.05}
        allowed, _ = app._verify_tingting_choice_spear(20.10)
        self.assertTrue(allowed)

        # Occluded instant grab within 250ms also falls back to fresh choice cache.
        app.capture.grab_rgb.side_effect = RuntimeError("occluded")
        allowed, _ = app._verify_tingting_choice_spear(20.20)
        self.assertTrue(allowed)

        # Stale cache (> 250ms) -> reject.
        allowed, _ = app._verify_tingting_choice_spear(20.35)
        self.assertFalse(allowed)


class TingtingVisionTest(unittest.TestCase):
    @staticmethod
    def _synthetic_diamond(kind: str, bg=(30, 35, 45), bright_scale=1.0, keycap="Q", pad=12, side=68):
        import cv2
        import numpy as np
        h = side + pad * 2
        w = side + pad * 2
        img = np.zeros((h, w, 3), dtype=np.uint8)
        img[:, :] = bg
        cx, cy = w // 2, h // 2
        r = side // 2
        pts = np.array([[cx, cy - r], [cx + r, cy], [cx, cy + r], [cx - r, cy]], np.int32)
        parchment = tuple(int(min(255, c * bright_scale)) for c in (225, 212, 186))
        ink = tuple(int(min(255, c * bright_scale)) for c in (18, 16, 14))
        cv2.fillConvexPoly(img, pts, parchment)
        if kind == "choice":
            # Crossed spears + horizontal swirl
            cv2.line(img, (cx - r // 2, cy + r // 4), (cx + r // 2, cy - r // 3), ink, 3)
            cv2.line(img, (cx - r // 4, cy - r // 2), (cx + r // 4, cy + r // 3), ink, 3)
            cv2.ellipse(img, (cx, cy), (r // 2, r // 4), 0, 0, 360, ink, 2)
        else:
            # Upright shield / block glyph
            cv2.rectangle(img, (cx - r // 3, cy - r // 2), (cx + r // 3, cy + r // 4), ink, 3)
            cv2.line(img, (cx, cy - r // 2), (cx, cy + r // 3), ink, 3)
        if keycap:
            cv2.rectangle(img, (cx - 8, cy + r - 10), (cx + 8, cy + r + 6), (20, 20, 20), -1)
            cv2.putText(img, keycap, (cx - 5, cy + r + 3), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (235, 235, 235), 1)
        return img

    def test_extract_and_classify_choice_vs_block_across_bg_and_darkening(self):
        try:
            import cv2  # noqa: F401
        except ImportError:
            self.skipTest("Install requirements.txt for vision tests")
        import tempfile
        from PIL import Image
        from reminder_tingting_vision import (
            TingtingIconMatcher,
            extract_diamond_template,
            save_diamond_template,
        )

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            choice_raw = self._synthetic_diamond("choice", bg=(25, 30, 40), keycap="Q")
            block_raw = self._synthetic_diamond("block", bg=(25, 30, 40), keycap="Q")

            # Verify extracted template has transparent exterior + bottom keycap cutout.
            extracted = extract_diamond_template(choice_raw)
            self.assertEqual(extracted.mode, "RGBA")
            self.assertEqual(extracted.getpixel((0, 0))[3], 0)
            self.assertEqual(extracted.getpixel((32, 60))[3], 0)
            self.assertEqual(extracted.getpixel((32, 32))[3], 255)

            # Save choice as raw opaque PNG to test auto-extraction in load_diamond_template.
            choice_raw_path = root / "choice_raw.png"
            Image.fromarray(choice_raw, mode="RGB").save(choice_raw_path)

            # Single-template mode: bright/different bg + different keycap + 45% darkened cooldown still match choice.
            single = TingtingIconMatcher(choice_raw_path)
            self.assertTrue(single.ready)
            self.assertFalse(single.has_block)

            probe_bright_bg = self._synthetic_diamond("choice", bg=(210, 225, 240), keycap="E", pad=16)
            probe_dimmed = self._synthetic_diamond("choice", bg=(10, 15, 20), bright_scale=0.45, keycap="Q")
            probe_block = self._synthetic_diamond("block", bg=(210, 225, 240), keycap="Q")

            res_bright = single.classify(probe_bright_bg)
            res_dim = single.classify(probe_dimmed)
            res_block = single.classify(probe_block)
            self.assertEqual(res_bright["weapon"], "choice")
            self.assertGreater(res_bright["choice_score"], 0.80)
            self.assertEqual(res_dim["weapon"], "choice")
            self.assertGreater(res_dim["choice_score"], 0.80)
            self.assertEqual(res_block["weapon"], "block")
            self.assertLess(res_block["choice_score"], 0.50)

            # Dual-template mode: Choice vs Block head-to-head comparison.
            choice_clean = root / "choice.png"
            block_clean = root / "block.png"
            save_diamond_template(choice_raw, choice_clean)
            save_diamond_template(block_raw, block_clean)

            dual = TingtingIconMatcher(choice_clean, block_clean)
            self.assertTrue(dual.has_block)
            r1 = dual.classify(probe_dimmed)
            r2 = dual.classify(probe_block)
            self.assertEqual(r1["weapon"], "choice")
            self.assertGreater(r1["choice_score"], r1["block_score"] + 0.30)
            self.assertEqual(r2["weapon"], "block")
            self.assertGreater(r2["block_score"], r2["choice_score"] + 0.30)


@unittest.skipUnless(sys.platform == "win32", "Native Tk smoke test runs on Windows")
class TingtingTkSmokeTest(unittest.TestCase):
    def test_standalone_start_preview_and_config_validation(self):
        try:
            import cv2  # noqa: F401
        except ImportError:
            self.skipTest("Install requirements.txt for full Tk smoke test")
        import json
        import tempfile
        import tkinter as tk
        from unittest.mock import patch
        import buff_reminder_v2_dizi_hotkey as module

        # Validate imported config handles TingTing fields cleanly.
        validated = module.validate_imported_config({
            "tingting_enabled": True,
            "tingting_skill_key": "E",
            "tingting_select_window": 3.5,
            "tingting_cooldown": 8.0,
            "tingting_overlay_position": [120, 240],
        })
        self.assertTrue(validated["tingting_enabled"])
        self.assertEqual(validated["tingting_skill_key"], "E")
        self.assertAlmostEqual(validated["tingting_select_window"], 3.5)
        self.assertAlmostEqual(validated["tingting_cooldown"], 8.0)
        self.assertEqual(validated["tingting_overlay_position"], [120, 240])
        with self.assertRaises(ValueError):
            module.validate_imported_config({"tingting_cooldown": 99.0})

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            root = tk.Tk()
            root.withdraw()
            app = None
            with patch.object(module, "CONFIG_DIR", path), patch.object(module, "CONFIG_PATH", path / "config.json"):
                try:
                    app = module.ReminderApp(root)
                    # Disable all Buff/Qishu skills and leave regions empty; enable TingTing only.
                    for skill in app.catalog.skills:
                        app.catalog.set_enabled(skill, False)
                    app.tingting_enabled_var.set(True)
                    app.tingting_key_var.set("E")
                    app.tingting_window_var.set(4.0)
                    app.tingting_cd_var.set(6.0)
                    app.apply_tingting_quick()

                    # Preview toggle creates and destroys independent TingTing overlay.
                    app.toggle_tingting_preview()
                    self.assertIsNotNone(app.tingting_overlay)
                    self.assertTrue(app.tingting_overlay_preview)
                    app.toggle_tingting_preview()
                    self.assertIsNone(app.tingting_overlay)

                    # Standalone start works with zero regions configured.
                    app.start_monitor()
                    self.assertIsNotNone(app.worker)
                    self.assertTrue(app.worker.is_alive())
                    self.assertIsNotNone(app.tingting_overlay)
                    self.assertFalse(app.tingting_overlay_preview)

                    # Applying Red -> Blue updates single-line overlay widgets cleanly.
                    self.assertEqual(len(app._tingting_overlay_parts), 3)
                    self.assertEqual(app._tingting_overlay_parts[2].cget("text"), "上次：无")
                    app._apply_tingting_state({"last_color": "red", "waiting": False, "cooldown_remaining": 5.0})
                    root.update_idletasks()
                    self.assertEqual(app._tingting_overlay_parts[2].cget("text"), "上次：红")
                    app._apply_tingting_state({"last_color": "red", "waiting": True, "wait_remaining": 3.2, "cooldown_remaining": 0.0})
                    root.update_idletasks()
                    self.assertEqual(app._tingting_overlay_parts[2].cget("text"), "上次：红")
                    app._apply_tingting_state({"last_color": "blue", "waiting": False, "cooldown_remaining": 5.5})
                    root.update_idletasks()
                    self.assertEqual(app._tingting_overlay_parts[2].cget("text"), "上次：蓝")

                    # Persisted config includes TingTing fields.
                    persisted = json.loads((path / "config.json").read_text(encoding="utf-8"))
                    self.assertTrue(persisted["tingting_enabled"])
                    self.assertEqual(persisted["tingting_skill_key"], "E")
                    self.assertAlmostEqual(persisted["tingting_cooldown"], 6.0)

                    app.stop_monitor()
                    self.assertIsNone(app.tingting_overlay)
                finally:
                    if app is not None:
                        app.on_close()
                    else:
                        root.destroy()


if __name__ == "__main__":
    unittest.main()
