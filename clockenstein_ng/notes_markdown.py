"""Nextcloud-kompatibler Markdown-Parser, Pango-Renderer & modernes Lucide-SVG-Iconset für GTK3."""

from __future__ import annotations

import re
from typing import Any

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib, Gtk  # noqa: E402

from .contacts_notes_io import sanitize_safe_url

_CHECKBOX_RE = re.compile(r"^(\s*[-*+]\s+)\[([ xX])\](\s*.*)$")
_ORDERED_RE = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")
_HR_RE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
_ATX_RE = re.compile(r"^(#{1,6})\s+(.+?)(?:\s+#+)?$")
_FENCE_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")
_DETAILS_OPEN_RE = re.compile(r"^<details(?:\s+open)?\s*>$", re.IGNORECASE)
_DETAILS_CLOSE_RE = re.compile(r"^</details>$", re.IGNORECASE)
_SUMMARY_RE = re.compile(r"^<summary>(.*?)</summary>$", re.IGNORECASE)
_IMG_ONLY_RE = re.compile(r"^!\[([^\]]*)\]\(([^)\n]+)\)$")
_QUOTE_RE = re.compile(r"^\s*(>+)\s?(.*)$")
_CALLOUT_RE = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\](?:\s+(.*))?$", re.IGNORECASE)
_FN_DEF_RE = re.compile(r"^\[\^([A-Za-z0-9_-]+)\]:\s+(.*)$")
_REF_DEF_RE = re.compile(r'^\[([^\]^][^\]]*)\]:\s+(\S+)(?:\s+(?:"([^"]*)"|\'([^\']*)\'))?$')
_ANCHOR_RE = re.compile(r"^#[A-Za-z0-9._\-äöüÄÖÜß]+$")
_TITLE_TARGET_RE = re.compile(r'^(\S+)\s+(?:"([^"]*)"|\'([^\']*)\')$')
_SEP_CELL_RE = re.compile(r"^:?-{3,}:?$")

