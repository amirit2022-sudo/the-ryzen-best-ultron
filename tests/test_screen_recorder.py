import shutil
import tempfile
import time
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import MagicMock, patch

from actions import screen_recorder
from core import sensors
from core.action_loader import _validate
from plugins import screen_recorder as plugin_wrapper


class ScreenRecorderTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp())
        self.recordings_dir = self.test_dir / "Pictures" / "JARVIS_Recordings"

        # Patch _recordings_dir so tests don't touch the real Pictures folder
        self.patcher = patch("actions.screen_recorder._recordings_dir", return_value=self.recordings_dir)
        self.patcher.start()

        # Use a deterministic capture device and codec. CI/headless machines
        # often have OpenCV installed without an MP4 encoder or a display, so
        # these tests should exercise lifecycle behavior rather than host media.
        self.writer = MagicMock()
        self.writer.isOpened.return_value = True
        cv = MagicMock()
        cv.VideoWriter.return_value = self.writer
        capture = MagicMock()
        capture.monitors = [{}, {"left": 0, "top": 0, "width": 4, "height": 4}]
        capture.grab.return_value = SimpleNamespace(rgb=bytes(4 * 4 * 3), width=4, height=4)
        self.backend_patches = [
            patch.object(screen_recorder, "_MSS", True),
            patch.object(screen_recorder, "_CV2", True),
            patch.object(screen_recorder, "cv2", cv),
            patch.object(screen_recorder.mss, "mss", return_value=capture),
        ]
        for backend_patch in self.backend_patches:
            backend_patch.start()

    def tearDown(self):
        for backend_patch in reversed(self.backend_patches):
            backend_patch.stop()
        self.patcher.stop()
        sensors.stop("screen_recorder")
        if self.test_dir.exists():
            shutil.rmtree(self.test_dir)
        # Clean up global state
        with screen_recorder._recorder_lock:
            if screen_recorder._active_recorder:
                screen_recorder._active_recorder.stop()
                screen_recorder._active_recorder = None

    def test_action_and_plugin_validation(self):
        # Validate the action tool schema
        record = _validate(screen_recorder, "screen_recorder.py")
        self.assertTrue(record.valid, record.error)
        self.assertEqual(record.tier, "core")
        self.assertEqual(screen_recorder.TOOL["name"], "screen_recorder")

        # Validate the plugin wrapper schema
        self.assertIn("name", plugin_wrapper.PLUGIN)
        self.assertEqual(plugin_wrapper.PLUGIN["name"], "screen_recorder")

    def test_status_when_idle(self):
        result = screen_recorder.screen_recorder({"action": "status"})
        self.assertIn("idle", result.lower())

    def test_start_and_status_with_sensor_and_log(self):
        player = MagicMock()
        result = screen_recorder.screen_recorder({"action": "start", "fps": 10}, player=player)

        self.assertIn("started", result)
        self.assertIn("path", result)

        # Verify sensor registration
        active_sensors = sensors.active()
        self.assertIn("screen", active_sensors)
        self.assertIn("screen_recorder", active_sensors["screen"])

        # Verify player log output
        player.write_log.assert_called()
        log_args = [call.args[0] for call in player.write_log.call_args_list]
        self.assertTrue(any("SYS: Screen recording started →" in msg for msg in log_args))

        # Verify status now reports active
        status = screen_recorder.screen_recorder({"action": "status"})
        self.assertIn("active", status.lower())
        self.assertTrue(screen_recorder._active_recorder.status()["recording"])

    def test_stop_recording_cleans_sensor_and_logs(self):
        player = MagicMock()
        screen_recorder.screen_recorder({"action": "start", "fps": 5}, player=player)
        time.sleep(0.5)  # Allow thread to initialize

        player.reset_mock()
        result = screen_recorder.screen_recorder({"action": "stop"}, player=player)

        self.assertIn("saved successfully", result)
        self.assertIn("path", result)

        # Verify sensor cleanup
        active_sensors = sensors.active()
        self.assertNotIn("screen_recorder", active_sensors.get("screen", []))

        # Verify player log output
        player.write_log.assert_called()
        log_args = [call.args[0] for call in player.write_log.call_args_list]
        self.assertTrue(any("SYS: Screen recording saved →" in msg for msg in log_args))

        # Should be idle again
        status = screen_recorder.screen_recorder({"action": "status"})
        self.assertIn("idle", status.lower())

    def test_start_failure_handles_error_log_and_sensor_cleanup(self):
        player = MagicMock()
        with patch.object(screen_recorder.ScreenRecorderSession, "start", side_effect=RuntimeError("Device error")):
            result = screen_recorder.screen_recorder({"action": "start"}, player=player)

        self.assertIn("status=failed", result)
        self.assertIn("Device error", result)

        # Verify sensor cleanup
        active_sensors = sensors.active()
        self.assertNotIn("screen_recorder", active_sensors.get("screen", []))

        # Verify player error log
        player.write_log.assert_called()
        log_args = [call.args[0] for call in player.write_log.call_args_list]
        self.assertTrue(any("ERR: Screen recording failed — Device error" in msg for msg in log_args))

    def test_invalid_parameters(self):
        # Unknown action
        result = screen_recorder.screen_recorder({"action": "jump"})
        self.assertIn("failed", result.lower())

        # Invalid FPS (constrained by class)
        screen_recorder.screen_recorder({"action": "start", "fps": 999})
        self.assertEqual(screen_recorder._active_recorder.fps, 30)
        screen_recorder.screen_recorder({"action": "stop"})

        screen_recorder.screen_recorder({"action": "start", "fps": 0})
        self.assertEqual(screen_recorder._active_recorder.fps, 1)
        screen_recorder.screen_recorder({"action": "stop"})

    def test_double_start_prevention(self):
        screen_recorder.screen_recorder({"action": "start"})
        result = screen_recorder.screen_recorder({"action": "start"})
        self.assertIn("already in progress", result)

    def test_stop_when_no_recording_active(self):
        result = screen_recorder.screen_recorder({"action": "stop"})
        self.assertIn("No screen recording is currently active", result)


if __name__ == "__main__":
    unittest.main()
