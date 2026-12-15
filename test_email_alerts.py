import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import email_alerts


class FakeIMAP:
    def __init__(self, header, part_header, body):
        self.header = header
        self.part_header = part_header
        self.body = body
        self.sections = []
        self.readonly_selected = False
        self.logged_out = False

    def login(self, username, password):
        return "OK", [b"LOGIN completed"]

    def select(self, mailbox, readonly=False):
        self.readonly_selected = (mailbox == "INBOX" and readonly is True)
        return ("OK" if self.readonly_selected else "NO"), [b"1"]

    def response(self, name):
        if name == "UIDVALIDITY":
            return "UIDVALIDITY", [b"12345"]
        return name, [b""]

    def uid(self, command, uid, section, *extra):
        self.sections.append(section)
        if command == "search":
            return "OK", [b"101"]
        if "HEADER.FIELDS" in section:
            return "OK", [(b"1 FETCH (BODY[HEADER.FIELDS] {100}", self.header), b")"]
        if "1.MIME" in section:
            return "OK", [(b"1 FETCH (BODY[1.MIME] {100}", self.part_header), b")"]
        if "BODY.PEEK[1]<" in section:
            return "OK", [(b"1 FETCH (BODY[1]<0> {100}", self.body), b")"]
        if "BODY.PEEK[TEXT]<" in section:
            return "OK", [(b"1 FETCH (BODY[TEXT]<0> {100}", self.body), b")"]
        raise AssertionError(f"Unexpected IMAP section: {section}")

    def logout(self):
        self.logged_out = True
        return "BYE", [b"LOGOUT completed"]


class EmailAlertTests(unittest.TestCase):
    def make_multipart_mail(self, part_header=None, body=None):
        header = (
            b"From: Skyscanner Alerts <alerts@skyscanner.com>\r\n"
            b"Subject: Price alert: Frankfurt to Buenos Aires\r\n"
            b"Date: Tue, 15 Dec 2026 10:00:00 +0000\r\n"
            b"Message-ID: <test-1@example.com>\r\n"
            b"Content-Type: multipart/alternative; boundary=demo\r\n\r\n"
        )
        part_header = part_header or (
            b"Content-Type: text/plain; charset=UTF-8\r\n"
            b"Content-Transfer-Encoding: quoted-printable\r\n\r\n"
        )
        body = body or (
            b"Price dropped for your flight to Buenos Aires: =E2=82=AC790\r\n"
        )
        return FakeIMAP(header, part_header, body)

    def test_reads_only_first_text_part_and_never_fetches_full_message(self):
        client = self.make_multipart_mail()
        parsed = email_alerts.read_message_text(client, b"101")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["sender"], "alerts@skyscanner.com")
        self.assertIn("Buenos Aires", parsed["body"])
        self.assertIn("€790", parsed["body"])
        self.assertTrue(any("HEADER.FIELDS" in section for section in client.sections))
        self.assertTrue(any("1.MIME" in section for section in client.sections))
        self.assertTrue(any("BODY.PEEK[1]<" in section for section in client.sections))
        self.assertFalse(any("BODY[]" in section or "RFC822" in section for section in client.sections))

    def test_does_not_download_attachment(self):
        client = self.make_multipart_mail(
            part_header=(
                b"Content-Type: application/pdf; name=itinerary.pdf\r\n"
                b"Content-Disposition: attachment; filename=itinerary.pdf\r\n\r\n"
            )
        )
        parsed = email_alerts.read_message_text(client, b"101")
        self.assertIsNone(parsed)
        self.assertFalse(any("BODY.PEEK[1]<" in section for section in client.sections))

    def test_read_only_poll_and_exact_sender_allowlist(self):
        client = self.make_multipart_mail()
        with tempfile.TemporaryDirectory() as temp_dir:
            state = Path(temp_dir) / "seen.json"
            config = {
                "imap_alerts_enabled": True,
                "imap_allowed_senders": ["alerts@skyscanner.com"],
                "imap_lookback_days": 14,
                "imap_max_messages_per_poll": 30,
            }
            with mock.patch("email_alerts.load_credentials", return_value=("alerts@example.com", "secret")):
                with mock.patch("email_alerts.imaplib.IMAP4_SSL", return_value=client):
                    matches, identifiers, status = email_alerts.poll_email_alerts(config, state)

            self.assertTrue(client.readonly_selected)
            self.assertTrue(client.logged_out)
            self.assertEqual(len(matches), 1)
            self.assertEqual(len(identifiers), 1)
            self.assertEqual(status["status"], "ok")
            # A matching message remains unmarked until Telegram accepts it.
            self.assertFalse(state.exists())

    def test_unapproved_sender_is_rejected_before_body_fetch(self):
        client = self.make_multipart_mail()
        client.header = client.header.replace(
            b"alerts@skyscanner.com", b"spoof@unapproved.example"
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            state = Path(temp_dir) / "seen.json"
            config = {
                "imap_alerts_enabled": True,
                "imap_allowed_senders": ["alerts@skyscanner.com"],
                "imap_lookback_days": 14,
                "imap_max_messages_per_poll": 30,
            }
            with mock.patch("email_alerts.load_credentials", return_value=("alerts@example.com", "secret")):
                with mock.patch("email_alerts.imaplib.IMAP4_SSL", return_value=client):
                    matches, identifiers, status = email_alerts.poll_email_alerts(config, state)

            self.assertEqual(matches, [])
            self.assertEqual(identifiers, [])
            self.assertFalse(any("1.MIME" in section for section in client.sections))
            self.assertFalse(any("BODY.PEEK[1]<" in section for section in client.sections))
            self.assertTrue(state.exists())
            self.assertEqual(status["skipped"], 1)

    def test_no_sender_allowlist_means_no_connection(self):
        with mock.patch("email_alerts.imaplib.IMAP4_SSL") as connect:
            matches, identifiers, status = email_alerts.poll_email_alerts(
                {"imap_alerts_enabled": True, "imap_allowed_senders": []},
                Path("unused.json"),
            )
        self.assertEqual(matches, [])
        self.assertEqual(identifiers, [])
        self.assertEqual(status["status"], "disabled")
        connect.assert_not_called()

    def test_telegram_message_strips_urls_and_escapes_markup(self):
        message = email_alerts.format_email_alert([{
            "sender": "alerts@example.com",
            "subject": "<script>price</script> & flight",
            "date": "Today",
            "preview": "Price €800 https://evil.example/track?x=1",
        }])
        self.assertIn("&lt;script&gt;", message)
        self.assertIn("&amp; flight", message)
        self.assertIn("[enlace omitido]", message)
        self.assertNotIn("https://evil.example", message)

    def test_processed_ids_persist_without_email_content(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            state = Path(temp_dir) / "seen.json"
            email_alerts.mark_email_items_seen(state, ["one", "two"])
            saved = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(saved, {"seen_ids": ["one", "two"]})
            self.assertNotIn("subject", state.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
