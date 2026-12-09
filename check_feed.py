#!/usr/bin/env python3

import argparse
import fcntl
import hashlib
import http.client
import ipaddress
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import timezone
from email.utils import format_datetime, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path


FEED_URL = "https://www.heise.de/security/Alerts/feed.xml"
APP_NAME = "Heise Security Alerts"
ATOM = "{http://www.w3.org/2005/Atom}"
MAX_FEED_BYTES = 512 * 1024
MAX_TITLE_CHARS = 240
MAX_FIELD_CHARS = 2048
MAX_RECENT_ARTICLES = 5


class CheckError(Exception):
    pass


@dataclass(frozen=True)
class Alert:
    identifier: str
    title: str
    url: str


@dataclass(frozen=True)
class Feed:
    alerts: list[Alert]
    last_modified: str | None = None


@dataclass
class State:
    seen: set[str] = field(default_factory=set)
    pending: list[Alert] = field(default_factory=list)
    last_modified: str | None = None
    recent: list[dict[str, str]] | None = None


class TextFromHtml(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


class AtomTreeBuilder(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise CheckError("Feed contains a doctype")


class SameOriginRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old = urllib.parse.urlsplit(req.full_url)
        new = https_url_parts(newurl)
        if new and (new.hostname, new.port or 443) == (old.hostname, old.port or 443):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        return None


def plain_title(node):
    if node is None:
        return ""
    if node.get("type") == "html":
        parser = TextFromHtml()
        parser.feed(node.text or "")
        parser.close()
        text = "".join(parser.parts)
    else:
        text = "".join(node.itertext())
    return clean_title(text)


def clean_title(text):
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "", text)
    text = " ".join(text.split())
    if len(text) > MAX_TITLE_CHARS:
        return text[:MAX_TITLE_CHARS - 1].rstrip() + "…"
    return text


def https_url_parts(url):
    if not url or len(url) > MAX_FIELD_CHARS or not url.isascii():
        return None
    if re.search(r"[\x00-\x20\x7f\\<>\"']|%(?:0[0-9a-f]|1[0-9a-f]|7f|25|5c)|%(?![0-9a-f]{2})", url, re.I):
        return None
    try:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.port == 0:
            return None
        if ":" in parts.hostname:
            ipaddress.IPv6Address(parts.hostname)
            authority = f"[{parts.hostname}]"
        elif not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.?", parts.hostname):
            return None
        else:
            authority = parts.hostname
        if not re.fullmatch(re.escape(authority) + r"(?::[0-9]+)?", parts.netloc.lower()):
            return None
    except ValueError:
        return None
    return parts


def valid_article_url(url, feed_url=FEED_URL):
    parts = https_url_parts(url)
    if not parts:
        return False
    return feed_url != FEED_URL or (parts.netloc.lower() == "www.heise.de" and parts.path not in ("", "/"))


def article_url(links, feed_url, base_url):
    for link in links:
        if link:
            try:
                # Check raw characters as well. urljoin silently strips some controls.
                if re.search(r"[\x00-\x20\x7f\\]", link):
                    continue
                candidate = urllib.parse.urljoin(base_url, link)
            except ValueError:
                continue
            if valid_article_url(candidate, feed_url):
                return candidate
    return None


def parse_feed(payload, feed_url=FEED_URL, base_url=None):
    try:
        root = ET.fromstring(payload, parser=ET.XMLParser(target=AtomTreeBuilder()))
    except (ET.ParseError, LookupError) as error:
        raise CheckError(f"Invalid feed XML: {error}") from error
    if root.tag == ATOM + "feed":
        entries = root.findall(ATOM + "entry")
        prefix = ATOM
    elif root.tag == "rss" and root.get("version") == "2.0" and root.find("channel") is not None:
        entries = root.findall("channel/item")
        prefix = ""
    else:
        raise CheckError("Response is not an Atom or RSS 2.0 feed")

    alerts = {}
    for entry in entries:
        if prefix:
            identifier = entry.findtext(ATOM + "id", "").strip()
            links = (link.get("href") for link in entry.findall(ATOM + "link")
                     if link.get("rel", "alternate") == "alternate")
        else:
            guid = entry.find("guid")
            identifier = (guid.text or "").strip() if guid is not None else ""
            permalink = identifier if guid is not None and guid.get("isPermaLink", "true") == "true" else ""
            links = (entry.findtext("link", "").strip(), permalink if https_url_parts(permalink) else "")

        url = article_url(links, feed_url, base_url or feed_url)
        if not prefix:
            identifier = identifier or url
        title = plain_title(entry.find(prefix + "title"))
        if identifier and len(identifier) <= MAX_FIELD_CHARS and identifier not in alerts and url and title:
            alerts[identifier] = Alert(identifier, title, url)
    return list(alerts.values())


def http_date(value):
    if not value:
        return None
    try:
        timestamp = parsedate_to_datetime(value)
        return format_datetime(timestamp.astimezone(timezone.utc), usegmt=True) if timestamp.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def fetch_feed(last_modified, *, feed_url=FEED_URL, refresh=False, opener=None):
    if opener is None:
        opener = urllib.request.build_opener(SameOriginRedirects()).open
    request = urllib.request.Request(feed_url, headers={
        "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml",
        "User-Agent": "mbinder.heise-alerts/1.0",
    })
    if refresh:
        request.add_header("Cache-Control", "no-cache")
    elif value := http_date(last_modified):
        request.add_header("If-Modified-Since", value)

    try:
        with opener(request, timeout=8) as response:
            if response.status != 200:
                raise CheckError(f"Feed request failed: HTTP {response.status}")
            payload = response.read(MAX_FEED_BYTES + 1)
            modified = http_date(response.headers.get("Last-Modified"))
            base_url = response.geturl()
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 304 and request.has_header("If-modified-since"):
            return None
        raise CheckError(f"Feed request failed: HTTP {error.code}") from error
    except (OSError, http.client.HTTPException) as error:
        raise CheckError(f"Feed request failed: {error}") from error

    if len(payload) > MAX_FEED_BYTES:
        raise CheckError("Feed exceeds the size limit")
    return Feed(parse_feed(payload, feed_url, base_url), modified)


def fetch_with_deadline(last_modified, feed_url, refresh=False):
    def timed_out(signum, frame):
        raise TimeoutError("feed download timed out")

    # A socket timeout alone allows a server to drip bytes indefinitely.
    previous = signal.signal(signal.SIGALRM, timed_out)
    signal.alarm(20)
    try:
        return fetch_feed(last_modified, feed_url=feed_url, refresh=refresh)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def state_directory():
    root = Path(os.environ.get("XDG_STATE_HOME", ""))
    if not root.is_absolute():
        root = Path.home() / ".local" / "state"
    return root / "mbinder.heise-alerts"


def feed_state_path(directory, feed_url):
    url = https_url_parts(feed_url)
    if not url or url.fragment:
        raise CheckError("Feed URL must be an absolute HTTPS URL without credentials or a fragment")
    if feed_url != FEED_URL:
        directory = directory / "feeds" / hashlib.sha256(feed_url.encode("ascii")).hexdigest()
    return directory / "state.json"


def load_recent(raw, feed_url):
    if not isinstance(raw, list):
        return None
    recent = []
    for item in raw[:MAX_RECENT_ARTICLES]:
        if not isinstance(item, dict):
            continue
        title, url = item.get("title"), item.get("url")
        if isinstance(title, str) and isinstance(url, str) and valid_article_url(url, feed_url):
            title = clean_title(title)
            if title:
                recent.append({"title": title, "url": url})
    return recent


def load_state(path, feed_url=FEED_URL):
    try:
        with path.open(encoding="utf-8") as state_file:
            saved = json.load(state_file)
    except FileNotFoundError:
        return None
    except (ValueError, UnicodeError) as error:
        raise CheckError("Cannot read saved feed state") from error

    try:
        seen = saved["seen"]
        pending = [Alert(**item) for item in saved["pending"]]
        modified = saved["last_modified"]
        if not isinstance(seen, list) or not all(isinstance(item, str) for item in seen):
            raise ValueError
        if modified is not None and not isinstance(modified, str):
            raise ValueError
        if any(not isinstance(alert.identifier, str) or not isinstance(alert.title, str)
               or not isinstance(alert.url, str) or not valid_article_url(alert.url, feed_url) for alert in pending):
            raise ValueError
        return State(set(seen), pending, modified, load_recent(saved.get("recent"), feed_url))
    except (KeyError, TypeError, ValueError) as error:
        raise CheckError("Invalid saved feed state") from error


def save_state(path, state):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as state_file:
        temporary = Path(state_file.name)
        try:
            json.dump({
                "seen": sorted(state.seen),
                "pending": [asdict(alert) for alert in state.pending],
                "last_modified": state.last_modified,
                "recent": state.recent,
            }, state_file, ensure_ascii=False)
            state_file.flush()
            os.fsync(state_file.fileno())
            state_file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def send_notification(alert, action_label):
    # The summary is plain text in Omarchy. A leading dash would enter its flag parser.
    title = " " + alert.title if alert.title.startswith("-") else alert.title
    try:
        subprocess.run([
            "omarchy", "notification", "send", "--app-name", APP_NAME, "-u", "normal", "--sticky",
            title, "", "--action", action_label, "xdg-open", "--with", alert.url,
        ], check=True, timeout=8)
    except (OSError, subprocess.SubprocessError) as error:
        raise CheckError("Could not send an Omarchy notification") from error


def send_pending(path, state, action_label, notify):
    while state.pending:
        notify(state.pending[0], action_label)
        state.pending.pop(0)
        save_state(path, state)


def check_feed(directory, notifications, action_label, *, feed_url=FEED_URL, refresh=False, fetch=None,
               notify=send_notification):
    path = feed_state_path(directory, feed_url)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.with_name("check.lock").open("a") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return

        state = load_state(path, feed_url)
        if state and not notifications and state.pending:
            state.pending.clear()
            save_state(path, state)

        try:
            # Old state can have a validator but no recent cache. Reload its feed once.
            modified = state.last_modified if state and state.recent is not None and not refresh else None
            feed = fetch(modified) if fetch is not None else fetch_with_deadline(modified, feed_url, refresh=refresh)
        except CheckError:
            if state and notifications:
                send_pending(path, state, action_label, notify)
            raise

        if feed is not None:
            if state is None:
                state = State()
            elif notifications:
                state.pending.extend(alert for alert in reversed(feed.alerts) if alert.identifier not in state.seen)
            state.seen.update(alert.identifier for alert in feed.alerts)
            state.last_modified = feed.last_modified
            state.recent = [{"title": alert.title, "url": alert.url} for alert in feed.alerts[:MAX_RECENT_ARTICLES]]
            save_state(path, state)

        if state and notifications:
            send_pending(path, state, action_label, notify)


def recent_articles(directory, feed_url=FEED_URL):
    state = load_state(feed_state_path(directory, feed_url), feed_url)
    return state.recent if state and state.recent is not None else []


def main():
    parser = argparse.ArgumentParser(description="Check an Atom or RSS feed once or show its cached recent articles")
    parser.add_argument("--feed-url", default=FEED_URL)
    parser.add_argument("--recent", action="store_true", help="Print up to five cached articles as JSON")
    parser.add_argument("--refresh", action="store_true", help="Request feed revalidation without a saved validator")
    parser.add_argument("--notifications", choices=("on", "off"))
    parser.add_argument("--action-label")
    args = parser.parse_args()
    if args.recent and (args.refresh or args.notifications is not None or args.action_label is not None):
        parser.error("--recent cannot be combined with --refresh, --notifications, or --action-label")
    if not args.recent and (args.notifications is None or args.action_label is None):
        parser.error("feed checks need --notifications and --action-label")
    try:
        if args.recent:
            print(json.dumps(recent_articles(state_directory(), args.feed_url), ensure_ascii=False))
        else:
            check_feed(state_directory(), args.notifications == "on", args.action_label, feed_url=args.feed_url,
                       refresh=args.refresh)
    except (CheckError, OSError) as error:
        print(f"{APP_NAME}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
