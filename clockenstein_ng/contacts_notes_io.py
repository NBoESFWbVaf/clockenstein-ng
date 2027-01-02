"""vCard-3.0/4.0-Import/Export, Markdown-Notizen, CardDAV- und Nextcloud-Notes-Sync (nur stdlib)."""

from __future__ import annotations

import base64
import json
import quopri
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .sync import (
    DAV_NS,
    DEFAULT_TIMEOUT_SECONDS,
    MAX_HTTP_RESPONSE_BYTES,
    SyncError,
    load_source_password,
    validate_remote_url,
)

CARDDAV_NS = "urn:ietf:params:xml:ns:carddav"
CS_NS = "http://calendarserver.org/ns/"
MAX_IMPORT_BYTES = 10 * 1024 * 1024  # 10 MB Schutzgrenze

_CHECKBOX_RE = re.compile(r"^(\s*[-*+]\s+)\[([ xX])\](\s*.*)$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_COMPACT_DATE_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sanitize_safe_url(raw_url: str | None) -> str:
    """Erlaubt ausschließlich sichere Link-Schemata (https, http, mailto)."""
    if not raw_url:
        return ""
    cleaned = str(raw_url).strip()
    if not cleaned:
        return ""
    parsed = urllib.parse.urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme in ("https", "http") and parsed.netloc:
        return cleaned
    if scheme == "mailto" and parsed.path and "@" in parsed.path:
        return cleaned
    return ""


def _read_bounded_bytes(path: Path, max_bytes: int = MAX_IMPORT_BYTES) -> bytes:
    size = path.stat().st_size
    if size > max_bytes:
        raise ValueError(f"Datei überschreitet das Sicherheitslimit von {max_bytes // (1024 * 1024)} MB.")
    return path.read_bytes()


def _decode_text_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# ----------------------------------------------------------------------
# VCARD 3.0 / 4.0 PARSER & EXPORTER
# ----------------------------------------------------------------------
def _unfold_vcard_lines(text: str) -> list[str]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    unfolded: list[str] = []
    for raw_line in normalized.split("\n"):
        if raw_line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += raw_line[1:]
        else:
            unfolded.append(raw_line)
    return unfolded


def _unescape_vcard_value(val: str) -> str:
    out: list[str] = []
    i = 0
    length = len(val)
    while i < length:
        ch = val[i]
        if ch == "\\" and i + 1 < length:
            nxt = val[i + 1]
            if nxt in ("n", "N"):
                out.append("\n")
            elif nxt in (",", ";", "\\"):
                out.append(nxt)
            else:
                out.append(nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _escape_vcard_value(val: str) -> str:
    return (
        val.replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def _split_vcard_escaped(val: str, sep: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    escaped = False
    for ch in val:
        if escaped:
            buf.append("\\" + ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == sep:
            parts.append(_unescape_vcard_value("".join(buf)))
            buf = []
        else:
            buf.append(ch)
    if escaped:
        buf.append("\\")
    parts.append(_unescape_vcard_value("".join(buf)))
    return parts


def _fold_vcard_line(line: str) -> str:
    # RFC 6350: Zeilen auf 75 Oktette begrenzen, Fortsetzung mit CRLF + Leerzeichen
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return line
    chunks: list[str] = []
    current = ""
    limit = 75
    for ch in line:
        ch_len = len(ch.encode("utf-8"))
        if len(current.encode("utf-8")) + ch_len > limit:
            chunks.append(current)
            current = " " + ch
            limit = 75
        else:
            current += ch
    if current:
        chunks.append(current)
    return "\r\n".join(chunks)


def _parse_vcard_params(raw_header: str) -> tuple[str, dict[str, list[str]]]:
    segments = raw_header.split(";")
    prop_name = segments[0].strip().upper()
    if "." in prop_name:
        prop_name = prop_name.split(".", 1)[1]
    params: dict[str, list[str]] = {}
    for seg in segments[1:]:
        seg = seg.strip()
        if not seg:
            continue
        if "=" in seg:
            k, v = seg.split("=", 1)
            key = k.strip().upper()
            values = [part.strip().strip('"').upper() for part in v.split(",") if part.strip()]
            params.setdefault(key, []).extend(values)
        else:
            params.setdefault("TYPE", []).append(seg.upper())
    return prop_name, params


def _normalize_bday(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        return ""
    if "T" in cleaned:
        cleaned = cleaned.split("T", 1)[0]
    if _ISO_DATE_RE.match(cleaned):
        return cleaned
    m = _COMPACT_DATE_RE.match(cleaned)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return ""


def _map_email_type(types: list[str]) -> str:
    if "WORK" in types:
        return "work"
    if "HOME" in types:
        return "home"
    return "other"


def _map_phone_type(types: list[str]) -> str:
    if "CELL" in types or "MOBILE" in types:
        return "mobile"
    if "WORK" in types:
        return "work"
    if "HOME" in types:
        return "home"
    return "other"


def _map_address_type(types: list[str]) -> str:
    if "WORK" in types:
        return "work"
    if "HOME" in types:
        return "home"
    return "other"


def parse_vcards(text: str, *, source_id: str = "csrc_local") -> list[dict[str, Any]]:
    """Parst ein oder mehrere vCard 3.0/4.0-Objekte in das clockenstein-ng-Kontaktschema."""
    lines = _unfold_vcard_lines(text)
    contacts: list[dict[str, Any]] = []
    in_card = False
    card_lines: list[str] = []

    for line in lines:
        upper = line.strip().upper()
        if upper == "BEGIN:VCARD":
            in_card = True
            card_lines = []
            continue
        if upper == "END:VCARD" and in_card:
            in_card = False
            parsed = _parse_single_vcard(card_lines, source_id=source_id)
            if parsed is not None:
                contacts.append(parsed)
            card_lines = []
            continue
        if in_card and line.strip():
            card_lines.append(line)

    return contacts


def _parse_single_vcard(lines: list[str], *, source_id: str) -> dict[str, Any] | None:
    uid = ""
    first_name = ""
    last_name = ""
    display_name = ""
    organization = ""
    job_title = ""
    emails: list[dict[str, str]] = []
    phones: list[dict[str, str]] = []
    addresses: list[dict[str, str]] = []
    birthday = ""
    website = ""
    groups: list[str] = []
    notes = ""
    favorite = False

    for line in lines:
        if ":" not in line:
            continue
        header, raw_value = line.split(":", 1)
        prop, params = _parse_vcard_params(header)
        value = raw_value
        if "QUOTED-PRINTABLE" in params.get("ENCODING", []):
            try:
                value = quopri.decodestring(raw_value.encode("utf-8", errors="ignore")).decode("utf-8", errors="replace")
            except Exception:
                value = raw_value

        types = params.get("TYPE", [])

        if prop == "UID":
            uid = _unescape_vcard_value(value).strip()
        elif prop == "FN":
            display_name = _unescape_vcard_value(value).strip()
        elif prop == "N":
            parts = _split_vcard_escaped(value, ";")
            if len(parts) >= 1 and parts[0].strip():
                last_name = parts[0].strip()
            if len(parts) >= 2 and parts[1].strip():
                first_name = parts[1].strip()
        elif prop == "ORG":
            parts = [p.strip() for p in _split_vcard_escaped(value, ";") if p.strip()]
            organization = " – ".join(parts)
        elif prop == "TITLE":
            job_title = _unescape_vcard_value(value).strip()
        elif prop == "EMAIL":
            email_val = _unescape_vcard_value(value).strip()
            if email_val:
                emails.append({"type": _map_email_type(types), "value": email_val})
        elif prop == "TEL":
            phone_val = _unescape_vcard_value(value).strip()
            if phone_val:
                phones.append({"type": _map_phone_type(types), "value": phone_val})
        elif prop == "ADR":
            parts = _split_vcard_escaped(value, ";")
            # RFC 6350: po_box;ext;street;city;region;postal;country
            while len(parts) < 7:
                parts.append("")
            street = parts[2].strip()
            city = parts[3].strip()
            postal = parts[5].strip()
            country = parts[6].strip()
            if any((street, city, postal, country)):
                addresses.append(
                    {
                        "type": _map_address_type(types),
                        "street": street,
                        "postal_code": postal,
                        "city": city,
                        "country": country,
                    }
                )
        elif prop == "BDAY":
            birthday = _normalize_bday(_unescape_vcard_value(value))
        elif prop == "URL":
            safe = sanitize_safe_url(_unescape_vcard_value(value))
            if safe and not website:
                website = safe
        elif prop == "CATEGORIES":
            for cat in _split_vcard_escaped(value, ","):
                cleaned = cat.strip()
                if cleaned and cleaned not in groups:
                    groups.append(cleaned)
        elif prop == "NOTE":
            note_val = _unescape_vcard_value(value).strip()
            if note_val:
                notes = f"{notes}\n{note_val}".strip() if notes else note_val
        elif prop == "X-CLOCKENSTEIN-FAVORITE":
            favorite = value.strip().lower() in ("1", "true", "yes")

    if not display_name:
        display_name = f"{first_name} {last_name}".strip() or organization or (emails[0]["value"] if emails else "")
    if not display_name:
        return None

    if not first_name and not last_name and " " in display_name:
        tokens = display_name.split()
        first_name = tokens[0]
        last_name = " ".join(tokens[1:])
    elif not first_name and not last_name:
        first_name = display_name

    now_iso = _now_iso()
    return {
        "id": f"cnt_{uuid.uuid4().hex[:10]}",
        "source_id": source_id,
        "uid": uid or f"clockenstein-cnt-{uuid.uuid4().hex}@local",
        "first_name": first_name,
        "last_name": last_name,
        "display_name": display_name,
        "organization": organization,
        "job_title": job_title,
        "emails": emails,
        "phones": phones,
        "addresses": addresses,
        "birthday": birthday,
        "website": website,
        "groups": groups,
        "notes": notes,
        "favorite": favorite,
        "created_at": now_iso,
        "updated_at": now_iso,
    }


def export_contact_vcard(contact: dict[str, Any]) -> str:
    """Serialisiert einen Kontakt als RFC-konforme vCard 3.0 (kompatibel mit Nextcloud/Android/iOS)."""
    uid = str(contact.get("uid") or f"clockenstein-cnt-{contact.get('id', uuid.uuid4().hex)}@local").strip()
    first = str(contact.get("first_name") or "").strip()
    last = str(contact.get("last_name") or "").strip()
    display = str(contact.get("display_name") or f"{first} {last}".strip() or "Kontakt").strip()

    lines = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"PRODID:-//clockenstein-ng//{__version__}//DE",
        f"UID:{_escape_vcard_value(uid)}",
        f"FN:{_escape_vcard_value(display)}",
        f"N:{_escape_vcard_value(last)};{_escape_vcard_value(first)};;;",
    ]

    org = str(contact.get("organization") or "").strip()
    if org:
        lines.append(f"ORG:{_escape_vcard_value(org)}")

    title = str(contact.get("job_title") or "").strip()
    if title:
        lines.append(f"TITLE:{_escape_vcard_value(title)}")

    for item in contact.get("emails") or []:
        val = str(item.get("value") or "").strip()
        if not val:
            continue
        t = str(item.get("type") or "other").upper()
        type_str = "INTERNET,WORK" if t == "WORK" else ("INTERNET,HOME" if t == "HOME" else "INTERNET")
        lines.append(f"EMAIL;TYPE={type_str}:{_escape_vcard_value(val)}")

    for item in contact.get("phones") or []:
        val = str(item.get("value") or "").strip()
        if not val:
            continue
        t = str(item.get("type") or "other").upper()
        type_map = {"MOBILE": "CELL,VOICE", "WORK": "WORK,VOICE", "HOME": "HOME,VOICE"}
        type_str = type_map.get(t, "VOICE")
        lines.append(f"TEL;TYPE={type_str}:{_escape_vcard_value(val)}")

    for addr in contact.get("addresses") or []:
        street = str(addr.get("street") or "").strip()
        postal = str(addr.get("postal_code") or "").strip()
        city = str(addr.get("city") or "").strip()
        country = str(addr.get("country") or "").strip()
        if not any((street, postal, city, country)):
            continue
        t = str(addr.get("type") or "home").upper()
        type_str = "WORK" if t == "WORK" else ("HOME" if t == "HOME" else "POSTAL")
        lines.append(
            f"ADR;TYPE={type_str}:;;{_escape_vcard_value(street)};{_escape_vcard_value(city)};;"
            f"{_escape_vcard_value(postal)};{_escape_vcard_value(country)}"
        )

    bday = _normalize_bday(str(contact.get("birthday") or ""))
    if bday:
        lines.append(f"BDAY:{bday}")

    website = sanitize_safe_url(str(contact.get("website") or ""))
    if website:
        lines.append(f"URL:{_escape_vcard_value(website)}")

    groups = [str(g).strip() for g in (contact.get("groups") or []) if str(g).strip()]
    if groups:
        escaped_groups = ",".join(_escape_vcard_value(g) for g in groups)
        lines.append(f"CATEGORIES:{escaped_groups}")

    notes = str(contact.get("notes") or "").strip()
    if notes:
        lines.append(f"NOTE:{_escape_vcard_value(notes)}")

    if contact.get("favorite"):
        lines.append("X-CLOCKENSTEIN-FAVORITE:TRUE")

    rev = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines.append(f"REV:{rev}")
    lines.append("END:VCARD")
    return "\r\n".join(_fold_vcard_line(ln) for ln in lines) + "\r\n"


def export_contacts_vcard(contacts: list[dict[str, Any]]) -> str:
    return "".join(export_contact_vcard(c) for c in contacts)


def import_vcard_file(path: str | Path, *, source_id: str = "csrc_local") -> list[dict[str, Any]]:
    raw = _read_bounded_bytes(Path(path))
    return parse_vcards(_decode_text_bytes(raw), source_id=source_id)


def export_vcard_file(path: str | Path, contacts: list[dict[str, Any]]) -> None:
    target = Path(path)
    target.write_text(export_contacts_vcard(contacts), encoding="utf-8")


# ----------------------------------------------------------------------
# MARKDOWN + FRONTMATTER PARSER, EXPORTER & CHECKLIST-HELFER
# ----------------------------------------------------------------------
def parse_markdown_note(
    raw_text: str,
    *,
    fallback_title: str = "Importierte Notiz",
    source_id: str = "nsrc_local",
) -> dict[str, Any]:
    """Parst eine Markdown-Datei inkl. optionalem YAML-Frontmatter in eine Notiz."""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    title = fallback_title.strip() or "Importierte Notiz"
    category = "Allgemein"
    tags: list[str] = []
    journal_date = ""
    linked_event_id = ""
    pinned = False
    favorite = False
    body = normalized

    if normalized.startswith("---\n"):
        end_idx = normalized.find("\n---\n", 4)
        if end_idx != -1:
            fm_block = normalized[4:end_idx]
            body = normalized[end_idx + 5 :].lstrip("\n")
            for fm_line in fm_block.splitlines():
                if ":" not in fm_line:
                    continue
                k, v = fm_line.split(":", 1)
                key = k.strip().lower()
                val = v.strip().strip('"').strip("'")
                if key == "title" and val:
                    title = val
                elif key == "category" and val:
                    category = val
                elif key == "tags":
                    raw_tags = v.strip().strip("[]")
                    parsed_tags = [t.strip().strip('"').strip("'") for t in raw_tags.split(",") if t.strip()]
                    tags = [t for t in parsed_tags if t]
                elif key in ("journal_date", "journaldate", "date"):
                    if _ISO_DATE_RE.match(val):
                        journal_date = val
                elif key in ("linked_event_id", "linkedeventid"):
                    linked_event_id = val
                elif key == "pinned":
                    pinned = val.lower() in ("true", "1", "yes")
                elif key == "favorite":
                    favorite = val.lower() in ("true", "1", "yes")

    # Falls kein Frontmatter-Titel gesetzt, erste H1-Überschrift heranziehen
    if title == fallback_title:
        for line in body.splitlines():
            stripped = line.strip()
            if stripped.startswith("# "):
                h1 = stripped[2:].strip()
                if h1:
                    title = h1
                break

    now_iso = _now_iso()
    return {
        "id": f"note_{uuid.uuid4().hex[:10]}",
        "source_id": source_id,
        "title": title,
        "content": body,
        "category": category,
        "tags": tags,
        "pinned": pinned,
        "favorite": favorite,
        "journal_date": journal_date,
        "linked_event_id": linked_event_id,
        "created_at": now_iso,
        "updated_at": now_iso,
    }


def export_markdown_note(note: dict[str, Any], *, include_frontmatter: bool = True) -> str:
    title = str(note.get("title") or "Notiz").replace('"', "'")
    category = str(note.get("category") or "Allgemein").replace('"', "'")
    tags = [str(t).strip() for t in (note.get("tags") or []) if str(t).strip()]
    journal_date = str(note.get("journal_date") or "").strip()
    pinned = bool(note.get("pinned", False))
    favorite = bool(note.get("favorite", False))
    body = str(note.get("content") or "")

    if not include_frontmatter:
        return body

    fm_lines = [
        "---",
        f'title: "{title}"',
        f'category: "{category}"',
    ]
    if tags:
        fm_lines.append("tags: [" + ", ".join(f'"{t}"' for t in tags) + "]")
    if journal_date:
        fm_lines.append(f'journal_date: "{journal_date}"')
    if pinned:
        fm_lines.append("pinned: true")
    if favorite:
        fm_lines.append("favorite: true")
    fm_lines.append("---")
    return "\n".join(fm_lines) + "\n\n" + body


def import_markdown_file(path: str | Path, *, source_id: str = "nsrc_local") -> dict[str, Any]:
    p = Path(path)
    raw = _read_bounded_bytes(p)
    return parse_markdown_note(_decode_text_bytes(raw), fallback_title=p.stem, source_id=source_id)


def export_markdown_file(path: str | Path, note: dict[str, Any]) -> None:
    Path(path).write_text(export_markdown_note(note, include_frontmatter=True), encoding="utf-8")


def toggle_markdown_checkbox(content: str, line_index: int) -> str:
    """Schaltet eine Markdown-Checkbox (- [ ] <-> - [x]) an der angegebenen Zeilennummer um."""
    lines = content.replace("\r\n", "\n").split("\n")
    if line_index < 0 or line_index >= len(lines):
        return content
    m = _CHECKBOX_RE.match(lines[line_index])
    if not m:
        return content
    prefix, state, rest = m.group(1), m.group(2), m.group(3)
    new_state = " " if state.lower() == "x" else "x"
    lines[line_index] = f"{prefix}[{new_state}]{rest}"
    return "\n".join(lines)


def count_markdown_checklist(content: str) -> tuple[int, int]:
    """Gibt (erledigt, gesamt) für alle Markdown-Checkboxen im Text zurück."""
    done = 0
    total = 0
    for line in content.replace("\r\n", "\n").split("\n"):
        m = _CHECKBOX_RE.match(line)
        if m:
            total += 1
            if m.group(2).lower() == "x":
                done += 1
    return done, total


_MD_FENCE_LINE_RE = re.compile(r"(?m)^\s*(?:```|~~~)[^\n]*$")
_MD_REF_DEF_LINE_RE = re.compile(r"(?m)^\s*\[[^\]]+\]:\s+\S+.*$")
_MD_TABLE_SEP_LINE_RE = re.compile(r"(?m)^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")
_MD_CALLOUT_LINE_RE = re.compile(r"(?im)^\s*>\s*\[!(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*")
_MD_CHECKBOX_PREFIX_RE = re.compile(r"(?m)^\s*[-*+]\s+\[[ xX]\]\s*")
_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]+\)")
_MD_INLINE_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_FOOTNOTE_RE = re.compile(r"\[\^[^\]]+\]:?")
_MD_INLINE_TAG_RE = re.compile(r"</?(?:details|summary|mark|u|sup|sub|kbd|br)\s*/?>", re.IGNORECASE)


def count_markdown_words(content: str) -> int:
    """Zählt echte Wörter im Markdown-Text ohne reine Syntax-Tokens (##, -, [ ], >, ---, Tabellen)."""
    if not content or not content.strip():
        return 0
    cleaned = content.replace("\r\n", "\n")
    cleaned = _MD_FENCE_LINE_RE.sub(" ", cleaned)
    cleaned = _MD_REF_DEF_LINE_RE.sub(" ", cleaned)
    cleaned = _MD_TABLE_SEP_LINE_RE.sub(" ", cleaned)
    cleaned = _MD_CALLOUT_LINE_RE.sub(" ", cleaned)
    cleaned = _MD_CHECKBOX_PREFIX_RE.sub(" ", cleaned)
    cleaned = _MD_IMAGE_RE.sub(r"\1", cleaned)
    cleaned = _MD_INLINE_LINK_RE.sub(r"\1", cleaned)
    cleaned = _MD_FOOTNOTE_RE.sub(" ", cleaned)
    cleaned = _MD_INLINE_TAG_RE.sub(" ", cleaned)
    return sum(1 for tok in cleaned.split() if any(ch.isalnum() for ch in tok))


# ----------------------------------------------------------------------
# HTTP-BASISHELFER FÜR CARDDAV & NEXTCLOUD NOTES
# ----------------------------------------------------------------------
def _basic_auth_header(username: str, password: str) -> str:
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def _http_request(
    url: str,
    *,
    method: str = "GET",
    username: str = "",
    password: str = "",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[int, dict[str, str], bytes]:
    clean_url = validate_remote_url(url)
    req_headers: dict[str, str] = {
        "User-Agent": f"clockenstein-ng/{__version__}",
    }
    if username or password:
        req_headers["Authorization"] = _basic_auth_header(username, password)
    if headers:
        req_headers.update(headers)

    req = urllib.request.Request(clean_url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            data = resp.read(MAX_HTTP_RESPONSE_BYTES + 1)
            if len(data) > MAX_HTTP_RESPONSE_BYTES:
                raise SyncError("Serverantwort überschreitet das Sicherheitslimit von 10 MB.")
            return status, resp_headers, data
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise SyncError(
                f"Anmeldung fehlgeschlagen (HTTP {exc.code}). Bitte Benutzername und App-Passwort prüfen.",
                is_auth_error=True,
            ) from exc
        if exc.code == 404:
            raise SyncError(f"Endpunkt nicht gefunden (HTTP 404): {clean_url}") from exc
        if exc.code == 412:
            raise SyncError("Konflikt auf dem Server (ETag veraltet, HTTP 412). Bitte erneut synchronisieren.") from exc
        raise SyncError(f"Serverfehler (HTTP {exc.code}): {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise SyncError(f"Server nicht erreichbar: {exc.reason}", is_network_error=True) from exc
    except TimeoutError as exc:
        raise SyncError("Zeitüberschreitung bei der Serververbindung.", is_network_error=True) from exc


def _xml_find_text(elem: ET.Element, tag: str) -> str:
    node = elem.find(tag)
    if node is not None and node.text:
        return node.text.strip()
    return ""


def _resolve_href(base_url: str, href: str) -> str:
    return urllib.parse.urljoin(base_url, href.strip())


# ----------------------------------------------------------------------
# CARDDAV ZWEI-WEGE-SYNCHRONISATION (NEXTCLOUD / STANDARD-CARDDAV)
# ----------------------------------------------------------------------
def discover_carddav_addressbooks(
    server_url: str,
    username: str,
    password: str,
) -> list[dict[str, Any]]:
    """Erkennt CardDAV-Adressbücher automatisch (inkl. Nextcloud /remote.php/dav/)."""
    base = validate_remote_url(server_url).rstrip("/")
    candidates = [base]
    parsed = urllib.parse.urlsplit(base)
    root = f"{parsed.scheme}://{parsed.netloc}"
    if "/remote.php/dav" not in base:
        candidates.append(f"{base}/remote.php/dav")
        candidates.append(f"{root}/.well-known/carddav")
        if username:
            encoded_user = urllib.parse.quote(username, safe="")
            candidates.append(f"{base}/remote.php/dav/addressbooks/users/{encoded_user}/")

    propfind_principal = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav">'
        "<d:prop><d:current-user-principal/><c:addressbook-home-set/><d:resourcetype/><d:displayname/></d:prop>"
        "</d:propfind>"
    ).encode("utf-8")

    home_url = ""
    direct_books: list[dict[str, Any]] = []
    last_error: Exception | None = None

    for candidate in candidates:
        try:
            _, _, data = _http_request(
                candidate,
                method="PROPFIND",
                username=username,
                password=password,
                headers={"Depth": "0", "Content-Type": "application/xml; charset=utf-8"},
                body=propfind_principal,
            )
            tree = ET.fromstring(data)
            for resp in tree.findall(f"{{{DAV_NS}}}response"):
                href = _xml_find_text(resp, f"{{{DAV_NS}}}href")
                for propstat in resp.findall(f"{{{DAV_NS}}}propstat"):
                    prop = propstat.find(f"{{{DAV_NS}}}prop")
                    if prop is None:
                        continue
                    rtype = prop.find(f"{{{DAV_NS}}}resourcetype")
                    if rtype is not None and rtype.find(f"{{{CARDDAV_NS}}}addressbook") is not None:
                        direct_books.append(
                            {
                                "name": _xml_find_text(prop, f"{{{DAV_NS}}}displayname") or "Adressbuch",
                                "remote_url": _resolve_href(candidate, href) if href else candidate,
                            }
                        )
                    home_node = prop.find(f"{{{CARDDAV_NS}}}addressbook-home-set/{{{DAV_NS}}}href")
                    if home_node is not None and home_node.text:
                        home_url = _resolve_href(candidate, home_node.text)
                    principal_node = prop.find(f"{{{DAV_NS}}}current-user-principal/{{{DAV_NS}}}href")
                    if not home_url and principal_node is not None and principal_node.text:
                        principal_url = _resolve_href(candidate, principal_node.text)
                        _, _, p_data = _http_request(
                            principal_url,
                            method="PROPFIND",
                            username=username,
                            password=password,
                            headers={"Depth": "0", "Content-Type": "application/xml; charset=utf-8"},
                            body=propfind_principal,
                        )
                        p_tree = ET.fromstring(p_data)
                        p_home = p_tree.find(f".//{{{CARDDAV_NS}}}addressbook-home-set/{{{DAV_NS}}}href")
                        if p_home is not None and p_home.text:
                            home_url = _resolve_href(principal_url, p_home.text)
            if direct_books:
                return direct_books
            if home_url:
                break
        except SyncError as exc:
            last_error = exc
            if exc.is_auth_error:
                raise
        except Exception as exc:
            last_error = exc

    if not home_url:
        if last_error:
            raise SyncError(str(last_error))
        raise SyncError("Es konnte kein CardDAV-Adressbuch auf diesem Server gefunden werden.")

    list_body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav" '
        'xmlns:cs="http://calendarserver.org/ns/">'
        "<d:prop><d:displayname/><d:resourcetype/><cs:getctag/></d:prop>"
        "</d:propfind>"
    ).encode("utf-8")

    _, _, home_data = _http_request(
        home_url,
        method="PROPFIND",
        username=username,
        password=password,
        headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
        body=list_body,
    )
    home_tree = ET.fromstring(home_data)
    books: list[dict[str, Any]] = []
    for resp in home_tree.findall(f"{{{DAV_NS}}}response"):
        href = _xml_find_text(resp, f"{{{DAV_NS}}}href")
        if not href:
            continue
        for propstat in resp.findall(f"{{{DAV_NS}}}propstat"):
            status_text = _xml_find_text(propstat, f"{{{DAV_NS}}}status")
            if status_text and "200" not in status_text:
                continue
            prop = propstat.find(f"{{{DAV_NS}}}prop")
            if prop is None:
                continue
            rtype = prop.find(f"{{{DAV_NS}}}resourcetype")
            if rtype is not None and rtype.find(f"{{{CARDDAV_NS}}}addressbook") is not None:
                full_url = _resolve_href(home_url, href)
                display = _xml_find_text(prop, f"{{{DAV_NS}}}displayname") or Path(href.rstrip("/")).name or "Kontakte"
                ctag = _xml_find_text(prop, f"{{{CS_NS}}}getctag")
                books.append({"name": display, "remote_url": full_url, "ctag": ctag})
    if not books:
        raise SyncError("Keine CardDAV-Adressbücher unter diesem Konto gefunden.")
    return books


def push_carddav_contact(
    source: dict[str, Any],
    contact: dict[str, Any],
    password: str,
) -> dict[str, Any]:
    """Lädt einen einzelnen Kontakt per PUT auf den CardDAV-Server hoch."""
    remote_base = validate_remote_url(str(source.get("remote_url") or "")).rstrip("/")
    username = str(source.get("username") or "")
    uid = str(contact.get("uid") or f"clockenstein-cnt-{uuid.uuid4().hex}@local").strip()
    contact["uid"] = uid
    safe_filename = re.sub(r"[^A-Za-z0-9._@-]+", "_", uid)
    target_url = str(contact.get("remote_href") or f"{remote_base}/{safe_filename}.vcf")
    vcard_bytes = export_contact_vcard(contact).encode("utf-8")

    headers: dict[str, str] = {"Content-Type": "text/vcard; charset=utf-8"}
    if contact.get("etag") and contact.get("remote_href"):
        headers["If-Match"] = str(contact["etag"])

    _, resp_headers, _ = _http_request(
        target_url,
        method="PUT",
        username=username,
        password=password,
        headers=headers,
        body=vcard_bytes,
    )
    contact["remote_href"] = target_url
    if resp_headers.get("etag"):
        contact["etag"] = resp_headers["etag"]
    contact["sync_dirty"] = False
    return contact


def delete_carddav_contact(source: dict[str, Any], remote_href: str, password: str) -> None:
    if not remote_href:
        return
    username = str(source.get("username") or "")
    try:
        _http_request(remote_href, method="DELETE", username=username, password=password)
    except SyncError as exc:
        if "404" in str(exc):
            return
        raise


def sync_carddav_source(store: dict[str, Any], source_id: str, *, password: str | None = None) -> dict[str, Any]:
    """Synchronisiert eine CardDAV-Adressbuchquelle bidirektional (Offline-First-Delta + REPORT)."""
    sources = store.get("contact_sources", [])
    source = next((s for s in sources if s.get("id") == source_id), None)
    if source is None:
        raise SyncError("Adressbuchquelle nicht gefunden.")
    if source.get("provider") != "carddav":
        return {"pulled": 0, "pushed": 0, "deleted": 0}

    pwd = password if password is not None else load_source_password(source_id)
    username = str(source.get("username") or "")
    remote_url = validate_remote_url(str(source.get("remote_url") or ""))

    pushed = 0
    deleted = 0
    pulled = 0

    # 1. Ausstehende Löschungen auf den Server übertragen
    pending_deletes = list(store.get("contact_pending_deletes") or [])
    remaining_deletes: list[dict[str, Any]] = []
    for item in pending_deletes:
        if item.get("source_id") != source_id:
            remaining_deletes.append(item)
            continue
        href = str(item.get("remote_href") or "")
        if href:
            delete_carddav_contact(source, href, pwd)
            deleted += 1
    store["contact_pending_deletes"] = remaining_deletes

    # 2. Lokal geänderte Kontakte per PUT hochladen
    contacts = list(store.get("contacts") or [])
    for contact in contacts:
        if contact.get("source_id") == source_id and contact.get("sync_dirty") and not source.get("read_only"):
            push_carddav_contact(source, contact, pwd)
            pushed += 1

    # 3. Vollständige Serverliste per CardDAV REPORT abrufen
    report_body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<c:addressbook-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav">'
        "<d:prop><d:getetag/><c:address-data/></d:prop>"
        "</c:addressbook-query>"
    ).encode("utf-8")

    _, _, report_data = _http_request(
        remote_url,
        method="REPORT",
        username=username,
        password=password if password is not None else pwd,
        headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
        body=report_body,
    )

    tree = ET.fromstring(report_data)
    remote_by_uid: dict[str, dict[str, Any]] = {}
    for resp in tree.findall(f"{{{DAV_NS}}}response"):
        href = _xml_find_text(resp, f"{{{DAV_NS}}}href")
        full_href = _resolve_href(remote_url, href) if href else ""
        for propstat in resp.findall(f"{{{DAV_NS}}}propstat"):
            prop = propstat.find(f"{{{DAV_NS}}}prop")
            if prop is None:
                continue
            etag = _xml_find_text(prop, f"{{{DAV_NS}}}getetag")
            vcard_raw = _xml_find_text(prop, f"{{{CARDDAV_NS}}}address-data")
            if not vcard_raw:
                continue
            parsed_list = parse_vcards(vcard_raw, source_id=source_id)
            for parsed in parsed_list:
                parsed["remote_href"] = full_href
                parsed["etag"] = etag
                parsed["sync_dirty"] = False
                remote_by_uid[parsed["uid"]] = parsed

    # 4. Zusammenführen
    local_for_source = {
        str(c.get("uid") or c.get("id")): c for c in contacts if c.get("source_id") == source_id
    }
    other_contacts = [c for c in contacts if c.get("source_id") != source_id]
    merged_for_source: list[dict[str, Any]] = []

    for uid, remote_contact in remote_by_uid.items():
        existing = local_for_source.get(uid)
        if existing is not None:
            remote_contact["id"] = existing["id"]
            remote_contact["created_at"] = existing.get("created_at", remote_contact["created_at"])
            if not remote_contact.get("favorite") and existing.get("favorite"):
                remote_contact["favorite"] = True
        merged_for_source.append(remote_contact)
        pulled += 1

    # Noch nicht hochgeladene dirty Kontakte behalten
    for uid, local_contact in local_for_source.items():
        if uid not in remote_by_uid and local_contact.get("sync_dirty"):
            merged_for_source.append(local_contact)

    store["contacts"] = other_contacts + merged_for_source
    source["sync_status"] = "synced"
    source["last_synced_at"] = _now_iso()
    source["error_message"] = ""
    return {"pulled": pulled, "pushed": pushed, "deleted": deleted}


# ----------------------------------------------------------------------
# NEXTCLOUD NOTES REST API V1 ZWEI-WEGE-SYNCHRONISATION
# ----------------------------------------------------------------------
def _notes_api_base(server_url: str) -> str:
    clean = validate_remote_url(server_url).rstrip("/")
    if clean.endswith("/index.php/apps/notes/api/v1"):
        return clean
    if clean.endswith("/index.php/apps/notes/api/v1/notes"):
        return clean[: -len("/notes")]
    return f"{clean}/index.php/apps/notes/api/v1"


def test_nextcloud_notes_connection(server_url: str, username: str, password: str) -> dict[str, Any]:
    """Prüft die Verbindung zur Nextcloud-Notes-App (REST API v1)."""
    endpoint = f"{_notes_api_base(server_url)}/notes"
    _, _, data = _http_request(
        endpoint,
        method="GET",
        username=username,
        password=password,
        headers={"Accept": "application/json", "OCS-APIRequest": "true"},
    )
    try:
        payload = json.loads(data.decode("utf-8"))
    except Exception as exc:
        raise SyncError("Antwort der Nextcloud Notes API war kein gültiges JSON.") from exc
    if not isinstance(payload, list):
        raise SyncError("Unerwartete Antwort von Nextcloud Notes API v1.")
    return {"count": len(payload), "endpoint": endpoint}


def push_nextcloud_note(source: dict[str, Any], note: dict[str, Any], password: str) -> dict[str, Any]:
    """Erstellt oder aktualisiert eine einzelne Notiz in Nextcloud Notes."""
    base = _notes_api_base(str(source.get("server_url") or ""))
    username = str(source.get("username") or "")
    remote_id = note.get("remote_id")
    payload = {
        "title": str(note.get("title") or "Neue Notiz"),
        "content": str(note.get("content") or ""),
        "category": str(note.get("category") or ""),
        "favorite": bool(note.get("favorite", False)),
    }
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        "OCS-APIRequest": "true",
    }
    if remote_id:
        endpoint = f"{base}/notes/{int(remote_id)}"
        method = "PUT"
        if note.get("etag"):
            headers["If-Match"] = f'"{str(note["etag"]).strip(chr(34))}"'
    else:
        endpoint = f"{base}/notes"
        method = "POST"

    _, _, data = _http_request(
        endpoint,
        method=method,
        username=username,
        password=password,
        headers=headers,
        body=json.dumps(payload).encode("utf-8"),
    )
    resp = json.loads(data.decode("utf-8"))
    if isinstance(resp, dict):
        if resp.get("id") is not None:
            note["remote_id"] = int(resp["id"])
        if resp.get("etag"):
            note["etag"] = str(resp["etag"]).strip('"')
        if resp.get("title"):
            note["title"] = str(resp["title"])
    note["sync_dirty"] = False
    note["updated_at"] = _now_iso()
    return note


def delete_nextcloud_note(source: dict[str, Any], remote_id: int, password: str) -> None:
    base = _notes_api_base(str(source.get("server_url") or ""))
    username = str(source.get("username") or "")
    try:
        _http_request(
            f"{base}/notes/{int(remote_id)}",
            method="DELETE",
            username=username,
            password=password,
            headers={"Accept": "application/json", "OCS-APIRequest": "true"},
        )
    except SyncError as exc:
        if "404" in str(exc):
            return
        raise


def sync_nextcloud_notes_source(
    store: dict[str, Any],
    source_id: str,
    *,
    password: str | None = None,
) -> dict[str, Any]:
    """Synchronisiert eine Nextcloud-Notes-Quelle bidirektional per REST API v1."""
    sources = store.get("note_sources", [])
    source = next((s for s in sources if s.get("id") == source_id), None)
    if source is None:
        raise SyncError("Notizquelle nicht gefunden.")
    if source.get("provider") != "nextcloud_notes":
        return {"pulled": 0, "pushed": 0, "deleted": 0}

    pwd = password if password is not None else load_source_password(source_id)
    username = str(source.get("username") or "")
    endpoint = f"{_notes_api_base(str(source.get('server_url') or ''))}/notes"

    pushed = 0
    deleted = 0
    pulled = 0

    # 1. Ausstehende Löschungen übertragen
    pending = list(store.get("note_pending_deletes") or [])
    remaining: list[dict[str, Any]] = []
    for item in pending:
        if item.get("source_id") != source_id:
            remaining.append(item)
            continue
        rid = item.get("remote_id")
        if rid is not None:
            delete_nextcloud_note(source, int(rid), pwd)
            deleted += 1
    store["note_pending_deletes"] = remaining

    # 2. Lokal geänderte Notizen pushen
    notes = list(store.get("notes") or [])
    for note in notes:
        if note.get("source_id") == source_id and note.get("sync_dirty"):
            push_nextcloud_note(source, note, pwd)
            pushed += 1

    # 3. Alle Server-Notizen laden
    _, _, data = _http_request(
        endpoint,
        method="GET",
        username=username,
        password=pwd,
        headers={"Accept": "application/json", "OCS-APIRequest": "true"},
    )
    remote_items = json.loads(data.decode("utf-8"))
    if not isinstance(remote_items, list):
        raise SyncError("Nextcloud Notes API lieferte keine Notizliste zurück.")

    local_by_remote_id = {
        int(n["remote_id"]): n
        for n in notes
        if n.get("source_id") == source_id and n.get("remote_id") is not None
    }
    other_notes = [n for n in notes if n.get("source_id") != source_id]
    merged_for_source: list[dict[str, Any]] = []
    seen_remote_ids: set[int] = set()

    for ritem in remote_items:
        if not isinstance(ritem, dict) or ritem.get("id") is None:
            continue
        rid = int(ritem["id"])
        seen_remote_ids.add(rid)
        existing = local_by_remote_id.get(rid)
        modified_ts = ritem.get("modified")
        if isinstance(modified_ts, (int, float)) and modified_ts > 0:
            updated_iso = datetime.fromtimestamp(modified_ts, tz=timezone.utc).isoformat()
        else:
            updated_iso = _now_iso()

        merged_for_source.append(
            {
                "id": existing["id"] if existing else f"note_nc_{rid}_{uuid.uuid4().hex[:6]}",
                "source_id": source_id,
                "remote_id": rid,
                "title": str(ritem.get("title") or "Ohne Titel"),
                "content": str(ritem.get("content") or ""),
                "category": str(ritem.get("category") or "Allgemein"),
                "tags": list(existing.get("tags") or []) if existing else [],
                "pinned": bool(existing.get("pinned", False)) if existing else False,
                "favorite": bool(ritem.get("favorite", False)),
                "journal_date": str(existing.get("journal_date") or "") if existing else "",
                "linked_event_id": str(existing.get("linked_event_id") or "") if existing else "",
                "created_at": existing.get("created_at", updated_iso) if existing else updated_iso,
                "updated_at": updated_iso,
                "etag": str(ritem.get("etag") or "").strip('"'),
                "sync_dirty": False,
            }
        )
        pulled += 1

    # Noch nicht hochgeladene lokale Entwürfe für diese Quelle behalten
    for n in notes:
        if n.get("source_id") == source_id and n.get("sync_dirty") and n.get("remote_id") not in seen_remote_ids:
            merged_for_source.append(n)

    store["notes"] = other_notes + merged_for_source
    source["sync_status"] = "synced"
    source["last_synced_at"] = _now_iso()
    source["error_message"] = ""
    return {"pulled": pulled, "pushed": pushed, "deleted": deleted}
