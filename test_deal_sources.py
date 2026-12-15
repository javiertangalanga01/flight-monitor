import tempfile
import unittest
from pathlib import Path

from deal_sources import (
    format_deal_alert,
    is_relevant_flight_deal,
    mark_items_seen,
    parse_feed,
    _load_seen,
    _safe_feed_url,
)


class DealSourceTests(unittest.TestCase):
    def test_atom_prefers_alternate_link(self):
        xml = b"""<?xml version='1.0'?>
        <feed xmlns='http://www.w3.org/2005/Atom'>
          <entry>
            <title>Flights from Germany to Buenos Aires</title>
            <link rel='self' href='https://example.test/api/item/1'/>
            <link rel='alternate' href='https://example.test/deal/1'/>
            <summary>Cheap airfare to Argentina</summary>
            <updated>2026-12-14T10:00:00Z</updated>
          </entry>
        </feed>"""
        items = parse_feed(xml, "Example")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://example.test/deal/1")
        self.assertTrue(is_relevant_flight_deal(items[0]))

    def test_rss_article_link_and_plain_text(self):
        xml = b"""<rss version='2.0'><channel><item>
          <title>Vuelos baratos a Rosario</title>
          <link>https://example.test/rosario</link>
          <description><![CDATA[<p>Flights to <b>Argentina</b></p>]]></description>
          <pubDate>Tue, 15 Dec 2026 10:00:00 GMT</pubDate>
        </item></channel></rss>"""
        items = parse_feed(xml, "Example")
        self.assertEqual(items[0]["url"], "https://example.test/rosario")
        self.assertIn("Flights to Argentina", items[0]["summary"])
        self.assertTrue(is_relevant_flight_deal(items[0]))

    def test_rejects_non_https_article_links(self):
        xml = b"""<rss version='2.0'><channel><item>
          <title>Flights to Buenos Aires</title>
          <link>http://example.test/deal</link>
        </item></channel></rss>"""
        self.assertEqual(parse_feed(xml, "Example"), [])

    def test_rejects_dtd_and_entities(self):
        xml = b"""<!DOCTYPE rss [<!ENTITY xxe SYSTEM 'file:///etc/passwd'>]>
        <rss><channel><item><title>&xxe;</title></item></channel></rss>"""
        with self.assertRaises(ValueError):
            parse_feed(xml, "Example")

    def test_feed_allowlist_requires_https_and_exact_host(self):
        self.assertTrue(_safe_feed_url("https://travel-dealz.de/feed/"))
        self.assertTrue(_safe_feed_url("https://www.mydealz.de/rss/new"))
        self.assertFalse(_safe_feed_url("http://travel-dealz.de/feed/"))
        self.assertFalse(_safe_feed_url("https://not-travel-dealz.de/feed/"))
        self.assertFalse(_safe_feed_url("https://travel-dealz.de.evil.test/feed/"))

    def test_state_only_records_explicitly_delivered_items(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            state = Path(temp_dir) / "seen.json"
            mark_items_seen(state, [{"id": "abc"}, {"id": "def"}])
            self.assertEqual(_load_seen(state), {"abc", "def"})

    def test_telegram_alert_escapes_untrusted_html(self):
        message = format_deal_alert([{
            "title": "<script>bad</script> & cheap flight",
            "source": "Source & Co",
            "age_warning": "Today",
            "url": "https://example.test/?a=1&b=2",
            "summary": "<b>not markup</b>",
        }])
        self.assertIn("&lt;script&gt;", message)
        self.assertIn("&amp; cheap flight", message)
        self.assertIn("&lt;b&gt;not markup&lt;/b&gt;", message)
        self.assertNotIn("<script>", message)


if __name__ == "__main__":
    unittest.main()
