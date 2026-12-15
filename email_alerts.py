"""Read provider price-alert emails from a dedicated Gmail inbox.

The client uses IMAP over TLS, selects INBOX read-only, fetches only headers
and the first plain-text/HTML MIME part with BODY.PEEK, and never downloads
attachments, marks messages read, deletes, moves, or sends email.

Credentials are read from environment variables or the operating-system
credential store. They are never read from config.json or committed to Git.
"""
from __future__ import annotations

import hashlib
import html
import imaplib
import json
import os
import re
import ssl
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from pathlib import Path

from deal_sources import _plain_text, is_relevant_flight_deal

IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
IMAP_TIMEOUT_SECONDS = 20
MAX_MESSAGES_PER_POLL = 30
MAX_BODY_BYTES = 8192
KEYRING_SERVICE = "flight-monitor-imap"
ALLOWED_IMAP_HOSTS = {"imap.gmail.com"}
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def load_credentials() -> tuple[str, str]:
    """Get credentials from process environment or Windows/macOS keyring."""
    username = os.environ.get("FLIGHT_IMAP_USERNAME", "").strip()
    password = os.environ.get("FLIGHT_IMAP_PASSWORD", "")
    if username and password:
        return username, password

    try:
        import keyring
        stored_username = keyring.get_password(KEYRING_SERVICE, "username") or ""
        stored_password = (
            keyring.get_password(KEYRING_SERVICE, stored_username)
            if stored_username else None
        ) or ""
        if stored_username and stored_password:
            return stored_username.strip(), stored_password
    except Exception:
        # Never log keyring errors; they may contain backend details.
        pass
    return "", ""


def _fetch_literal(connection, uid: bytes, section: str) -> bytes:
    """Fetch one named IMAP section, never the whole RFC822 message."""
    status, data = connection.uid("fetch", uid, f"({section})")
    if status != "OK":
        raise RuntimeError("IMAP section fetch failed")
    for item in data or []:
        if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes):
            return item[1]
    return b""


def _decode_part(headers: bytes, body: bytes) -> str:
    """Decode a fetched text MIME part; no MIME attachment is accepted."""
    message = BytesParser(policy=policy.default).parsebytes(headers + b"\r\n" + body)
    if message.get_content_disposition() == "attachment" or message.get_filename():
        return ""
    if message.get_content_maintype() != "text":
        return ""
    try:
        payload = message.get_content()
    except Exception:
        raw = message.get_payload(decode=True) or b""
        charset = message.get_content_charset() or "utf-8"
        payload = raw.decode(charset, errors="replace")
    if isinstance(payload, bytes):
        payload = payload.decode(message.get_content_charset() or "utf-8", errors="replace")
    if message.get_content_subtype() == "html":
        return _plain_text(payload)
    return re.sub(r"\s+", " ", str(payload)).strip()


def read_message_text(connection, uid: bytes, allowed_senders: set[str] | None = None) -> dict | None:
    """Read allowlist-checkable headers and one safe text part for a message.

    Multipart messages are accepted only when their first MIME part is
    text/plain or text/html and is not an attachment. Nested MIME structures
    are skipped rather than risking a fetch of an attachment.
    """
    header_section = (
        "BODY.PEEK[HEADER.FIELDS "
        "(FROM SUBJECT DATE MESSAGE-ID CONTENT-TYPE CONTENT-DISPOSITION CONTENT-TRANSFER-ENCODING)]"
    )
    header_bytes = _fetch_literal(connection, uid, header_section)
    if not header_bytes:
        return None

    headers = BytesParser(policy=policy.default).parsebytes(header_bytes)
    sender = parseaddr(str(headers.get("From", "")))[1].strip().casefold()
    subject = str(headers.get("Subject", "")).strip()
    date_header = str(headers.get("Date", "")).strip()
    message_id = str(headers.get("Message-ID", "")).strip()
    root_type = headers.get_content_type().casefold()

    header_record = {
        "sender": sender,
        "subject": subject,
        "date": date_header,
        "message_id": message_id,
        "uid": uid.decode("ascii", errors="ignore"),
    }
    # Reject senders from headers alone. Do not fetch any message body for
    # addresses that have not been explicitly allowlisted.
    if allowed_senders is not None and sender not in allowed_senders:
        return {**header_record, "body": "", "authorized": False}

    if headers.get_content_disposition() == "attachment" or headers.get_filename():
        return None

    if root_type.startswith("multipart/"):
        part_headers = _fetch_literal(connection, uid, "BODY.PEEK[1.MIME]")
        if not part_headers:
            return None
        part_meta = BytesParser(policy=policy.default).parsebytes(part_headers)
        if (
            part_meta.get_content_maintype() != "text"
            or part_meta.get_content_disposition() == "attachment"
            or part_meta.get_filename()
        ):
            return None
        body_section = f"BODY.PEEK[1]<0.{MAX_BODY_BYTES}>"
        raw_body = _fetch_literal(connection, uid, body_section)
        body = _decode_part(part_headers, raw_body)
    elif root_type in {"text/plain", "text/html"}:
        raw_body = _fetch_literal(connection, uid, f"BODY.PEEK[TEXT]<0.{MAX_BODY_BYTES}>")
        body = _decode_part(header_bytes, raw_body)
    else:
        return None

    return {
        **header_record,
        "body": body[:1600],
        "authorized": True,
    }


