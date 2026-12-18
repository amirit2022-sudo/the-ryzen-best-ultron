import base64
import unittest
from pathlib import Path
from unittest.mock import patch

from core.plugin_loader import _validate, discover_plugins
from plugins import clock, google_maps, google_workspace


class AppIntegrationTests(unittest.TestCase):
    def test_new_plugins_match_loader_contract(self):
        for module in (clock, google_maps, google_workspace):
            with self.subTest(plugin=module.PLUGIN["name"]):
                record = _validate(module, module.PLUGIN["name"] + ".py")
                self.assertTrue(record.valid, record.error)

    def test_new_plugins_are_discovered(self):
        plugin_dir = Path(__file__).resolve().parents[1] / "plugins"
        registry = discover_plugins(plugin_dir, set(), logger=lambda _: None)

        self.assertTrue({"clock", "google_maps", "google_workspace"} <= set(registry._plugins))

    def test_gmail_search_requires_a_query_before_accessing_google(self):
        with patch.object(google_workspace, "_api_request") as api_request:
            result = google_workspace.run({"action": "search_email", "query": " "})

        self.assertIn("search query", result)
        api_request.assert_not_called()

    def test_gmail_search_marks_returned_mail_as_untrusted(self):
        listing = {"messages": [{"id": "abc123"}]}
        message = {
            "snippet": "Preview text",
            "payload": {
                "mimeType": "text/plain",
                "headers": [
                    {"name": "From", "value": "sender@example.com"},
                    {"name": "Subject", "value": "Hello"},
                ],
                "body": {},
            },
        }
        with patch.object(
            google_workspace, "_api_request", side_effect=[listing, message]
        ) as api_request:
            result = google_workspace.run(
                {"action": "search_email", "query": "from:sender@example.com"}
            )

        self.assertIn("<<<UNTRUSTED source=gmail>>>", result)
        self.assertIn("Subject: Hello", result)
        self.assertIn("Preview text", result)
        self.assertEqual(api_request.call_count, 2)

    def test_gmail_send_is_parked_for_user_confirmation(self):
        pending = "confirmation pending"
        with (
            patch.object(google_workspace, "_credentials"),
            patch("core.confirm.pending_title", return_value=""),
            patch("core.confirm.request", return_value=pending) as request,
            patch.object(
                google_workspace, "_api_request", return_value={"id": "gmail-id"}
            ) as api_request,
        ):
            result = google_workspace.run({
                "action": "send_email",
                "to": "person@example.com",
                "subject": "Hello",
                "body": "Test message",
            })
            self.assertEqual(result, pending)
            request.assert_called_once()
            self.assertIn("person@example.com", request.call_args.kwargs["detail"])
            api_request.assert_not_called()
            sent_result = request.call_args.kwargs["run"]()
            self.assertIn("accepted", sent_result)
            self.assertEqual(api_request.call_args.args[:2], (
                "POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
            ))
            raw_message = api_request.call_args.kwargs["json"]["raw"]
            decoded = base64.urlsafe_b64decode(
                raw_message + "=" * (-len(raw_message) % 4)
            )
            self.assertIn(b"Test message", decoded)

    def test_invalid_gmail_recipient_is_not_confirmed_or_sent(self):
        for recipient in (
            "person@example.com\r\nBcc: other@example.com",
            "person@example.com, other@example.com",
        ):
            with self.subTest(recipient=recipient):
                with (
                    patch.object(google_workspace, "_credentials") as credentials,
                    patch("core.confirm.request") as request,
                    patch.object(google_workspace, "_api_request") as api_request,
                ):
                    result = google_workspace.run({
                        "action": "send_email",
                        "to": recipient,
                        "subject": "Hello",
                        "body": "Test message",
                    })

                self.assertIn("valid single email address", result)
                credentials.assert_not_called()
                request.assert_not_called()
                api_request.assert_not_called()

    def test_maps_encodes_search_and_does_not_claim_to_verify_page(self):
        with patch.object(google_maps.webbrowser, "open", return_value=True) as open_url:
            result = google_maps.run({"query": "coffee & tea"})

        self.assertIn("status=unverified", result)
        self.assertIn("coffee+%26+tea", open_url.call_args.args[0])

    def test_maps_rejects_unsupported_travel_mode_before_opening_browser(self):
        with patch.object(google_maps.webbrowser, "open") as open_url:
            result = google_maps.run({
                "destination": "Example",
                "travel_mode": "flying",
            })

        self.assertIn("supported travel mode", result)
        open_url.assert_not_called()

    def test_clock_reports_local_time(self):
        result = clock.run({"action": "now"})

        self.assertIn("Local date and time:", result)
        self.assertIn("time zone:", result)


if __name__ == "__main__":
    unittest.main()
