import fcntl
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import check_feed as checker


MODIFIED = "Wed, 09 Dec 2026 10:05:56 GMT"
REFRESHED = "Wed, 09 Dec 2026 10:06:56 GMT"


def alert(identifier, title="Security alert"):
    return checker.Alert(identifier, title, f"https://www.heise.de/news/{identifier}.html")


class StateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.state_path = self.directory / "state.json"
        self.notifications = []

    def check(self, feed, enabled=True, notify=None, refresh=False):
        def capture(item, _label):
            self.notifications.append(item)

        fetch = feed if callable(feed) else lambda _: feed
        checker.check_feed(self.directory, enabled, "Open article", refresh=refresh, fetch=fetch, notify=notify or capture)

    def test_manual_refresh_preserves_deduplication_and_updates_the_recent_cache(self):
        existing, latest = alert("existing", "Initial title"), alert("latest", "Latest title")
        self.check(checker.Feed([existing], MODIFIED), refresh=True)
        self.assertEqual(self.notifications, [])

        def revalidated(validator):
            self.assertIsNone(validator)
            return checker.Feed([latest, existing], REFRESHED)

        self.check(revalidated, refresh=True)
        self.check(revalidated, refresh=True)

        def not_modified(validator):
            self.assertEqual(validator, REFRESHED)
            return None

        self.check(not_modified)
        self.assertEqual(self.notifications, [latest])
        self.assertEqual(checker.recent_articles(self.directory), [
            {"title": item.title, "url": item.url} for item in (latest, existing)
        ])

    def test_feeds_have_independent_baselines_and_validators(self):
        default, first_custom, second_custom = alert("default"), alert("first"), alert("second")
        custom_url = "https://feeds.example.net/channel.xml"

        def capture(item, _label):
            self.notifications.append(item)

        def custom_fetch(last_modified):
            self.assertIsNone(last_modified)
            return checker.Feed([first_custom], MODIFIED)

        self.check(checker.Feed([default]))
        checker.check_feed(self.directory, True, "Open article", feed_url=custom_url, fetch=custom_fetch, notify=capture)
        self.assertEqual(self.notifications, [])
        self.assertEqual(checker.load_state(self.state_path).seen, {"default"})

        def custom_update(last_modified):
            self.assertEqual(last_modified, MODIFIED)
            return checker.Feed([second_custom, first_custom], MODIFIED)

        checker.check_feed(self.directory, True, "Open article", feed_url=custom_url, fetch=custom_update, notify=capture)
        self.check(checker.Feed([default]))
        self.assertEqual(self.notifications, [second_custom])
        self.assertEqual(checker.recent_articles(self.directory), [{"title": default.title, "url": default.url}])
        self.assertEqual(checker.recent_articles(self.directory, custom_url), [
            {"title": item.title, "url": item.url} for item in (second_custom, first_custom)
        ])

    def test_recent_baseline_is_silent_and_cached_in_feed_order(self):
        entries = [alert(f"story-{index}", f"Headline {index}") for index in range(8)]
        self.check(checker.Feed(entries, MODIFIED))
        expected = [{"title": item.title, "url": item.url} for item in entries[:5]]
        self.assertEqual(checker.recent_articles(self.directory), expected)
        self.check(None)
        self.assertEqual(checker.recent_articles(self.directory), expected)
        self.assertEqual(self.notifications, [])

    def test_recent_cache_updates_with_notifications_off(self):
        existing, quiet = alert("existing", "Older title"), alert("quiet", "Latest title")
        self.check(checker.Feed([existing]))
        self.check(checker.Feed([quiet, existing]), enabled=False, refresh=True)
        self.assertEqual(checker.recent_articles(self.directory), [
            {"title": item.title, "url": item.url} for item in (quiet, existing)
        ])
        self.assertEqual(self.notifications, [])

    def test_legacy_state_reloads_once_to_fill_cache_without_old_notifications(self):
        item = alert("known")
        self.state_path.write_text(json.dumps({
            "seen": [item.identifier], "pending": [], "last_modified": MODIFIED,
        }), encoding="utf-8")
        self.assertEqual(checker.recent_articles(self.directory), [])

        def reloaded_feed(validator):
            self.assertIsNone(validator)
            return checker.Feed([item], MODIFIED)

        self.check(reloaded_feed)
        self.assertEqual(checker.recent_articles(self.directory), [{"title": item.title, "url": item.url}])

        def not_modified(validator):
            self.assertEqual(validator, MODIFIED)
            return None

        self.check(not_modified)
        self.assertEqual(self.notifications, [])

    def test_recent_cli_is_read_only_without_saved_state(self):
        directory = self.directory / "absent"
        output = io.StringIO()
        with patch.object(checker, "state_directory", return_value=directory), \
             patch.object(checker.sys, "argv", ["check_feed.py", "--recent"]), \
             patch.object(checker.sys, "stdout", output):
            self.assertEqual(checker.main(), 0)
        self.assertEqual(json.loads(output.getvalue()), [])
        self.assertFalse(directory.exists())

    def test_recent_cli_rejects_manual_refresh(self):
        errors = io.StringIO()
        with patch.object(checker.sys, "argv", ["check_feed.py", "--recent", "--refresh"]), \
             patch.object(checker.sys, "stderr", errors), self.assertRaises(SystemExit) as failure:
            checker.main()
        self.assertEqual(failure.exception.code, 2)
        self.assertIn("--recent cannot be combined with --refresh", errors.getvalue())

    def test_recent_rejects_unsafe_cached_links_and_cleans_titles(self):
        valid = alert("valid")
        self.state_path.write_text(json.dumps({
            "seen": [], "pending": [], "last_modified": None,
            "recent": [
                {"title": "Bad URL", "url": "file:///etc/hosts"},
                {"title": "   A\nheadline\u202e   ", "url": valid.url},
            ],
        }), encoding="utf-8")
        self.assertEqual(checker.recent_articles(self.directory), [{"title": "A headline", "url": valid.url}])

    def test_baseline_reorders_title_changes_and_restarts(self):
        existing, newest = alert("existing"), alert("newest")
        self.check(checker.Feed([existing]))
        self.assertEqual(self.notifications, [])

        self.check(checker.Feed([newest, alert("existing", "Corrected title")]))
        self.check(checker.Feed([existing, newest]))
        self.assertEqual(self.notifications, [newest])
        self.assertEqual(checker.load_state(self.state_path).seen, {"existing", "newest"})

    def test_disable_keeps_baseline_current_without_replaying(self):
        existing, quiet, newest = alert("existing"), alert("quiet"), alert("newest")
        self.check(checker.Feed([existing]))
        self.check(checker.Feed([quiet, existing]), enabled=False)
        self.check(checker.Feed([newest, quiet, existing]))
        self.assertEqual(self.notifications, [newest])

    def test_failed_notification_retries_after_not_modified_response(self):
        existing, newest = alert("existing"), alert("newest")
        self.check(checker.Feed([existing]))

        def fail(_item, _label):
            raise checker.CheckError("Notifier unavailable")

        with self.assertRaisesRegex(checker.CheckError, "Notifier unavailable"):
            self.check(checker.Feed([newest, existing], MODIFIED), notify=fail)
        state = checker.load_state(self.state_path)
        self.assertEqual(state.pending, [newest])
        self.assertEqual(state.last_modified, MODIFIED)

        self.check(None)
        self.check(None)
        self.assertEqual(self.notifications, [newest])
        self.assertEqual(checker.load_state(self.state_path).pending, [])

    def test_fetch_error_retains_baseline_and_disabling_discards_pending(self):
        existing, queued = alert("existing"), alert("queued")
        self.check(checker.Feed([existing], MODIFIED))

        def offline(validator):
            self.assertEqual(validator, MODIFIED)
            raise checker.CheckError("Feed unavailable")

        before = self.state_path.read_bytes()
        with self.assertRaisesRegex(checker.CheckError, "Feed unavailable"):
            self.check(offline)
        self.assertEqual(self.state_path.read_bytes(), before)
        self.assertEqual(checker.recent_articles(self.directory), [{"title": existing.title, "url": existing.url}])

        def fail(_item, _label):
            raise checker.CheckError("Notifier unavailable")

        with self.assertRaisesRegex(checker.CheckError, "Notifier unavailable"):
            self.check(checker.Feed([queued, existing], MODIFIED), notify=fail)
        with self.assertRaisesRegex(checker.CheckError, "Feed unavailable"):
            self.check(offline, enabled=False)
        self.check(None)
        self.assertEqual(self.notifications, [])
        self.assertEqual(checker.load_state(self.state_path).pending, [])

    def test_overlapping_run_does_not_fetch(self):
        def unexpected_fetch(_validator):
            self.fail("An overlapping run should skip the fetch")

        with (self.directory / "check.lock").open("a") as lock_file:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.check(unexpected_fetch)
        self.assertFalse(self.state_path.exists())


