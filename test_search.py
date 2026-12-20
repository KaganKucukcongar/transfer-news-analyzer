import json
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from requests import Response

with patch("dotenv.load_dotenv"), patch.dict(os.environ, {"TWITTERAPI_IO_KEY": "legacy"}, clear=True):
    import newsanalyze as news


def page(status=200):
    r = Response()
    r.status_code = status
    r._content = json.dumps({
        "tweets": [{"id": "42", "text": "Transfer news", "likeCount": 2,
                    "createdAt": datetime.now(timezone.utc).strftime("%a %b %d %H:%M:%S %z %Y")}],
        "has_next_page": True,
        "next_cursor": "A+B=",
    }).encode()
    return r


@patch.object(news, "_get_tweets_twikit", return_value=["fallback"])
@patch("requests.get")
@patch.object(news.time, "sleep")
class SearchTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"X_SEARCH_ORIGIN": "https://example.org/",
                                     "X_SEARCH_KEY": "new"}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_overlapping_pages_and_stalled_cursor(self, sleep, get, fallback):
        get.side_effect = [page(), page(), page()]
        items = news.get_tweets("Player", limit=3)
        self.assertEqual([item.text for item in items], ["Transfer news"])
        self.assertEqual(items[0].url, "https://x.com/i/status/42")
        self.assertEqual(items[0].engagement, 2)
        self.assertEqual(get.call_count, 2)
        url, = get.call_args.args
        self.assertEqual(url, "https://example.org/twitter/tweet/advanced_search")
        options = get.call_args.kwargs
        self.assertEqual(options["headers"]["X-API-Key"], "new")
        self.assertFalse(options["allow_redirects"])
        self.assertEqual(options["params"]["cursor"], "A+B=")
        self.assertIn("since_time:", options["params"]["query"])
        self.assertEqual(options["params"]["queryType"], "Latest")

    def test_invalid_pair_skips_paid_search(self, sleep, get, fallback):
        get.return_value = page(410)
        for origin in ("", "http://example.org", "https://example.org/api", "https://user@example.org"):
            os.environ["X_SEARCH_ORIGIN"] = origin
            self.assertEqual(news.get_tweets("Player", limit=1), ["fallback"])
        os.environ["X_SEARCH_ORIGIN"] = "https://example.org"
        del os.environ["X_SEARCH_KEY"]
        self.assertEqual(news.get_tweets("Player"), ["fallback"])
        get.assert_not_called()

    def test_legacy_key_stays_on_old_host(self, sleep, get, fallback):
        with patch.dict(os.environ, {}, clear=True):
            get.return_value = page(410)
            self.assertEqual(news.get_tweets("Player"), ["fallback"])
        self.assertEqual(get.call_count, 1)
        self.assertTrue(get.call_args.args[0].startswith("https://api.twitterapi.io/"))
        self.assertEqual(get.call_args.kwargs["headers"]["X-API-Key"], "legacy")
        sleep.assert_not_called()

    def test_backoff_only_until_limit(self, sleep, get, fallback):
        get.side_effect = [page(429), page()]
        self.assertEqual(news.get_tweets("Player", limit=1)[0].text, "Transfer news")
        self.assertEqual(get.call_count, 2)
        sleep.assert_called_once_with(3)