# ---------------------------------------------------------------------------
# MODERNES LUCIDE-SVG-ICONSET (24x24, stroke-width=1.9, rund, theme-adaptiv)
# ---------------------------------------------------------------------------
LUCIDE_ICON_PATHS: dict[str, str] = {
    "heading": '<path d="M6 12h12"/><path d="M6 20V4"/><path d="M18 20V4"/>',
    "heading1": '<path d="M4 12h8"/><path d="M4 18V6"/><path d="M12 18V6"/><path d="m17 12 3-2v8"/>',
    "heading2": '<path d="M4 12h8"/><path d="M4 18V6"/><path d="M12 18V6"/><path d="M21 18h-4c0-4 4-3 4-6 0-1.5-2-2.5-4-1"/>',
    "heading3": '<path d="M4 12h8"/><path d="M4 18V6"/><path d="M12 18V6"/><path d="M17.5 10.5c1.7-1 3.5 0 3.5 1.5a2 2 0 0 1-2 2"/><path d="M17 17.5c2 1.5 4 .3 4-1.5a2 2 0 0 0-2-2"/>',
    "heading4": '<path d="M4 12h8"/><path d="M4 18V6"/><path d="M12 18V6"/><path d="M17 10v4h4"/><path d="M21 10v8"/>',
    "heading5": '<path d="M4 12h8"/><path d="M4 18V6"/><path d="M12 18V6"/><path d="M17 13v-3h4"/><path d="M17 17.7c.4.2.8.3 1.3.3 1.5 0 2.7-1.1 2.7-2.5S19.8 13 18.3 13H17"/>',
    "heading6": '<path d="M4 12h8"/><path d="M4 18V6"/><path d="M12 18V6"/><circle cx="19" cy="16" r="2"/><path d="M20 10c-2 2-3 3.5-3 6"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "bold": '<path d="M6 12h9a4 4 0 0 1 0 8H7a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h7a4 4 0 0 1 0 8"/>',
    "italic": '<line x1="19" x2="10" y1="4" y2="4"/><line x1="14" x2="5" y1="20" y2="20"/><line x1="15" x2="9" y1="4" y2="20"/>',
    "underline": '<path d="M6 4v6a6 6 0 0 0 12 0V4"/><line x1="4" x2="20" y1="20" y2="20"/>',
    "strikethrough": '<path d="M16 4H9a3 3 0 0 0-2.83 4"/><path d="M14 12a4 4 0 0 1 0 8H6"/><line x1="4" x2="20" y1="12" y2="12"/>',
    "highlighter": '<path d="m9 11-6 6v3h9l3-3"/><path d="m22 12-4.6 4.6a2 2 0 0 1-2.8 0l-5.2-5.2a2 2 0 0 1 0-2.8L14 4"/>',
    "superscript": '<path d="m4 19 8-8"/><path d="m12 19-8-8"/><path d="M20 12h-4c0-1.5.442-2 1.5-2.5S20 8.334 20 7.002c0-.472-.17-.93-.484-1.29a2.105 2.105 0 0 0-2.617-.436c-.42.239-.738.614-.899 1.06"/>',
    "subscript": '<path d="m4 5 8 8"/><path d="m12 5-8 8"/><path d="M20 19h-4c0-1.5.44-2 1.5-2.5S20 15.33 20 14c0-.47-.17-.93-.48-1.29a2.11 2.11 0 0 0-2.62-.44c-.42.24-.74.62-.9 1.07"/>',
    "list-todo": '<rect x="3" y="5" width="6" height="6" rx="1"/><path d="m3 17 2 2 4-4"/><path d="M13 6h8"/><path d="M13 12h8"/><path d="M13 18h8"/>',
    "list": '<path d="M3 12h.01"/><path d="M3 18h.01"/><path d="M3 6h.01"/><path d="M8 12h13"/><path d="M8 18h13"/><path d="M8 6h13"/>',
    "list-ordered": '<path d="M10 12h11"/><path d="M10 18h11"/><path d="M10 6h11"/><path d="M4 10h2"/><path d="M4 6h1v4"/><path d="M6 18H4c0-1 2-2 2-3s-1-1.5-2-1"/>',
    "quote": '<path d="M16 3a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2 1 1 0 0 1 1 1v1a2 2 0 0 1-2 2 1 1 0 0 0-1 1v2a1 1 0 0 0 1 1 6 6 0 0 0 6-6V5a2 2 0 0 0-2-2z"/><path d="M5 3a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2 1 1 0 0 1 1 1v1a2 2 0 0 1-2 2 1 1 0 0 0-1 1v2a1 1 0 0 0 1 1 6 6 0 0 0 6-6V5a2 2 0 0 0-2-2z"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    "lightbulb": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
    "shield-alert": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
    "alert-triangle": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "flame": '<path d="M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153.433-2.294 1-3a2.5 2.5 0 0 0 2.5 2.5z"/>',
    "code": '<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>',
    "square-code": '<path d="M10 9.5 8 12l2 2.5"/><path d="m14 9.5 2 2.5-2 2.5"/><rect width="18" height="18" x="3" y="3" rx="2"/>',
    "table": '<path d="M12 3v18"/><rect width="18" height="18" x="3" y="3" rx="2"/><path d="M3 9h18"/><path d="M3 15h18"/>',
    "minus": '<path d="M5 12h14"/>',
    "chevrons-up-down": '<path d="m7 15 5 5 5-5"/><path d="m7 9 5-5 5 5"/>',
    "link2": '<path d="M9 17H7A5 5 0 0 1 7 7h2"/><path d="M15 7h2a5 5 0 1 1 0 10h-2"/><line x1="8" x2="16" y1="12" y2="12"/>',
    "image": '<rect width="18" height="18" x="3" y="3" rx="2" ry="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/>',
    "asterisk": '<path d="M12 6v12"/><path d="M17.196 9 6.804 15"/><path d="m6.804 9 10.392 6"/>',
    "pen-line": '<path d="M12 20h9"/><path d="M16.376 3.622a1 1 0 0 1 3.002 3.002L7.368 18.635a2 2 0 0 1-.855.506l-2.872.838a.5.5 0 0 1-.62-.62l.838-2.872a2 2 0 0 1 .506-.854z"/>',
    "columns2": '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M12 3v18"/>',
    "eye": '<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/>',
    "copy": '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
    "pin": '<path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>',
    "star": '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    "star-filled": '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" fill="#F59E0B" stroke="#F59E0B"/>',
    "trash2": '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><line x1="10" x2="10" y1="11" y2="17"/><line x1="14" x2="14" y1="11" y2="17"/>',
    "calendar": '<path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/>',
}

_FALLBACK_SYMBOLIC: dict[str, str] = {
    "bold": "format-text-bold-symbolic",
    "italic": "format-text-italic-symbolic",
    "underline": "format-text-underline-symbolic",
    "strikethrough": "format-text-strikethrough-symbolic",
    "list": "view-list-bullet-symbolic",
    "list-ordered": "view-list-ordered-symbolic",
    "list-todo": "checkbox-checked-symbolic",
    "quote": "format-indent-more-symbolic",
    "info": "dialog-information-symbolic",
    "link2": "insert-link-symbolic",
    "image": "insert-image-symbolic",
    "copy": "edit-copy-symbolic",
    "pin": "view-pin-symbolic",
    "star": "non-starred-symbolic",
    "star-filled": "starred-symbolic",
    "trash2": "user-trash-symbolic",
    "calendar": "x-office-calendar-symbolic",
}