def _identity_id(username: str, uid_validity: str, uid: str) -> str:
    material = f"{username.casefold()}|{uid_validity}|{uid}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _load_seen(path: Path) -> set[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return set(data.get("seen_ids", [])) if isinstance(data, dict) else set()
    except (OSError, ValueError, TypeError):
        return set()


def mark_email_items_seen(path: Path, identifiers: list[str]) -> None:
    seen = _load_seen(path)
    seen.update(value for value in identifiers if value)
    path.write_text(
        json.dumps({"seen_ids": sorted(seen)[-5000:]}, indent=2),
        encoding="utf-8",
    )


def poll_email_alerts(config: dict, state_path: Path, logger=None) -> tuple[list[dict], list[str], dict]:
    """Poll a dedicated Gmail inbox read-only for route-related price alerts.

    Exact sender addresses must be explicitly allowlisted in config. Nonmatching
    messages from those senders are marked locally as processed. Matching items
    are returned unmarked and should be marked seen only after Telegram accepts
    the notification.
    """
    allowed_senders = {
        str(value).strip().casefold()
        for value in config.get("imap_allowed_senders", [])
        if str(value).strip()
    }
    if not config.get("imap_alerts_enabled", False):
        return [], [], {"status": "disabled", "reason": "IMAP alerts are disabled"}
    if not allowed_senders:
        return [], [], {"status": "disabled", "reason": "No approved sender addresses"}
    if IMAP_HOST not in ALLOWED_IMAP_HOSTS:
        return [], [], {"status": "disabled", "reason": "IMAP host is not allowlisted"}

    username, password = load_credentials()
    if not username or not password:
        return [], [], {"status": "needs_credentials", "reason": "No local IMAP credentials found"}

    lookback_days = max(1, min(30, int(config.get("imap_lookback_days", 14))))
    max_messages = max(1, min(MAX_MESSAGES_PER_POLL, int(
        config.get("imap_max_messages_per_poll", MAX_MESSAGES_PER_POLL)
    )))
    since_date = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%d-%b-%Y")
    seen = _load_seen(state_path)
    processed_ids: list[str] = []
    matches: list[dict] = []
    status = {"status": "ok", "checked": 0, "matches": 0, "skipped": 0}

    connection = None
    try:
        connection = imaplib.IMAP4_SSL(
            IMAP_HOST,
            IMAP_PORT,
            ssl_context=ssl.create_default_context(),
            timeout=IMAP_TIMEOUT_SECONDS,
        )
        connection.login(username, password)
        select_status, _ = connection.select("INBOX", readonly=True)
        if select_status != "OK":
            raise RuntimeError("Could not select INBOX in read-only mode")

        validity_data = connection.response("UIDVALIDITY")
        uid_validity = "unknown"
        if validity_data and len(validity_data) > 1 and validity_data[1]:
            raw_validity = validity_data[1][0]
            uid_validity = raw_validity.decode("ascii", errors="ignore") if isinstance(raw_validity, bytes) else str(raw_validity)

        search_status, search_data = connection.uid("search", None, "SINCE", since_date)
        if search_status != "OK":
            raise RuntimeError("IMAP message search failed")

        uids = (search_data[0] or b"").split() if search_data else []
        for uid in uids[-max_messages:]:
            status["checked"] += 1
            uid_text = uid.decode("ascii", errors="ignore")
            identifier = _identity_id(username, uid_validity, uid_text)
            if identifier in seen:
                continue

            try:
                message = read_message_text(connection, uid, allowed_senders)
            except Exception:
                status["skipped"] += 1
                processed_ids.append(identifier)
                continue

            if not message or not message["sender"]:
                status["skipped"] += 1
                processed_ids.append(identifier)
                continue

            if not message.get("authorized", True):
                status["skipped"] += 1
                processed_ids.append(identifier)
                continue

            if not is_relevant_flight_deal({"title": message["subject"], "summary": message["body"]}):
                processed_ids.append(identifier)
                continue

            matches.append({
                "id": identifier,
                "sender": message["sender"],
                "subject": message["subject"][:240],
                "date": message["date"][:100],
                "preview": message["body"][:500],
            })

        status["matches"] = len(matches)
        # Messages that do not match the filters need not be scanned again.
        if processed_ids:
            mark_email_items_seen(state_path, processed_ids)
    except Exception as exc:
        status = {"status": "error", "reason": type(exc).__name__}
        if logger:
            logger("IMAP: conexión o lectura fallida; revisa la cuenta y la configuración local.")
    finally:
        if connection is not None:
            try:
                connection.logout()
            except Exception:
                pass

    return matches[:10], [item["id"] for item in matches[:10]], status


def format_email_alert(items: list[dict]) -> str:
    """Create a safe Telegram alert; strip URLs and do not forward full emails."""
    lines = [
        "📨 <b>Alerta de precio recibida por correo</b>",
        "<i>El aviso original debe comprobarse en la cuenta dedicada. No se descargaron adjuntos ni se abrieron enlaces.</i>",
    ]
    for item in items:
        sender = html.escape(item.get("sender", ""))
        subject = html.escape(item.get("subject", "Aviso de vuelo"))
        date_label = html.escape(item.get("date", ""))
        preview = URL_RE.sub("[enlace omitido]", item.get("preview", "") or "")
        preview = html.escape(preview[:350])
        lines.append(
            f"\n<b>{subject}</b>\n"
            f"{sender} · {date_label}"
            + (f"\n{preview}" if preview else "")
        )
    return "\n".join(lines)
