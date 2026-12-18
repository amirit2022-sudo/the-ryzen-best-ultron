import unittest

from core.screenview import Element, View, ROLE_EDIT, screen_watch_preflight


class ScreenWatchPrivacyTests(unittest.TestCase):
    @staticmethod
    def accessible_view(*elements):
        return View(source="uia", degraded=False, elements=list(elements))

    def test_locked_or_unknown_desktop_is_never_sent(self):
        view = self.accessible_view()

        self.assertFalse(screen_watch_preflight(view, True)[0])
        self.assertFalse(screen_watch_preflight(view, None)[0])

    def test_password_field_prevents_capture_upload(self):
        password = Element(
            eid=1, role=ROLE_EDIT, name="Password", value="",
            left=0, top=0, width=100, height=20, protected=True,
        )

        allowed, reason = screen_watch_preflight(
            self.accessible_view(password), False
        )

        self.assertFalse(allowed)
        self.assertIn("protected field", reason)

    def test_degraded_accessibility_view_fails_closed(self):
        view = View(source="ocr", degraded=True)

        allowed, reason = screen_watch_preflight(view, False)

        self.assertFalse(allowed)
        self.assertIn("reliable accessibility", reason)

    def test_clear_accessible_desktop_can_be_monitored(self):
        self.assertEqual(
            screen_watch_preflight(self.accessible_view(), False),
            (True, ""),
        )


if __name__ == "__main__":
    unittest.main()