_PIXBUF_CACHE: dict[tuple[str, int, str], Any] = {}


def render_lucide_pixbuf(name: str, *, size: int = 16, color: str = "#CBD5E1") -> Any:
    """Rendert ein modernes Lucide-SVG-Icon als GdkPixbuf (gecacht pro Name/Größe/Farbe)."""
    key = (name, size, color)
    if key in _PIXBUF_CACHE:
        return _PIXBUF_CACHE[key]
    paths = LUCIDE_ICON_PATHS.get(name)
    if not paths:
        return None
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.95" '
        f'stroke-linecap="round" stroke-linejoin="round">{paths}</svg>'
    ).encode("utf-8")
    try:
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.set_size(size, size)
        loader.write(svg)
        loader.close()
        pb = loader.get_pixbuf()
        if pb is not None:
            _PIXBUF_CACHE[key] = pb
            return pb
    except Exception:
        return None
    return None


def make_lucide_image(name: str, *, size: int = 16, dark: bool = False, color: str | None = None) -> Gtk.Image:
    """Erstellt ein Gtk.Image aus dem gebündelten Lucide-Iconset mit sicherem Fallback."""
    stroke = color or ("#E2E8F0" if dark else "#334155")
    pb = render_lucide_pixbuf(name, size=size, color=stroke)
    if pb is not None:
        return Gtk.Image.new_from_pixbuf(pb)
    fallback = _FALLBACK_SYMBOLIC.get(name, "text-x-generic-symbolic")
    return Gtk.Image.new_from_icon_name(fallback, Gtk.IconSize.MENU)


# ---------------------------------------------------------------------------
# SICHERE URL-PRÜFUNG & MARKDOWN-AST-PARSER (NEXTCLOUD / GFM)
# ---------------------------------------------------------------------------
def sanitize_markdown_link_url(raw_url: str | None) -> str:
    if not raw_url:
        return ""
    cleaned = str(raw_url).strip().strip("<>")
    if not cleaned:
        return ""
    if cleaned.startswith("#") and _ANCHOR_RE.match(cleaned):
        return cleaned
    return sanitize_safe_url(cleaned)


def sanitize_markdown_image_url(raw_url: str | None) -> str:
    if not raw_url:
        return ""
    cleaned = str(raw_url).strip().strip("<>")
    safe = sanitize_safe_url(cleaned)
    if safe.startswith(("https://", "http://")):
        return safe
    return ""


def _split_href_and_title(raw_target: str) -> tuple[str, str]:
    trimmed = raw_target.strip()
    m = _TITLE_TARGET_RE.match(trimmed)
    if m:
        return m.group(1), (m.group(2) if m.group(2) is not None else (m.group(3) or ""))
    return trimmed, ""