class FeedTests(unittest.TestCase):
    def test_parses_plain_titles_and_only_uses_the_article_link(self):
        entries = checker.parse_feed(b"""
            <feed xmlns="http://www.w3.org/2005/Atom">
              <entry>
                <id>urn:bid:32</id>
                <title type="html"><![CDATA[<em>Update</em> &amp; fixes <img src="https://example.net/tracker">]]></title>
                <link rel="self" href="https://www.heise.de/security/Alerts/feed.xml"/>
                <link href="https://www.heise.de/news/updates.html"/>
              </entry>
              <entry>
                <id>urn:bid:32</id><title>Duplicate</title>
                <link href="https://www.heise.de/news/duplicate.html"/>
              </entry>
              <entry>
                <id>urn:bid:33</id><title>Foreign URL</title>
                <link href="https://www.heise.de@example.net/news/article.html"/>
              </entry>
            </feed>
        """)
        self.assertEqual(entries, [
            checker.Alert("urn:bid:32", "Update & fixes", "https://www.heise.de/news/updates.html"),
        ])

    def test_rejects_malformed_and_non_feed_documents(self):
        for payload in (b"<feed", b"<html />", b'<!DOCTYPE feed [<!ENTITY x "y">]><feed>&x;</feed>'):
            with self.subTest(payload=payload), self.assertRaises(checker.CheckError):
                checker.parse_feed(payload)

    def test_rss_uses_guid_or_link_and_resolves_relative_urls(self):
        entries = checker.parse_feed(b"""
            <rss version="2.0"><channel>
              <item><guid isPermaLink="false">entry-a</guid><title>First title</title><link>story.html</link></item>
              <item><title>Second title</title><link>https://publisher.example/blog/news</link></item>
              <item><title>Third title</title><guid>https://publisher.example/blog/other</guid></item>
              <item><title>Skip HTTP</title><link>http://publisher.example/blog/other</link></item>
            </channel></rss>
        """, "https://feeds.example.net/channel.xml", "https://feeds.example.net/rss/channel.xml")
        self.assertEqual(entries, [
            checker.Alert("entry-a", "First title", "https://feeds.example.net/rss/story.html"),
            checker.Alert("https://publisher.example/blog/news", "Second title", "https://publisher.example/blog/news"),
            checker.Alert("https://publisher.example/blog/other", "Third title", "https://publisher.example/blog/other"),
        ])

    def test_source_url_accepts_https_and_rejects_credentials_and_bad_authorities(self):
        self.assertIsNotNone(checker.https_url_parts("https://feeds.example.net:8443/rss.xml?type=all"))
        for url in (
            "http://feeds.example.net/rss.xml",
            "https://user:secret@feeds.example.net/rss.xml",
            "https://feeds.example.net:65536/rss.xml",
            "https://[::1]extra/rss.xml",
            "https://feeds.example.net/rss\n.xml",
            "https://feeds.example.net\\@example.net/rss.xml",
        ):
            with self.subTest(url=url):
                self.assertIsNone(checker.https_url_parts(url))

    def test_redirects_stay_on_the_same_https_origin(self):
        handler = checker.SameOriginRedirects()
        request = urllib.request.Request("https://feeds.example.net/rss.xml")
        redirect = handler.redirect_request(request, None, 301, "Moved", {}, "https://feeds.example.net/atom.xml")
        self.assertEqual(redirect.full_url, "https://feeds.example.net/atom.xml")
        for target in (
            "https://elsewhere.example/rss.xml",
            "http://feeds.example.net/rss.xml",
            "https://feeds.example.net:444/rss.xml",
        ):
            self.assertIsNone(handler.redirect_request(request, None, 301, "Moved", {}, target))

    def test_rejects_untrusted_url_shapes(self):
        for url in (
            "http://www.heise.de/news/article.html",
            "https://heise.de.example.net/news/article.html",
            "https://www.heise.de:443/news/article.html",
            "https://www.heise.de/news/%0Aarticle.html",
            "https://www.heise.de\\@example.net/news/article.html",
            "file:///etc/hosts",
        ):
            with self.subTest(url=url):
                self.assertFalse(checker.valid_article_url(url))

    def test_request_uses_fixed_source_and_conditional_header(self):
        def open_feed(request, timeout):
            self.assertEqual(request.full_url, checker.FEED_URL)
            self.assertEqual(request.get_header("If-modified-since"), MODIFIED)
            self.assertIsNone(request.get_header("Cache-control"))
            self.assertGreater(timeout, 0)
            raise urllib.error.HTTPError(request.full_url, 304, "Not Modified", {}, None)

        self.assertIsNone(checker.fetch_feed(MODIFIED, opener=open_feed))

    def test_manual_request_revalidates_without_sending_the_previous_validator(self):
        def open_feed(request, timeout):
            self.assertEqual(request.get_header("Cache-control"), "no-cache")
            self.assertIsNone(request.get_header("If-modified-since"))
            response = io.BytesIO(b'<feed xmlns="http://www.w3.org/2005/Atom"/>')
            response.status = 200
            response.headers = {"Last-Modified": REFRESHED}
            response.geturl = lambda: checker.FEED_URL
            return response

        self.assertEqual(checker.fetch_feed(MODIFIED, refresh=True, opener=open_feed), checker.Feed([], REFRESHED))

    def test_response_size_and_network_errors(self):
        def open_large_feed(_request, timeout):
            response = io.BytesIO(b"x" * (checker.MAX_FEED_BYTES + 2))
            response.status = 200
            response.headers = {}
            response.geturl = lambda: checker.FEED_URL
            return response

        def open_timed_out_feed(_request, timeout):
            raise TimeoutError("timed out")

        with self.assertRaisesRegex(checker.CheckError, "size limit"):
            checker.fetch_feed(None, opener=open_large_feed)
        with self.assertRaisesRegex(checker.CheckError, "timed out"):
            checker.fetch_feed(None, opener=open_timed_out_feed)


class NotificationTests(unittest.TestCase):
    def test_title_and_url_are_positional_arguments(self):
        entry = alert("test", "--app-name=<script>$(anything)</script>")
        with patch.object(checker.subprocess, "run") as run:
            checker.send_notification(entry, "Artikel öffnen")

        args = run.call_args.args[0]
        self.assertEqual(args, [
            "omarchy", "notification", "send", "--app-name", "Heise Security Alerts", "-u", "normal", "--sticky",
            " --app-name=<script>$(anything)</script>", "", "--action", "Artikel öffnen", "xdg-open",
            "--with", entry.url,
        ])
        self.assertTrue(run.call_args.kwargs["check"])


if __name__ == "__main__":
    unittest.main()
