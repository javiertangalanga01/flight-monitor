"""Read public travel-deal RSS feeds without scraping search websites.

RSS items are leads only. They are never treated as confirmed live fares.
Only HTTPS feeds from an explicit allowlist are fetched. No API keys,
browser automation, proxies, logins, CAPTCHA handling, or paid services.
"""
from __future__ import annotations

import hashlib
import html
from html.parser import HTMLParser
import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

import requests


ALLOWED_FEED_HOSTS = {
    "mydealz.de",
    "travel-dealz.de",
    "travel-dealz.com",
    "fly4free.com",
}
MAX_FEED_BYTES = 2 * 1024 * 1024
MAX_ITEMS_PER_FEED = 100
MAX_ALERTS_DEFAULT = 5
REQUEST_TIMEOUT = (5, 15)

DEFAULT_FEEDS = [
    {
        "name": "Travel-Dealz.de",
        "url": "https://travel-dealz.de/feed/",
        "enabled": True,
    },
    {
        "name": "Travel-Dealz.com",
        "url": "https://travel-dealz.com/feed/",
        "enabled": True,
    },
    {
        "name": "Fly4free Europe",
        "url": "https://www.fly4free.com/flights/flight-deals/europe/feed/",
        "enabled": True,
    },
    {
        "name": "Mydealz (experimental feed)",
        "url": "https://www.mydealz.de/rss/new?feeder_proxy=1",
        "enabled": False,
    },
]

DESTINATION_TERMS = (
    "argentina", "argentinien", "argentine", "buenos aires",
    "rosario", "ezeiza", "aeroparque", "sudamerica",
    "südamerika", "south america",
)
FLIGHT_TERMS = (
    "flight", "flights", "airfare", "airline", "airlines",
    "flug", "flüge", "flugpreis", "flugticket", "flugangebote",
    "vuelos", "vuelo", "pasajes", "pasaje", "aerolínea",
    "aerolinea", "billete", "billetes", "voli", "volo",
    "flugtickets", "air ticket", "air tickets",
)
AIRPORT_CODE_RE = re.compile(r"\b(?:EZE|AEP|ROS)\b", re.IGNORECASE)