def _parse_table_cells(line: str) -> list[str]:
    working = line.strip()
    if working.startswith("|"):
        working = working[1:]
    if working.endswith("|") and not working.endswith("\\|"):
        working = working[:-1]
    cells: list[str] = []
    buf: list[str] = []
    in_code = False
    i = 0
    length = len(working)
    while i < length:
        ch = working[i]
        if ch == "\\" and i + 1 < length and working[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
            buf.append(ch)
            i += 1
            continue
        if ch == "|" and not in_code:
            cells.append("".join(buf).strip())
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def _parse_table_separator_row(line: str) -> list[str] | None:
    trimmed = line.strip()
    if "-" not in trimmed or "|" not in trimmed:
        return None
    raw_cells = _parse_table_cells(trimmed)
    if not raw_cells:
        return None
    alignments: list[str] = []
    for cell in raw_cells:
        if not _SEP_CELL_RE.match(cell):
            return None
        left = cell.startswith(":")
        right = cell.endswith(":")
        if left and right:
            alignments.append("center")
        elif right:
            alignments.append("right")
        else:
            alignments.append("left")
    return alignments


def _compute_indent_level(line: str) -> int:
    spaces = 0
    for ch in line:
        if ch == " ":
            spaces += 1
        elif ch == "\t":
            spaces += 2
        else:
            break
    return min(5, spaces // 2)


def _is_block_start_line(lines: list[str], idx: int) -> bool:
    line = lines[idx]
    trimmed = line.strip()
    if not trimmed:
        return True
    if _FENCE_RE.match(trimmed) or trimmed == "$$":
        return True
    if _ATX_RE.match(trimmed) or _HR_RE.match(trimmed):
        return True
    if _CHECKBOX_RE.match(line):
        return True
    if re.match(r"^\s*[-*+]\s+", line):
        return True
    if _ORDERED_RE.match(line):
        return True
    if _QUOTE_RE.match(line):
        return True
    if _DETAILS_OPEN_RE.match(trimmed) or _IMG_ONLY_RE.match(trimmed):
        return True
    if "|" in trimmed and idx + 1 < len(lines) and _parse_table_separator_row(lines[idx + 1]) is not None:
        return True
    return False


def _parse_blocks_slice(lines: list[str], base_offset: int) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    i = 0
    total = len(lines)

    while i < total:
        line = lines[i]
        trimmed = line.strip()
        if not trimmed:
            i += 1
            continue

        # 1. Fenced code block (``` or ~~~)
        fm = _FENCE_RE.match(trimmed)
        if fm:
            fence_char = fm.group(1)[0]
            fence_len = len(fm.group(1))
            language = fm.group(2).strip()
            start_line = base_offset + i
            code_lines: list[str] = []
            i += 1
            while i < total:
                ct = lines[i].strip()
                if len(ct) >= fence_len and all(c == fence_char for c in ct):
                    i += 1
                    break
                code_lines.append(lines[i])
                i += 1
            blocks.append({"type": "codeblock", "language": language, "code": "\n".join(code_lines), "line_index": start_line})
            continue

        # 2. Display math block ($$ ... $$)
        if trimmed == "$$":
            start_line = base_offset + i
            math_lines: list[str] = []
            i += 1
            while i < total and lines[i].strip() != "$$":
                math_lines.append(lines[i])
                i += 1
            if i < total and lines[i].strip() == "$$":
                i += 1
            blocks.append({"type": "mathblock", "code": "\n".join(math_lines), "line_index": start_line})
            continue

        # 3. Collapsible <details> block
        if _DETAILS_OPEN_RE.match(trimmed):
            start_line = base_offset + i
            summary = "Details"
            inner_start = i + 1
            inner_end = total
            depth = 1
            j = i + 1
            while j < total:
                jt = lines[j].strip()
                if _DETAILS_OPEN_RE.match(jt):
                    depth += 1
                elif _DETAILS_CLOSE_RE.match(jt):
                    depth -= 1
                    if depth == 0:
                        inner_end = j
                        break
                j += 1
            body_start = inner_start
            if body_start < inner_end:
                sm = _SUMMARY_RE.match(lines[body_start].strip())
                if sm:
                    summary = sm.group(1).strip() or "Details"
                    body_start += 1
            inner_blocks = _parse_blocks_slice(lines[body_start:inner_end], base_offset + body_start)
            blocks.append({"type": "details", "summary": summary, "blocks": inner_blocks, "line_index": start_line})
            i = inner_end + 1 if inner_end < total else total
            continue

        # 4. ATX Headings H1..H6
        hm = _ATX_RE.match(trimmed)
        if hm:
            blocks.append(
                {
                    "type": "heading",
                    "level": len(hm.group(1)),
                    "text": hm.group(2).strip(),
                    "line_index": base_offset + i,
                }
            )
            i += 1
            continue

        # 5. Horizontal Rule
        if _HR_RE.match(trimmed):
            blocks.append({"type": "hr", "line_index": base_offset + i})
            i += 1
            continue

        # 6. GFM Pipe Table
        if "|" in trimmed and i + 1 < total:
            alignments = _parse_table_separator_row(lines[i + 1])
            if alignments is not None:
                start_line = base_offset + i
                headers = _parse_table_cells(line)
                col_count = max(len(headers), len(alignments))
                headers.extend([""] * (col_count - len(headers)))
                alignments.extend(["left"] * (col_count - len(alignments)))
                rows: list[list[str]] = []
                i += 2
                while i < total:
                    rt = lines[i].strip()
                    if not rt or "|" not in rt or _parse_table_separator_row(rt) is not None:
                        break
                    cells = _parse_table_cells(lines[i])
                    cells.extend([""] * max(0, col_count - len(cells)))
                    rows.append(cells[:col_count])
                    i += 1
                blocks.append(
                    {
                        "type": "table",
                        "headers": headers[:col_count],
                        "alignments": alignments[:col_count],
                        "rows": rows,
                        "line_index": start_line,
                    }
                )
                continue

        # 7. Standalone image line
        im = _IMG_ONLY_RE.match(trimmed)
        if im:
            raw_url, title = _split_href_and_title(im.group(2))
            safe_src = sanitize_markdown_image_url(raw_url)
            if safe_src:
                blocks.append(
                    {
                        "type": "image",
                        "alt": im.group(1),
                        "src": safe_src,
                        "title": title,
                        "line_index": base_offset + i,
                    }
                )
                i += 1
                continue

        # 8. Blockquote & Nextcloud/GFM Callout
        qm = _QUOTE_RE.match(line)
        if qm:
            start_line = base_offset + i
            depth = len(qm.group(1))
            first_body = qm.group(2)
            cm = _CALLOUT_RE.match(first_body.strip())
            collected: list[str] = []
            if not cm:
                collected.append(first_body)
            i += 1
            while i < total:
                nq = _QUOTE_RE.match(lines[i])
                if not nq:
                    break
                if not cm and len(nq.group(1)) != depth:
                    break
                collected.append(nq.group(2))
                i += 1
            if cm:
                blocks.append(
                    {
                        "type": "callout",
                        "kind": cm.group(1).lower(),
                        "title": (cm.group(2) or "").strip(),
                        "lines": collected,
                        "line_index": start_line,
                    }
                )
            else:
                blocks.append({"type": "blockquote", "lines": collected, "depth": depth, "line_index": start_line})
            continue

        # 9. Interactive Checkbox
        cb = _CHECKBOX_RE.match(line)
        if cb:
            blocks.append(
                {
                    "type": "checkbox",
                    "checked": cb.group(2).lower() == "x",
                    "text": cb.group(3).strip(),
                    "indent": _compute_indent_level(line),
                    "line_index": base_offset + i,
                }
            )
            i += 1
            continue

        # 10. Unordered List
        if re.match(r"^\s*[-*+]\s+", line):
            blocks.append(
                {
                    "type": "bullet",
                    "text": re.sub(r"^\s*[-*+]\s+", "", line),
                    "indent": _compute_indent_level(line),
                    "line_index": base_offset + i,
                }
            )
            i += 1
            continue

        # 11. Ordered List
        om = _ORDERED_RE.match(line)
        if om:
            blocks.append(
                {
                    "type": "ordered",
                    "number": om.group(1),
                    "text": om.group(2),
                    "indent": _compute_indent_level(line),
                    "line_index": base_offset + i,
                }
            )
            i += 1
            continue

        # 12. Setext Heading
        if i + 1 < total:
            nt = lines[i + 1].strip()
            if re.match(r"^={3,}$", nt):
                blocks.append({"type": "heading", "level": 1, "text": trimmed, "line_index": base_offset + i})
                i += 2
                continue
            if re.match(r"^-{3,}$", nt):
                blocks.append({"type": "heading", "level": 2, "text": trimmed, "line_index": base_offset + i})
                i += 2
                continue

        # 13. Multi-line paragraph (preserving single line breaks as in Nextcloud Notes)
        start_line = base_offset + i
        para_lines = [line.rstrip(" \t")]
        i += 1
        while i < total and not _is_block_start_line(lines, i):
            if i + 1 < total and re.match(r"^(?:={3,}|-{3,})$", lines[i + 1].strip()):
                break
            para_lines.append(lines[i].rstrip(" \t"))
            i += 1
        blocks.append({"type": "paragraph", "text": "\n".join(para_lines), "line_index": start_line})

    return blocks


def parse_markdown_document(content: str) -> dict[str, Any]:
    """Parst ein komplettes Nextcloud-/GFM-Markdown-Dokument inkl. Referenzen & Fußnoten."""
    raw_lines = content.replace("\r\n", "\n").split("\n")
    references: dict[str, dict[str, str]] = {}
    footnotes: list[dict[str, Any]] = []
    footnote_index_by_id: dict[str, int] = {}

    body_lines = list(raw_lines)
    in_fence = False
    fence_char = ""
    fence_len = 0

    for idx, raw_line in enumerate(raw_lines):
        trimmed = raw_line.strip()
        fm = _FENCE_RE.match(trimmed)
        if fm:
            if not in_fence:
                in_fence = True
                fence_char = fm.group(1)[0]
                fence_len = len(fm.group(1))
            elif len(trimmed) >= fence_len and all(c == fence_char for c in trimmed):
                in_fence = False
            continue
        if in_fence:
            continue

        fn_m = _FN_DEF_RE.match(trimmed)
        if fn_m:
            fn_id = fn_m.group(1)
            if fn_id not in footnote_index_by_id:
                index = len(footnotes) + 1
                footnote_index_by_id[fn_id] = index
                footnotes.append({"id": fn_id, "index": index, "text": fn_m.group(2).strip()})
            body_lines[idx] = ""
            continue

        ref_m = _REF_DEF_RE.match(trimmed)
        if ref_m:
            href = sanitize_markdown_link_url(ref_m.group(2))
            if href:
                references[ref_m.group(1).strip().lower()] = {
                    "href": href,
                    "title": ref_m.group(3) if ref_m.group(3) is not None else (ref_m.group(4) or ""),
                }
                body_lines[idx] = ""

    blocks = _parse_blocks_slice(body_lines, 0)
    return {
        "blocks": blocks,
        "references": references,
        "footnotes": footnotes,
        "footnote_index_by_id": footnote_index_by_id,
    }


def inline_markdown_to_pango(
    text: str,
    *,
    references: dict[str, dict[str, str]] | None = None,
    footnote_index_by_id: dict[str, int] | None = None,
    dark: bool = False,
    _depth: int = 0,
) -> str:
    """Wandelt Nextcloud-/GFM-Inline-Markdown sicher (escaped) in Pango-Markup um."""
    if not text:
        return ""
    if _depth > 6:
        return GLib.markup_escape_text(text)

    refs = references or {}
    fn_map = footnote_index_by_id or {}
    accent = "#34D399" if dark else "#15803D"
    code_bg = "#1E293B" if dark else "#E2E8F0"
    mark_bg = "#713F12" if dark else "#FEF08A"
    mark_fg = "#FEF3C7" if dark else "#111827"

    out: list[str] = []
    i = 0
    length = len(text)

    while i < length:
        ch = text[i]

        # 1. Backslash escape
        if ch == "\\" and i + 1 < length:
            nxt = text[i + 1]
            if nxt == "\n":
                out.append("\n")
                i += 2
                continue
            if nxt in "\\`*_{}[]()#+-.!~=|<>^":
                out.append(GLib.markup_escape_text(nxt))
                i += 2
                continue

        # 2. Explicit newline
        if ch == "\n":
            out.append("\n")
            i += 1
            continue

        # 3. Inline code (`...` or ``...``)
        if ch == "`":
            double_tick = i + 1 < length and text[i + 1] == "`"
            delim = "``" if double_tick else "`"
            close_idx = text.find(delim, i + len(delim))
            if close_idx != -1:
                inner = text[i + len(delim) : close_idx]
                if double_tick:
                    inner = inner.strip()
                out.append(f'<tt><span background="{code_bg}"> {GLib.markup_escape_text(inner)} </span></tt>')
                i = close_idx + len(delim)
                continue

        # 4. Safe HTML inline tags & Autolinks
        if ch == "<":
            tail = text[i:]
            br_m = re.match(r"^<br\s*/?>", tail, re.IGNORECASE)
            if br_m:
                out.append("\n")
                i += len(br_m.group(0))
                continue

            tag_m = re.match(r"^<(u|mark|sup|sub|kbd)>(.*?)</\1>", tail, re.IGNORECASE | re.DOTALL)
            if tag_m:
                tag = tag_m.group(1).lower()
                inner = tag_m.group(2)
                if tag == "kbd":
                    out.append(f'<tt><span background="{code_bg}"><b> {GLib.markup_escape_text(inner)} </b></span></tt>')
                else:
                    rendered = inline_markdown_to_pango(
                        inner,
                        references=refs,
                        footnote_index_by_id=fn_map,
                        dark=dark,
                        _depth=_depth + 1,
                    )
                    if tag == "u":
                        out.append(f"<u>{rendered}</u>")
                    elif tag == "mark":
                        out.append(f'<span background="{mark_bg}" foreground="{mark_fg}"> {rendered} </span>')
                    elif tag == "sup":
                        out.append(f"<sup><small>{rendered}</small></sup>")
                    elif tag == "sub":
                        out.append(f"<sub><small>{rendered}</small></sub>")
                i += len(tag_m.group(0))
                continue

            auto_m = re.match(r"^<((?:https?://|mailto:)[^>\s]+)>", tail)
            if auto_m:
                href = sanitize_safe_url(auto_m.group(1))
                if href:
                    disp = re.sub(r"^mailto:", "", auto_m.group(1), flags=re.IGNORECASE)
                    out.append(f'<a href="{GLib.markup_escape_text(href)}">{GLib.markup_escape_text(disp)}</a>')
                    i += len(auto_m.group(0))
                    continue

            mail_m = re.match(r"^<([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})>", tail)
            if mail_m:
                href = sanitize_safe_url(f"mailto:{mail_m.group(1)}")
                if href:
                    out.append(f'<a href="{GLib.markup_escape_text(href)}">{GLib.markup_escape_text(mail_m.group(1))}</a>')
                    i += len(mail_m.group(0))
                    continue

        # 5. Inline image ![alt](url)
        if ch == "!" and i + 1 < length and text[i + 1] == "[":
            im = re.match(r"^!\[([^\]]*)\]\(([^)\n]+)\)", text[i:])
            if im:
                raw_url, _title = _split_href_and_title(im.group(2))
                safe_src = sanitize_markdown_image_url(raw_url)
                label = im.group(1) or "Bild"
                if safe_src:
                    out.append(f'<a href="{GLib.markup_escape_text(safe_src)}">🖼 {GLib.markup_escape_text(label)}</a>')
                else:
                    out.append(GLib.markup_escape_text(label))
                i += len(im.group(0))
                continue

        # 6. Footnote reference [^id]
        if ch == "[" and i + 1 < length and text[i + 1] == "^":
            fn_m = re.match(r"^\[\^([A-Za-z0-9_-]+)\]", text[i:])
            if fn_m and fn_m.group(1) in fn_map:
                out.append(f'<sup><small><span foreground="{accent}" weight="bold">[{fn_map[fn_m.group(1)]}]</span></small></sup>')
                i += len(fn_m.group(0))
                continue

        # 7. Markdown link or reference link
        if ch == "[":
            lm = re.match(r"^\[((?:[^\]\\]|\\.)+)\]\(([^)\n]+)\)", text[i:])
            if lm:
                raw_url, _title = _split_href_and_title(lm.group(2))
                href = sanitize_markdown_link_url(raw_url)
                inner_pango = inline_markdown_to_pango(
                    lm.group(1),
                    references=refs,
                    footnote_index_by_id=fn_map,
                    dark=dark,
                    _depth=_depth + 1,
                )
                if href:
                    out.append(f'<a href="{GLib.markup_escape_text(href)}">{inner_pango}</a>')
                else:
                    out.append(inner_pango)
                i += len(lm.group(0))
                continue

            rm = re.match(r"^\[((?:[^\]\\]|\\.)+)\]\[([^\]]*)\]", text[i:])
            if rm:
                ref_key = (rm.group(2) or rm.group(1)).strip().lower()
                ref_def = refs.get(ref_key)
                if ref_def:
                    inner_pango = inline_markdown_to_pango(
                        rm.group(1),
                        references=refs,
                        footnote_index_by_id=fn_map,
                        dark=dark,
                        _depth=_depth + 1,
                    )
                    out.append(f'<a href="{GLib.markup_escape_text(ref_def["href"])}">{inner_pango}</a>')
                    i += len(rm.group(0))
                    continue

        # 8. Bold + Italic (*** or ___)
        if text.startswith("***", i) or text.startswith("___", i):
            delim = text[i : i + 3]
            close_idx = text.find(delim, i + 3)
            if close_idx != -1 and close_idx > i + 3:
                inner_pango = inline_markdown_to_pango(
                    text[i + 3 : close_idx],
                    references=refs,
                    footnote_index_by_id=fn_map,
                    dark=dark,
                    _depth=_depth + 1,
                )
                out.append(f"<b><i>{inner_pango}</i></b>")
                i = close_idx + 3
                continue

        # 9. Bold (** or __)
        if text.startswith("**", i) or text.startswith("__", i):
            delim = text[i : i + 2]
            prev_ch = text[i - 1] if i > 0 else ""
            if delim == "**" or not prev_ch.isalnum():
                close_idx = text.find(delim, i + 2)
                if close_idx != -1 and close_idx > i + 2:
                    inner = text[i + 2 : close_idx]
                    if not inner.startswith(" ") and not inner.endswith(" "):
                        inner_pango = inline_markdown_to_pango(
                            inner,
                            references=refs,
                            footnote_index_by_id=fn_map,
                            dark=dark,
                            _depth=_depth + 1,
                        )
                        out.append(f"<b>{inner_pango}</b>")
                        i = close_idx + 2
                        continue

        # 10. Strikethrough (~~)
        if text.startswith("~~", i):
            close_idx = text.find("~~", i + 2)
            if close_idx != -1 and close_idx > i + 2:
                inner_pango = inline_markdown_to_pango(
                    text[i + 2 : close_idx],
                    references=refs,
                    footnote_index_by_id=fn_map,
                    dark=dark,
                    _depth=_depth + 1,
                )
                out.append(f"<s>{inner_pango}</s>")
                i = close_idx + 2
                continue

        # 11. Highlight (==)
        if text.startswith("==", i):
            close_idx = text.find("==", i + 2)
            if close_idx != -1 and close_idx > i + 2:
                inner_pango = inline_markdown_to_pango(
                    text[i + 2 : close_idx],
                    references=refs,
                    footnote_index_by_id=fn_map,
                    dark=dark,
                    _depth=_depth + 1,
                )
                out.append(f'<span background="{mark_bg}" foreground="{mark_fg}"> {inner_pango} </span>')
                i = close_idx + 2
                continue

        # 12. Italic (* or _)
        if ch in ("*", "_"):
            prev_ch = text[i - 1] if i > 0 else ""
            next_ch = text[i + 1] if i + 1 < length else ""
            if next_ch and next_ch != ch and next_ch != " " and (ch == "*" or not prev_ch.isalnum()):
                close_idx = text.find(ch, i + 1)
                while close_idx != -1:
                    before_c = text[close_idx - 1]
                    after_c = text[close_idx + 1] if close_idx + 1 < length else ""
                    if before_c not in (" ", "\\") and (ch == "*" or not after_c.isalnum()):
                        break
                    close_idx = text.find(ch, close_idx + 1)
                if close_idx != -1 and close_idx > i + 1:
                    inner_pango = inline_markdown_to_pango(
                        text[i + 1 : close_idx],
                        references=refs,
                        footnote_index_by_id=fn_map,
                        dark=dark,
                        _depth=_depth + 1,
                    )
                    out.append(f"<i>{inner_pango}</i>")
                    i = close_idx + 1
                    continue

        # 13. Superscript (^...^)
        if ch == "^" and i + 1 < length and text[i + 1] not in (" ", "^"):
            close_idx = text.find("^", i + 1)
            if close_idx != -1 and close_idx > i + 1 and "\n" not in text[i + 1 : close_idx]:
                inner = text[i + 1 : close_idx]
                if not inner.endswith(" "):
                    inner_pango = inline_markdown_to_pango(
                        inner,
                        references=refs,
                        footnote_index_by_id=fn_map,
                        dark=dark,
                        _depth=_depth + 1,
                    )
                    out.append(f"<sup><small>{inner_pango}</small></sup>")
                    i = close_idx + 1
                    continue

        # 14. Subscript (~...~, single tilde)
        if ch == "~" and i + 1 < length and text[i + 1] not in (" ", "~"):
            close_idx = text.find("~", i + 1)
            if (
                close_idx != -1
                and close_idx > i + 1
                and (close_idx + 1 >= length or text[close_idx + 1] != "~")
                and "\n" not in text[i + 1 : close_idx]
            ):
                inner = text[i + 1 : close_idx]
                if not inner.endswith(" "):
                    inner_pango = inline_markdown_to_pango(
                        inner,
                        references=refs,
                        footnote_index_by_id=fn_map,
                        dark=dark,
                        _depth=_depth + 1,
                    )
                    out.append(f"<sub><small>{inner_pango}</small></sub>")
                    i = close_idx + 1
                    continue

        # 15. Inline math ($expr$)
        if ch == "$" and i + 1 < length and text[i + 1] not in (" ", "$"):
            close_idx = text.find("$", i + 1)
            if close_idx != -1 and close_idx > i + 1:
                inner = text[i + 1 : close_idx]
                if "\n" not in inner and not inner.endswith(" ") and not re.match(r"^\d+(?:[.,]\d+)?$", inner):
                    out.append(f'<tt><i><span foreground="{accent}">{GLib.markup_escape_text(inner)}</span></i></tt>')
                    i = close_idx + 1
                    continue

        # 16. Bare URL autolink
        if (text.startswith("https://", i) or text.startswith("http://", i)) and (
            i == 0 or text[i - 1] in " \t\n([{- "
        ):
            um = re.match(r"^(https?://[^\s<>()]+(?:\([^\s<>()]*\)[^\s<>()]*)*)", text[i:])
            if um:
                raw_url = um.group(1).rstrip(".,;:!?")
                safe = sanitize_safe_url(raw_url)
                if safe:
                    out.append(f'<a href="{GLib.markup_escape_text(safe)}">{GLib.markup_escape_text(raw_url)}</a>')
                    i += len(raw_url)
                    continue

        out.append(GLib.markup_escape_text(ch))
        i += 1

    return "".join(out)
