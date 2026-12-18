import unittest

from actions import holodesk
from core.action_loader import _validate


class HoloDeskTests(unittest.TestCase):
    def test_action_is_discovered_and_routes_open_close(self):
        record = _validate(holodesk, "holodesk.py")
        self.assertTrue(record.valid, record.error)

        class Player:
            def __init__(self):
                self.calls = []

            def open_holodesk(self):
                self.calls.append("open")

            def close_holodesk(self):
                self.calls.append("close")

        player = Player()
        self.assertIn("Holo Desk open requested", holodesk.run({"action": "open"}, player))
        self.assertIn("Holo Desk close requested", holodesk.run({"action": "close"}, player))
        self.assertEqual(player.calls, ["open", "close"])

    def test_workspace_is_fullscreen_cursorless_and_gesture_draggable(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QImage
        from PyQt6.QtWidgets import QApplication
        from gui.holodesk import HoloDeskOverlay

        app = QApplication.instance() or QApplication([])
        overlay = HoloDeskOverlay()
        overlay.resize(1366, 768)
        overlay.show_fullscreen()
        app.processEvents()
        self.assertTrue(overlay.isFullScreen())
        self.assertEqual(overlay.cursor().shape(), Qt.CursorShape.BlankCursor)

        image = QImage(1366, 768, QImage.Format.Format_ARGB32)
        overlay.render(image)
        rect = overlay._panel_rects["CLOCK"]
        start = overlay._positions["CLOCK"]
        overlay._apply_frame(
            None,
            (rect.center().x() / overlay.width(), (rect.top() + 15) / overlay.height()),
            "press",
        )
        overlay._apply_frame(
            None,
            ((rect.center().x() + 90) / overlay.width(),
             (rect.top() + 55) / overlay.height()),
            "move",
        )
        overlay._apply_frame(None, None, "release")
        self.assertNotEqual(overlay._positions["CLOCK"], start)
        self.assertEqual(len(overlay._dock_rects), 7)
        overlay.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