class _TextExtractor(HTMLParser):
    """Convert RSS HTML fragments into plain text without loading resources."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() in {"script", "style"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self.parts.append(data)


def _plain_text(value: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(value or "")
        parser.close()
        text = " ".join(parser.parts)
    except Exception:
        text = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(element: ET.Element, names: set[str]) -> str:
    for child in list(element):
        if _local_name(child.tag) in names:
            value = "".join(child.itertext()).strip()
            if value:
                return value
    return ""


def _child_link(element: ET.Element) -> str:
    for child in list(element):
        if _local_name(child.tag) == "link":
            relation = child.attrib.get("rel", "alternate").lower()
            if relation in {"", "alternate"}:
                href = child.attrib.get("href", "").strip()
                if href:
                    return href
                if child.text and child.text.strip():
                    return child.text.strip()
    return ""


def _parse_datetime(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (TypeError, ValueError, OverflowError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _safe_feed_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        return (
            parsed.scheme == "https"
            and host in ALLOWED_FEED_HOSTS
            and not parsed.username
            and not parsed.password
        )
    except ValueError:
        return False


def _fetch_feed(url: str) -> bytes:
    if not _safe_feed_url(url):
        raise ValueError("Feed URL is not HTTPS or is not on the allowlist")

    from urllib.parse import urljoin

    current_url = url
    headers = {"User-Agent": "FlightMonitor-RSS/1.0 (personal use; RSS reader)"}
    response = None
    try:
        # Validate each redirect before following it.
        for _ in range(4):
            response = requests.get(
                current_url,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
                stream=True,
                allow_redirects=False,
            )
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("Location", "")
                response.close()
                if not location:
                    raise ValueError("Feed redirect did not include a Location")
                current_url = urljoin(current_url, location)
                if not _safe_feed_url(current_url):
                    raise ValueError("Feed redirected outside the HTTPS allowlist")
                response = None
                continue
            response.raise_for_status()
            break
        else:
            raise ValueError("Too many feed redirects")

        chunks = []
        total = 0
        for chunk in response.iter_content(chunk_size=64 * 1024):
            if not chunk:
                continue
            total += len(chunk)
            if total > MAX_FEED_BYTES:
                raise ValueError("Feed exceeded the 2 MB safety limit")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        if response is not None:
            response.close()


def parse_feed(xml_bytes: bytes, source_name: str) -> list[dict]:
    """Parse RSS 2.0 or Atom entries into small, plain-text records."""
    if re.search(br"<!\s*(DOCTYPE|ENTITY)\b", xml_bytes, re.IGNORECASE):
        raise ValueError("Feed contains a forbidden DTD/entity declaration")
    root = ET.fromstring(xml_bytes)
    nodes = [
        node for node in root.iter()
        if _local_name(node.tag) in {"item", "entry"}
    ][:MAX_ITEMS_PER_FEED]

    records = []
    for node in nodes:
        title = _plain_text(_child_text(node, {"title"}))
        link = _child_link(node) or _child_text(node, {"link"})
        guid = _child_text(node, {"guid", "id"})
        description = _plain_text(
            _child_text(node, {"description", "summary", "encoded", "content"})
        )
        published_raw = _child_text(
            node, {"pubdate", "published", "updated", "date"}
        )
        published = _parse_datetime(published_raw)

        if not link:
            link = guid if guid.startswith("https://") else ""
        try:
            link_parts = urlparse(link)
        except ValueError:
            continue
        if (
            not title or link_parts.scheme != "https"
            or not link_parts.hostname or link_parts.username or link_parts.password
        ):
            continue

        stable_key = guid or link or f"{title}|{published_raw}"
        item_id = hashlib.sha256(
            f"{source_name}|{stable_key}".encode("utf-8")
        ).hexdigest()
        records.append({
            "id": item_id,
            "source": source_name,
            "title": title,
            "summary": description[:1200],
            "url": link,
            "published": published.isoformat() if published else "",
        })
    return records


def is_relevant_flight_deal(item: dict) -> bool:
    text = f"{item.get('title', '')} {item.get('summary', '')}".casefold()
    has_destination = any(term in text for term in DESTINATION_TERMS)
    has_airport = bool(AIRPORT_CODE_RE.search(text))
    has_flight_context = any(term in text for term in FLIGHT_TERMS)
    return (has_destination or has_airport) and has_flight_context


def _load_seen(path: Path) -> set[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        values = data.get("seen_ids", []) if isinstance(data, dict) else []
        return {str(value) for value in values}
    except (OSError, ValueError, TypeError):
        return set()


def mark_items_seen(path: Path, items: list[dict]) -> None:
    """Persist only items that were actually delivered to the user."""
    seen = _load_seen(path)
    seen.update(item["id"] for item in items if item.get("id"))
    path.write_text(
        json.dumps({"seen_ids": sorted(seen)[-3000:]}, indent=2),
        encoding="utf-8",
    )


def scan_deal_feeds(
    config: dict,
    seen_path: Path,
    logger=None,
    now: datetime | None = None,
) -> tuple[list[dict], list[dict]]:
    """Return fresh route-matching items and per-feed status.

    Only matching items are considered for alerts. Items are not marked as
    delivered here; the caller must call mark_items_seen only after a
    successful notification so that failed Telegram sends are retried.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)

    feeds = config.get("deal_feeds") or DEFAULT_FEEDS
    lookback_hours = max(1, int(config.get("deal_feed_lookback_hours", 168)))
    max_alerts = max(1, min(10, int(config.get("deal_feed_max_alerts", MAX_ALERTS_DEFAULT))))
    cutoff = now - timedelta(hours=lookback_hours)
    seen = _load_seen(seen_path)
    matches: list[dict] = []
    statuses: list[dict] = []

    for feed in feeds:
        if not isinstance(feed, dict) or not feed.get("enabled", True):
            continue
        name = str(feed.get("name") or "Unnamed feed")
        url = str(feed.get("url") or "")
        try:
            xml_bytes = _fetch_feed(url)
            records = parse_feed(xml_bytes, name)
            relevant = 0
            fresh = 0
            for item in records:
                if item["id"] in seen or not is_relevant_flight_deal(item):
                    continue
                published = _parse_datetime(item["published"])
                if published and published < cutoff:
                    continue
                relevant += 1
                item["age_warning"] = (
                    "Fecha no indicada" if not published
                    else published.strftime("%d/%m/%Y %H:%M UTC")
                )
                matches.append(item)
                fresh += 1
            statuses.append({
                "source": name,
                "status": "ok",
                "items_checked": len(records),
                "matches": relevant,
            })
        except Exception as exc:
            statuses.append({
                "source": name,
                "status": "error",
                "error": str(exc)[:240],
            })
            if logger:
                logger(f"RSS {name}: {str(exc)[:180]}")

    def sort_key(item: dict):
        return item.get("published") or ""

    matches.sort(key=sort_key, reverse=True)
    return matches[:max_alerts], statuses


def format_deal_alert(items: list[dict]) -> str:
    """Build Telegram HTML; make clear these are unverified leads, not live fares."""
    lines = [
        "🧭 <b>Posible oferta de vuelo a Argentina</b>",
        "<i>Publicación detectada; precio, fechas, equipaje y disponibilidad aún deben verificarse.</i>",
    ]
    for item in items:
        title = html.escape(item.get("title", "Oferta sin título"))
        source = html.escape(item.get("source", "Fuente RSS"))
        date_label = html.escape(item.get("age_warning", "Fecha no indicada"))
        url = html.escape(item.get("url", ""), quote=True)
        summary = html.escape((item.get("summary") or "")[:220])
        lines.append(
            f"\n<b>{title}</b>\n"
            f"{source} · {date_label}\n"
            f'<a href="{url}">Abrir publicación</a>'
            + (f"\n{summary}" if summary else "")
        )
    return "\n".join(lines)
