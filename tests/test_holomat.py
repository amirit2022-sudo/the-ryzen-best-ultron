import unittest

from actions import holomat
from core.action_loader import _validate
from core.holomat import CursorSmoother, HandTracker, PinchState


class HoloMatTests(unittest.TestCase):
    def test_action_is_discovered_as_a_builtin_action(self):
        record = _validate(holomat, "holomat.py")
        self.assertTrue(record.valid, record.error)

    def test_action_routes_open_and_close_requests_to_jarvis_ui(self):
        class Player:
            def __init__(self):
                self.calls = []

            def open_holomat(self):
                self.calls.append("open")

            def close_holomat(self):
                self.calls.append("close")

        player = Player()
        self.assertIn("Holo Mat open requested", holomat.run({"action": "open"}, player))
        self.assertIn("Holo Mat close requested", holomat.run({"action": "close"}, player))
        self.assertEqual(player.calls, ["open", "close"])

    def test_overlay_is_a_fullscreen_window_when_parented_to_jarvis(self):
        from PyQt6.QtWidgets import QApplication, QWidget
        from gui.holomat import HoloMatOverlay

        app = QApplication.instance() or QApplication([])
        parent = QWidget()
        overlay = HoloMatOverlay(parent)
        self.assertTrue(overlay.isWindow())
        overlay.show_fullscreen()
        app.processEvents()
        self.assertTrue(overlay.isFullScreen())
        overlay.close()
        parent.close()
        self.assertIsNotNone(app)

    def test_recent_apps_are_pinch_focus_targets(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QImage
        from PyQt6.QtWidgets import QApplication
        from gui.holomat import HoloMatOverlay

        app = QApplication.instance() or QApplication([])
        overlay = HoloMatOverlay()
        overlay.resize(1200, 900)
        overlay.set_apps(["Calculator", "Notepad", "Calculator"])
        image = QImage(1200, 900, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        overlay.render(image)
        self.assertEqual(len(overlay._app_targets), 2)
        left, top, right, bottom, _ = overlay._app_targets[0]
        self.assertEqual(
            overlay.app_at((left + right) / 2, (top + bottom) / 2),
            "Calculator",
        )
        self.assertIsNone(overlay.app_at(0.1, 0.1))
        overlay.close()
        self.assertIsNotNone(app)

    def test_open_app_notifies_holomat_only_through_player_api(self):
        from actions.open_app import _notify_holomat_app

        class Player:
            def __init__(self):
                self.apps = []

            def holomat_app_opened(self, name):
                self.apps.append(name)

        player = Player()
        _notify_holomat_app(player, "Calculator")
        _notify_holomat_app(None, "Notepad")
        self.assertEqual(player.apps, ["Calculator"])

    def test_recording_a_voice_opened_app_opens_holomat_if_closed(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from gui.window import MainWindow

        window = SimpleNamespace(
            _holomat_apps=[],
            _holomat=None,
            _holomat_sig=Mock(),
        )
        MainWindow._remember_holomat_app(window, "Microsoft Edge")

        self.assertEqual(window._holomat_apps, ["Microsoft Edge"])
        window._holomat_sig.emit.assert_called_once_with("open")

    def test_pinch_holds_and_release_drops(self):
        gesture = PinchState()
        self.assertEqual(gesture.update(0.7), "move")
        self.assertEqual(gesture.update(0.2), "press")
        self.assertEqual(gesture.update(0.4), "move")
        self.assertEqual(gesture.update(0.6), "release")

    def test_lost_hand_releases_and_requires_rearming(self):
        gesture = PinchState()
        gesture.update(0.7)
        self.assertEqual(gesture.update(0.2), "press")
        self.assertEqual(gesture.update(None), "release")
        self.assertEqual(gesture.update(0.2), "move")
        self.assertEqual(gesture.update(0.7), "move")
        self.assertEqual(gesture.update(0.2), "press")

    def test_cursor_smoother_reduces_jitter_and_tracks_fast_movements(self):
        smoother = CursorSmoother()
        self.assertEqual(smoother.update(0.5, 0.5), (0.5, 0.5))
        smoother.reset()
        smoother.update(0.5, 0.5, now=0.0)
        filtered = [
            smoother.update(0.51 if frame % 2 else 0.49, 0.5, now=frame / 30)[0]
            for frame in range(1, 21)
        ]
        self.assertLess(max(filtered) - min(filtered), 0.02)

        smoother.reset()
        smoother.update(0.0, 0.0, now=1.0)
        moved = smoother.update(1.0, 1.0, now=1.03)
        self.assertGreater(moved[0], 0.0)
        for frame in range(2, 12):
            moved = smoother.update(1.0, 1.0, now=1.0 + frame / 30)
        self.assertGreater(moved[0], 0.9)

    def test_hand_tracker_reuses_palm_detection_between_refreshes(self):
        import numpy as np

        tracker = HandTracker.__new__(HandTracker)
        tracker.np = np
        tracker._palm_interval = 4
        tracker._frames_since_palm = 0
        tracker._tracked_palm = None
        tracker._tracking_points = None
        palm_calls = []
        landmark_calls = []

        def detect(_frame):
            palm_calls.append(1)
            return [(np.arange(18, dtype=np.float32), 1.0)]

        def landmarks(_frame, _palm):
            landmark_calls.append(1)
            points = np.zeros((21, 3), dtype=np.float32)
            offset = len(landmark_calls) * 2
            for index in (0, 5, 9, 13, 17):
                points[index, :2] = (offset, 0)
            points[9, 1] = 10
            points[4, :2] = (offset, 2)
            points[8, :2] = (offset + 10, 2)
            return points

        tracker._palms = detect
        tracker._landmarks = landmarks
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        for _ in range(5):
            self.assertIsNotNone(tracker.locate(frame))
        self.assertEqual(len(palm_calls), 2)


if __name__ == "__main__":
    unittest.main()
